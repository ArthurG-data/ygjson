"""Add Yugipedia's set infobox and archetype metadata to sets/sets.json, data/archetypes.json, and data/cards/*.json,
and write review/yugipedia.json.

    uv run python tools/import_yugipedia.py [--refresh]

Each set with source ygoprodeck is matched to its Yugipedia page: by mappings/yugipedia_sets.json override, else by
identifiers.yugipediaId, else by title (the set's name, then the name without a leading "Yu-Gi-Oh! "). The pages come
from .cache/yugipedia (see yugipedia.py; only a page not yet cached is fetched). The {{Infobox set}} of the page gives:

  type        mappings/set_types.json from the infobox type, then its series; two name rules on top (a set named
              "...Sneak Peek..." whose infobox type is a participation card is sneak_peek, a set named
              "...: Special Edition" is special_edition). A type the mapping lacks goes to review and leaves the
              set's current type.
  series      the infobox series as written, when it has one.
  identifiers yugipediaId (when found by title/override), konamiDatabaseIds united with every *database_id value.
  code        the prefix before the hyphen of `prefix` / `en_prefix`, only for a set whose code is UNKNOWN.
  releases[0] releaseDate when the set has none: the first date that parses of na_release_date, en_release_date,
              release_date, else the earliest of the other TCG regions' dates, never jp, kr, ae, sc or tc (a month-only
              date is the 1st).
              keyArt when the set has none and the infobox has an image: Special:FilePath of the file, the page as
              source.
  parent      a sneak_peek, special_edition or promo set (a promo only when its name says premiere or promotional
              card) gets the one booster that shares its code, whose name its name starts with, or that the two
              infoboxes' other_sets name (the child's lists the booster in italics or a link, the booster's lists the
              child). Two or more boosters go to review. A parent already on the set is kept.
  era         a set with no era takes the era of its release date, else its parent's.
  editions    a set with none takes the English card galleries the page links, by edition (yugipedia.english_editions);
              a page with no infobox gives them too. A set no page states any for is left with none, for import_tcgcsv
              to settle.

Archetypes (data/archetypes.json) are enriched from Yugipedia's `Category:TCG and OCG archetypes` (isArchetype: true),
`Category:TCG and OCG series` (isArchetype: false), and Semantic MediaWiki localized names + `Archseries` card
memberships: matched YGOPRODeck archetypes gain localized `names`, `isArchetype`, and `identifiers.yugipediaId`, and
additional TCG/OCG archetypes with at least one card in the catalog are added (`source: "yugipedia"`) with their card
memberships attached to `card.archetypes`.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
from collections.abc import Container, Mapping
from pathlib import Path

import decisions
import fetch
import ids
import import_ygoprodeck
import sources
import ygjson
import yugipedia
from ygjson import fold_name

MAPPING = ygjson.ROOT / "mappings" / "set_types.json"
SET_TITLES = ygjson.ROOT / "mappings" / "yugipedia_sets.json"
REVIEW = ygjson.ROOT / "review" / "yugipedia.json"
SOURCE = "ygoprodeck"
WIKI_SOURCE = "yugipedia"

_DATABASE_ID = re.compile(r"(?:^|_)database_id$")
_RELEASE_DATE = re.compile(r"release_date$")
_PREFERRED_DATES = ("na_release_date", "en_release_date", "release_date")
# The regions of the TCG's other languages. A jp, kr, ae, sc or tc date is an OCG release, not one of an English set.
_TCG_REGIONS = {"eu", "oc", "au", "fr", "de", "it", "sp", "sp-lat", "pt", "fc"}
_PROMO_CHILD = re.compile(r"premiere|promotional cards?", re.IGNORECASE)
_SNEAK_PEEK = re.compile(r"sneak peek", re.IGNORECASE)
_SPECIAL_EDITION = re.compile(r":\s*special edition\s*$", re.IGNORECASE)
_SPEED_DUEL = re.compile(r"\bspeed duel\b", re.IGNORECASE)

_SMW_NAME_PROPS: dict[str, str] = {
    "Japanese name": "ja",
    "French name": "fr",
    "German name": "de",
    "Italian name": "it",
    "Portuguese name": "pt",
    "Spanish name": "es",
    "Korean name": "ko",
    "Simplified Chinese name": "zh-CN",
    "Traditional Chinese name": "zh-TW",
}


def load_mapping(path: Path = MAPPING) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_set_titles(path: Path = SET_TITLES) -> dict[str, str]:
    """{set id: Yugipedia page title} overrides from mappings/yugipedia_sets.json."""
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {sid: str(entry["title"]) for sid, entry in raw.items() if isinstance(entry, dict) and entry.get("title")}


def _titles(set_name: str) -> list[str]:
    """The page titles to try for a set, in order."""
    titles = [set_name]
    if set_name.startswith("Yu-Gi-Oh! "):
        titles.append(set_name[len("Yu-Gi-Oh! "):])
    return titles


def map_type(ib: dict[str, str], name: str, mapping: dict) -> str | None:
    """Our type for an infobox, or None when its type is not in the mapping."""
    raw_type = fold_name(ib.get("type", ""))
    kind = mapping["types"].get(raw_type)
    if kind is None:
        return None
    series = fold_name(ib.get("series", ""))
    if series:
        exact = {fold_name(k): v for k, v in mapping["series"].items() if not k.endswith("*")}
        prefixes = sorted(((fold_name(k[:-1]), v) for k, v in mapping["series"].items() if k.endswith("*")),
                          key=lambda kv: -len(kv[0]))
        if series in exact:
            kind = exact[series]
        else:
            kind = next((v for p, v in prefixes if series.startswith(p)), kind)
    if "participation card" in raw_type and _SNEAK_PEEK.search(name):
        kind = "sneak_peek"
    if _SPECIAL_EDITION.search(name):
        kind = "special_edition"
    # Speed Duel is its own product line and format; Yugipedia files its boosters and boxes as plain ones.
    if _SPEED_DUEL.search(name):
        kind = "speed_duel"
    return kind


def database_ids(ib: dict[str, str]) -> list[int]:
    """Every *database_id value as an int, blanks and non-numbers skipped; a "a; b" list gives both."""
    found: set[int] = set()
    for key, value in ib.items():
        if _DATABASE_ID.search(key):
            found.update(int(part) for part in (p.strip() for p in value.split(";")) if part.isdigit())
    return sorted(found)


def _tcg_region(key: str) -> bool:
    """Whether a *_release_date key names only regions the TCG sells in (fr/de/it/sp_release_date does)."""
    return set(key.removesuffix("_release_date").split("/")) <= _TCG_REGIONS


def release_date(ib: dict[str, str]) -> str | None:
    """na, else en, else the undecorated release_date, else the earliest of the other TCG regions' release dates."""
    for key in _PREFERRED_DATES:
        if date := yugipedia.parse_date(ib.get(key)):
            return date
    others = [yugipedia.parse_date(v) for k, v in ib.items()
              if _RELEASE_DATE.search(k) and k not in _PREFERRED_DATES and _tcg_region(k)]
    return min((d for d in others if d), default=None)


def prefix_code(ib: dict[str, str]) -> str | None:
    """The part before the hyphen of the infobox's prefix, else en_prefix (LOB-EN -> LOB)."""
    for key in ("prefix", "en_prefix"):
        first = ib.get(key, "").split(";")[0].strip()
        if first and first.split("-")[0].strip():
            return first.split("-")[0].strip()
    return None


def key_art(ib: dict[str, str], title: str) -> dict | None:
    image = ib.get("image", "").split(";")[0].strip()
    if not image:
        return None
    return {"url": yugipedia.file_url(image), "source": yugipedia.page_url(title)}


def apply_infobox(s: dict, ib: dict[str, str], page: dict, write_id: bool, mapping: dict, eras: list[dict],
                  stats: collections.Counter, review_unmapped: list[dict]) -> None:
    """Fold one infobox into set s, touching only the fields the module docstring lists."""
    kind = map_type(ib, s["name"], mapping)
    if kind is None:
        if ib.get("type", "").strip():
            review_unmapped.append({"id": s["id"], "name": s["name"], "type": ib.get("type", ""),
                                    "series": ib.get("series", "")})
    else:
        s["type"] = kind
    if ib.get("series"):
        s["series"] = ib["series"]
    ids = dict(s.get("identifiers", {}))
    if write_id:
        ids["yugipediaId"] = page["pageid"]
    db_ids = sorted({*ids.get("konamiDatabaseIds", []), *database_ids(ib)})
    if db_ids:
        ids["konamiDatabaseIds"] = db_ids
    if ids:
        s["identifiers"] = ids
    if s["code"] == "UNKNOWN" and (code := prefix_code(ib)):
        s["code"] = code
        stats["codes"] += 1
    release = s["releases"][0]
    if not release.get("releaseDate") and (date := release_date(ib)):
        release["releaseDate"] = date
        stats["dates"] += 1
    if not release.get("keyArt") and (art := key_art(ib, page["title"])):
        release["keyArt"] = art
        stats["keyArt"] += 1
    if ("era" not in s and release.get("releaseDate")
            and (era := import_ygoprodeck.era_of(release["releaseDate"], eras))):
        s["era"] = era


def _child_eligible(s: dict) -> bool:
    return s["type"] in ("sneak_peek", "special_edition") or (
        s["type"] == "promo" and bool(_PROMO_CHILD.search(s["name"])))


def find_parents(sets: list[dict], raw_boxes: dict[str, dict[str, str]]) -> tuple[dict, dict]:
    """({child id: (booster id, evidence)}, {child id: [booster ids]}) for the children without a parent.

    Evidence is code, name or other_sets, joined with + when several name the same booster. raw_boxes is
    {set id: infobox_raw} for the sets that have a page."""
    # A reprint set (minted from a booster, so it has a parent and the booster's code and type) is not a parent itself.
    boosters = [s for s in sets if not ygjson.is_ocg_set(s) and s["type"] == "booster" and "parent" not in s]
    by_name = collections.defaultdict(list)
    for b in boosters:
        by_name[fold_name(b["name"])].append(b)
        if b["name"].startswith("Yu-Gi-Oh! "):
            by_name[fold_name(b["name"][len("Yu-Gi-Oh! "):])].append(b)
    # booster id -> the names its other_sets points at, whole or by item.
    listed = {}
    for b in boosters:
        raw = raw_boxes.get(b["id"], {}).get("other_sets", "")
        listed[b["id"]] = ({fold_name(n) for n in yugipedia.named_in(raw)}
                           | {fold_name(i) for i in yugipedia.clean(raw).split(";")})
    found, ambiguous = {}, {}
    for s in sorted(sets, key=lambda s: s["id"]):
        if ygjson.is_ocg_set(s) or "parent" in s or not _child_eligible(s):
            continue
        evidence = collections.defaultdict(set)
        for b in boosters:
            if b["id"] != s["id"] and s["code"] != "UNKNOWN" and b["code"] == s["code"]:
                evidence[b["id"]].add("code")
        child = fold_name(s["name"])
        starts = [b for b in boosters
                  if b["id"] != s["id"] and re.match(re.escape(fold_name(b["name"])) + r"(?![a-z0-9])", child)]
        # A booster whose name starts another matched booster's name is the shorter, vaguer match: keep the longest.
        starts = [b for b in starts
                  if not any(o is not b and fold_name(o["name"]).startswith(fold_name(b["name"])) for o in starts)]
        for b in starts:
            evidence[b["id"]].add("name")
        for name in yugipedia.named_in(raw_boxes.get(s["id"], {}).get("other_sets", "")):
            for b in by_name.get(fold_name(name), []):
                if b["id"] != s["id"]:
                    evidence[b["id"]].add("other_sets")
        for b in boosters:
            if b["id"] != s["id"] and child in listed[b["id"]]:
                evidence[b["id"]].add("other_sets")
        if len(evidence) == 1:
            (bid, kinds), = evidence.items()
            found[s["id"]] = (bid, "+".join(k for k in ("code", "name", "other_sets") if k in kinds))
        elif evidence:
            ambiguous[s["id"]] = sorted(evidence)
    return found, ambiguous


def inherit_eras(sets: list[dict]) -> int:
    """A set with no era takes its parent's (parents first, so a chain resolves). Returns how many got one."""
    by_id = {s["id"]: s for s in sets}
    count = 0
    changed = True
    while changed:
        changed = False
        for s in sets:
            if ygjson.is_ocg_set(s):
                continue
            parent = by_id.get(s.get("parent"))
            if "era" not in s and parent and "era" in parent:
                s["era"] = parent["era"]
                count += 1
                changed = True
    return count


def resolve_pages(sets: list[dict], cache: Path = yugipedia.DEFAULT_CACHE,
                  title_overrides: Mapping[str, str] | None = None) -> tuple[dict, collections.Counter]:
    """{set id: (page, found_by_title)} for the sets whose page exists, and how many were found each way."""
    pages: dict[str, tuple[dict, bool]] = {}
    how = collections.Counter[str]()
    overrides = title_overrides or {}
    ours = [s for s in sets if s["source"] == SOURCE]
    by_id = yugipedia.pages_by_id([s["identifiers"]["yugipediaId"] for s in ours
                                   if "yugipediaId" in s.get("identifiers", {}) and s["id"] not in overrides], cache)
    need_titles: list[tuple[dict, list[str]]] = []
    for s in ours:
        if s["id"] in overrides:
            need_titles.append((s, [overrides[s["id"]]]))
            continue
        page = by_id.get(s.get("identifiers", {}).get("yugipediaId"))
        if page:
            pages[s["id"]] = (page, False)
            how["id"] += 1
        else:
            need_titles.append((s, _titles(s["name"])))

    # Fetch first candidate titles in batch, then fallback titles only for sets whose first candidate missed.
    first_titles = [cands[0] for _, cands in need_titles]
    fetched = yugipedia.pages_by_title(first_titles, cache) if first_titles else {}
    second_titles = [cands[1] for _, cands in need_titles if not fetched.get(cands[0]) and len(cands) > 1]
    if second_titles:
        fetched.update(yugipedia.pages_by_title(second_titles, cache))
    for s, cands in need_titles:
        for title in cands:
            if page := fetched.get(title):
                pages[s["id"]] = (page, True)
                how["title"] += 1
                break
        else:
            how["missing"] += 1
    return pages, how


def build(sets: list[dict], pages: dict, eras: list[dict], mapping: dict) -> tuple[dict, collections.Counter, dict]:
    """Apply the pages to the sets in place. Returns the review body, the counters and the parent evidence counts."""
    stats = collections.Counter[str]()
    no_page: list[dict] = []
    no_infobox: list[dict] = []
    unmapped: list[dict] = []
    shared: list[dict] = []
    raw_boxes = {}
    # A page belongs to one set: the one that already holds its id, else the first set (by id) that found it by
    # title. A title that redirects to a page another set owns (Magic Ruler -> Spell Ruler) still gives its infobox
    # but not the id, so identifiers.yugipediaId stays unique.
    owner = {p["pageid"]: sid for sid, (p, by_title) in pages.items() if not by_title}
    for sid, (p, by_title) in sorted(pages.items()):
        if by_title:
            owner.setdefault(p["pageid"], sid)
    for s in sorted(sets, key=lambda s: s["id"]):
        if s["source"] != SOURCE:
            continue
        found = pages.get(s["id"])
        if found is None:
            no_page.append({"id": s["id"], "name": s["name"]})
            continue
        page, by_title = found
        write_id = by_title and owner[page["pageid"]] == s["id"]
        if by_title and not write_id:
            shared.append({"id": s["id"], "name": s["name"], "page": page["title"], "pageid": page["pageid"],
                           "ownedBy": owner[page["pageid"]]})
        if "editions" not in s and (editions := yugipedia.english_editions(yugipedia.wikitext(page))):
            s["editions"] = editions
            stats["editions"] += 1
        raw = yugipedia.infobox_raw(yugipedia.wikitext(page))
        if raw is None:
            no_infobox.append({"id": s["id"], "name": s["name"]})
            continue
        ib = {k: yugipedia.clean(v) for k, v in raw.items()}
        raw_boxes[s["id"]] = raw
        apply_infobox(s, ib, page, write_id, mapping, eras, stats, unmapped)
    found_parents, ambiguous = find_parents(sets, raw_boxes)
    by_id = {s["id"]: s for s in sets}
    evidence = collections.Counter[str]()
    for child, (parent, kinds) in found_parents.items():
        by_id[child]["parent"] = parent
        evidence[kinds] += 1
    stats["parents"] = len(found_parents)
    stats["erasInherited"] = inherit_eras(sets)
    review = {
        "noPage": no_page,
        "noInfobox": no_infobox,
        "unmappedType": unmapped,
        "sharedPage": shared,
        "parentCandidates": [{"id": c, "name": by_id[c]["name"], "candidates": ids}
                             for c, ids in sorted(ambiguous.items())],
    }
    return review, stats, evidence


# --- archetypes & series (Yugipedia categories + Semantic MediaWiki) --------------------------------------------

def _smw_names(printouts: Mapping) -> dict[str, str]:
    """Extract cleaned localized names from an SMW result's printouts."""
    out: dict[str, str] = {}
    for prop, lang in _SMW_NAME_PROPS.items():
        vals = printouts.get(prop) or []
        for raw in vals:
            if isinstance(raw, str) and (cleaned := ygjson.clean_name(yugipedia.clean_html(raw))):
                out[lang] = cleaned
                break
    return out


def fetch_archseries(cache: Path = yugipedia.DEFAULT_CACHE,
                     refresh: bool = False) -> tuple[list[dict], list[dict]]:
    """Fetch TCG/OCG archetypes, TCG/OCG series (with localized names), and card->archseries memberships from
    Yugipedia, cached under `.cache/yugipedia/`."""
    props = "".join(f"|?{p}" for p in _SMW_NAME_PROPS)
    arch_members = yugipedia.category_members("TCG and OCG archetypes", cache, refresh)
    series_members = yugipedia.category_members("TCG and OCG series", cache, refresh)
    arch_smw = yugipedia.ask_all(f"[[Category:TCG and OCG archetypes]]{props}", "tcg_ocg_archetypes", cache, refresh)
    series_smw = yugipedia.ask_all(f"[[Category:TCG and OCG series]]{props}", "tcg_ocg_series", cache, refresh)
    card_smw = yugipedia.ask_all("[[Archseries::+]]|?Database ID|?Archseries",
                                 "archseries_cards", cache, refresh, keyset_prop="Database ID")

    by_title: dict[str, dict] = {}
    for is_arch, members, smw in ((False, series_members, series_smw), (True, arch_members, arch_smw)):
        for m in members:
            title = m["title"]
            entry = smw.get(title) or {}
            by_title[title] = {
                "title": title,
                "pageid": m["pageid"],
                "isArchetype": is_arch,
                "names": _smw_names(entry.get("printouts") or {}),
            }

    memberships: list[dict] = []
    for title, entry in sorted(card_smw.items()):
        p = entry.get("printouts") or {}
        db_ids = [int(v) for v in (p.get("Database ID") or []) if isinstance(v, int) or str(v).isdigit()]
        arch_names = [a["fulltext"] for a in (p.get("Archseries") or [])
                      if isinstance(a, dict) and isinstance(a.get("fulltext"), str)]
        if arch_names:
            memberships.append({"title": title, "konamiId": db_ids[0] if db_ids else None, "archseries": arch_names})
    return sorted(by_title.values(), key=lambda x: x["title"]), memberships


def _match_wiki_series(archetypes: list[dict], wiki_series: list[dict]) -> dict[str, dict]:
    """{archetype slug: wiki_series entry} by exact name, then unique case-insensitive name (preferring archetypes)."""
    by_name = {a["name"]: a for a in archetypes}
    found: dict[str, dict] = {}
    used: set[int] = set()
    for w in sorted(wiki_series, key=lambda x: (not x["isArchetype"], x["pageid"])):
        owner = by_name.get(w["title"])
        if owner and owner["slug"] not in found and w["pageid"] not in used:
            found[owner["slug"]] = w
            used.add(w["pageid"])
    left_a: dict[str, list[dict]] = collections.defaultdict(list)
    for a in archetypes:
        if a["slug"] not in found:
            left_a[a["name"].casefold()].append(a)
    left_w: dict[str, list[dict]] = collections.defaultdict(list)
    for w in wiki_series:
        if w["pageid"] not in used:
            left_w[w["title"].casefold()].append(w)
    for key, group in left_w.items():
        if len(left_a.get(key, [])) != 1:
            continue
        if len(group) > 1:
            group = [w for w in group if w["isArchetype"]]
        if len(group) == 1:
            found[left_a[key][0]["slug"]] = group[0]
    return found


def sync_archetypes(archetypes: list[dict], cards: list[dict], wiki_series: list[dict], memberships: list[dict],
                    held: Mapping[str, str] = {}, reserved: Container[str] = frozenset()) -> dict[str, int]:
    """Enrich `archetypes` and `cards` from Yugipedia archetypes/series in place and afresh.

    YGOPRODeck-sourced archetypes keep their memberships and gain localized `names`, `isArchetype`, and
    `identifiers.yugipediaId`. Previous `yugipedia`/`ygojson` archetypes and memberships are dropped and rebuilt from
    `wiki_series` (true archetypes only) for every unmatched archetype with at least one card in `cards`."""
    # Strip previous non-ygoprodeck archetypes and their memberships on cards so every run is idempotent.
    ygop_slugs = {a["slug"] for a in archetypes if a.get("source") == SOURCE}
    archetypes[:] = [a for a in archetypes if a.get("source") == SOURCE]
    for c in cards:
        if "archetypes" in c:
            kept = [s for s in c["archetypes"] if s in ygop_slugs]
            if kept:
                c["archetypes"] = kept
            else:
                c.pop("archetypes", None)

    matched = _match_wiki_series(archetypes, wiki_series)
    for a in archetypes:
        if w := matched.get(a["slug"]):
            a["names"] = {**w["names"], "en": a["name"]}
            a["isArchetype"] = bool(w["isArchetype"])
            a.setdefault("identifiers", {})["yugipediaId"] = w["pageid"]
        else:
            a.setdefault("isArchetype", True)

    # Index cards by konamiId, with unique normalised English name as fallback.
    by_konami: dict[int, list[dict]] = collections.defaultdict(list)
    by_name: dict[str, list[dict]] = collections.defaultdict(list)
    for c in cards:
        if (kid := (c.get("identifiers") or {}).get("konamiId")) is not None:
            by_konami[int(kid)].append(c)
        by_name[ygjson.normalise(c["name"])].append(c)

    cards_by_arch: dict[str, list[dict]] = collections.defaultdict(list)
    for row in memberships:
        cands = by_konami.get(row["konamiId"], []) if row.get("konamiId") is not None else []
        if len(cands) != 1:
            by_t = by_name.get(ygjson.normalise(re.sub(r"\s*\(card\)$", "", row["title"], flags=re.IGNORECASE)), [])
            cands = by_t if len(by_t) == 1 else []
        if len(cands) == 1:
            for arch_name in row["archseries"]:
                cards_by_arch[arch_name].append(cands[0])

    taken = {a["slug"] for a in archetypes}
    used_pageids = {w["pageid"] for w in matched.values()}
    added = 0
    memberships_added = 0
    for w in sorted(wiki_series, key=lambda x: (x["title"], x["pageid"])):
        if w["pageid"] in used_pageids or not w["isArchetype"]:
            continue
        member_cards = cards_by_arch.get(w["title"])
        if not member_cards:
            continue
        slug = held.get(w["title"])
        if slug is None:
            slug = ygjson.slugify(w["title"])
            if slug in reserved:
                continue
        if slug in taken:
            continue
        a = {
            "slug": slug,
            "name": w["title"],
            "names": {**w["names"], "en": w["title"]},
            "isArchetype": True,
            "source": WIKI_SOURCE,
            "identifiers": {"yugipediaId": w["pageid"]},
        }
        archetypes.append(a)
        taken.add(slug)
        added += 1
        for c in member_cards:
            cur = c.get("archetypes", [])
            if slug not in cur:
                c["archetypes"] = sorted({*cur, slug})
                memberships_added += 1

    archetypes.sort(key=lambda a: a["slug"])
    return {"matched": len(matched), "added": added, "memberships": memberships_added}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--refresh", action="store_true", help="refresh Yugipedia archetype/series lists and memberships")
    args = ap.parse_args(argv)
    offline = bool(os.environ.get(fetch.OFFLINE))
    refresh = args.refresh and not offline

    sets = ygjson.load_sets()
    mapping = load_mapping()
    title_overrides = load_set_titles()
    pages, how = resolve_pages(sets, title_overrides=title_overrides)
    review, stats, evidence = build(sets, pages, ygjson.load_eras(), mapping)
    ygjson.save_json(ygjson.SETS, sets)
    decisions.save_review(REVIEW, review)

    arch_stats = {"matched": 0, "added": 0, "memberships": 0}
    if ygjson.ARCHETYPES.exists() and ygjson.CARDS.exists():
        arch_doc = ygjson.load_archetypes()
        files = ygjson.load_cards()
        cards = [c for body in files.values() for c in body["cards"]]
        ledger = ids.load_ledger()
        wiki_series, memberships = fetch_archseries(refresh=refresh)
        arch_stats = sync_archetypes(
            arch_doc["archetypes"], cards, wiki_series, memberships,
            ids.held_names(ledger, "archetypes"), ids.reserved(ledger, "archetypes"),
        )
        ygjson.save_json(ygjson.ARCHETYPES, arch_doc)
        for bucket, body in sorted(files.items()):
            ygjson.save_json(ygjson.CARDS / f"{bucket}.json", body)

    if (pages_read := sources.yugipedia(yugipedia.DEFAULT_CACHE)) is not None:
        sources.record("yugipedia", pages_read)
    types = collections.Counter(s["type"] for s in sets)
    print(f"pages: {how['id']} by id, {how['title']} by title, {how['missing']} missing "
          f"({len(review['noInfobox'])} without an infobox)")
    print("types: " + ", ".join(f"{k} {v}" for k, v in sorted(types.items(), key=lambda kv: (-kv[1], kv[0]))))
    print(f"parents set: {stats['parents']} (" + ", ".join(f"{k} {v}" for k, v in sorted(evidence.items())) +
          f"), {len(review['parentCandidates'])} ambiguous, {sum('parent' in s for s in sets)} sets have one")
    print(f"editions stated: {stats['editions']}, dates filled: {stats['dates']}, "
          f"key art filled: {stats['keyArt']}, codes filled: {stats['codes']}, "
          f"eras inherited: {stats['erasInherited']}, unmapped types: {len(review['unmappedType'])}")
    print(f"archetypes: {arch_stats['matched']} enriched, {arch_stats['added']} added from Yugipedia, "
          f"{arch_stats['memberships']} card memberships added")


if __name__ == "__main__":
    main()
