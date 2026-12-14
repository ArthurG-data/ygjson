"""Write sets/sets.json, data/cards/<bucket>.json, data/archetypes.json and review/rarities.json from YGOPRODeck.

    uv run python tools/import_ygoprodeck.py [--refresh]

YGOPRODeck is the lead source: a set is one distinct set name, a card is one YGOPRODeck card id, a print is one
(set, card, set number, rarity). The files are merged with what is already on disk by id: this tool owns the facts
YGOPRODeck states, and keeps what the later tools add (identifiers, names in other languages, TCGplayer matches,
parents, series and refined types), so it can be rerun after any of them. A set's editions are not kept: YGOPRODeck
states none, and import_yugipedia and import_tcgcsv state them afresh on every run, so a guess or a
price an earlier run saw cannot outlive its source. A print keeps the editions it had, spelt out (see merge_card).

A YGOPRODeck placeholder is not a card: "???" (149694341) stands in for the cards a player left unrevealed in a
tournament deck list. It is left out (is_placeholder).
"""
from __future__ import annotations

import argparse
import collections
import html
import json
import re
from collections.abc import Container, Mapping, Set
from pathlib import Path
from urllib.parse import quote

import decisions
import fetch
import ids
import rarities
import sources
import ygjson
import ygoprodeck

REVIEW = ygjson.ROOT / "review" / "rarities.json"
# YGOPRODeck sets that are another set under a second name: {alias set id: {"set": owner id, "why": evidence}}.
# The alias is not written, and its prints are filed under the owner.
SET_ALIASES = ygjson.ROOT / "mappings" / "ygoprodeck_set_aliases.json"
SOURCE = "ygoprodeck"

# Set type by name, first match wins, case-insensitive. Tins sit before the rest so Mega-Tins and Collectible Tins
# are tins; "tin" is a word here, not a substring (Destiny).
_TYPE_RULES: tuple[tuple[str, str], ...] = (
    (r"structure deck", "structure_deck"),
    (r"starter deck|\bstarter\b", "starter_deck"),
    (r"\btins?\b", "tin"),
    (r"special edition|deluxe edition|advanced? edition|secret edition|gold edition", "special_edition"),
    (r"sneak peek|sneak preview", "sneak_peek"),
    (r"duel terminal", "duel_terminal"),
    (r"speed duel", "speed_duel"),
    (r"promo|\bprize\b|participation|championship|\bjudge\b|\bjump\b", "promo"),
    (r"collector'?s set|\bcollection\b|\blegendary\b|box set|mega pack", "box_set"),
)
_TYPE_PATTERNS = tuple((re.compile(p, re.IGNORECASE), t) for p, t in _TYPE_RULES)

_KINDS = {"Spell Card": "spell", "Trap Card": "trap", "Token": "token", "Skill Card": "skill"}
_DIGITAL_GAMES = {"Master Duel": "master_duel", "Duel Links": "duel_links"}
_RANK_FRAMES = {"xyz", "xyz_pendulum"}
# YGOPRODeck's `race` column was VARCHAR(13), truncating 13 Speed Duel Skill character names and leaving one blank.
_SKILL_CHARACTER_FIXES: dict[str, str] = {
    "Abidos the Th": "Abidos the Third",
    "Bastion Misaw": "Bastion Misawa",
    "Chazz Princet": "Chazz Princeton",
    "Chumley Huffi": "Chumley Huffington",
    "Dr. Vellian C": "Dr. Vellian Crowler",
    "Jesse Anderso": "Jesse Anderson",
    "Lumis and Umb": "Lumis and Umbra",
    "Paradox Broth": "Paradox Brothers",
    "Syrus Truesda": "Syrus Truesdale",
    "The Supreme K": "The Supreme King",
    "Thelonious Vi": "Thelonious Viper",
    "Tyranno Hassl": "Tyranno Hassleberry",
    "Zane Truesdal": "Zane Truesdale",
}
_SKILL_CHARACTER_BY_ID: dict[str, str] = {
    "300302044": "Jaden & Syrus",  # Believe in your Bro (SGX2-ENS11)
}
_PREFIX = re.compile(r"^([^-]+)-")
# What a print id can hold for a set number; YGOPRODeck's one placeholder (MF03-EN0??) is treated as no number.
_NUMBER = re.compile(r"^[A-Za-z0-9-]+$")
# Set fields this tool writes; everything else on an existing set is kept.
_SET_KEYS = ("code", "name", "source")


def set_type(name: str) -> str:
    for pattern, kind in _TYPE_PATTERNS:
        if pattern.search(name):
            return kind
    return "booster"


def set_editions(name: str) -> list[str]:
    """The editions import_tcgcsv guesses for a set that no source states any for (see Importer.merge_editions)."""
    return ["limited"] if "limited edition" in name.lower() else ["unlimited"]


era_of = ygjson.era_of  # the era whose window holds a release date


def collisions(slugs: dict[str, str]) -> dict[str, list[str]]:
    """{plain slug: [names]} for the names whose slug was changed to stay unique, with the names they clashed with."""
    by_plain = collections.defaultdict(list)
    for name in slugs:
        by_plain[ygjson.slugify(name)].append(name)
    return {slug: sorted(names) for slug, names in sorted(by_plain.items()) if len(names) > 1}


def _prefix_of(number: str) -> str | None:
    m = _PREFIX.match(number)
    return m.group(1) if m else None


def _number_prefixes(card_list: list[dict]) -> dict[str, str]:
    """{set name: its most common set-number prefix}, for sets cardsets.php gives no code."""
    counts: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for card in card_list:
        for row in card.get("card_sets", []):
            prefix = _prefix_of(row.get("set_code") or "")
            if prefix:
                counts[row["set_name"]][prefix] += 1
    return {name: max(sorted(c), key=c.__getitem__) for name, c in counts.items()}


def build_sets(card_list: list[dict], set_list: list[dict], eras: list[dict], existing: list[dict],
               aliases: dict[str, dict] | None = None, held: Mapping[str, str] = {},
               reserved: Container[str] = frozenset()) -> tuple[list[dict], dict[str, str]]:
    """Returns the sets sorted by id and {set name: set id}. Existing sets that are not YGOPRODeck's (source
    tcgplayer) are kept as they are. A set in ``aliases`` is not written and its name maps to the owner's id, so its
    prints land in the owner; an alias whose owner is not written fails. ``held`` and ``reserved`` are the set
    ledger's {name: slug} and slugs (see ygjson.dedupe_slugs)."""
    aliases = aliases or {}
    listed = {s["set_name"]: s for s in set_list}
    raw_names = set(listed) | {r["set_name"] for c in card_list for r in c.get("card_sets", [])}
    # YGOPRODeck escapes one name ("Legendary 5D&apos;s Decks"); the dataset carries the decoded text.
    decoded = {raw: html.unescape(raw) for raw in raw_names}
    slugs = ygjson.dedupe_slugs(decoded.values(), held, reserved)
    ids = {raw: slugs[decoded[raw]] for raw in raw_names}
    prefixes = _number_prefixes(card_list)
    old = {s["id"]: s for s in existing}
    out = []
    for raw_name, set_id in sorted(ids.items(), key=lambda kv: kv[1]):
        if set_id in aliases:
            continue
        info = listed.get(raw_name, {})
        name = decoded[raw_name]
        code = info.get("set_code") or prefixes.get(raw_name) or "UNKNOWN"
        s = {"id": set_id, "code": code, "name": name, "market": "tcg", "source": SOURCE, "type": set_type(name)}
        prev = old.get(set_id, {})
        # What an earlier run or a later tool decided wins over the placeholder type. Editions are not kept: the tools
        # after this one state them on every run (see the module docstring).
        for key in ("type", "series", "parent", "tcgplayerGroupIds"):
            if key in prev:
                s[key] = prev[key]
        if prev_ids := {k: v for k, v in (prev.get("identifiers") or {}).items() if k != "ygojsonId"}:
            s["identifiers"] = prev_ids
        release = dict(prev["releases"][0]) if prev.get("releases") else {"language": "en"}
        release["name"] = name
        if info.get("tcg_date"):
            release["releaseDate"] = info["tcg_date"]
        if info.get("set_image"):
            release["keyArt"] = {"url": info["set_image"], "source": f"https://ygoprodeck.com/sets/{quote(code)}"}
        s["releases"] = [release]
        era = era_of(release.get("releaseDate"), eras) or prev.get("era")
        if era:
            s["era"] = era
        out.append(s)
    out += [{**s, "market": "tcg"} for s in existing
            if s.get("source") != SOURCE and not ygjson.is_ocg_set(s) and s["id"] not in ids.values()]
    written = {s["id"] for s in out}
    for alias, entry in aliases.items():
        if entry.get("drop"):
            continue
        if entry["set"] not in written:
            raise ValueError(f"set alias {alias}: owner {entry['set']} is not a set")
    # An alias with "drop": true (aggregate duplicate whose prints already live across multiple canonical sets) or
    # "language" (non-English duplicate set, e.g. Portuguese OTS Tournament Packs) is omitted and its rows are skipped.
    return sorted(out, key=lambda s: s["id"]), {
        raw: aliases[sid]["set"] if sid in aliases else sid
        for raw, sid in ids.items()
        if not (sid in aliases and (aliases[sid].get("drop") or "language" in aliases[sid]))
    }


def _present(value) -> bool:
    return value is not None


def is_placeholder(raw: dict) -> bool:
    """Whether a YGOPRODeck card is a placeholder for deck lists, not a card: its page is /card/placeholder-<n>."""
    return "/card/placeholder-" in raw.get("ygoprodeck_url", "")


def card_entry(raw: dict) -> dict:
    """The card without its prints."""
    card_id = str(raw["id"])
    frame = raw["frameType"]
    misc = (raw.get("misc_info") or [{}])[0]
    kind = _KINDS.get(raw["type"], "monster")
    card: dict = {"id": card_id, "name": raw["name"], "names": {"en": raw["name"]}, "kind": kind, "frame": frame,
                  "hasEffect": False if frame in ygjson.NORMAL_FRAMES else bool(misc.get("has_effect")),
                  "isTuner": "Tuner" in raw["type"],
                  "identifiers": {"ygoprodeckId": raw["id"]}}
    if raw["id"] < 100_000_000:
        card["passcode"] = raw["id"]
    if misc.get("konami_id") is not None:
        card["identifiers"]["konamiId"] = misc["konami_id"]
    if misc.get("beta_name") and misc["beta_name"] != raw["name"]:
        card["betaName"] = misc["beta_name"]
        card["aliases"] = [misc["beta_name"]]
    if raw.get("attribute"):
        card["attribute"] = raw["attribute"].lower()
    if raw.get("race"):
        race = raw["race"]
        if kind in ("monster", "token"):
            card["monsterType"] = race
        elif kind in ("spell", "trap"):
            card["spellTrapSubtype"] = race
        elif kind == "skill":
            card["skillCharacter"] = _SKILL_CHARACTER_FIXES.get(race, race)
    elif kind == "skill" and card_id in _SKILL_CHARACTER_BY_ID:
        card["skillCharacter"] = _SKILL_CHARACTER_BY_ID[card_id]
    if _present(raw.get("level")):
        card["rank" if frame in _RANK_FRAMES else "level"] = raw["level"]
    if _present(raw.get("linkval")):
        card["linkRating"] = raw["linkval"]
    if raw.get("linkmarkers"):
        card["linkArrows"] = raw["linkmarkers"]
    if _present(raw.get("scale")):
        card["scale"] = raw["scale"]
    if raw.get("atk") == -1:
        card["atkUnknown"] = True
    elif raw.get("atk") is not None:
        card["atk"] = raw["atk"]
    if frame != "link":
        if raw.get("def") == -1:
            card["defUnknown"] = True
        elif raw.get("def") is not None:
            card["def"] = raw["def"]
    if typeline := [t for t in raw.get("typeline") or [] if t]:  # one card has [""]
        card["typeline"] = typeline
    if raw.get("archetype"):
        card["archetypes"] = []  # filled in by the caller, which holds the slug table
    for src, dst in (("tcg_date", "tcgDate"), ("ocg_date", "ocgDate")):
        if misc.get(src):
            card[dst] = misc[src]
    main_field = ygjson.text_field_for(frame)
    if frame.endswith("_pendulum") and (raw.get("monster_desc") or raw.get("pend_desc")):
        raw_text = {main_field: raw.get("monster_desc"), "pendulumEffect": raw.get("pend_desc")}
    else:
        raw_text = {main_field: raw.get("desc")}
    if text := {k: cleaned for k, v in raw_text.items() if v and (cleaned := ygjson.clean_card_text(v))}:
        card["text"] = {"en": text}
    images = []
    for img in raw.get("card_images", []):
        image = {"id": img["id"], "card": img["image_url"]}
        if img.get("image_url_small"):
            image["small"] = img["image_url_small"]
        if img.get("image_url_cropped"):
            image["art"] = img["image_url_cropped"]
        images.append(image)
    if images:
        card["images"] = images
    ygjson.sync_card_mechanics(card)
    digital_games = [_DIGITAL_GAMES[f] for f in misc.get("formats") or [] if f in _DIGITAL_GAMES]
    ygjson.sync_playability(card, digital_games=digital_games)
    return card


def build_prints(raw: dict, set_ids: dict[str, str]) -> tuple[list[dict], int, list[str]]:
    """The card's prints sorted by id, the number of duplicate rows skipped, and the raw strings that mapped to
    unknown (one per kept row). A row is a duplicate when an earlier row has the same print id, which covers
    exact repeats and two spellings of one rarity."""
    card_id = str(raw["id"])
    prints: dict[str, dict] = {}
    duplicates, unknown = 0, []
    for row in raw.get("card_sets", []):
        set_id = set_ids.get(row["set_name"])
        if set_id is None:
            continue
        raw_rarity = row.get("set_rarity")
        rarity = rarities.canonical(raw_rarity)
        number = row.get("set_code") if _NUMBER.match(row.get("set_code") or "") else None
        pid = ygjson.print_id(set_id, card_id, number, rarity)
        if pid in prints:
            duplicates += 1
            continue
        p = {"id": pid, "set": set_id, "rarity": rarity}
        if number:
            p["number"] = number
            region = ygjson.region_of(number)
            if region:
                p["region"] = region
        if rarity == rarities.UNKNOWN:
            unknown.append(raw_rarity)
            if raw_rarity:
                p["rawRarity"] = raw_rarity
        prints[pid] = p
    return [prints[k] for k in sorted(prints)], duplicates, unknown


def merge_card(card: dict, prev: dict | None, tcgplayer_sets: Set[str], foreign_slugs: Set[str] = frozenset(),
               set_editions: Mapping[str, list[str]] = {}) -> dict:
    """Fold what other tools added to the card on disk into the freshly built one. foreign_slugs are the
    archetypes another tool owns (source yugipedia): their memberships on the card are kept, YGOPRODeck's own
    archetype is taken fresh. A print an earlier run wrote keeps the editions it had, spelt out: its own, else its
    set's as that run left them (set_editions), because the set's are stated afresh and may change before
    import_tcgcsv, which keeps a print's editions while its products' prices are missing and otherwise settles them."""
    if prev is None:
        return card
    card["names"] = {**{k: v for k, v in prev.get("names", {}).items() if k != "en"}, **card["names"]}
    # A Konami id YGOPRODeck lacks stays; one YGOPRODeck gives wins. Retired ygojsonId is dropped.
    card["identifiers"] = {**{k: v for k, v in prev.get("identifiers", {}).items()
                              if k not in ("ygoprodeckId", "ygojsonId")},
                           **card["identifiers"]}
    kept = [a for a in prev.get("archetypes", []) if a in foreign_slugs]
    if kept:
        card["archetypes"] = sorted(set(card.get("archetypes", [])) | set(kept))
    old_prints = {p["id"]: p for p in prev.get("prints", [])}
    for p in card["prints"]:
        for key in ("identifiers", "tcgplayer"):
            if key in old_prints.get(p["id"], {}):
                p[key] = old_prints[p["id"]][key]
    ours = {p["id"] for p in card["prints"]}
    card["prints"] += [p for p in prev.get("prints", []) if p["id"] not in ours
                       and (p["set"] in tcgplayer_sets or p.get("source") == "tcgplayer")]
    for p in card["prints"]:
        old_p = old_prints.get(p["id"])
        if old_p is not None and ygjson.has_english(old_p) and (
                editions := old_p.get("editions", set_editions.get(old_p["set"]))):
            p["editions"] = list(editions)
    card["prints"].sort(key=lambda p: p["id"])
    return card


def build_cards(card_list: list[dict], set_ids: dict[str, str], archetype_slugs: dict[str, str],
                existing: dict[str, dict], tcgplayer_sets: Set[str] = frozenset(),
                foreign_slugs: Set[str] = frozenset(),
                set_editions: Mapping[str, list[str]] = {}) -> tuple[dict[str, dict], dict]:
    """Returns {bucket: file body} and the counts: duplicates and the unknown rarity strings. set_editions are the
    sets' editions on disk, before this run (see merge_card)."""
    old = {c["id"]: c for body in existing.values() for c in body["cards"]}
    files: dict[str, list[dict]] = collections.defaultdict(list)
    duplicates, unknown = 0, collections.Counter[str]()
    for raw in sorted(card_list, key=lambda r: r["id"]):
        if is_placeholder(raw):
            continue
        card = card_entry(raw)
        if "archetypes" in card:
            card["archetypes"] = [archetype_slugs[ygjson.clean_archetype_name(raw["archetype"])]]
        card["prints"], dup, unk = build_prints(raw, set_ids)
        duplicates += dup
        unknown.update(unk)
        merged = merge_card(card, old.get(card["id"]), tcgplayer_sets, foreign_slugs, set_editions)
        ygjson.sync_card_mechanics(merged)
        ygjson.sync_playability(merged)
        files[ygjson.card_bucket(card["id"])].append(merged)
    # A card YGOPRODeck no longer lists is gone (it was a placeholder id, replaced by a passcode), unless a print
    # of it came from TCGplayer: that print is not ours to drop.
    seen = {c["id"] for cards in files.values() for c in cards}
    for cid, prev in old.items():
        if cid not in seen and any(p.get("source") == "tcgplayer" for p in prev.get("prints", [])):
            ygjson.sync_playability(prev, keep_illegal=True)
            files[ygjson.card_bucket(cid)].append(prev)
    bodies = {bucket: {"cards": sorted(cards, key=lambda c: int(c["id"]))} for bucket, cards in sorted(files.items())}
    return bodies, {"duplicates": duplicates, "unknown": unknown}


def write_cards(files: Mapping[str, dict], cards_dir: Path = ygjson.CARDS) -> None:
    """Write each bucket of `files`, and delete a bucket file left with no card: another tool reads every file there,
    so a card dropped from YGOPRODeck would otherwise come back from it."""
    for bucket, body in files.items():
        ygjson.save_json(cards_dir / f"{bucket}.json", body)
    for stale in sorted(cards_dir.glob("*.json")):
        if stale.stem not in files:
            stale.unlink()


def build_archetypes(card_list: list[dict], listed: list[str], existing: dict, held: Mapping[str, str] = {},
                     reserved: Container[str] = frozenset()) -> tuple[dict, dict[str, str]]:
    """The archetypes sorted by slug and {name: slug}; ``held`` and ``reserved`` come from the archetype ledger."""
    raw = [*listed, *(c["archetype"] for c in card_list if c.get("archetype"))]
    names = {ygjson.clean_archetype_name(n) for n in raw}
    slugs = ygjson.dedupe_slugs(names, held, reserved)
    old = {a["slug"]: a for a in existing.get("archetypes", [])}
    out = []
    for name, slug in slugs.items():
        a: dict[str, object] = {"slug": slug, "name": name, "source": SOURCE}
        prev_a = old.get(slug, {})
        for key in ("names", "isArchetype"):
            if key in prev_a:
                a[key] = prev_a[key]
        if prev_ids := {k: v for k, v in (prev_a.get("identifiers") or {}).items() if k != "ygojsonId"}:
            a["identifiers"] = prev_ids
        out.append(a)
    out += [a for a in existing.get("archetypes", [])
            if a["slug"] not in slugs.values() and a.get("source") not in (SOURCE, "ygojson")]
    return {"archetypes": sorted(out, key=lambda a: a["slug"])}, slugs


def review_body(unknown: collections.Counter, duplicates: int) -> dict:
    rows = sorted(unknown.items(), key=lambda kv: (-kv[1], kv[0]))
    return {"unknown": [{"rarity": raw, "prints": n} for raw, n in rows], "duplicateRows": duplicates}


def load_existing_cards() -> dict[str, dict]:
    return ygjson.load_cards() if ygjson.CARDS.exists() else {}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--refresh", action="store_true", help="download the YGOPRODeck files again")
    refresh = parser.parse_args().refresh
    with fetch.cache_dir(ygoprodeck.DEFAULT_CACHE, refresh) as cache:  # a refresh replaces the four files together
        card_list = ygoprodeck.cards(cache)
        set_list = ygoprodeck.sets(cache)
        archetype_names = ygoprodeck.archetypes(cache)
        dbver = ygoprodeck.db_version(cache)

    existing_sets = ygjson.load_sets() if ygjson.SETS.exists() else []
    existing_archetypes = ygjson.load_archetypes() if ygjson.ARCHETYPES.exists() else {}
    aliases = json.loads(SET_ALIASES.read_text()) if SET_ALIASES.exists() else {}
    ledger = ids.load_ledger()
    sets, set_ids = build_sets(card_list, set_list, ygjson.load_eras(), existing_sets, aliases,
                               ids.held_names(ledger, "sets"), ids.reserved(ledger, "sets"))
    archetypes, archetype_slugs = build_archetypes(card_list, archetype_names, existing_archetypes,
                                                   ids.held_names(ledger, "archetypes"),
                                                   ids.reserved(ledger, "archetypes"))
    tcgplayer_sets = {s["id"] for s in sets if s["source"] != SOURCE}
    foreign_slugs = {a["slug"] for a in archetypes["archetypes"] if a.get("source") != SOURCE}
    files, counts = build_cards(card_list, set_ids, archetype_slugs, load_existing_cards(), tcgplayer_sets,
                                foreign_slugs, {s["id"]: s["editions"] for s in existing_sets
                                                if "editions" in s and not ygjson.is_ocg_set(s)})

    ygjson.save_json(ygjson.SETS, sets)
    write_cards(files)
    ygjson.save_json(ygjson.ARCHETYPES, archetypes)
    decisions.save_review(REVIEW, review_body(counts["unknown"], counts["duplicates"]))
    sources.record("ygoprodeck", sources.ygoprodeck(dbver))

    set_collisions, archetype_collisions = collisions(set_ids), collisions(archetype_slugs)
    print(f"{len(sets)} sets, {sum(len(b['cards']) for b in files.values())} cards, "
          f"{sum(len(c['prints']) for b in files.values() for c in b['cards'])} prints, "
          f"{len(archetypes['archetypes'])} archetypes, {sum(counts['unknown'].values())} unknown-rarity rows, "
          f"{counts['duplicates']} duplicate rows, {len(set_collisions)} set slug collisions, "
          f"{len(archetype_collisions)} archetype slug collisions")
    for label, found in (("set", set_collisions), ("archetype", archetype_collisions)):
        for slug, names in found.items():
            print(f"  {label} {slug}: {names}")


if __name__ == "__main__":
    main()
