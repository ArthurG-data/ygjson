"""Import Yu-Gi-Oh! OCG sets and printings (ja, ko, en-AE, zh-CN, zh-TW) from Yugipedia and Konami Card DB.

    uv run python tools/import_ocg.py [--refresh]

Pipeline stage after import_languages (before import_sealed and ids). Reads sets/sets.json, sets/eras.json,
data/cards/*.json, mappings/set_types.json, Yugipedia's Set Card Lists namespace (`allpages(3006)`) plus parent set
pages from .cache/yugipedia, and Konami's official OCG pack lists (`packs_{ja,ko,ae,cn}.html`) from .cache/konami_db.

Rewrites sets/sets.json and data/cards/*.json in place, afresh on every run:
  - drops all existing `market: "ocg"` sets and their prints, and clears old `counterpart` links on TCG sets;
  - discovers every `Set Card Lists:<base> (OCG-{JP,JA,KR,AE,SC,TC})` page, skipping Rush Duel sets and `RD/` rows;
  - cross-matches each set against Konami's regional pack list (by `*_database_id`, then exact/normalised localized
    name) for authoritative `konamiDatabaseIds`, localized release name, and official release date;
  - builds deterministic, ledger-respecting OCG set slugs (`<slug>-{jp,ja,kr,ae,sc,tc}`) with `market: "ocg"`,
    `editions: ["standard"]`, `counterpart` linking to matching TCG sets via shared `yugipediaId`, `era`, `type`,
    `series`, `code`, and localized `releases[0]`;
  - parses `{{Set list}}` templates (including `options=noabbr` sets, Special Colour Versions -> `(rarity, variant)`,
    and `// description::(...)` alternate/extended art variants on duplicate `(card, number, rarity)` rows);
  - attaches OCG prints (`source: "yugipedia"`) to matched cards, backfills missing `ocgDate` from earliest dated OCG
    print, writes review/ocg.json, and updates `yugipedia` and `konami` in sources.json.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import os
import re
import sys
import unicodedata
from collections.abc import Container, Iterable, Mapping, Sequence
from dataclasses import dataclass

import decisions
import fetch
import ids
import import_languages
import import_ygoprodeck
import import_yugipedia
import konami_db
import rarities
import sources
import ygjson
import yugipedia

REVIEW = ygjson.ROOT / "review" / "ocg.json"
SOURCE = "yugipedia"
SET_LIST_NAMESPACE = 3006
MIN_RELEASE_DATE = "1999-01-01"
MAX_PACK_DATE_DELTA_DAYS = 400
MIN_RETENTION_RATIO = 0.90


@dataclass(frozen=True)
class RegionSpec:
    tag: str                  # OCG-JP, OCG-JA, OCG-KR, OCG-AE, OCG-SC, OCG-TC
    language: str             # ja, ko, en-AE, zh-CN, zh-TW
    slug: str                 # jp, ja, kr, ae, sc, tc
    konami_locale: str | None  # ja, ko, ae, cn, or None
    name_keys: tuple[str, ...]
    date_keys: tuple[str, ...]
    prefix_keys: tuple[str, ...]
    dbid_keys: tuple[str, ...]


REGIONS: dict[str, RegionSpec] = {
    "OCG-JP": RegionSpec("OCG-JP", "ja", "jp", "ja", ("ja_name",), ("jp",), ("jp_prefix", "prefix"),
                         ("ja_database_id", "database_id")),
    "OCG-JA": RegionSpec("OCG-JA", "ja", "ja", None, ("ja_name",), ("ja", "ae"), ("ja_prefix", "prefix"), ()),
    "OCG-KR": RegionSpec("OCG-KR", "ko", "kr", "ko", ("ko_name",), ("kr",), ("kr_prefix", "prefix"),
                         ("ko_database_id", "database_id")),
    "OCG-AE": RegionSpec("OCG-AE", "en-AE", "ae", "ae", ("ae_name", "en_name"), ("ae",), ("ae_prefix", "prefix"),
                         ("ae_database_id", "database_id")),
    "OCG-SC": RegionSpec("OCG-SC", "zh-CN", "sc", "cn", ("sc_name",), ("sc",), ("sc_prefix", "prefix"),
                         ("sc_database_id", "database_id")),
    "OCG-TC": RegionSpec("OCG-TC", "zh-TW", "tc", None, ("tc_name",), ("tc",), ("tc_prefix", "prefix"), ()),
}
KONAMI_OCG_LOCALES: tuple[str, ...] = ("ja", "ko", "ae", "cn")

_OCG_TITLE_RE = re.compile(r"^Set Card Lists:(.+?) \((OCG-(?:JP|JA|KR|AE|SC|TC))\)$")
_SET_HEADER_RE = re.compile(r"\{\{\s*Set page header\s*\|[^}]*\bset\s*=\s*([^|}]+)", re.IGNORECASE)
_SET_LIST_RE = re.compile(r"\{\{\s*Set list\b", re.IGNORECASE)
_NAMED_RE = re.compile(r"^\s*\$?\w+\s*=")
_DISAMBIGUATION_RE = re.compile(r"\s*\(card\)$", re.IGNORECASE)
_DESC_RE = re.compile(r"description::\(([^)]+)\)", re.IGNORECASE)
_BIDI_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff]")
_VALID_NUMBER_RE = re.compile(r"^[A-Za-z0-9-]+$")
_VALID_CODE_RE = re.compile(r"^[A-Za-z0-9]+$")
_ARTWORK_SUFFIX_RE = re.compile(r"-artwork$")

# Region suffixes that represent genuine regional set prefixes (excludes promo/sub-pack suffixes like G4-B or EXPP-SE).
_PREFIX_REGIONS: frozenset[str] = frozenset({"JP", "JA", "KR", "AE", "SC", "TC", "EN", "CN", "TW", "J", "K", "C"})

# Normalise Yugipedia `description::(...)` variant slugs onto ygjson's TCG variant vocabulary.
_VARIANT_ALIASES: dict[str, str] = {
    "manga-style-color-version": "manga-color",
    "manga-style-monochrome-version": "manga-monochrome",
}

# Generic words ignored when scoring token overlap between Yugipedia infobox names and Konami pack names.
_PACK_STOPWORDS: frozenset[str] = frozenset({
    "structure", "deck", "starter", "booster", "pack", "box", "special", "limited", "edition", "bonus",
    "promotional", "card", "cards", "vol", "set", "the", "of",
    "스트럭처", "스타터", "부스터", "덱", "팩", "스페셜", "박스", "프로모션", "카드",
    "ストラクチャーデッキ", "スターターデッキ", "ブースターパック", "パック", "プロモーションカード",
})
_BONUS_PACK_RE = re.compile(r"\+1 bonus pack|power-up pack|special pack|promotional card|bonus pack", re.IGNORECASE)

# OCG Special Colour Versions map onto (canonical rarity, colour variant) rather than new rarity codes.
SPECIAL_COLOUR_RARITIES: dict[str, tuple[str, str]] = {
    "secret rare (special red version)": ("secret_rare", "red"),
    "scrred": ("secret_rare", "red"),
    "secret rare (special blue version)": ("secret_rare", "blue"),
    "secret rare special blue version": ("secret_rare", "blue"),
    "scrblue": ("secret_rare", "blue"),
    "ultra rare (special purple version)": ("ultra_rare", "purple"),
    "ultra rare (special blue version)": ("ultra_rare", "blue"),
    "ultra rare (special red version)": ("ultra_rare", "red"),
}

# Rush Duel rarities never belong to the OCG format.
_RUSH_RARITIES: frozenset[str] = frozenset({
    "rush rare",
    "rush rare (special red version)",
    "over rush rare",
    "over rush rare (special red version)",
})


@dataclass(frozen=True)
class SetListRow:
    number: str | None
    name: str
    rarities: tuple[str, ...]
    description: str | None = None


def parse_ocg_title(title: str) -> tuple[str, str] | None:
    """Return `(base_title, region_tag)` for an OCG Set Card List page title, else None."""
    m = _OCG_TITLE_RE.match(title)
    return (m.group(1), m.group(2)) if m else None


def set_page_target(wikitext: str, base_title: str) -> str:
    """Return the set page title from `{{Set page header|set=...}}` when present, else `base_title`.

    Disambiguates classic OCG sets whose bare title is a card page (`Curse of Anubis (set)`) or the TCG release
    (`Legend of Blue Eyes White Dragon (Japanese)`).
    """
    m = _SET_HEADER_RE.search(wikitext)
    if not m:
        return base_title
    target = ygjson.clean_name(m.group(1))
    return target or base_title


def is_rush_duel_set(base_title: str, ib: Mapping[str, str]) -> bool:
    """True when a set is Rush-Duel-only (not OCG)."""
    if "rush duel" in base_title.lower():
        return True
    medium = ib.get("medium", "").lower()
    return "rush duel" in medium and "ocg" not in medium


def parse_ocg_set_list(wikitext: str) -> list[SetListRow]:
    """Parse all `{{Set list}}` templates on an OCG Set Card List page into `SetListRow` entries.

    Supports `options=noabbr` (columns are `name; rarities[; print]`, with no set number), `rarities=` template
    defaults, `// description::(...)` variant tags, Unicode bidi stripping on numbers, placeholder number handling
    (`????-JP???` -> None), and skips Rush Duel rows (`RD/...` or Rush Duel rarities).
    """
    rows: list[SetListRow] = []
    for fields in yugipedia.templates(wikitext, _SET_LIST_RE):
        named = {k.strip().lower(): v.strip() for f in fields if _NAMED_RE.match(f) for k, _, v in [f.partition("=")]}
        default = named.get("rarities", "")
        opts = {o.strip().lower() for o in named.get("options", "").split(",") if o.strip()}
        noabbr = "noabbr" in opts
        for field in (f for f in fields if not _NAMED_RE.match(f)):
            for line in field.splitlines():
                head, _, comment = line.partition("//")
                parts = [part.strip() for part in head.split(";")]
                if not parts[0] and len(parts) == 1:
                    continue
                if noabbr:
                    raw_num = ""
                    raw_name = parts[0]
                    listed = parts[1] if len(parts) > 1 and parts[1] else default
                else:
                    raw_num = _BIDI_RE.sub("", parts[0]).strip()
                    raw_name = parts[1] if len(parts) > 1 else ""
                    listed = parts[2] if len(parts) > 2 and parts[2] else default
                if raw_num.upper().startswith("RD/"):
                    continue
                name = _DISAMBIGUATION_RE.sub("", raw_name).strip()
                if not name:
                    continue
                number = raw_num if raw_num and _VALID_NUMBER_RE.match(raw_num) else None
                raw_rarities = tuple(
                    r for r in (x.strip() for x in listed.split(",") if x.strip())
                    if r.casefold() not in _RUSH_RARITIES
                )
                if not raw_rarities:
                    continue
                m_desc = _DESC_RE.search(comment)
                desc = m_desc.group(1).strip() if m_desc else None
                rows.append(SetListRow(number=number, name=name, rarities=raw_rarities, description=desc))
    return rows


def map_ocg_rarity(raw: str) -> tuple[str, str | None]:
    """Map an OCG rarity string onto `(canonical_rarity, variant)`."""
    cleaned = raw.strip()
    if (special := SPECIAL_COLOUR_RARITIES.get(cleaned.casefold())) is not None:
        return special
    return rarities.canonical(cleaned), None


def _infobox_db_ids(ib: Mapping[str, str], keys: Sequence[str]) -> list[int]:
    found: list[int] = []
    for key in keys:
        val = ib.get(key, "")
        for part in val.split(";"):
            p = part.strip()
            if p.isdigit() and int(p) not in found:
                found.append(int(p))
    return found


def _infobox_date(ib: Mapping[str, str], date_keys: Sequence[str], allow_plain: bool = False) -> str | None:
    for region in date_keys:
        keys = [k for k in ib if k.endswith("_release_date") and region in k.removesuffix("_release_date").split("/")]
        for key in sorted(keys, key=lambda k: ("/" in k, k)):
            if date := yugipedia.parse_date(ib[key]):
                if date >= MIN_RELEASE_DATE:
                    return date
    if allow_plain and (date := yugipedia.parse_date(ib.get("release_date"))):
        if date >= MIN_RELEASE_DATE:
            return date
    return None


def _era_from_year(ib: Mapping[str, str], date_keys: Sequence[str], eras: Sequence[dict]) -> str | None:
    """Return the era code when a regional `*_release_date` is a 4-digit year wholly contained in one era."""
    for region in date_keys:
        keys = [k for k in ib if k.endswith("_release_date") and region in k.removesuffix("_release_date").split("/")]
        for key in sorted(keys, key=lambda k: ("/" in k, k)):
            raw = ib[key].strip()
            if len(raw) == 4 and raw.isdigit():
                start = ygjson.era_of(f"{raw}-01-01", eras)
                end = ygjson.era_of(f"{raw}-12-31", eras)
                if start and start == end:
                    return start
    return None


def _infobox_local_name(ib: Mapping[str, str], name_keys: Sequence[str]) -> str | None:
    for key in name_keys:
        if val := ygjson.clean_name(ib.get(key, "")):
            return val
    return None


def _infobox_prefix(ib: Mapping[str, str], prefix_keys: Sequence[str]) -> tuple[str | None, str | None]:
    """Return `(code, full_prefix)` from infobox prefix keys (e.g. `PHNI-JP` -> `('PHNI', 'PHNI-JP')`)."""
    for key in prefix_keys:
        first = _BIDI_RE.sub("", ib.get(key, "").split(";")[0]).strip()
        if not first:
            continue
        code = first.split("-", 1)[0].strip()
        if code and _VALID_CODE_RE.match(code):
            full = first if "-" in first and _VALID_NUMBER_RE.match(first) else None
            return code, full
    return None, None


def _code_and_prefix_from_numbers(numbers: Iterable[str]) -> tuple[str | None, str | None]:
    """Most common set code (before `-`) and `<CODE>-<REGION>` prefix from valid card numbers."""
    codes: collections.Counter[str] = collections.Counter()
    prefixes: collections.Counter[str] = collections.Counter()
    for n in numbers:
        if "-" not in n:
            continue
        head = n.split("-", 1)[0]
        if head and _VALID_CODE_RE.match(head):
            codes[head] += 1
            if (reg := ygjson.region_of(n)) and reg in _PREFIX_REGIONS:
                prefixes[f"{head}-{reg}"] += 1
    code = min(codes, key=lambda k: (-codes[k], k)) if codes else None
    prefix = min(prefixes, key=lambda k: (-prefixes[k], k)) if prefixes else None
    return code, prefix


def _ocg_slugify(text: str) -> str:
    """Slugify an OCG set title, transliterating diacritics (`Shōnen` -> `shonen`, `Ryū` -> `ryu`).

    Strips only Unicode combining marks (category `Mn`) after NFKD decomposition so punctuation/symbols like
    `★` or `–` still separate tokens with hyphens just as in `ygjson.slugify`.
    """
    stripped = "".join(ch for ch in unicodedata.normalize("NFKD", text) if unicodedata.category(ch) != "Mn")
    return ygjson.slugify(stripped)


def normalize_variant(desc: str) -> str:
    """Normalise a Yugipedia `description::(...)` tag onto ygjson's TCG variant vocabulary."""
    slug = ygjson.slugify(desc)
    if not slug:
        return ""
    slug = _ARTWORK_SUFFIX_RE.sub("-art", slug)
    return _VARIANT_ALIASES.get(slug, slug)


def _free_slug(base: str, taken: set[str], reserved: Container[str]) -> str:
    slug, n = base, 1
    while slug in taken or slug in reserved:
        n += 1
        slug = f"{base}-{n}"
    return slug


def _assign_slug(set_name: str, base_title: str, suffix: str, taken: set[str],
                 held: Mapping[str, str], reserved: Container[str]) -> str:
    """Ledger-stable OCG set slug: reuse held slug for `set_name`, else `<_ocg_slugify(base_title)>-<suffix>`."""
    if (existing := held.get(set_name)) is not None and existing not in taken:
        return existing
    stem = _ocg_slugify(base_title) or "ocg"
    return _free_slug(f"{stem}-{suffix}", taken, reserved)


def _pack_date_delta(d1: str | None, d2: str | None) -> int | None:
    if not d1 or not d2:
        return None
    try:
        return abs((datetime.date.fromisoformat(d1) - datetime.date.fromisoformat(d2)).days)
    except ValueError:
        return None


def _pack_date_ok(ib_date: str | None, pk_date: str | None) -> bool:
    delta = _pack_date_delta(ib_date, pk_date)
    return delta is None or delta <= MAX_PACK_DATE_DELTA_DAYS


def _content_tokens(text: str) -> set[str]:
    return {tok for tok in ygjson.normalise(text).split() if len(tok) >= 2 and tok not in _PACK_STOPWORDS}


def _candidate_pack_rank(sid: str, base: str, ib: Mapping[str, str], spec: RegionSpec,
                         pack: konami_db.PackEntry) -> tuple[int, int, int, int, int, str]:
    """Lower tuple wins when multiple sets claim the same Konami pack pid."""
    ib_name = _infobox_local_name(ib, spec.name_keys) or ""
    exact = 0
    if ib_name:
        if ygjson.fold_name(ib_name) == ygjson.fold_name(pack.name):
            exact = 2
        elif ygjson.normalise(ib_name) == ygjson.normalise(pack.name):
            exact = 1
    overlap = len(_content_tokens(ib_name) & _content_tokens(pack.name)) if ib_name else 0
    ib_date = _infobox_date(ib, spec.date_keys, allow_plain=(spec.tag == "OCG-JP"))
    delta = _pack_date_delta(ib_date, pack.release_date)
    date_penalty = delta if delta is not None else 9999
    bonus_penalty = 1 if _BONUS_PACK_RE.search(base) else 0
    return (-exact, -overlap, date_penalty, bonus_penalty, len(base), sid)


def match_konami_packs(
    candidates: Sequence[tuple[str, str, Mapping[str, str]]],
    spec: RegionSpec,
    packs: Sequence[konami_db.PackEntry],
) -> dict[str, konami_db.PackEntry]:
    """Match OCG sets in one region against Konami's regional pack list.

    `candidates` is `[(set_id, base_title, infobox), ...]` (sorted by `set_id` internally).
    Rules (in order):
      1. `*_database_id` from the infobox pointing to a pack in `packs` whose release date agrees with the
         infobox date (within `MAX_PACK_DATE_DELTA_DAYS`). When multiple sets cite the same pid (e.g. a core
         booster and its `+1 Bonus Pack`), the best name/date match wins and the others fall through.
      2. Exact folded localized name (`<lang>_name`, else `base_title`), unique on both sides.
      3. Normalised localized name, unique on both sides.
    """
    if not packs:
        return {}
    ordered = sorted(candidates, key=lambda c: c[0])
    by_pid = {p.pid: p for p in packs}
    found: dict[str, konami_db.PackEntry] = {}
    claimed: set[int] = set()

    # 1. Explicit database_id match with date plausibility and contention scoring.
    pid_claimants: dict[int, list[tuple[str, str, Mapping[str, str]]]] = collections.defaultdict(list)
    for sid, base, ib in ordered:
        ib_date = _infobox_date(ib, spec.date_keys, allow_plain=(spec.tag == "OCG-JP"))
        valid_pids = [
            pid for pid in _infobox_db_ids(ib, spec.dbid_keys)
            if pid in by_pid and _pack_date_ok(ib_date, by_pid[pid].release_date)
        ]
        for pid in valid_pids:
            pid_claimants[pid].append((sid, base, ib))

    # Resolve uncontested pids first (for candidates citing a single valid pid), then contested pids by best match.
    for sid, _, ib in ordered:
        ib_date = _infobox_date(ib, spec.date_keys, allow_plain=(spec.tag == "OCG-JP"))
        valid_pids = [
            pid for pid in _infobox_db_ids(ib, spec.dbid_keys)
            if pid in by_pid and pid not in claimed and _pack_date_ok(ib_date, by_pid[pid].release_date)
        ]
        if len(valid_pids) == 1 and len(pid_claimants[valid_pids[0]]) == 1:
            found[sid] = by_pid[valid_pids[0]]
            claimed.add(valid_pids[0])

    for pid in sorted(pid_claimants):
        if pid in claimed:
            continue
        elig = [(sid, base, ib) for sid, base, ib in pid_claimants[pid] if sid not in found]
        if not elig:
            continue
        pack = by_pid[pid]
        winner_sid = min(elig, key=lambda c: _candidate_pack_rank(c[0], c[1], c[2], spec, pack))[0]
        found[winner_sid] = pack
        claimed.add(pid)

    # 2 & 3. Exact folded / normalised localized name match.
    for key_fn in (ygjson.fold_name, ygjson.normalise):
        free_sets = [(sid, _infobox_local_name(ib, spec.name_keys) or base, ib)
                     for sid, base, ib in ordered if sid not in found]
        free_packs = [p for p in packs if p.pid not in claimed]
        pack_by_key: dict[str, list[konami_db.PackEntry]] = collections.defaultdict(list)
        for p in free_packs:
            if k := key_fn(p.name):
                pack_by_key[k].append(p)
        set_counts = collections.Counter(key_fn(name) for _, name, _ in free_sets if key_fn(name))
        for sid, name, ib in free_sets:
            k = key_fn(name)
            if not k or set_counts[k] != 1:
                continue
            ib_date = _infobox_date(ib, spec.date_keys, allow_plain=(spec.tag == "OCG-JP"))
            cands = [
                p for p in pack_by_key.get(k, [])
                if p.pid not in claimed and _pack_date_ok(ib_date, p.release_date)
            ]
            if len(cands) == 1:
                found[sid] = cands[0]
                claimed.add(cands[0].pid)

    return found


def _resolve_card_id(name: str, names_index: Mapping[str, list[str]],
                     card_kinds: Mapping[str, str]) -> str | None:
    """Resolve an OCG row's English card name to a single card id, excluding Speed Duel Skills on collisions."""
    cids = names_index.get(ygjson.normalise(name), [])
    if len(cids) == 1:
        return cids[0]
    if len(cids) > 1:
        non_skill = [cid for cid in cids if card_kinds.get(cid) != "skill"]
        if len(non_skill) == 1:
            return non_skill[0]
    return None


def build_ocg_prints(
    set_id: str,
    rows: Sequence[SetListRow],
    names_index: Mapping[str, list[str]],
    card_kinds: Mapping[str, str],
) -> tuple[dict[str, list[dict]], list[tuple[str, str | None]], list[dict]]:
    """Build OCG prints for one set.

    Returns:
      - `{card_id: [print dicts]}` for matched rows;
      - `[(card_name, number)]` for rows whose card name did not match any card;
      - `[{"set", "card", "number", "rarity"}]` for rows whose rarity mapped to `unknown`.

    When two rows in the same set collide on `(card_id, number, rarity, colour_variant)`, any row carrying
    `// description::(...)` gets a normalised variant slug derived from its description (combined with colour if
    both exist) so alternate/extended artworks stay distinct prints. Exact duplicate rows with no distinguishing
    description (e.g., two copies of a card in an unnumbered Starter Box) are deduplicated.
    """
    expanded: list[tuple[str, str | None, str, str, str | None, str | None]] = []
    unmatched: list[tuple[str, str | None]] = []
    unknown_rarities: list[dict] = []

    for row in rows:
        cid = _resolve_card_id(row.name, names_index, card_kinds)
        if cid is None:
            unmatched.append((row.name, row.number))
            continue
        for raw_r in row.rarities:
            rarity, colour = map_ocg_rarity(raw_r)
            if rarity == rarities.UNKNOWN:
                unknown_rarities.append({"set": set_id, "card": cid, "number": row.number, "rarity": raw_r})
            expanded.append((cid, row.number, rarity, raw_r, colour, row.description))

    # Detect (card_id, number, rarity, colour) groups that appear more than once so descriptions become variants.
    base_counts = collections.Counter((cid, num, rar, col) for cid, num, rar, _, col, _ in expanded)
    by_card: dict[str, list[dict]] = collections.defaultdict(list)
    seen_pids: set[str] = set()

    for cid, number, rarity, raw_r, colour, desc in expanded:
        variant = colour
        if base_counts[(cid, number, rarity, colour)] > 1 and desc:
            desc_slug = normalize_variant(desc)
            if desc_slug:
                variant = f"{colour}-{desc_slug}" if colour else desc_slug
        pid = ygjson.print_id(set_id, cid, number, rarity, variant)
        if pid in seen_pids:
            continue
        seen_pids.add(pid)
        p: dict = {"id": pid, "set": set_id, "rarity": rarity, "source": SOURCE}
        if number:
            p["number"] = number
            if reg := ygjson.region_of(number):
                p["region"] = reg
        if variant:
            p["variant"] = variant
        if rarity == rarities.UNKNOWN:
            p["rawRarity"] = raw_r
        by_card[cid].append(p)

    return by_card, unmatched, unknown_rarities


_BOOL_INFOBOX_VALUES = frozenset({"yes", "no", "true", "false"})
_CHILD_TO_PARENT_FIELDS = ("main_set", "parent_set", "parent")
_PARENT_TO_CHILD_FIELDS = ("other_sets", "special_edition", "deluxe_edition")
_PARENT_LOOKUP_NAME_KEYS = ("en_name", "na_name", "eu_name", "ja_romaji_name")
_SEQUEL_SUFFIX = re.compile(r"^(?:[:\-–—]\s*)?(?:vol(?:ume)?\.?\s*)?\d+\b", re.I)
_EXPLICIT_SUBSET_SUFFIX = re.compile(
    r"^(?:[:\-–—]\s*)?(?:"
    r"\+1\s+(?:bonus|assist|expansion)\s+pack"
    r"|complement\s+pack"
    r"|vendor\s+edition"
    r"|2-pack\s+set"
    r"|(?:deck\s+)?enhancement\s+pack"
    r"|(?:transcend\s+)?power-up\s+pack"
    r")$",
    re.I,
)
_DECK_BONUS_PACK_PREFIX = re.compile(r"^(?:structure|starter|hundred battles)\s+deck\b", re.I)
_UNKNOWN_CODE_SUBSET_SUFFIX = re.compile(r"^:\s+\w+\s+pack$|^set\s+[ab]$", re.I)


def _infobox_set_names(raw: str, *, split_semicolons: bool = False) -> list[str]:
    """Extract candidate set names from a raw Yugipedia infobox field value."""
    text = raw.strip()
    if not text or text.lower() in _BOOL_INFOBOX_VALUES:
        return []
    names: list[str] = list(yugipedia.named_in(text))
    cleaned = yugipedia.clean(text)
    if split_semicolons:
        for part in cleaned.split(";"):
            p = part.strip()
            if p and p not in names:
                names.append(p)
    elif cleaned and cleaned not in names:
        names.append(cleaned)
    return names


def find_ocg_parents(
    ocg_sets: Sequence[dict],
    meta_by_id: Mapping[str, Mapping],
) -> tuple[dict[str, tuple[str, str]], dict[str, list[str]]]:
    """Resolve same-region OCG `parent` links from Yugipedia infoboxes and clean name/prefix rules.

    Returns `({child_id: (parent_id, evidence)}, {child_id: [candidate_parent_ids]})`.
    Links are strictly scoped within the same OCG region tag (`OCG-JP`, `OCG-JA`, `OCG-KR`,
    `OCG-AE`, `OCG-SC`, `OCG-TC`) and guaranteed to be acyclic and non-ambiguous.
    """
    by_region_fold: dict[str, dict[str, list[str]]] = collections.defaultdict(lambda: collections.defaultdict(list))
    by_region_items: dict[str, list[tuple[str, str, dict]]] = collections.defaultdict(list)
    for s in sorted(ocg_sets, key=lambda x: x["id"]):
        sid = s["id"]
        meta = meta_by_id.get(sid)
        if not meta:
            continue
        region = meta["region"]
        base_title = meta["base_title"]
        fold = import_yugipedia.fold_name(base_title)
        by_region_items[region].append((sid, fold, s))
        names: set[str] = {fold}
        if page_title := meta.get("page_title"):
            names.add(import_yugipedia.fold_name(page_title))
        ib = meta.get("ib") or {}
        for k in _PARENT_LOOKUP_NAME_KEYS:
            if val := ib.get(k):
                names.add(import_yugipedia.fold_name(val))
        for n in list(names):
            if n.startswith("the "):
                names.add(n[4:])
        for n in names:
            if n and sid not in by_region_fold[region][n]:
                by_region_fold[region][n].append(sid)

    evidence: dict[str, dict[str, set[str]]] = collections.defaultdict(lambda: collections.defaultdict(set))

    # 1. Explicit infobox relationships within the same OCG region.
    for s in sorted(ocg_sets, key=lambda x: x["id"]):
        sid = s["id"]
        meta = meta_by_id.get(sid)
        if not meta:
            continue
        region = meta["region"]
        ib_raw = meta.get("ib_raw") or {}
        lookup = by_region_fold[region]
        for field in _CHILD_TO_PARENT_FIELDS:
            for name in _infobox_set_names(ib_raw.get(field, "")):
                for pid in lookup.get(import_yugipedia.fold_name(name), ()):
                    if pid != sid:
                        evidence[sid][pid].add(field)
        for field in _PARENT_TO_CHILD_FIELDS:
            for name in _infobox_set_names(ib_raw.get(field, ""), split_semicolons=True):
                for cid in lookup.get(import_yugipedia.fold_name(name), ()):
                    if cid != sid:
                        evidence[cid][sid].add(field)

    # 2. Clean name/prefix fallback for sub-sets whose infobox omits or mistypes the parent set.
    for items in by_region_items.values():
        for sid, fold, s in items:
            if sid in evidence:
                continue
            code = s["code"]
            matches: list[tuple[str, str]] = []
            for pid, pfold, ps in items:
                if pid == sid or len(pfold) < 6 or len(fold) <= len(pfold):
                    continue
                if not (fold.startswith(pfold) and not fold[len(pfold)].isalnum()):
                    continue
                suffix = fold[len(pfold):].strip()
                if not suffix or _SEQUEL_SUFFIX.match(suffix):
                    continue
                same_code = code != "UNKNOWN" and ps["code"] == code
                if not same_code:
                    is_deck_pack = bool(_DECK_BONUS_PACK_PREFIX.match(pfold)) and suffix.endswith(" pack")
                    is_unknown_sub = (
                        code == "UNKNOWN"
                        and ps["code"] == "UNKNOWN"
                        and bool(_UNKNOWN_CODE_SUBSET_SUFFIX.match(suffix))
                    )
                    if not (_EXPLICIT_SUBSET_SUFFIX.match(suffix) or is_deck_pack or is_unknown_sub):
                        continue
                matches.append((pid, pfold))
            # Keep only the longest matching prefix(es).
            matches = [
                m for m in matches
                if not any(
                    o[0] != m[0] and o[1].startswith(m[1]) and not o[1][len(m[1])].isalnum()
                    for o in matches
                )
            ]
            for pid, _ in matches:
                evidence[sid][pid].add("name_prefix")

    found: dict[str, tuple[str, str]] = {}
    ambiguous: dict[str, list[str]] = {}
    for sid, cands in sorted(evidence.items()):
        if len(cands) == 1:
            (pid, kinds), = cands.items()
            found[sid] = (pid, "+".join(sorted(kinds)))
        elif cands:
            ambiguous[sid] = sorted(cands)

    # 3. Drop any cycle nodes so the resulting parent graph is guaranteed acyclic.
    cyclic: set[str] = set()
    for sid in list(found):
        seen: set[str] = set()
        cur: str | None = sid
        while cur and cur in found:
            if cur in seen:
                cyclic.add(sid)
                break
            seen.add(cur)
            cur = found[cur][0]
    for sid in cyclic:
        found.pop(sid, None)

    return found, ambiguous


def build(
    sets: list[dict],
    cards: list[dict],
    list_pages: Mapping[str, dict | None],
    base_pages: Mapping[str, dict | None],
    konami_packs: Mapping[str, Sequence[konami_db.PackEntry]],
    eras: Sequence[dict],
    type_mapping: Mapping,
    held: Mapping[str, str] = {},
    reserved: Container[str] = frozenset(),
) -> tuple[list[dict], dict, dict[str, int]]:
    """Rebuild all OCG sets and prints in place on `sets` and `cards`.

    Returns `(updated_sets_sorted, review_body, stats)`.
    """
    # 1. Drop any previous OCG sets and their prints, and clear previous TCG -> OCG counterpart links.
    old_ocg_ids = {s["id"] for s in sets if ygjson.is_ocg_set(s)}
    tcg_sets = [s for s in sets if not ygjson.is_ocg_set(s)]
    for s in tcg_sets:
        s.pop("counterpart", None)
    for c in cards:
        if old_ocg_ids:
            c["prints"] = [p for p in c["prints"] if p["set"] not in old_ocg_ids]

    names_index = import_languages.names_to_cards(cards)
    card_kinds = {c["id"]: c["kind"] for c in cards}
    cards_by_id = {c["id"]: c for c in cards}
    tcg_by_wiki_id = {
        s["identifiers"]["yugipediaId"]: s["id"]
        for s in sorted(tcg_sets, key=lambda s: s["id"])
        if "yugipediaId" in (s.get("identifiers") or {})
    }
    tcg_by_id = {s["id"]: s for s in tcg_sets}

    taken = {s["id"] for s in tcg_sets}
    # First pass: parse every non-Rush-Duel OCG list with a set infobox, build prints, assign slugs, and stage.
    staged: list[dict] = []
    by_region_candidates: dict[str, list[tuple[str, str, dict[str, str]]]] = collections.defaultdict(list)
    unmapped_types: list[dict] = []
    empty_sets: list[dict] = []
    unknown_rarities: list[dict] = []
    unmatched_cards: dict[str, set[str]] = collections.defaultdict(set)
    unmatched_row_counts: collections.Counter[str] = collections.Counter()
    rush_skipped = 0
    empty_lists_skipped = 0
    series_skipped = 0

    for title in sorted(list_pages):
        parsed = parse_ocg_title(title)
        if parsed is None:
            continue
        base_title, region_tag = parsed
        spec = REGIONS[region_tag]
        list_page = list_pages[title]
        if list_page is None:
            continue
        list_wikitext = yugipedia.wikitext(list_page)
        page_title = set_page_target(list_wikitext, base_title)
        base_page = base_pages.get(page_title) or base_pages.get(base_title)
        base_wikitext = yugipedia.wikitext(base_page) if base_page else ""
        ib_raw = (yugipedia.infobox_raw(base_wikitext) if base_wikitext else None) or {}
        ib = {k: yugipedia.clean(v) for k, v in ib_raw.items()}
        if is_rush_duel_set(base_title, ib):
            rush_skipped += 1
            continue
        if not ib:
            # Base page has no {{Infobox set}}: series/index aggregation page (e.g. V Jump Edition (series)).
            series_skipped += 1
            continue
        rows = parse_ocg_set_list(list_wikitext)
        if not rows:
            empty_lists_skipped += 1
            continue

        set_name = f"{ygjson.clean_name(base_title)} ({region_tag})"
        set_id = _assign_slug(set_name, base_title, spec.slug, taken, held, reserved)
        prints_by_card, unmatched, unk_r = build_ocg_prints(set_id, rows, names_index, card_kinds)

        if not prints_by_card:
            for cname, _ in unmatched:
                unmatched_cards[cname].add(set_id)
                unmatched_row_counts[cname] += 1
            unknown_rarities.extend(unk_r)
            empty_sets.append({"title": title, "region": region_tag, "rows": len(rows)})
            continue

        taken.add(set_id)
        staged.append({
            "id": set_id,
            "name": set_name,
            "base_title": base_title,
            "page_title": page_title,
            "region": region_tag,
            "spec": spec,
            "base_page": base_page,
            "ib": ib,
            "ib_raw": ib_raw,
            "prints_by_card": prints_by_card,
            "unmatched": unmatched,
            "unknown_rarities": unk_r,
        })
        by_region_candidates[region_tag].append((set_id, base_title, ib))

    # Second pass: match each region's sets against Konami's official OCG pack list.
    matched_konami: dict[str, konami_db.PackEntry] = {}
    for region_tag, cands in by_region_candidates.items():
        spec = REGIONS[region_tag]
        if spec.konami_locale and spec.konami_locale in konami_packs:
            matched_konami.update(match_konami_packs(cands, spec, konami_packs[spec.konami_locale]))

    # Pass 2.5: drop undated series-aggregate pages whose numbered prints are already covered by individual sets
    # (e.g. "V Jump promotional cards", "Weekly Shōnen Jump promotional cards").
    print_owners: dict[tuple[str, str, str], set[str]] = collections.defaultdict(set)
    for item in staged:
        lang = item["spec"].language
        sid = item["id"]
        for cid, ps in item["prints_by_card"].items():
            for p in ps:
                if num := p.get("number"):
                    print_owners[(lang, cid, num)].add(sid)

    kept_staged: list[dict] = []
    for item in staged:
        sid = item["id"]
        spec = item["spec"]
        pack = matched_konami.get(sid)
        rd = (
            (pack.release_date if pack and pack.release_date and pack.release_date >= MIN_RELEASE_DATE else None)
            or _infobox_date(item["ib"], spec.date_keys, allow_plain=(spec.tag == "OCG-JP"))
        )
        if rd is None:
            numbered = [(cid, p["number"]) for cid, ps in item["prints_by_card"].items() for p in ps if p.get("number")]
            if numbered:
                covered = sum(1 for cid, num in numbered if len(print_owners[(spec.language, cid, num)] - {sid}) > 0)
                if covered / len(numbered) >= 0.8:
                    series_skipped += 1
                    matched_konami.pop(sid, None)
                    continue
        item["release_date"] = rd
        kept_staged.append(item)

    # Track Konami pid ownership and infobox contention per locale so bogus/contested pids are not duplicated.
    packs_by_loc_pid = {loc: {p.pid: p for p in ps} for loc, ps in konami_packs.items()}
    pid_owner_by_loc: dict[tuple[str, int], str] = {}
    ib_pid_count_by_loc: collections.Counter[tuple[str, int]] = collections.Counter()
    for item in kept_staged:
        loc = item["spec"].konami_locale
        if not loc:
            continue
        if (pk := matched_konami.get(item["id"])) is not None:
            pid_owner_by_loc[(loc, pk.pid)] = item["id"]
        for pid in _infobox_db_ids(item["ib"], [k for k in item["spec"].dbid_keys if k != "database_id"]):
            ib_pid_count_by_loc[(loc, pid)] += 1

    # Third pass: assemble final OCG set records, attach prints to cards, link counterparts, and backfill ocgDate.
    ocg_sets: list[dict] = []
    ocg_set_dates: dict[str, str] = {}
    prints_added = 0
    counterparts_linked = 0
    konami_matched_count = 0

    for item in kept_staged:
        set_id = item["id"]
        spec = item["spec"]
        base_title = item["base_title"]
        base_page = item["base_page"]
        ib = item["ib"]
        prints_by_card = item["prints_by_card"]
        for cname, _ in item["unmatched"]:
            unmatched_cards[cname].add(set_id)
            unmatched_row_counts[cname] += 1
        unknown_rarities.extend(item["unknown_rarities"])

        pack = matched_konami.get(set_id)
        if pack is not None:
            konami_matched_count += 1

        # Set type: Yugipedia infobox mapping -> fallback to name rules.
        kind: str | None = None
        if ib:
            kind = import_yugipedia.map_type(ib, base_title, dict(type_mapping))
            if kind is None and ib.get("type"):
                unmapped_types.append({"id": set_id, "name": item["name"], "type": ib.get("type", ""),
                                       "series": ib.get("series", "")})
        if kind is None:
            kind = import_ygoprodeck.set_type(base_title)

        all_numbers = [p["number"] for ps in prints_by_card.values() for p in ps if p.get("number")]
        num_code, num_prefix = _code_and_prefix_from_numbers(all_numbers)
        ib_code, ib_prefix = _infobox_prefix(ib, spec.prefix_keys)
        code = num_code or ib_code or "UNKNOWN"
        prefix = num_prefix or ib_prefix

        local_name = (
            (ygjson.clean_name(pack.name) if pack and pack.name else None)
            or _infobox_local_name(ib, spec.name_keys)
            or ygjson.clean_name(base_title)
        )
        release_date = item["release_date"]

        release: dict = {"language": spec.language, "name": local_name}
        if release_date:
            release["releaseDate"] = release_date
            ocg_set_dates[set_id] = release_date
        if prefix:
            release["prefix"] = prefix
        if base_page and (art := import_yugipedia.key_art(ib, base_page["title"])):
            release["keyArt"] = art

        ocg_set: dict = {
            "id": set_id,
            "code": code,
            "name": item["name"],
            "market": "ocg",
            "type": kind,
            "editions": ["standard"],
            "source": SOURCE,
            "releases": [release],
        }
        if ib.get("series"):
            ocg_set["series"] = ib["series"]
        if release_date and (era := ygjson.era_of(release_date, eras)):
            ocg_set["era"] = era
        elif era := _era_from_year(ib, spec.date_keys, eras):
            ocg_set["era"] = era

        ident: dict = {}
        if base_page and "pageid" in base_page:
            ident["yugipediaId"] = base_page["pageid"]
        db_ids: set[int] = set()
        if pack is not None:
            db_ids.add(pack.pid)
        if spec.konami_locale:
            ib_date = _infobox_date(ib, spec.date_keys, allow_plain=(spec.tag == "OCG-JP"))
            loc_packs = packs_by_loc_pid.get(spec.konami_locale, {})
            for pid in _infobox_db_ids(ib, [k for k in spec.dbid_keys if k != "database_id"]):
                owner = pid_owner_by_loc.get((spec.konami_locale, pid))
                if owner is not None and owner != set_id:
                    continue
                if owner is None and ib_pid_count_by_loc[(spec.konami_locale, pid)] > 1:
                    continue
                if pid in loc_packs and not _pack_date_ok(ib_date, loc_packs[pid].release_date):
                    continue
                db_ids.add(pid)
        if db_ids:
            ident["konamiDatabaseIds"] = sorted(db_ids)
        if ident:
            ocg_set["identifiers"] = ident

        if base_page and (tcg_id := tcg_by_wiki_id.get(base_page.get("pageid"))) is not None:
            ocg_set["counterpart"] = tcg_id
            counterparts_linked += 1
            if spec.tag == "OCG-JP" and "counterpart" not in tcg_by_id[tcg_id]:
                tcg_by_id[tcg_id]["counterpart"] = set_id

        ocg_sets.append(ocg_set)

        for cid, ps in prints_by_card.items():
            cards_by_id[cid]["prints"].extend(ps)
            prints_added += len(ps)

    # Resolve same-region OCG parent links and inherit parent eras on undated OCG sub-sets.
    meta_by_id = {item["id"]: item for item in kept_staged}
    found_parents, ambiguous_parents = find_ocg_parents(ocg_sets, meta_by_id)
    ocg_by_id = {s["id"]: s for s in ocg_sets}
    for child_id, (parent_id, _) in found_parents.items():
        ocg_by_id[child_id]["parent"] = parent_id
    changed = True
    while changed:
        changed = False
        for s in ocg_sets:
            if (s.get("releases") or [{}])[0].get("releaseDate"):
                continue
            parent = ocg_by_id.get(s.get("parent") or "")
            if parent and "era" in parent and s.get("era") != parent["era"]:
                s["era"] = parent["era"]
                changed = True

    # Sort prints on every card, backfill missing ocgDate from earliest dated OCG print, and refresh playability.
    ocg_dates_added = 0
    for c in cards:
        c["prints"].sort(key=lambda p: p["id"])
        if not c.get("ocgDate"):
            dates = [d for p in c["prints"] if (d := ocg_set_dates.get(p["set"]))]
            if dates:
                c["ocgDate"] = min(dates)
                ocg_dates_added += 1
        ygjson.sync_playability(c, keep_illegal=True)

    review = {
        "unmappedType": sorted(unmapped_types, key=lambda r: r["id"]),
        "unknownRarity": sorted(unknown_rarities, key=lambda r: (r["set"], r["card"], r["number"] or "", r["rarity"])),
        "emptySets": sorted(empty_sets, key=lambda r: r["title"]),
        "parentCandidates": [
            {"id": cid, "name": ocg_by_id[cid]["name"], "candidates": cands}
            for cid, cands in sorted(ambiguous_parents.items())
        ],
        "unmatchedCards": [
            {"name": cname, "rows": unmatched_row_counts[cname], "sets": sorted(sids)}
            for cname, sids in sorted(unmatched_cards.items(), key=lambda kv: (-unmatched_row_counts[kv[0]], kv[0]))
        ],
    }
    stats = {
        "ocgSets": len(ocg_sets),
        "ocgPrints": prints_added,
        "rushSkipped": rush_skipped,
        "emptyListsSkipped": empty_lists_skipped,
        "seriesSkipped": series_skipped,
        "konamiMatched": konami_matched_count,
        "counterparts": counterparts_linked,
        "parentsLinked": len(found_parents),
        "ocgDatesAdded": ocg_dates_added,
    }
    return sorted([*tcg_sets, *ocg_sets], key=lambda s: s["id"]), review, stats


def _ledger_ocg_info(ledger: Mapping[str, Mapping[str, dict]]) -> tuple[int, dict[str, str]]:
    """Return `(live_ocg_set_count, {set_name: releaseDate})` from `ids/sets.json`."""
    count = 0
    dates: dict[str, str] = {}
    for entry in ledger.get("sets", {}).values():
        if entry.get("status") != "live":
            continue
        if not any(str(ident).startswith("ocg-") for ident in entry.get("identity", ())):
            continue
        count += 1
        if rd := entry.get("releaseDate"):
            for name in entry.get("names", ()):
                dates[name] = rd
    return count, dates


def select_refresh_targets(
    ocg_titles: Sequence[str],
    cache: yugipedia.Path,
    today: datetime.date,
    ledger_dates: Mapping[str, str] = {},
) -> tuple[set[str], set[str]]:
    """Choose cached OCG list titles and base set pages to re-fetch on an online run.

    Reads only existing files in `cache` (no network calls) and does not depend on `sets/sets.json`, which
    `import_ygoprodeck` strips of OCG sets at stage 1. Any cached non-Rush set with an infobox whose regional
    release date is missing (upcoming/undated) or within `import_languages.RECENT_DAYS` of `today` refreshes
    both its list page and its base set page.
    """
    refresh_lists: set[str] = set()
    refresh_bases: set[str] = set()
    for title in ocg_titles:
        parsed = parse_ocg_title(title)
        if parsed is None:
            continue
        base_title, region_tag = parsed
        list_page = yugipedia._read(yugipedia.title_path(title, cache))
        if list_page is None:
            continue
        try:
            target = set_page_target(yugipedia.wikitext(list_page), base_title)
        except (KeyError, IndexError, TypeError):
            continue
        base_page = yugipedia._read(yugipedia.title_path(target, cache))
        if base_page is None:
            continue
        try:
            ib = yugipedia.infobox(yugipedia.wikitext(base_page)) or {}
        except (KeyError, IndexError, TypeError):
            continue
        if not ib or is_rush_duel_set(base_title, ib):
            continue
        spec = REGIONS[region_tag]
        set_name = f"{ygjson.clean_name(base_title)} ({region_tag})"
        date = _infobox_date(ib, spec.date_keys, allow_plain=(region_tag == "OCG-JP")) or ledger_dates.get(set_name)
        if date is None or import_languages.recent_date(date, today):
            refresh_lists.add(title)
            refresh_bases.add(target)
    return refresh_lists, refresh_bases


def check_ocg_count(ocg_titles_count: int, ocg_sets_count: int, prev_ocg_sets: int) -> str | None:
    """Refuse to overwrite committed data if OCG discovery returned empty or shrank unexpectedly."""
    if ocg_titles_count == 0:
        return "Yugipedia namespace 3006 returned 0 OCG Set Card List titles; refusing to wipe OCG data"
    if prev_ocg_sets > 100 and ocg_sets_count < int(prev_ocg_sets * MIN_RETENTION_RATIO):
        return (
            f"OCG sets shrank from {prev_ocg_sets:,} to {ocg_sets_count:,} "
            f"(< {int(MIN_RETENTION_RATIO * 100)}% of previous count); refusing to write (pass --force to override)"
        )
    return None


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--refresh", action="store_true",
                    help="re-fetch OCG Konami pack lists, Yugipedia ns 3006 index, and recent/upcoming OCG pages")
    ap.add_argument("--force", action="store_true",
                    help="write even if the OCG set count shrank below the safety threshold")
    args = ap.parse_args(argv)
    offline = bool(os.environ.get(fetch.OFFLINE))
    refresh = args.refresh and not offline

    ledger = ids.load_ledger()
    prev_ocg_sets, ledger_dates = _ledger_ocg_info(ledger)

    all_titles = yugipedia.allpages(SET_LIST_NAMESPACE, yugipedia.DEFAULT_CACHE, refresh=refresh)
    ocg_titles = sorted(t for t in all_titles if parse_ocg_title(t) is not None)

    today = datetime.datetime.now(datetime.UTC).date()
    refresh_lists: set[str]
    refresh_bases: set[str]
    if offline:
        refresh_lists, refresh_bases = set(), set()
    else:
        refresh_lists, refresh_bases = select_refresh_targets(ocg_titles, yugipedia.DEFAULT_CACHE, today, ledger_dates)

    list_pages = yugipedia.pages_by_title(ocg_titles, yugipedia.DEFAULT_CACHE, refresh=refresh_lists)
    base_titles = sorted({
        set_page_target(yugipedia.wikitext(page), parsed[0])
        for t in ocg_titles
        if (parsed := parse_ocg_title(t)) is not None and (page := list_pages.get(t)) is not None
    })
    base_pages = yugipedia.pages_by_title(base_titles, yugipedia.DEFAULT_CACHE, refresh=refresh_bases)
    missing_fallbacks = sorted({
        parsed[0]
        for t in ocg_titles
        if (parsed := parse_ocg_title(t)) is not None
        and (page := list_pages.get(t)) is not None
        and (target := set_page_target(yugipedia.wikitext(page), parsed[0])) != parsed[0]
        and base_pages.get(target) is None
    })
    if missing_fallbacks:
        base_pages.update(yugipedia.pages_by_title(missing_fallbacks, yugipedia.DEFAULT_CACHE))
    konami_packs = {
        loc: konami_db.fetch_pack_list(loc, refresh=refresh)
        for loc in KONAMI_OCG_LOCALES
    }

    existing_sets = ygjson.load_sets()
    eras = ygjson.load_eras()
    files = ygjson.load_cards()
    cards = [c for body in files.values() for c in body["cards"]]
    type_mapping = import_yugipedia.load_mapping()

    sets, review, stats = build(
        existing_sets,
        cards,
        list_pages,
        base_pages,
        konami_packs,
        eras,
        type_mapping,
        ids.held_names(ledger, "sets"),
        ids.reserved(ledger, "sets"),
    )

    if not args.force and (err := check_ocg_count(len(ocg_titles), stats["ocgSets"], prev_ocg_sets)):
        print(f"error: {err}", file=sys.stderr)
        raise SystemExit(1)

    ygjson.save_json(ygjson.SETS, sets)
    for bucket, body in files.items():
        ygjson.save_json(ygjson.CARDS / f"{bucket}.json", body)
    decisions.save_review(REVIEW, review)

    if (pages_read := sources.yugipedia(yugipedia.DEFAULT_CACHE)) is not None:
        sources.record("yugipedia", pages_read)
    if (k_snap := sources.konami(konami_db.CACHE)) is not None:
        sources.record("konami", k_snap)

    by_lang = collections.Counter(ygjson.primary_language(s) for s in sets if ygjson.is_ocg_set(s))
    print(
        f"OCG: {stats['ocgSets']:,} sets ({', '.join(f'{lang} {by_lang[lang]}' for lang in ygjson.OCG_LANGUAGES)}), "
        f"{stats['ocgPrints']:,} prints, {stats['konamiMatched']:,} matched to Konami packs, "
        f"{stats['counterparts']:,} TCG counterparts linked, {stats['parentsLinked']:,} parents linked, "
        f"+{stats['ocgDatesAdded']:,} ocgDates, "
        f"{stats['rushSkipped']:,} Rush Duel / {stats['seriesSkipped']:,} series / "
        f"{stats['emptyListsSkipped']:,} empty lists skipped"
    )
    print(
        f"review: {len(review['unmappedType'])} unmapped types, {len(review['unknownRarity'])} unknown rarities, "
        f"{len(review['emptySets'])} empty sets, {len(review['parentCandidates'])} ambiguous parents, "
        f"{len(review['unmatchedCards'])} unmatched card names"
    )


if __name__ == "__main__":
    main()
