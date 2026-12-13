"""Resolve per-print artwork identity (`artworkId` and `konamiIllustrationId`) across all cards.

    uv run python tools/import_artworks.py [--offline] [--refresh] [--cache PATH]

Single-art cards receive their sole `card.images[0].id` as `artworkId` on every print. Multi-art candidates (cards
with >1 entry in `card.images`, BabelCDB alternate-art passcodes, or art-related print variants) are queried against
Konami's official Card Database (`card_en_<cid>.html` and `card_ja_<cid>.html`), assuming `pack_iid_<N>` illustration
IDs align across EN and JA (regional/censored TCG-vs-OCG art pairs that share a single Konami `ciid` stamp only
`konamiIllustrationId` without guessing `artworkId`). Curated overrides live in `mappings/artworks.json`; unresolved or
ambiguous multi-art prints are written to `review/artworks.json` instead of guessed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from collections import defaultdict
from collections.abc import Mapping
from pathlib import Path

import babelcdb
import decisions
import fetch
import konami_db
import rarities
import sources
import ygjson

MAPPINGS = ygjson.ROOT / "mappings" / "artworks.json"
REVIEW = ygjson.ROOT / "review" / "artworks.json"

_ART_VARIANT_RE = re.compile(
    r"\b(?:art|artwork|alt|alternate|original|new|tablet|arkana|bandai|manga|anime|version|ver)\b",
    re.IGNORECASE,
)
_ORIG_VARIANT_RE = re.compile(r"(?:^|-)(?:original-art(?:work)?|1st-art)(?:$|-)", re.IGNORECASE)
_ALT_VARIANT_RE = re.compile(r"(?:^|-)(?:alternate-art|alt-art|new-art(?:work)?|2nd-art)(?:$|-)", re.IGNORECASE)
_UNREGION_RE = re.compile(r"^([A-Z0-9]+)-[A-Z]{0,2}(\d+[A-Z]?)$")

# Konami DB rarity names/abbreviations (EN and JA) beyond rarities.ALIASES.
_KONAMI_RARITIES: dict[str, str] = {
    "normal": "common",
    "collectors rare": "collectors_rare",
    "secret rare (special blue version)": "secret_rare",
    "secret rare (special red version)": "secret_rare",
    "quarter century secret rare": "qc_secret_rare",
    "n": "common",
    "npr": "normal_parallel_rare",
    "se": "secret_rare",
    "ul": "ultra_rare",
    "ut": "ultimate_rare",
    "ur": "ultra_rare",
    "sr": "super_rare",
    "gr": "gold_rare",
    "hr": "holographic_rare",
    "cr": "collectors_rare",
    "20th": "20th_secret_rare",
    "pse": "prismatic_secret",
    "qcse": "qc_secret_rare",
    "exse": "extra_secret_rare",
    "hg": "holographic_rare",
    "ノーマル": "common",
    "ノーマルパラレル": "normal_parallel_rare",
    "レア": "rare",
    "スーパーレア": "super_rare",
    "ウルトラレア": "ultra_rare",
    "シークレットレア": "secret_rare",
    "アルティメットレア": "ultimate_rare",
    "ホログラフィックレア": "holographic_rare",
    "コレクターズレア": "collectors_rare",
    "ミレニアムレア": "millennium_rare",
    "ミレニアムスーパーレア": "millennium_super",
    "ミレニアムウルトラレア": "millennium_ultra",
    "ミレニアムシークレットレア": "millennium_secret",
    "ミレニアムゴールドレア": "millennium_gold_rare",
    "ゴールドレア": "gold_rare",
    "ゴールドシークレットレア": "gold_secret_rare",
    "プレミアムゴールドレア": "premium_gold_rare",
    "プリズマティックシークレットレア": "prismatic_secret",
    "クォーターセンチュリーシークレットレア": "qc_secret_rare",
    "20thシークレットレア": "20th_secret_rare",
    "エクストラシークレットレア": "extra_secret_rare",
    "10000シークレットレア": "10000_secret_rare",
    "ウルトラシークレットレア": "ultra_secret_rare",
    "kcレア": "kc_rare",
    "kcウルトラレア": "kc_ultra",
    "kcノーマル": "kc_common",
    "オーバーラッシュレア": "unknown",
}


def konami_rarity(kp: konami_db.CardPrint) -> str | None:
    """Map a Konami CardPrint's rarity name/abbreviation onto a canonical ygjson rarity code, or None."""
    for raw in (kp.rarity_name, kp.rarity_abbr):
        if not raw:
            continue
        cleaned = raw.strip()
        if not cleaned:
            continue
        low = cleaned.casefold()
        if low in _KONAMI_RARITIES:
            val = _KONAMI_RARITIES[low]
            return None if val == "unknown" else val
        canon = rarities.canonical(cleaned)
        if canon != rarities.UNKNOWN:
            return canon
    return None


def unregion(number: str | None) -> str | None:
    """Strip region letters from a card number (`LOB-EN005` -> `LOB-005`, `LOB-E005` -> `LOB-005`)."""
    if not number:
        return None
    m = _UNREGION_RE.match(number.strip().upper())
    return f"{m.group(1)}-{m.group(2)}" if m else None


def babelcdb_alt_passcodes(cdb: Mapping[int, babelcdb.CdbCard]) -> set[int]:
    """Passcodes (both base and alternate) of cards that have same-name alternate-art rows in BabelCDB."""
    out: set[int] = set()
    for row in cdb.values():
        if row.alias and row.alias in cdb and cdb[row.alias].name == row.name:
            out.add(row.alias)
            out.add(row.passcode)
    return out


def card_passcodes(card: dict) -> set[int]:
    """Every integer passcode associated with `card`: its `passcode`, numeric `id`, and `images[].id`."""
    codes: set[int] = set()
    pc = card.get("passcode")
    if isinstance(pc, int):
        codes.add(pc)
    if str(card["id"]).isdigit():
        codes.add(int(card["id"]))
    for img in card.get("images", []):
        if isinstance(img.get("id"), int):
            codes.add(img["id"])
    return codes


def is_candidate(card: dict, alt_passcodes: set[int]) -> bool:
    """Whether `card` might have more than one artwork and should be checked against Konami's Card Database."""
    if len(card.get("images", [])) > 1:
        return True
    if card_passcodes(card) & alt_passcodes:
        return True
    return any(_ART_VARIANT_RE.search(p.get("variant") or "") for p in card.get("prints", []))


def load_mappings(path: Path = MAPPINGS) -> dict[str, dict]:
    """Load `mappings/artworks.json` (`{"cards": {card_id: {...}}}`), or empty dict when absent."""
    if not path.exists():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    cards = doc.get("cards", {})
    if not isinstance(cards, dict):
        raise ValueError(f"{path.name}: 'cards' must be an object")
    for cid, entry in cards.items():
        if not str(entry.get("why", "")).strip():
            raise ValueError(f"{path.name}: card {cid!r} has no why")
    return cards


def _ciid_to_artwork(card: dict, all_ciids: set[int], override: Mapping | None) -> dict[int, int]:
    """Map Konami illustration IDs (`ciid`) to `card.images[].id` without guessing."""
    images = card.get("images", [])
    img_ids = [img["id"] for img in images]
    img_id_set = set(img_ids)

    if override and isinstance(override.get("ciidToArtworkId"), Mapping):
        mapped: dict[int, int] = {}
        for k, v in override["ciidToArtworkId"].items():
            ciid = int(k)
            art_id = int(v)
            if art_id not in img_id_set:
                raise ValueError(
                    f"mappings/artworks.json: card {card['id']} maps ciid {ciid} to unknown image {art_id}"
                )
            mapped[ciid] = art_id
        return mapped

    if not img_ids:
        return {}
    pc = card.get("passcode")
    if len(img_ids) == 1:
        if len(all_ciids) == 1:
            return {next(iter(all_ciids)): img_ids[0]}
        if 1 in all_ciids and (pc is None or img_ids[0] == pc):
            return {1: img_ids[0]}
        return {}
    if len(img_ids) == 2:
        if len(all_ciids) == 1:
            # 2 images vs 1 Konami ciid (e.g. regional/censored art): Konami cannot distinguish which image a print
            # uses, so never guess artworkId (unless curated in mappings/artworks.json).
            return {}
        if all_ciids == {1, 2} and (pc is None or img_ids[0] == pc):
            return {1: img_ids[0], 2: img_ids[1]}
        if 1 in all_ciids and isinstance(pc, int) and img_ids[0] == pc:
            return {1: img_ids[0]}
        return {}
    # >= 3 images: only map ciid 1 automatically when it matches card.passcode; curated mappings cover the rest.
    if 1 in all_ciids and isinstance(pc, int) and pc in img_id_set:
        return {1: pc}
    return {}


def _unique_ciid(rows: list[konami_db.CardPrint]) -> int | None:
    ciids = {r.illustration_id for r in rows if r.illustration_id is not None}
    return next(iter(ciids)) if len(ciids) == 1 else None


def _all_ciids_of(rows: list[konami_db.CardPrint]) -> set[int]:
    return {r.illustration_id for r in rows if r.illustration_id is not None}


def _match_print_ciid(
    p: dict,
    siblings: list[dict],
    set_pids: Mapping[str, set[int]],
    by_number: Mapping[str, list[konami_db.CardPrint]],
    by_unregion: Mapping[str, list[konami_db.CardPrint]],
    by_pid: Mapping[int, list[konami_db.CardPrint]],
) -> tuple[int | None, str | None, list[int]]:
    """Resolve one print `p` to a Konami `ciid`. Returns `(ciid, failure_reason, candidate_ciids)`."""
    rarity = p.get("rarity")
    number = (p.get("number") or "").strip().upper()
    lang_numbers = [
        str(info["number"]).strip().upper()
        for info in (p.get("languages") or {}).values()
        if isinstance(info, Mapping) and info.get("number")
    ]
    pids = set_pids.get(p["set"], set())

    def try_rows(rows: list[konami_db.CardPrint]) -> tuple[int | None, set[int]]:
        if not rows:
            return None, set()
        if rarity:
            r_rows = [r for r in rows if konami_rarity(r) == rarity]
            if (u := _unique_ciid(r_rows)) is not None:
                return u, {u}
        if (u := _unique_ciid(rows)) is not None:
            return u, {u}
        return None, _all_ciids_of(rows)

    ambiguous_pool: set[int] = set()

    # Tier 1: exact print number.
    if number and (rows := by_number.get(number, [])):
        u, pool = try_rows(rows)
        if u is not None:
            return u, None, [u]
        ambiguous_pool = pool

    # Tier 2: exact non-EN language numbers attached to this print.
    if not ambiguous_pool:
        lang_rows = [r for ln in lang_numbers for r in by_number.get(ln, [])]
        if lang_rows:
            u, pool = try_rows(lang_rows)
            if u is not None:
                return u, None, [u]
            ambiguous_pool = pool

    # Tier 3: set's Konami pack ID(s).
    if not ambiguous_pool and pids:
        pid_rows = [r for pid in pids for r in by_pid.get(pid, [])]
        if pid_rows:
            u, pool = try_rows(pid_rows)
            if u is not None:
                return u, None, [u]
            ambiguous_pool = pool

    # Tier 4: unregioned card number (e.g. LOB-005 <-> LOB-EN005).
    if not ambiguous_pool:
        unreg = unregion(number)
        if unreg and (rows := by_unregion.get(unreg, [])):
            u, pool = try_rows(rows)
            if u is not None:
                return u, None, [u]
            ambiguous_pool = pool

    # Tier 5: variant disambiguation when one set/number holds multiple artworks.
    if len(ambiguous_pool) >= 2:
        variant = p.get("variant") or ""
        if _ORIG_VARIANT_RE.search(variant) and 1 in ambiguous_pool:
            return 1, None, [1]
        if len(ambiguous_pool) == 2:
            lo, hi = sorted(ambiguous_pool)
            if _ALT_VARIANT_RE.search(variant):
                return hi, None, [hi]
            if not variant:
                # Plain print beside an explicit alternate-art sibling at the same (set, number, rarity).
                has_alt_sibling = any(
                    s is not p
                    and s.get("set") == p.get("set")
                    and s.get("number") == p.get("number")
                    and s.get("rarity") == p.get("rarity")
                    and _ALT_VARIANT_RE.search(s.get("variant") or "")
                    for s in siblings
                )
                if has_alt_sibling:
                    return lo, None, [lo]
        return None, "ambiguous-konami-ciids", sorted(ambiguous_pool)

    return None, "no-konami-match", []


def resolve_card(
    card: dict,
    details: list[konami_db.CardDetail],
    set_pids: Mapping[str, set[int]],
    override: Mapping | None,
    *,
    candidate: bool,
) -> list[dict]:
    """Stamp `artworkId` / `konamiIllustrationId` on `card`'s images and prints; return review rows for unresolved
    prints."""
    images = card.get("images", [])
    for img in images:
        img.pop("konamiIllustrationId", None)
    for p in card.get("prints", []):
        p.pop("artworkId", None)
        p.pop("konamiIllustrationId", None)

    if not candidate:
        if len(images) == 1:
            art_id = images[0]["id"]
            for p in card.get("prints", []):
                p["artworkId"] = art_id
        return []

    all_rows: list[konami_db.CardPrint] = [kp for d in details for kp in d.prints if kp.illustration_id is not None]
    all_ciids: set[int] = {kp.illustration_id for kp in all_rows if kp.illustration_id is not None}
    for d in details:
        all_ciids.update(d.illustration_ids)

    ciid_map = _ciid_to_artwork(card, all_ciids, override)
    art_to_ciid: dict[int, int] = {}
    for ciid, art_id in sorted(ciid_map.items()):
        art_to_ciid.setdefault(art_id, ciid)
    for img in images:
        if (img_ciid := art_to_ciid.get(img["id"])) is not None:
            img["konamiIllustrationId"] = img_ciid

    # If Konami confirms only 1 artwork and YGOPRODeck has only 1 image, it is genuinely single-art.
    if len(images) == 1 and len(all_ciids) <= 1:
        art_id = images[0]["id"]
        sole_ciid = next(iter(all_ciids), None)
        for p in card.get("prints", []):
            p["artworkId"] = art_id
            if sole_ciid is not None:
                p["konamiIllustrationId"] = sole_ciid
        return []

    by_number: dict[str, list[konami_db.CardPrint]] = defaultdict(list)
    by_unregion: dict[str, list[konami_db.CardPrint]] = defaultdict(list)
    by_pid: dict[int, list[konami_db.CardPrint]] = defaultdict(list)
    for kp in all_rows:
        if kp.card_number:
            num = kp.card_number.strip().upper()
            by_number[num].append(kp)
            if unreg := unregion(num):
                by_unregion[unreg].append(kp)
        by_pid[kp.pid].append(kp)

    print_art_override = (override or {}).get("printArtwork") or {}
    print_ciid_override = (override or {}).get("printCiid") or {}
    img_id_set = {img["id"] for img in images}

    review_rows: list[dict] = []
    prints = card.get("prints", [])
    for p in prints:
        pid = p["id"]
        if pid in print_art_override or pid in print_ciid_override:
            if pid in print_art_override:
                art_id = int(print_art_override[pid])
                if art_id not in img_id_set:
                    raise ValueError(f"mappings/artworks.json: print {pid} maps to unknown image {art_id}")
                p["artworkId"] = art_id
            if pid in print_ciid_override:
                p["konamiIllustrationId"] = int(print_ciid_override[pid])
            elif "artworkId" in p and p["artworkId"] in art_to_ciid:
                p["konamiIllustrationId"] = art_to_ciid[p["artworkId"]]
            continue

        # Single Konami ciid on a 2-image regional/censored card (e.g. Dian Keto): only stamp Konami ciid when safe.
        if len(all_ciids) == 1 and len(images) > 1:
            sole_ciid = next(iter(all_ciids))
            p["konamiIllustrationId"] = sole_ciid
            if sole_ciid in ciid_map:
                p["artworkId"] = ciid_map[sole_ciid]
            continue

        matched_ciid, reason, cands = _match_print_ciid(p, prints, set_pids, by_number, by_unregion, by_pid)
        if matched_ciid is not None:
            p["konamiIllustrationId"] = matched_ciid
            if matched_ciid in ciid_map:
                p["artworkId"] = ciid_map[matched_ciid]
            continue

        review_rows.append({
            "card": card["id"],
            "name": card["name"],
            "konamiId": card.get("identifiers", {}).get("konamiId"),
            "print": pid,
            "set": p["set"],
            "number": p.get("number"),
            "rarity": p.get("rarity"),
            "variant": p.get("variant"),
            "reason": reason or "unresolved",
            "candidateCiids": cands,
            "cardImages": [img["id"] for img in images],
        })
    return review_rows


def run(
    *,
    konami_cache: Path = konami_db.CACHE,
    babel_cache: Path = babelcdb.CACHE,
    mappings_path: Path = MAPPINGS,
    review_path: Path = REVIEW,
    refresh: bool = False,
) -> dict[str, int]:
    """Run artwork resolution across all cards in `data/cards/` and save updated card files + review/artworks.json."""
    sets = ygjson.load_sets()
    set_pids: dict[str, set[int]] = {}
    set_markets: dict[str, str] = {}
    for s in sets:
        set_markets[s["id"]] = s.get("market", "tcg")
        k_ids = s.get("identifiers", {}).get("konamiDatabaseIds")
        if isinstance(k_ids, list):
            set_pids[s["id"]] = {int(v) for v in k_ids if isinstance(v, int)}
        elif isinstance(k_ids, Mapping):
            set_pids[s["id"]] = {int(v) for v in k_ids.values() if isinstance(v, int)}

    cdb_path = babel_cache / "cards.cdb"
    alt_passcodes = babelcdb_alt_passcodes(babelcdb.read_cdb(cdb_path)) if cdb_path.exists() else set()
    overrides = load_mappings(mappings_path)

    files = ygjson.load_cards()
    cards = [c for body in files.values() for c in body.get("cards", [])]

    candidates = [c for c in cards if is_candidate(c, alt_passcodes)]
    candidate_ids = {c["id"] for c in candidates}

    details_by_cid: dict[int, list[konami_db.CardDetail]] = {}
    fetched = 0
    for c in candidates:
        cid = c.get("identifiers", {}).get("konamiId")
        if not isinstance(cid, int) or cid in details_by_cid:
            continue
        card_markets = {set_markets.get(p["set"], "tcg") for p in c.get("prints", [])}
        locales: list[str] = []
        if "tcg" in card_markets or len(c.get("images", [])) > 1 or not card_markets:
            locales.append("en")
        if "ocg" in card_markets or len(c.get("images", [])) > 1 or not card_markets:
            locales.append("ja")
        card_details: list[konami_db.CardDetail] = []
        for loc in locales:
            path = konami_cache / f"card_{loc}_{cid}.html"
            if refresh or not path.exists():
                fetched += 1
            card_details.append(konami_db.fetch_card_detail(cid, loc, cache=konami_cache, refresh=refresh))
        details_by_cid[cid] = card_details

    review_rows: list[dict] = []
    prints_total = 0
    prints_artwork = 0
    prints_konami = 0
    for letter, body in sorted(files.items()):
        for c in body.get("cards", []):
            cid = c.get("identifiers", {}).get("konamiId")
            details = details_by_cid.get(cid, []) if isinstance(cid, int) else []
            review_rows.extend(
                resolve_card(c, details, set_pids, overrides.get(c["id"]), candidate=c["id"] in candidate_ids)
            )
            for p in c.get("prints", []):
                prints_total += 1
                if "artworkId" in p:
                    prints_artwork += 1
                if "konamiIllustrationId" in p:
                    prints_konami += 1
        ygjson.save_json(ygjson.CARDS / f"{letter}.json", body)

    review_rows.sort(key=lambda r: (r["card"], r["print"]))
    decisions.save_review(review_path, {"unresolved": review_rows})

    if (snap := sources.konami(konami_cache)) is not None:
        sources.record("konami", snap)

    return {
        "candidates": len(candidates),
        "fetched": fetched,
        "prints": prints_total,
        "withArtworkId": prints_artwork,
        "withKonamiCiid": prints_konami,
        "unresolved": len(review_rows),
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--offline", action="store_true", help="read cached files only; fail if a fetch is needed")
    ap.add_argument("--refresh", action="store_true", help="re-fetch Konami card detail pages even when cached")
    ap.add_argument("--cache", type=Path, default=konami_db.CACHE, help="Konami cache directory")
    args = ap.parse_args(argv)

    prev = os.environ.get(fetch.OFFLINE)
    if args.offline:
        os.environ[fetch.OFFLINE] = "1"
    try:
        offline = bool(os.environ.get(fetch.OFFLINE))
        stats = run(konami_cache=args.cache, refresh=args.refresh and not offline)
    finally:
        if args.offline:
            if prev is None:
                os.environ.pop(fetch.OFFLINE, None)
            else:
                os.environ[fetch.OFFLINE] = prev
    print(
        f"artworks: {stats['candidates']} multi-art candidates ({stats['fetched']} Konami pages fetched), "
        f"{stats['withArtworkId']}/{stats['prints']} prints with artworkId, "
        f"{stats['withKonamiCiid']} with konamiIllustrationId, {stats['unresolved']} to review"
    )


if __name__ == "__main__":
    main()
