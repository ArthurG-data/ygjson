"""Enrich sets and cards from Konami's Official Card Database and ProjectIgnis/BabelCDB, writing review/konami.json.

    uv run python tools/import_konami.py [--refresh] [--update-babelcdb | --babelcdb-commit SHA]

Pipeline stage after import_tcgcsv (before import_languages). Reads sets/sets.json, sets/eras.json, and
data/cards/*.json, enriches them in place, records `konami` and `babelcdb` in sources.json, and writes
review/konami.json.

What it adds/updates (idempotently on every run):
  sets   identifiers.konamiDatabaseIds (matched against Konami `en` card_list.action by exact or normalised name)
         and releases[0].releaseDate + era when still missing (ignoring Konami's 1990-01-01 placeholder date).
  cards  identifiers.konamiId (for non-token/non-skill cards lacking one, by unique exact EN or JA name);
         authoritative names.<lang> and text.<lang> (marked source konami) for de, fr, it, es, pt, ja, ko, zh-CN
         from Konami's ope=1 card search pages (superseding stalled YGOJSON and wiki fallbacks, skipping English
         fallback stubs served under CJK locales);
         missing Spell/Trap spellTrapSubtype and missing monster stats/monsterType/typeline from Konami DB or BabelCDB;
         missing tcgDate on monster/spell/trap cards from the earliest non-OCG print's set releaseDate;
         missing ocgDate for Konami JA cards via their JA card detail page.
"""
from __future__ import annotations

import argparse
import collections
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

import babelcdb
import decisions
import konami_db
import sources
import ygjson

REVIEW = ygjson.ROOT / "review" / "konami.json"
SOURCE = "konami"

# The 9 Konami locales with distinct languages (ae is Asian-English; its sets/printings are handled in #56).
TEXT_LOCALES: tuple[str, ...] = ("en", "de", "fr", "it", "es", "pt", "ja", "ko", "cn")
NON_EN_LOCALES: tuple[str, ...] = ("de", "fr", "it", "es", "pt", "ja", "ko", "cn")
CJK_LOCALES: frozenset[str] = frozenset({"ja", "ko", "cn"})
OCG_REGIONS: frozenset[str] = frozenset({"JP", "KR", "AE", "SC", "TC"})
# Yu-Gi-Oh! OCG launched 1999-02-04; Konami uses 1990-01-01 as a sentinel for undated packs.
MIN_RELEASE_DATE = "1999-01-01"
_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u1100-\u11ff]")

# BabelCDB `datas.type` bitmask -> Spell/Trap property string.
_CDB_SPELL_TRAP_BITS: tuple[tuple[int, str], ...] = (
    (0x10000, "Quick-Play"),
    (0x20000, "Continuous"),
    (0x40000, "Equip"),
    (0x80000, "Field"),
    (0x80, "Ritual"),
    (0x100000, "Counter"),
)
# BabelCDB `datas.race` bitmask -> official Monster Type.
_CDB_MONSTER_RACES: dict[int, str] = {
    0x1: "Warrior",
    0x2: "Spellcaster",
    0x4: "Fairy",
    0x8: "Fiend",
    0x10: "Zombie",
    0x20: "Machine",
    0x40: "Aqua",
    0x80: "Pyro",
    0x100: "Rock",
    0x200: "Winged Beast",
    0x400: "Plant",
    0x800: "Insect",
    0x1000: "Thunder",
    0x2000: "Dragon",
    0x4000: "Beast",
    0x8000: "Beast-Warrior",
    0x10000: "Dinosaur",
    0x20000: "Fish",
    0x40000: "Sea Serpent",
    0x80000: "Reptile",
    0x100000: "Psychic",
    0x200000: "Divine-Beast",
    0x400000: "Creator God",
    0x800000: "Wyrm",
    0x1000000: "Cyberse",
    0x2000000: "Illusion",
}
_CDB_ATTRIBUTES: dict[int, str] = {
    0x1: "earth",
    0x2: "water",
    0x4: "fire",
    0x8: "wind",
    0x10: "light",
    0x20: "dark",
    0x40: "divine",
}
# BabelCDB `datas.type` bitmask -> typeline tokens in canonical printed order.
_CDB_TYPELINE_BITS: tuple[tuple[int, str], ...] = (
    (0x40, "Fusion"),
    (0x80, "Ritual"),
    (0x2000, "Synchro"),
    (0x800000, "Xyz"),
    (0x1000000, "Pendulum"),
    (0x4000000, "Link"),
    (0x200000, "Flip"),
    (0x400000, "Toon"),
    (0x200, "Spirit"),
    (0x400, "Union"),
    (0x800, "Gemini"),
    (0x1000, "Tuner"),
    (0x10, "Normal"),
    (0x20, "Effect"),
)


def cdb_spell_trap_property(card_type: int) -> str:
    """Decode a BabelCDB Spell/Trap `type` bitmask into its ygjson spellTrapSubtype ('Normal', 'Field', ...)."""
    for bit, name in _CDB_SPELL_TRAP_BITS:
        if card_type & bit:
            return name
    return "Normal"


def cdb_monster_typeline(race: int, card_type: int) -> list[str]:
    """Decode BabelCDB `race` and `type` bitmasks into a monster's typeline (e.g. ['Dragon', 'Effect'])."""
    mtype = _CDB_MONSTER_RACES.get(race)
    if not mtype:
        return []
    return [mtype, *(label for bit, label in _CDB_TYPELINE_BITS if card_type & bit)]


def match_en_packs(
    sets: list[dict], packs: Sequence[konami_db.PackEntry]
) -> tuple[dict[str, tuple[konami_db.PackEntry, str]], list[konami_db.PackEntry]]:
    """Match TCG sets against Konami `en` packs: first by existing konamiDatabaseIds, then exact folded name, then
    unique normalised name. Returns ({set id: (PackEntry, rule)}, unclaimed PackEntry list)."""
    tcg_sets = [s for s in sets if not ygjson.is_ocg_set(s)]
    by_pid = {p.pid: p for p in packs}
    found: dict[str, tuple[konami_db.PackEntry, str]] = {}
    claimed: set[int] = set()

    # 1. Existing konamiDatabaseIds that point to a single EN pack.
    for s in sorted(tcg_sets, key=lambda s: s["id"]):
        pids = [pid for pid in (s.get("identifiers") or {}).get("konamiDatabaseIds", []) if pid in by_pid]
        if len(pids) == 1 and pids[0] not in claimed:
            found[s["id"]] = (by_pid[pids[0]], "pid")
            claimed.add(pids[0])

    # 2. Exact folded name, unique on both sides.
    free_sets = [s for s in sorted(tcg_sets, key=lambda s: s["id"]) if s["id"] not in found]
    free_packs = [p for p in packs if p.pid not in claimed]
    pack_folded: dict[str, list[konami_db.PackEntry]] = collections.defaultdict(list)
    for p in free_packs:
        pack_folded[ygjson.fold_name(p.name)].append(p)
    set_folded = collections.Counter(ygjson.fold_name(s["name"]) for s in free_sets)
    for s in free_sets:
        key = ygjson.fold_name(s["name"])
        cands = [p for p in pack_folded.get(key, []) if p.pid not in claimed]
        if set_folded[key] == 1 and len(cands) == 1:
            found[s["id"]] = (cands[0], "exact_name")
            claimed.add(cands[0].pid)

    # 3. Normalised name, unique on both sides.
    free_sets = [s for s in sorted(tcg_sets, key=lambda s: s["id"]) if s["id"] not in found]
    free_packs = [p for p in packs if p.pid not in claimed]
    pack_norm: dict[str, list[konami_db.PackEntry]] = collections.defaultdict(list)
    for p in free_packs:
        pack_norm[ygjson.normalise(p.name)].append(p)
    set_norm = collections.Counter(ygjson.normalise(s["name"]) for s in free_sets)
    for s in free_sets:
        key = ygjson.normalise(s["name"])
        cands = [p for p in pack_norm.get(key, []) if p.pid not in claimed]
        if set_norm[key] == 1 and len(cands) == 1:
            found[s["id"]] = (cands[0], "normalised_name")
            claimed.add(cands[0].pid)

    unclaimed = sorted((p for p in packs if p.pid not in claimed), key=lambda p: (p.release_date or "", p.pid))
    return found, unclaimed


def enrich_sets(
    sets: list[dict], eras: list[dict], en_packs: Sequence[konami_db.PackEntry]
) -> tuple[dict[str, tuple[konami_db.PackEntry, str]], list[konami_db.PackEntry], dict[str, int]]:
    """Attach matched Konami EN pack IDs and backfill missing English release dates + eras on `sets` in place."""
    matched, unclaimed = match_en_packs(sets, en_packs)
    counts = {"matched": len(matched), "pidsAdded": 0, "datesAdded": 0}
    by_id = {s["id"]: s for s in sets}
    for sid, (pack, _) in matched.items():
        s = by_id[sid]
        ids = s.setdefault("identifiers", {})
        old_pids = ids.get("konamiDatabaseIds", [])
        if pack.pid not in old_pids:
            ids["konamiDatabaseIds"] = sorted({*old_pids, pack.pid})
            counts["pidsAdded"] += 1
        release = s["releases"][0]
        if pack.release_date and pack.release_date >= MIN_RELEASE_DATE and not release.get("releaseDate"):
            release["releaseDate"] = pack.release_date
            counts["datesAdded"] += 1
            if era := ygjson.era_of(pack.release_date, eras):
                s["era"] = era
    return matched, unclaimed, counts


def backfill_konami_ids(cards: list[dict], by_locale: Mapping[str, Mapping[int, konami_db.CardRow]]) -> int:
    """Fill missing `identifiers.konamiId` on non-token/non-skill cards by unique exact EN or JA name."""
    claimed = {kid for c in cards if (kid := (c.get("identifiers") or {}).get("konamiId")) is not None}
    added = 0
    for loc, lang in (("en", "en"), ("ja", "ja")):
        rows = by_locale.get(loc)
        if not rows:
            continue
        by_name: dict[str, list[int]] = collections.defaultdict(list)
        for cid, row in rows.items():
            if cid not in claimed:
                by_name[row.name].append(cid)
        unmatched = [
            c for c in cards
            if c["kind"] not in ("token", "skill")
            and "konamiId" not in c.get("identifiers", {})
            and c.get("names", {}).get(lang)
        ]
        our_counts = collections.Counter(c["names"][lang] for c in unmatched)
        for c in unmatched:
            name = c["names"][lang]
            cands = [cid for cid in by_name.get(name, []) if cid not in claimed]
            if our_counts[name] == 1 and len(cands) == 1:
                c["identifiers"]["konamiId"] = cands[0]
                claimed.add(cands[0])
                added += 1
    return added


def _konami_text_entry(row: konami_db.CardRow, frame: str = "") -> dict[str, str] | None:
    entry: dict[str, str] = {}
    main_field = ygjson.text_field_for(frame)
    if row.effect and not row.effect.lstrip().lower().startswith("<hr"):
        if cleaned := ygjson.clean_card_text(row.effect):
            entry[main_field] = cleaned
    if row.pendulum_effect:
        if cleaned := ygjson.clean_card_text(row.pendulum_effect):
            entry["pendulumEffect"] = cleaned
    if not entry:
        return None
    entry["source"] = SOURCE
    return entry


def _is_english_fallback(loc: str, row: konami_db.CardRow, en_name: str | None) -> bool:
    """True when Konami serves an English placeholder under a CJK locale for a card without an OCG print."""
    if loc not in CJK_LOCALES:
        return False
    if en_name and row.name != en_name:
        return False
    blob = " ".join(part for part in (row.name, row.effect or "", row.pendulum_effect or "") if part)
    return not _CJK_RE.search(blob)


def _backfill_monster_fields(
    card: dict,
    cdb_row: babelcdb.CdbCard | None,
    konami_row: konami_db.CardRow | None,
) -> bool:
    """Fill missing monsterType, attribute, level/rank, atk/def, or typeline from BabelCDB / Konami DB."""
    changed = False
    frame = card["frame"]
    if cdb_row is not None:
        if not card.get("monsterType") and (mtype := _CDB_MONSTER_RACES.get(cdb_row.race)):
            card["monsterType"] = mtype
            changed = True
        if not card.get("typeline") and (tl := cdb_monster_typeline(cdb_row.race, cdb_row.card_type)):
            card["typeline"] = tl
            changed = True
        if not card.get("attribute") and (attr := _CDB_ATTRIBUTES.get(cdb_row.attribute)):
            card["attribute"] = attr
            changed = True
        if frame != "link" and "level" not in card and "rank" not in card and (lvl := cdb_row.level & 0xFF):
            card["rank" if frame in ("xyz", "xyz_pendulum") else "level"] = lvl
            changed = True
        if "atk" not in card and not card.get("atkUnknown"):
            if cdb_row.atk == -2:
                card["atkUnknown"] = True
                changed = True
            elif cdb_row.atk >= 0:
                card["atk"] = cdb_row.atk
                changed = True
        if frame != "link" and "def" not in card and not card.get("defUnknown"):
            if cdb_row.def_ == -2:
                card["defUnknown"] = True
                changed = True
            elif cdb_row.def_ >= 0:
                card["def"] = cdb_row.def_
                changed = True
    if konami_row is not None and konami_row.kind == "monster":
        if not card.get("attribute") and konami_row.attribute:
            card["attribute"] = konami_row.attribute
            changed = True
        if frame != "link" and "level" not in card and "rank" not in card:
            if frame in ("xyz", "xyz_pendulum") and konami_row.rank is not None:
                card["rank"] = konami_row.rank
                changed = True
            elif konami_row.level is not None:
                card["level"] = konami_row.level
                changed = True
        if "atk" not in card and not card.get("atkUnknown"):
            if konami_row.atk_unknown:
                card["atkUnknown"] = True
                changed = True
            elif konami_row.atk is not None:
                card["atk"] = konami_row.atk
                changed = True
        if frame != "link" and "def" not in card and not card.get("defUnknown"):
            if konami_row.def_unknown:
                card["defUnknown"] = True
                changed = True
            elif konami_row.def_ is not None:
                card["def"] = konami_row.def_
                changed = True
    return changed


def enrich_cards(
    cards: list[dict],
    sets: list[dict],
    by_locale: Mapping[str, Mapping[int, konami_db.CardRow]],
    cdb_cards: Mapping[int, babelcdb.CdbCard] = {},
    ja_details: Mapping[int, konami_db.CardDetail] = {},
    *,
    backfill_ids: bool = True,
) -> dict[str, int]:
    """Enrich `cards` in place with official Konami names/text, missing subtypes/monster stats, and tcgDate/ocgDate."""
    set_dates = {s["id"]: s["releases"][0].get("releaseDate") for s in sets if not ygjson.is_ocg_set(s)}
    loaded_non_en = [loc for loc in NON_EN_LOCALES if loc in by_locale]
    loaded_langs = {konami_db.LOCALE_TO_LANG[loc] for loc in loaded_non_en}
    en_rows = by_locale.get("en") or {}
    stats = {
        "konamiIdsAdded": backfill_konami_ids(cards, by_locale) if backfill_ids else 0,
        "namesUpdated": 0,
        "textsUpdated": 0,
        "spellTrapSubtypesAdded": 0,
        "monsterFieldsBackfilled": 0,
        "tcgDatesAdded": 0,
        "ocgDatesAdded": 0,
    }

    for card in cards:
        # Drop earlier Konami text only for languages loaded in this run so a subset --locales never wipes others.
        if "text" in card and loaded_langs:
            kept = {
                lang: t for lang, t in card["text"].items()
                if not (lang in loaded_langs and t.get("source") == SOURCE)
            }
            if kept:
                card["text"] = kept
            else:
                card.pop("text", None)

        kid = (card.get("identifiers") or {}).get("konamiId")
        if kid is not None:
            en_row = en_rows.get(kid)
            en_name = en_row.name if en_row is not None else card.get("name")
            for loc in loaded_non_en:
                row = by_locale[loc].get(kid)
                if row is None or _is_english_fallback(loc, row, en_name):
                    continue
                lang = konami_db.LOCALE_TO_LANG[loc]
                if row.name:
                    if card["names"].get(lang) != row.name:
                        stats["namesUpdated"] += 1
                    card["names"][lang] = row.name
                if entry := _konami_text_entry(row, card.get("frame", "")):
                    card.setdefault("text", {})[lang] = entry
                    stats["textsUpdated"] += 1

        # Backfill missing Spell/Trap spellTrapSubtype from Konami icon or BabelCDB type bitmask.
        if card["kind"] in ("spell", "trap") and not card.get("spellTrapSubtype"):
            prop: str | None = None
            if kid is not None:
                for loc in ("en", "ja", *NON_EN_LOCALES):
                    row = (by_locale.get(loc) or {}).get(kid)
                    if row is not None and row.kind == card["kind"]:
                        prop = row.spell_trap_property or "Normal"
                        break
            if prop is None and isinstance(passcode := card.get("passcode"), int) and passcode in cdb_cards:
                prop = cdb_spell_trap_property(cdb_cards[passcode].card_type)
            if prop is not None:
                card["spellTrapSubtype"] = prop
                stats["spellTrapSubtypesAdded"] += 1

        # Backfill missing monsterType/typeline/stats on incomplete YGOPRODeck monsters from BabelCDB / Konami DB.
        if card["kind"] == "monster":
            passcode = card.get("passcode")
            cdb_row = cdb_cards.get(passcode) if isinstance(passcode, int) else None
            konami_row = next(
                (r for loc in ("en", "ja") if kid is not None and (r := (by_locale.get(loc) or {}).get(kid))),
                None,
            )
            if _backfill_monster_fields(card, cdb_row, konami_row):
                stats["monsterFieldsBackfilled"] += 1

        # Backfill missing tcgDate on playable cards from earliest non-OCG print whose set has a release date.
        if card["kind"] in ("monster", "spell", "trap") and not card.get("tcgDate") and card.get("prints"):
            tcg_dates = [
                d for p in card["prints"]
                if p.get("region") not in OCG_REGIONS and (d := set_dates.get(p["set"]))
            ]
            if tcg_dates:
                card["tcgDate"] = min(tcg_dates)
                stats["tcgDatesAdded"] += 1

        # Backfill missing ocgDate from Konami JA card detail when fetched.
        if not card.get("ocgDate") and kid is not None and (detail := ja_details.get(kid)) is not None:
            ja_dates = [p.release_date for p in detail.prints if p.release_date and p.release_date >= MIN_RELEASE_DATE]
            if ja_dates:
                card["ocgDate"] = min(ja_dates)
                stats["ocgDatesAdded"] += 1

        # Sync structured mechanics (subtypes, abilities, treatedAs, rulings) and playability flags.
        ygjson.sync_card_mechanics(card)
        has_official_locales = "en" in by_locale or "ja" in by_locale
        cannot_use = kid is not None and any(
            row.cannot_use_in_official_duels
            for loc in ("en", "ja")
            if (row := (by_locale.get(loc) or {}).get(kid)) is not None
        )
        ygjson.sync_playability(
            card,
            cannot_use_in_official_duels=cannot_use,
            keep_illegal=not has_official_locales,
        )

    return stats


def cards_needing_ocg_date(
    cards: list[dict],
    ja_cards: Mapping[int, konami_db.CardRow],
    en_cards: Mapping[int, konami_db.CardRow] = {},
) -> list[int]:
    """Konami CIDs of cards lacking ocgDate that have a real Japanese Konami DB entry (not an EN fallback stub)."""
    out: set[int] = set()
    for c in cards:
        if c.get("ocgDate"):
            continue
        kid = (c.get("identifiers") or {}).get("konamiId")
        if kid is None or (row := ja_cards.get(kid)) is None:
            continue
        en_row = en_cards.get(kid)
        en_name = en_row.name if en_row is not None else c.get("name")
        if not _is_english_fallback("ja", row, en_name):
            out.add(kid)
    return sorted(out)


def check_locale_counts(
    cards: list[dict],
    by_locale: Mapping[str, Mapping[int, konami_db.CardRow]],
    previous_counts: Mapping[str, int] = {},
) -> list[str]:
    """Refuse empty or severely truncated Konami locale parses before they can wipe existing Konami texts."""
    errors: list[str] = []
    if not cards:
        return errors
    existing_by_lang = collections.Counter(
        lang
        for c in cards
        for lang, t in (c.get("text") or {}).items()
        if t.get("source") == SOURCE
    )
    for loc, rows in sorted(by_locale.items()):
        if not rows:
            errors.append(f"konami_db [{loc}]: parsed 0 cards; refusing to overwrite existing data")
            continue
        lang = konami_db.LOCALE_TO_LANG[loc]
        prev = max(existing_by_lang.get(lang, 0), previous_counts.get(loc, 0))
        if prev > 100 and len(rows) < int(prev * 0.75):
            errors.append(
                f"konami_db [{loc}]: parsed {len(rows):,} cards, less than 75% of previous {prev:,} "
                f"{lang} Konami cards; refusing to wipe"
            )
    return errors


def review_body(
    sets: list[dict],
    matched_sets: Mapping[str, tuple[konami_db.PackEntry, str]],
    unclaimed_packs: Sequence[konami_db.PackEntry],
    cards: list[dict],
    cdb_cards: Mapping[int, babelcdb.CdbCard],
) -> dict:
    by_id = {s["id"]: s for s in sets}
    return {
        "setsMatchedByFallback": [
            {"id": sid, "name": by_id[sid]["name"], "konamiName": pack.name, "pid": pack.pid, "rule": rule}
            for sid, (pack, rule) in sorted(matched_sets.items())
            if rule not in ("pid", "exact_name")
        ],
        "konamiEnPacksUnclaimed": [
            {"pid": p.pid, "name": p.name, "releaseDate": p.release_date, "category": p.category}
            for p in unclaimed_packs
        ],
        "cardsWithoutKonamiId": [
            {"id": c["id"], "name": c["name"], "kind": c["kind"]}
            for c in sorted(cards, key=lambda c: int(c["id"]))
            if c["kind"] not in ("token", "skill") and "konamiId" not in c.get("identifiers", {})
        ],
        "cardsWithNoDates": [
            {
                "id": c["id"],
                "name": c["name"],
                "kind": c["kind"],
                "konamiId": c.get("identifiers", {}).get("konamiId"),
                "babelcdbOt": cdb_cards[p].ot if isinstance(p := c.get("passcode"), int) and p in cdb_cards else None,
            }
            for c in sorted(cards, key=lambda c: int(c["id"]))
            if c["kind"] != "token" and not c.get("tcgDate") and not c.get("ocgDate")
        ],
    }


def pinned_babelcdb(
    commit: str | None = None,
    update: bool = False,
    cache: Path = babelcdb.CACHE,
    manifest: Mapping | None = None,
) -> str:
    """Resolve the BabelCDB commit to use and download it into `cache` when absent or different."""
    manifest = sources.load() if manifest is None else manifest
    want = commit or (babelcdb.head() if update else (manifest.get("babelcdb") or {}).get("commit"))
    if want is None:
        want = babelcdb.cached_commit(cache) or babelcdb.head()
    if babelcdb.cached_commit(cache) != want:
        print(f"downloading BabelCDB {babelcdb.BRANCH} at {want}", flush=True)
        babelcdb.download(want, cache)
    return want


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--refresh", action="store_true", help="re-download Konami Card Database pages")
    pick = ap.add_mutually_exclusive_group()
    pick.add_argument("--update-babelcdb", action="store_true", help="take BabelCDB master HEAD")
    pick.add_argument("--babelcdb-commit", help="download and import this 40-char BabelCDB commit SHA")
    ap.add_argument("--locales", nargs="+", choices=konami_db.LOCALES, default=list(TEXT_LOCALES),
                    help="Konami locales to fetch/read (default: all 9 distinct languages)")
    args = ap.parse_args(argv)

    pinned_babelcdb(commit=args.babelcdb_commit, update=args.update_babelcdb)
    cdb_cards = babelcdb.load_cards()
    cdb_skills = babelcdb.load_skills()

    en_packs = konami_db.fetch_pack_list("en", refresh=args.refresh)
    by_locale: dict[str, dict[int, konami_db.CardRow]] = {}
    for loc in args.locales:
        rows = konami_db.fetch_all_cards(loc, refresh=args.refresh)
        by_locale[loc] = {row.cid: row for row in rows}
        print(f"konami_db [{loc}]: {len(rows):,} cards", flush=True)

    sets = ygjson.load_sets()
    eras = ygjson.load_eras()
    files = ygjson.load_cards()
    cards = [c for body in files.values() for c in body["cards"]]

    prev_counts = (sources.load().get("konami") or {}).get("cards") or {}
    if count_errors := check_locale_counts(cards, by_locale, previous_counts=prev_counts):
        sys.exit("\n".join(count_errors))

    matched_sets, unclaimed_packs, set_stats = enrich_sets(sets, eras, en_packs)
    # Resolve missing konamiIds first so cards_needing_ocg_date sees them too.
    pre_ids = backfill_konami_ids(cards, by_locale)
    need_ocg = cards_needing_ocg_date(cards, by_locale.get("ja", {}), by_locale.get("en", {}))
    ja_details = {cid: konami_db.fetch_card_detail(cid, "ja", refresh=args.refresh) for cid in need_ocg}
    card_stats = enrich_cards(cards, sets, by_locale, cdb_cards, ja_details, backfill_ids=False)
    card_stats["konamiIdsAdded"] = pre_ids

    ygjson.save_json(ygjson.SETS, sets)
    for bucket, body in files.items():
        ygjson.save_json(ygjson.CARDS / f"{bucket}.json", body)
    decisions.save_review(REVIEW, review_body(sets, matched_sets, unclaimed_packs, cards, cdb_cards))

    if (k_snap := sources.konami(konami_db.CACHE)) is not None:
        sources.record("konami", k_snap)
    if (b_snap := sources.babelcdb_snapshot(babelcdb.CACHE)) is not None:
        sources.record("babelcdb", b_snap)

    print(
        f"sets: {set_stats['matched']:,}/{len(sets):,} matched to Konami EN packs "
        f"(+{set_stats['pidsAdded']} pids, +{set_stats['datesAdded']} dates; "
        f"{len(unclaimed_packs)} EN packs unclaimed)"
    )
    print(
        f"cards: +{card_stats['konamiIdsAdded']} konamiIds, {card_stats['namesUpdated']:,} names updated, "
        f"{card_stats['textsUpdated']:,} Konami texts written, "
        f"+{card_stats['spellTrapSubtypesAdded']} spell/trap subtypes, "
        f"+{card_stats['monsterFieldsBackfilled']} monster backfills, "
        f"+{card_stats['tcgDatesAdded']} tcgDates, +{card_stats['ocgDatesAdded']} ocgDates "
        f"(BabelCDB: {len(cdb_cards):,} cards, {len(cdb_skills):,} skills)"
    )


if __name__ == "__main__":
    main()
