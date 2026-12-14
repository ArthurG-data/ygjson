"""Backfill per-print card scans from cached YGOJSON (post-mint) and Yugipedia `Set Card Galleries:`.

    uv run python tools/import_scans.py [--offline] [--refresh]

Runs after `import_tcgcsv`, `import_languages`, and `import_ocg`:
  1. Post-mint YGOJSON pass (offline): matches cached `.cache/ygojson/sets.json` `cardImages` onto prints that were
     minted after `import_ygojson` ran (`source == "tcgplayer"` and colour variants like `rare-blue`), plus any
     remaining English or Western non-English prints missing a scan edition.
  2. Yugipedia gallery pass: lists `Set Card Galleries:` (namespace 3024) via `yugipedia.allpages`, fetches image
     lists via batched `yugipedia.gallery_images` ONLY for sets/languages still missing scans, parses the standard
     `<CardName>-<SET>-<REGION>-<RARITY>[-<ED>][-<TAG>].png` filenames, and attaches deterministic CDN URLs
     (`yugipedia.img_url`) when a filename maps uniquely to one print. Zero guesses on ambiguous multi-art/variant
     collisions.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import urllib.parse
from collections.abc import Mapping
from pathlib import Path

import fetch
import import_ygojson
import rarities
import sources
import ygjson
import yugipedia

GALLERY_NAMESPACE = 3024
_EDITION_ORDER = ("first", "unlimited", "limited", "standard")
_GALLERY_EDITIONS = {"1E": "first", "UE": "unlimited", "LE": "limited", "ST": "standard"}
_TCG_NON_EN = {"FR": "fr", "DE": "de", "IT": "it", "SP": "es", "PT": "pt"}
_OCG_REGIONS = {"JP", "KR", "AE", "SC", "TC", "CN"}

_GALLERY_TITLE_RE = re.compile(
    r"^Set Card Galleries:(.+?)\s+\((TCG|OCG)-([A-Z]{2})(?:-(1E|UE|LE|ST))?\)$"
)
_FILENAME_RE = re.compile(
    r"^(.+?)-([A-Z0-9]{2,8})-(EN|NA|EU|AU|FR|DE|IT|SP|PT|JP|KR|AE|SC|TC|CN|OC|C|E|F|G|I|P|S|K)-([A-Za-z0-9]+)(?:-(.+))?\.(?:png|jpe?g|webp)$",
    re.IGNORECASE,
)

# Yugipedia gallery rarity abbreviations -> canonical ygjson rarity codes.
_GALLERY_RARITIES: dict[str, str] = {
    "c": "common",
    "r": "rare",
    "sr": "super_rare",
    "ur": "ultra_rare",
    "scr": "secret_rare",
    "utr": "ultimate_rare",
    "cr": "collectors_rare",
    "pcr": "collectors_rare",
    "pur": "ultimate_rare",
    "str": "starlight_rare",
    "qcscr": "qc_secret_rare",
    "pscr": "prismatic_secret",
    "plscr": "platinum_secret_rare",
    "plr": "platinum_rare",
    "gur": "gold_rare",
    "gscr": "gold_secret_rare",
    "pgr": "premium_gold_rare",
    "gr": "ghost_rare",
    "ggr": "ghost_gold_rare",
    "sfr": "starfoil_rare",
    "msr": "mosaic_rare",
    "shr": "shatterfoil_rare",
    "sp": "short_print",
    "ssp": "super_short_print",
    "nr": "short_print",
    "npr": "normal_parallel_rare",
    "rpr": "rare_parallel_rare",
    "spr": "super_parallel_rare",
    "upr": "ultra_parallel_rare",
    "scpr": "secret_parallel_rare",
    "dnpr": "dt_normal_parallel",
    "drpr": "dt_rare_parallel",
    "dnrpr": "dt_rare_parallel",
    "dspr": "dt_super_parallel",
    "dupr": "dt_ultra_parallel",
    "dscpr": "dt_secret_parallel",
    "hgr": "holographic_rare",
    "hr": "holographic_rare",
    "hpr": "holographic_parallel_rare",
    "hgpr": "holographic_parallel_rare",
    "20scr": "20th_secret_rare",
    "escr": "extra_secret_rare",
    "escpr": "extra_secret_parallel",
    "uscr": "ultra_secret_rare",
    "10000scr": "10000_secret_rare",
    "mr": "millennium_rare",
    "mlr": "millennium_rare",
    "mspr": "millennium_super",
    "mlsr": "millennium_super",
    "mur": "millennium_ultra",
    "mlur": "millennium_ultra",
    "mscr": "millennium_secret",
    "mlscr": "millennium_secret",
    "mgr": "millennium_gold_rare",
    "mlgr": "millennium_gold_rare",
    "kcc": "kc_common",
    "kcr": "kc_rare",
    "kcur": "kc_ultra",
    "gmr": "grand_master_rare",
    "phr": "pharaohs_rare",
    "urpr": "pharaohs_rare",
    "scrpr": "secret_pharaohs_rare",
}

_COLOUR_TOKENS = frozenset({"red", "blue", "green", "purple", "silver", "gold", "black", "white", "bronze", "teal"})
_ALT_ART_TOKENS = frozenset({"aa", "alt", "altart", "alternateart"})
_SKIP_TOKENS = frozenset({"op", "proxy", "tf", "md", "dl", "anime", "manga", "vg"})


def compact_name(name: str) -> str:
    """Normalise a card name to the alphanumeric key Yugipedia scan filenames start with."""
    return re.sub(r"[^A-Za-z0-9]", "", name).casefold()


def _order_scans(scans: Mapping[str, str]) -> dict[str, str]:
    return {ed: scans[ed] for ed in _EDITION_ORDER if ed in scans}


def _yugipedia_page_of_set(s: dict) -> str | None:
    """Extract the Yugipedia page title from a set's `releases[0].keyArt.source`, if present."""
    for rel in s.get("releases") or []:
        src = (rel.get("keyArt") or {}).get("source")
        if isinstance(src, str) and "/wiki/" in src:
            tail = src.split("/wiki/", 1)[1].split("#", 1)[0]
            return urllib.parse.unquote(tail).replace("_", " ")
    return None


def prune_invalid_scans(sets: list[dict], cards: list[dict]) -> int:
    """Remove scans that violate settled print/language editions, point to `.gif` files, or carry a filename rarity
    that matches a different sibling print at the same `(set, card, number)` (e.g. a Ghost Rare scan attached to an
    Ultra Rare print when a Ghost Rare print exists at that number). Returns the number of scans removed."""
    set_editions = {
        s["id"]: s.get("editions") or (["standard"] if s.get("market") == "ocg" else [])
        for s in sets
    }
    sibling_rarities: dict[tuple[str, str, str], set[str]] = collections.defaultdict(set)
    for c in cards:
        for p in c.get("prints", []):
            if num := p.get("number"):
                sibling_rarities[(p["set"], c["id"], num)].add(p["rarity"])

    def _is_valid(p: dict, cid: str, ed: str, url: str, allowed_eds: set[str]) -> bool:
        if ed not in allowed_eds:
            return False
        if url.lower().endswith(".gif"):
            return False
        if num := p.get("number"):
            fname = urllib.parse.unquote(url.rsplit("/", 1)[-1])
            parsed = parse_scan_filename(fname)
            if parsed and parsed[3] and parsed[3] != p["rarity"]:
                if parsed[3] in sibling_rarities.get((p["set"], cid, num), ()):
                    return False
        return True

    removed = 0
    for c in cards:
        cid = c["id"]
        for p in c.get("prints", []):
            set_eds = set_editions.get(p["set"], [])
            if scans := p.get("scans"):
                allowed = set(ygjson.print_editions(p, set_eds))
                kept = {ed: url for ed, url in scans.items() if _is_valid(p, cid, ed, url, allowed)}
                removed += len(scans) - len(kept)
                if kept:
                    p["scans"] = _order_scans(kept)
                else:
                    p.pop("scans", None)
            for entry in (p.get("languages") or {}).values():
                if l_scans := entry.get("scans"):
                    allowed = set(ygjson.language_editions(entry, set_eds))
                    kept = {ed: url for ed, url in l_scans.items() if _is_valid(p, cid, ed, url, allowed)}
                    removed += len(l_scans) - len(kept)
                    if kept:
                        entry["scans"] = _order_scans(kept)
                    else:
                        entry.pop("scans", None)
    return removed


def backfill_from_ygojson(sets: list[dict], cards: list[dict], ygojson_cache: Path = import_ygojson.CACHE) -> int:
    """Fill missing scans on TCG prints (including TCGplayer-minted and colour-variant prints) from cached YGOJSON."""
    sets_path = ygojson_cache / "sets.json"
    if not sets_path.exists():
        return 0
    ygo_sets = {g["id"]: g for g in json.loads(sets_path.read_text(encoding="utf-8"))}

    card_of: dict[str, str] = {}
    for c in cards:
        yid = (c.get("identifiers") or {}).get("ygojsonId")
        if yid:
            card_of[yid] = c["id"]

    ours: dict[tuple[str, str, str], list[dict]] = collections.defaultdict(list)
    versions: dict[tuple[str, str, str], list[dict]] = collections.defaultdict(list)
    for c in cards:
        for p in c.get("prints", []):
            num = p.get("number")
            if not num:
                continue
            key = (p["set"], c["id"], num)
            if p.get("variant"):
                versions[key].append(p)
            elif ygjson.has_english(p):
                ours[key].append(p)

    added = 0
    for s in sorted(sets, key=lambda x: x["id"]):
        yid = (s.get("identifiers") or {}).get("ygojsonId")
        g = ygo_sets.get(yid) if yid else None
        if g is None:
            continue
        sid = s["id"]
        set_eds = s.get("editions") or []
        for code, locale in sorted((g.get("locales") or {}).items()):
            if code not in import_ygojson.ENGLISH_LOCALES:
                continue
            images = locale.get("cardImages") or {}
            if not images:
                continue
            printings: dict[tuple[str, str, str], list[dict]] = collections.defaultdict(list)
            for content in g.get("contents", []):
                if code not in content.get("locales", []):
                    continue
                for e in content.get("cards", []):
                    if e.get("card") in card_of and e.get("suffix"):
                        printings[(sid, card_of[e["card"]], import_ygojson.number_of(locale, e))].append(e)
            for key, entries in sorted(printings.items()):
                plain_entries = [e for e in entries if not import_ygojson._is_colour(e)]
                plain_prints = ours.get(key, [])
                for e in entries:
                    scanned = {
                        import_ygojson._EDITIONS[ed]: urls[e["id"]]
                        for ed, urls in images.items()
                        if ed in import_ygojson._EDITIONS and e["id"] in urls
                        and not str(urls[e["id"]]).lower().endswith(".gif")
                    }
                    if not scanned:
                        continue
                    target: dict | None = None
                    if import_ygojson._is_colour(e):
                        base, colour = e["rarity"].split("-", 1)
                        cands = [p for p in versions.get(key, []) if p.get("variant") == colour]
                        if len(cands) > 1:
                            cands = [p for p in cands if p["rarity"] == rarities.YGOJSON.get(base)]
                        if len(cands) == 1:
                            target = cands[0]
                    elif plain_prints:
                        rarity = rarities.YGOJSON.get(e.get("rarity") or "")
                        exact = [p for p in plain_prints if p["rarity"] == rarity]
                        twins = [x for x in plain_entries if rarities.YGOJSON.get(x.get("rarity") or "") == rarity]
                        if rarity and len(exact) == 1 and len(twins) == 1:
                            target = exact[0]
                        elif len(plain_prints) == 1 and len(plain_entries) == 1:
                            target = plain_prints[0]
                    if target is None:
                        continue
                    allowed = set(ygjson.print_editions(target, set_eds))
                    cur = target.get("scans") or {}
                    before = len(cur)
                    merged = dict(cur)
                    for ed, url in scanned.items():
                        if ed in allowed:
                            merged.setdefault(ed, url)
                    if len(merged) > before:
                        target["scans"] = _order_scans(merged)
                        added += len(merged) - before
    return added


def parse_gallery_title(title: str) -> tuple[str, str, str, str, str] | None:
    """Parse `Set Card Galleries:<Name> (<Market>-<Region>[-<Ed>])` into
    `(set_name, market, region, lang, edition)` or None."""
    m = _GALLERY_TITLE_RE.match(title)
    if not m:
        return None
    name, market_raw, region, ed_code = m.group(1), m.group(2), m.group(3), m.group(4)
    market = market_raw.lower()
    if market == "tcg":
        if ed_code not in _GALLERY_EDITIONS:
            return None
        edition = _GALLERY_EDITIONS[ed_code]
        if region in ("EN", "NA", "EU", "AU"):
            return name, "tcg", region, "en", edition
        if region in _TCG_NON_EN:
            return name, "tcg", region, _TCG_NON_EN[region], edition
        return None
    if market == "ocg":
        if region not in _OCG_REGIONS:
            return None
        # OCG sets in ygjson always use the `standard` edition.
        return name, "ocg", region, region.lower(), "standard"
    return None


def match_gallery_set(
    set_name: str,
    market: str,
    region: str,
    tcg_exact: Mapping[str, list[str]],
    tcg_norm: Mapping[str, list[str]],
    ocg_exact: Mapping[str, str],
) -> str | None:
    """Match a gallery's `(set_name, market, region)` to a single ygjson set ID, or None."""
    if market == "ocg":
        return ocg_exact.get(f"{set_name} (OCG-{region})")
    if len(cands := tcg_exact.get(set_name, [])) == 1:
        return cands[0]
    if len(cands := tcg_norm.get(ygjson.normalise(set_name), [])) == 1:
        return cands[0]
    return None


def parse_scan_filename(filename: str) -> tuple[str, str, str, str | None, tuple[str, ...]] | None:
    """Parse `<CardName>-<SET>-<REGION>-<RARITY>[-<TAGS>].<ext>` into
    `(compact_card_name, set_prefix, region, canonical_rarity, tag_tokens)` or None."""
    m = _FILENAME_RE.match(filename)
    if not m:
        return None
    raw_name, prefix, region, raw_rarity, tail = m.groups()
    name_key = compact_name(raw_name)
    if not name_key:
        return None
    r_low = raw_rarity.casefold()
    rarity = _GALLERY_RARITIES.get(r_low)
    extra_tokens: list[str] = []
    if rarity is None:
        for colour in sorted(_COLOUR_TOKENS):
            if r_low.endswith(colour) and (base := _GALLERY_RARITIES.get(r_low[:-len(colour)])):
                rarity = base
                extra_tokens.append(colour)
                break
    tokens = tuple([*extra_tokens, *(t.casefold() for t in (tail or "").split("-") if t)])
    if any(t in _SKIP_TOKENS for t in tokens):
        return None
    return name_key, prefix.upper(), region.upper(), rarity, tokens


def _matches_gallery_region(file_region: str, market: str, lang: str, gallery_region: str) -> bool:
    if market == "ocg":
        return file_region == gallery_region or (gallery_region == "KR" and file_region == "K")
    if lang == "en":
        return file_region in ("EN", "NA", "EU", "AU", "E", "C", "OC")
    allowed = {
        "fr": ("FR", "F"),
        "de": ("DE", "G"),
        "it": ("IT", "I"),
        "es": ("SP", "S"),
        "pt": ("PT", "P"),
    }
    return file_region in allowed.get(lang, ())


def _var_tokens(p: dict) -> set[str]:
    var = (p.get("variant") or "").casefold()
    return set(re.split(r"[-_\s]+", var)) if var else set()


def _is_alt_variant(p: dict) -> bool:
    var = (p.get("variant") or "").casefold()
    return "alternate-art" in var or "new-art" in var


def _pick_print_for_file(
    cands: list[dict],
    rarity: str | None,
    tokens: tuple[str, ...],
) -> dict | None:
    """Pick the single print matching a gallery scan filename, or None if unrecognized, mismatched, or ambiguous."""
    if rarity is None:
        return None
    pool = [p for p in cands if p.get("rarity") == rarity]
    if not pool:
        return None

    colours = [t for t in tokens if t in _COLOUR_TOKENS]
    has_aa = any(t in _ALT_ART_TOKENS for t in tokens)

    # Colour guard: colour-tagged scans require matching colour variants; untagged scans never match colour prints.
    if colours:
        pool = [p for p in pool if all(c in _var_tokens(p) for c in colours)]
    else:
        pool = [p for p in pool if not (_var_tokens(p) & _COLOUR_TOKENS)]
    if not pool:
        return None

    if has_aa:
        if len(pool) == 1:
            p = pool[0]
            if colours:
                return p if _is_alt_variant(p) else None
            var = (p.get("variant") or "").casefold()
            if var and not _is_alt_variant(p):
                return None
            return p
        matched = [p for p in pool if _is_alt_variant(p)]
        return matched[0] if len(matched) == 1 else None

    non_alt = [p for p in pool if not _is_alt_variant(p)]
    if len(non_alt) == 1:
        return non_alt[0]
    if not colours:
        plain = [p for p in non_alt if not p.get("variant")]
        return plain[0] if len(plain) == 1 else None
    return None


def backfill_from_galleries(
    sets: list[dict],
    cards: list[dict],
    *,
    yugipedia_cache: Path = yugipedia.DEFAULT_CACHE,
    refresh: bool = False,
) -> tuple[int, int, int]:
    """Backfill missing TCG EN, TCG non-EN, and OCG scans from Yugipedia `Set Card Galleries:`.
    Returns `(galleries_used, en_or_ocg_scans_added, non_en_scans_added)`."""
    tcg_exact: dict[str, list[str]] = collections.defaultdict(list)
    tcg_norm: dict[str, list[str]] = collections.defaultdict(list)
    ocg_exact: dict[str, str] = {}
    set_by_id = {s["id"]: s for s in sets}
    for s in sets:
        if s.get("market") == "ocg":
            ocg_exact[s["name"]] = s["id"]
        else:
            names = {s["name"]}
            if yp := _yugipedia_page_of_set(s):
                names.add(yp)
            for n in names:
                tcg_exact[n].append(s["id"])
                tcg_norm[ygjson.normalise(n)].append(s["id"])

    # Index prints per (set_id, compact_card_name) and detect which (set_id, lang, edition) have missing scans.
    prints_by_set_card: dict[tuple[str, str], list[dict]] = collections.defaultdict(list)
    need_en_or_ocg: set[tuple[str, str]] = set()  # (set_id, edition)
    need_non_en: set[tuple[str, str, str]] = set()  # (set_id, lang, edition)

    for c in cards:
        ckey = compact_name(c["name"])
        for p in c.get("prints", []):
            sid = p["set"]
            set_rec = set_by_id.get(sid)
            if set_rec is None:
                continue
            prints_by_set_card[(sid, ckey)].append(p)
            set_eds = set_rec.get("editions") or (["standard"] if set_rec.get("market") == "ocg" else [])
            if set_rec.get("market") == "ocg":
                for ed in ygjson.print_editions(p, set_eds):
                    if ed not in (p.get("scans") or {}):
                        need_en_or_ocg.add((sid, ed))
            else:
                if ygjson.has_english(p):
                    p_scans = p.get("scans") or {}
                    for ed in ygjson.print_editions(p, set_eds):
                        if ed not in p_scans:
                            need_en_or_ocg.add((sid, ed))
                for lang, entry in (p.get("languages") or {}).items():
                    if lang not in ("fr", "de", "it", "es", "pt"):
                        continue
                    l_eds = ygjson.language_editions(entry, set_eds)
                    l_scans = entry.get("scans") or {}
                    for ed in l_eds:
                        if ed not in l_scans:
                            need_non_en.add((sid, lang, ed))

    all_gallery_titles = yugipedia.allpages(GALLERY_NAMESPACE, cache=yugipedia_cache, refresh=refresh)

    # Select only gallery pages that match a set + language + edition with missing scans.
    wanted: list[tuple[str, str, str, str, str, str]] = []  # (title, sid, market, region, lang, edition)
    for title in sorted(all_gallery_titles):
        parsed = parse_gallery_title(title)
        if parsed is None:
            continue
        set_name, market, region, lang, edition = parsed
        sid = match_gallery_set(set_name, market, region, tcg_exact, tcg_norm, ocg_exact)
        if sid is None:
            continue
        if market == "ocg" or lang == "en":
            if (sid, edition) not in need_en_or_ocg:
                continue
        else:
            if (sid, lang, edition) not in need_non_en:
                continue
        wanted.append((title, sid, market, region, lang, edition))

    # Prefer EN over regional NA/EU/AU when ordering TCG English galleries for deterministic precedence.
    region_rank = {"EN": 0, "NA": 1, "EU": 2, "AU": 3}
    wanted.sort(key=lambda x: (x[1], x[4], x[5], region_rank.get(x[3], 9), x[0]))

    refresh_set = {w[0] for w in wanted} if refresh else ()
    images_by_title = yugipedia.gallery_images([w[0] for w in wanted], cache=yugipedia_cache, refresh=refresh_set)

    added_primary = 0
    added_non_en = 0
    for title, sid, market, region, lang, edition in wanted:
        set_eds = set_by_id[sid].get("editions") or (["standard"] if market == "ocg" else [])
        files = images_by_title.get(title) or []
        for fname in sorted(files):
            parsed_f = parse_scan_filename(fname)
            if parsed_f is None:
                continue
            name_key, _prefix, f_region, rarity, tokens = parsed_f
            if not _matches_gallery_region(f_region, market, lang, region):
                continue
            cands = prints_by_set_card.get((sid, name_key), [])
            if not cands:
                continue
            if market == "ocg":
                cands = [p for p in cands if edition in ygjson.print_editions(p, set_eds)]
            elif lang == "en":
                cands = [p for p in cands if ygjson.has_english(p) and edition in ygjson.print_editions(p, set_eds)]
            else:
                cands = [
                    p for p in cands
                    if lang in (p.get("languages") or {})
                    and edition in ygjson.language_editions(p["languages"][lang], set_eds)
                ]
            if not cands:
                continue
            target = _pick_print_for_file(cands, rarity, tokens)
            if target is None:
                continue
            url = yugipedia.img_url(fname)
            if market == "ocg" or lang == "en":
                cur = target.get("scans") or {}
                if edition not in cur:
                    target["scans"] = _order_scans({**cur, edition: url})
                    added_primary += 1
            else:
                entry = target["languages"][lang]
                cur = entry.get("scans") or {}
                if edition not in cur:
                    entry["scans"] = _order_scans({**cur, edition: url})
                    added_non_en += 1

    return len(wanted), added_primary, added_non_en


def run(
    *,
    ygojson_cache: Path = import_ygojson.CACHE,
    yugipedia_cache: Path = yugipedia.DEFAULT_CACHE,
    refresh: bool = False,
) -> dict[str, int]:
    """Run both scan backfill passes and save updated card files + sources.json."""
    sets = ygjson.load_sets()
    files = ygjson.load_cards()
    cards = [c for body in files.values() for c in body.get("cards", [])]

    pruned = prune_invalid_scans(sets, cards)
    ygo_added = backfill_from_ygojson(sets, cards, ygojson_cache=ygojson_cache)
    galleries, primary_added, non_en_added = backfill_from_galleries(
        sets, cards, yugipedia_cache=yugipedia_cache, refresh=refresh
    )

    for letter, body in sorted(files.items()):
        ygjson.save_json(ygjson.CARDS / f"{letter}.json", body)

    if (snap := sources.yugipedia(yugipedia_cache)) is not None:
        sources.record("yugipedia", snap)

    total_prints = sum(len(c.get("prints", [])) for c in cards)
    with_scans = sum(1 for c in cards for p in c.get("prints", []) if p.get("scans"))
    return {
        "pruned": pruned,
        "ygojsonAdded": ygo_added,
        "galleries": galleries,
        "galleryPrimaryAdded": primary_added,
        "galleryNonEnAdded": non_en_added,
        "printsWithScans": with_scans,
        "totalPrints": total_prints,
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--offline", action="store_true", help="read cached files only; fail if a fetch is needed")
    ap.add_argument("--refresh", action="store_true", help="re-fetch Yugipedia gallery lists even when cached")
    args = ap.parse_args(argv)

    prev = os.environ.get(fetch.OFFLINE)
    if args.offline:
        os.environ[fetch.OFFLINE] = "1"
    try:
        offline = bool(os.environ.get(fetch.OFFLINE))
        stats = run(refresh=args.refresh and not offline)
    finally:
        if args.offline:
            if prev is None:
                os.environ.pop(fetch.OFFLINE, None)
            else:
                os.environ[fetch.OFFLINE] = prev
    print(
        f"scans: -{stats['pruned']} pruned, +{stats['ygojsonAdded']} from cached YGOJSON, "
        f"+{stats['galleryPrimaryAdded']} primary & +{stats['galleryNonEnAdded']} non-EN from "
        f"{stats['galleries']} Yugipedia galleries "
        f"({stats['printsWithScans']}/{stats['totalPrints']} prints now have scans)"
    )


if __name__ == "__main__":
    main()
