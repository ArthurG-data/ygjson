"""Add YGOJSON's identifiers, editions, names and series to the YGOPRODeck-led files, and write review/ygojson.json.

    uv run python tools/import_ygojson.py [--update | --commit SHA]

Reads sets/sets.json, data/cards/*.json and data/archetypes.json (written by import_ygoprodeck) and the YGOJSON
aggregate under .cache/ygojson (sets.json, cards.json, series.json), and rewrites the three files in place. The
aggregate is the commit of YGOJSON's v1/aggregate branch that sources.json pins, downloaded when the cache holds
another (see ygojson_aggregate.py); --update takes the branch's current commit instead, --commit a given one, and
sources.json records the commit read. It adds only:

  sets        identifiers.ygojsonId / yugipediaId / konamiDatabaseIds, editions (when YGOJSON states some),
              releases[0].releaseDate and releases[0].keyArt (only where the set has none), and
              one release per Western locale (fr, de, it, sp as es, pt) written afresh on every run: name, releaseDate,
              prefix, keyArt. Every non-English release is dropped first; a later stage adds its own.
              A YGOPRODeck set is matched to one YGOJSON set with an English release (locale en, else na, eu, ae,
              oc) by five rules, applied in order to the sets still unmatched on both sides: exact English name;
              normalised name plus
              prefix equal to our code; normalised name alone when unique on both sides; Yugipedia page title equal
              to our name; prefix alone when unique on both sides. A YGOPRODeck set no longer matched loses its
              ygojsonId and its other releases, so the stored id is always this run's match (import_languages reads it).
  cards       identifiers.ygojsonId / yugipediaIds, identifiers.konamiId (only when the card has none), and
              names.<lang> for every language but en. A card matches by YGOJSON's YGOPRODeck id, else by a password;
              one no longer matched loses its ygojsonId.
  prints      scans: {edition: url}, the Yugipedia scan of the print in each edition, from the English locales'
              cardImages of the print's matched set (see match_scans). Written afresh on every run.
  archetypes  each YGOJSON series is matched to one of our archetypes by name; a match gets names, isArchetype and
              identifiers. Archetypes with no series get isArchetype true. A series flagged archetype that we lack
              is added (source ygojson) and its members' cards gain its slug.

Everything it does not mention stays as it was, so it is idempotent and can be rerun after import_ygoprodeck.

The prints' other languages (fr, de, it, es and pt) are the import_languages stage's, which runs after import_tcgcsv
so that the prints import_tcgcsv mints are there to receive them. It calls the functions here (place_english,
match_languages, pick_print, apply_languages, save_language_review), and Yugipedia's set lists use pick_print,
held_numbers, refusal, western_releases and save_language_review too.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
from collections.abc import Callable, Container, Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import NamedTuple

import decisions
import rarities
import sources
import ygjson
import ygojson_aggregate
from yugipedia import page_url

CACHE = ygjson.ROOT / ".cache" / "ygojson"
REVIEW = ygjson.ROOT / "review" / "ygojson.json"
SOURCE = "ygojson"

_EDITIONS = {"1st": "first", "unlimited": "unlimited", "limited": "limited"}
_EDITION_ORDER = ("first", "unlimited", "limited")
# The language keys the schemas accept: ja_romaji and ko_rr are romanisations, not languages.
_LANGUAGE = re.compile(r"^[a-z]{2}(-[A-Za-z]+)?$")

# YGOJSON files a set's English release under en, or, for the older sets, under the region it came out in.
ENGLISH_LOCALES = ("en", "na", "eu", "ae", "oc")
RULES = ("exact_name", "name_and_prefix", "name", "yugipedia_name", "prefix")


def english(ygo_set: dict) -> dict:
    """The set's English locale: en, else the first regional English one (na, eu, ae, oc)."""
    locales = ygo_set["locales"]
    return locales[next(code for code in ENGLISH_LOCALES if code in locales)]


def en_prefix(ygo_set: dict) -> str | None:
    """The English prefix before its hyphen (LOB-EN -> LOB, AST- -> AST), None when the locale has none."""
    prefix = english(ygo_set).get("prefix")
    return prefix.split("-", 1)[0] if prefix else None


def yugipedia_name(ygo_set: dict) -> str | None:
    return ((ygo_set.get("externalIDs") or {}).get("yugipedia") or {}).get("name")


def en_sets(ygo_sets: list[dict]) -> list[dict]:
    """The YGOJSON sets with an English release and an English name, the only ones that can be one of ours."""
    return [s for s in ygo_sets if any(c in (s.get("locales") or {}) for c in ENGLISH_LOCALES)
            and (s.get("name") or {}).get("en")]


def match_sets(ours: list[dict], theirs: list[dict]) -> dict[str, tuple[dict, str]]:
    """{our set id: (YGOJSON set, rule)} for the ygoprodeck sets of ours, by the five rules in RULES, in order."""
    ours = sorted((s for s in ours if s["source"] == "ygoprodeck"), key=lambda s: s["id"])
    found: dict[str, tuple[dict, str]] = {}
    claimed: set[str] = set()

    def free_ours():
        return [s for s in ours if s["id"] not in found]

    def free_theirs():
        return [g for g in theirs if g["id"] not in claimed]

    def take(s, g, rule):
        found[s["id"]] = (g, rule)
        claimed.add(g["id"])

    # 1. exact English name. Two YGOJSON sets with one name are told apart by prefix.
    by_name = collections.defaultdict(list)
    for g in free_theirs():
        by_name[g["name"]["en"]].append(g)
    for s in free_ours():
        cands = [g for g in by_name.get(s["name"], []) if g["id"] not in claimed]
        if len(cands) > 1:
            cands = [g for g in cands if en_prefix(g) == s["code"]]
        if len(cands) == 1:
            take(s, cands[0], "exact_name")

    # 2. normalised name and prefix == code, unique on both sides.
    keyed = collections.defaultdict(list)
    for g in free_theirs():
        keyed[(ygjson.normalise(g["name"]["en"]), en_prefix(g))].append(g)
    ours_keys = collections.Counter((ygjson.normalise(s["name"]), s["code"]) for s in free_ours())
    for s in free_ours():
        key = (ygjson.normalise(s["name"]), s["code"])
        if ours_keys[key] == 1 and len(keyed.get(key, [])) == 1:
            take(s, keyed[key][0], "name_and_prefix")

    # 3. normalised name alone, unique on both sides.
    named = collections.defaultdict(list)
    for g in free_theirs():
        named[ygjson.normalise(g["name"]["en"])].append(g)
    ours_names = collections.Counter(ygjson.normalise(s["name"]) for s in free_ours())
    for s in free_ours():
        name = ygjson.normalise(s["name"])
        if ours_names[name] == 1 and len(named.get(name, [])) == 1:
            take(s, named[name][0], "name")

    # 4. the Yugipedia page title equals our name: YGOJSON names two sets alike (the 25th Anniversary reprints) but
    # their pages differ.
    titled = collections.defaultdict(list)
    for g in free_theirs():
        if yugipedia_name(g):
            titled[yugipedia_name(g)].append(g)
    ours_exact = collections.Counter(s["name"] for s in free_ours())
    for s in free_ours():
        if ours_exact[s["name"]] == 1 and len(titled.get(s["name"], [])) == 1:
            take(s, titled[s["name"]][0], "yugipedia_name")

    # 5. our code == the English prefix, unique on both sides.
    prefixed = collections.defaultdict(list)
    for g in free_theirs():
        if en_prefix(g):
            prefixed[en_prefix(g)].append(g)
    ours_codes = collections.Counter(s["code"] for s in free_ours())
    for s in free_ours():
        if ours_codes[s["code"]] == 1 and len(prefixed.get(s["code"], [])) == 1:
            take(s, prefixed[s["code"]][0], "prefix")
    return found


def apply_set(s: dict, g: dict) -> None:
    """Fold the matched YGOJSON set into ours, touching only the fields the module docstring lists."""
    en = english(g)
    ids = s.setdefault("identifiers", {})
    ids["ygojsonId"] = g["id"]
    yugipedia = (g.get("externalIDs") or {}).get("yugipedia") or {}
    if yugipedia.get("id") is not None:
        ids["yugipediaId"] = yugipedia["id"]
    db_ids = (en.get("externalIDs") or {}).get("dbIDs")
    if db_ids:
        ids["konamiDatabaseIds"] = sorted({*ids.get("konamiDatabaseIds", []), *(int(i) for i in db_ids)})
    editions = {_EDITIONS[e] for e in en.get("editions") or [] if e in _EDITIONS}
    if editions:
        s["editions"] = [e for e in _EDITION_ORDER if e in editions]
    release = s["releases"][0]
    if en.get("date") and not release.get("releaseDate"):
        release["releaseDate"] = en["date"]
    if en.get("image") and yugipedia.get("name") and not release.get("keyArt"):
        release["keyArt"] = {"url": en["image"], "source": page_url(yugipedia["name"])}
    s["releases"][1:] = western_releases(g, en_name=release["name"], page=yugipedia.get("name"))


def unmatch_sets(sets: list[dict], found: Mapping[str, tuple[dict, str]]) -> None:
    """Take YGOJSON's id away from each YGOPRODeck set match_sets no longer matches, with its releases in other
    languages, so the id a later stage reads (import_languages) is always this run's match."""
    for s in sets:
        if s["source"] != "ygoprodeck" or s["id"] in found:
            continue
        s["releases"][1:] = []
        ids = s.get("identifiers", {})
        ids.pop("ygojsonId", None)
        if not ids:
            s.pop("identifiers", None)


def unmatch_cards(cards: list[dict], card_found: Mapping[str, dict]) -> None:
    """Take YGOJSON's id away from each card match_cards no longer matches, as unmatch_sets does for a set."""
    for c in cards:
        if c["id"] not in card_found:
            c["identifiers"].pop("ygojsonId", None)


# YGOJSON's Western locale other than English -> our language
WESTERN_LOCALES = {"fr": "fr", "de": "de", "it": "it", "sp": "es", "pt": "pt"}


def western_releases(g: dict, en_name: str, page: str | None) -> list[dict]:
    """One release per Western locale YGOJSON gives the set: the name in that language (else the English one), the
    date, the prefix and the art (sourced to the Yugipedia page)."""
    out = []
    for locale, lang in WESTERN_LOCALES.items():
        body = (g.get("locales") or {}).get(locale)
        if not body:
            continue
        name = ygjson.clean_name(g["name"][lang]) if (g.get("name") or {}).get(lang, "").strip() else en_name
        release: dict = {"language": lang, "name": name}
        if body.get("date"):
            release["releaseDate"] = body["date"]
        if body.get("prefix"):
            release["prefix"] = body["prefix"]
        if body.get("image") and page:
            release["keyArt"] = {"url": body["image"], "source": page_url(page)}
        out.append(release)
    return out


def languages(names: dict) -> dict[str, str]:
    """{language: name} for the keys that are languages, dropping romanisations and empty names, with stray spaces
    cleaned (ygjson.clean_name)."""
    return {lang: ygjson.clean_name(name) for lang, name in names.items()
            if _LANGUAGE.match(lang) and name and name.strip()}


def canonical_password(password) -> str:
    """A password without leading zeros, as our card ids write it: YGOJSON's "06850209" is our "6850209"."""
    text = str(password).strip()
    return str(int(text)) if text.isdigit() else text


def match_cards(ours: list[dict], theirs: list[dict]) -> dict[str, dict]:
    """{our card id: YGOJSON card}: by YGOJSON's YGOPRODeck id, else by a password no other match has claimed."""
    by_ygoprodeck = collections.defaultdict(list)
    by_password = collections.defaultdict(list)
    for g in theirs:
        ext = ((g.get("externalIDs") or {}).get("ygoprodeck") or {}).get("id")
        if ext is not None:
            by_ygoprodeck[str(ext)].append(g)
        for password in g.get("passwords") or []:
            by_password[canonical_password(password)].append(g)
    found: dict[str, dict] = {}
    claimed: set[str] = set()
    for card in ours:
        cands = by_ygoprodeck.get(card["id"], [])
        if len(cands) == 1 and cands[0]["id"] not in claimed:
            found[card["id"]] = cands[0]
            claimed.add(cands[0]["id"])
    for card in ours:
        if card["id"] in found:
            continue
        cands = [g for g in by_password.get(card["id"], []) if g["id"] not in claimed]
        if len(cands) == 1:
            found[card["id"]] = cands[0]
            claimed.add(cands[0]["id"])
    return found


def ygojson_names(g: dict) -> dict[str, str]:
    """{language: name} YGOJSON's card `g` gives in the languages but English (see `languages`)."""
    names = languages({k: (v or {}).get("name") for k, v in (g.get("text") or {}).items()})
    return {lang: name for lang, name in names.items() if lang != "en"}


def ygojson_text(g: dict, frame: str = "") -> dict[str, dict]:
    """{language: {effect?, flavorText?, pendulumEffect?}} YGOJSON's card `g` gives in the languages but English: never
    a text it marks `official: false`, nor an empty one (a null entry is one). Normal / Normal Pendulum lore goes to
    `flavorText`."""
    main_field = ygjson.text_field_for(frame)
    out = {}
    for lang, entry in (g.get("text") or {}).items():
        t = entry or {}
        if lang == "en" or t.get("official") is False:
            continue
        found = {}
        if (raw_eff := t.get("effect")) and (cleaned := ygjson.clean_card_text(raw_eff)):
            found[main_field] = cleaned
        if (raw_pend := t.get("pendulumEffect")) and (cleaned := ygjson.clean_card_text(raw_pend)):
            found["pendulumEffect"] = cleaned
        if found and languages({lang: "x"}):
            out[lang] = found
    return out


def apply_card(card: dict, g: dict) -> None:
    ids = card["identifiers"]
    ids["ygojsonId"] = g["id"]
    yugipedia = [e["id"] for e in (g.get("externalIDs") or {}).get("yugipedia") or [] if e.get("id") is not None]
    if yugipedia:
        ids["yugipediaIds"] = sorted(set(yugipedia))
    db_id = (g.get("externalIDs") or {}).get("dbID")
    if db_id is not None and "konamiId" not in ids:
        ids["konamiId"] = int(db_id)
    konami_langs = {lang for lang, t in (card.get("text") or {}).items() if t.get("source") == "konami"}
    for lang, name in ygojson_names(g).items():
        if lang not in konami_langs:
            card["names"][lang] = name
    # YGOJSON's text is rewritten afresh: official Konami text and Yugipedia fallbacks outlive a run.
    text = {lang: t for lang, t in (card.get("text") or {}).items()
            if lang == "en" or t.get("source") in ("konami", "yugipedia")}
    for lang, entry in ygojson_text(g, card.get("frame", "")).items():
        if text.get(lang, {}).get("source") != "konami":
            text[lang] = entry
    if text:
        card["text"] = text
    else:
        card.pop("text", None)
    ygjson.sync_card_mechanics(card)


def match_series(archetypes: list[dict], series: list[dict]) -> dict[str, dict]:
    """{our archetype slug: series}: exact name first, then case-insensitively where one archetype and one series
    are left with that lower-cased name."""
    by_name = {a["name"]: a for a in archetypes}
    by_id = {g["id"]: g for g in series}
    found: dict[str, dict] = {}
    # A series we matched on an earlier run keeps its archetype, unless it was a non-archetype series and an
    # archetype-flagged series exists with the same name.
    arch_names = {g["name"]["en"].casefold() for g in series if g["archetype"]}
    for a in archetypes:
        g = by_id.get((a.get("identifiers") or {}).get("ygojsonId"))
        if g and g["name"]["en"].casefold() == a["name"].casefold():
            if g["archetype"] or g["name"]["en"].casefold() not in arch_names:
                found[a["slug"]] = g
    used = {g["id"] for g in found.values()}
    # Series that share a name: the one flagged archetype first, then by id, whatever order the file is in.
    for g in sorted(series, key=lambda g: (not g["archetype"], g["id"])):
        owner = by_name.get(g["name"]["en"])
        if owner and owner["slug"] not in found and g["id"] not in used:
            found[owner["slug"]] = g
            used.add(g["id"])
    used = {g["id"] for g in found.values()}
    left_a = collections.defaultdict(list)
    for a in archetypes:
        if a["slug"] not in found:
            left_a[a["name"].casefold()].append(a)
    left_g = collections.defaultdict(list)
    for g in series:
        if g["id"] not in used:
            left_g[g["name"]["en"].casefold()].append(g)
    for key, group in left_g.items():
        if len(left_a.get(key, [])) != 1:
            continue
        if len(group) > 1:
            group = [g for g in group if g["archetype"]]
        if len(group) == 1:
            found[left_a[key][0]["slug"]] = group[0]
    return found


def apply_archetype(a: dict, g: dict) -> None:
    a["names"] = {**languages(g["name"]), "en": a["name"]}  # our name leads: YGOJSON writes some in lower case
    a["isArchetype"] = bool(g["archetype"])
    a.setdefault("identifiers", {})["ygojsonId"] = g["id"]
    yugipedia = (g.get("externalIDs") or {}).get("yugipedia") or {}
    if yugipedia.get("id") is not None:
        a["identifiers"]["yugipediaId"] = yugipedia["id"]


def sync_archetypes(archetypes: list[dict], series: list[dict]) -> tuple[dict[str, dict], list[dict], list[dict]]:
    """Update the archetype list in place. Returns {slug: series} for the archetypes that matched, the added
    archetypes, and the series skipped because their slug was taken."""
    matched = match_series(archetypes, series)
    for a in archetypes:
        if a["slug"] in matched:
            apply_archetype(a, matched[a["slug"]])
        else:
            a.setdefault("isArchetype", True)  # YGOPRODeck lists only true archetypes
    taken = {a["slug"] for a in archetypes}
    used = {g["id"] for g in matched.values()}
    added, skipped = [], []
    for g in sorted(series, key=lambda g: (g["name"]["en"], g["id"])):
        if g["id"] in used or not g["archetype"]:
            continue
        slug = ygjson.slugify(g["name"]["en"])
        if slug in taken:
            skipped.append(g)
            continue
        a = {"slug": slug, "name": g["name"]["en"], "source": SOURCE}
        apply_archetype(a, g)
        taken.add(slug)
        archetypes.append(a)
        matched[slug] = g
        added.append(a)
    archetypes.sort(key=lambda a: a["slug"])
    return matched, added, skipped


def add_memberships(cards: list[dict], archetypes: list[dict], matched: dict[str, dict]) -> int:
    """Give each of our cards named in a ygojson-sourced archetype's series the archetype's slug. Archetypes
    YGOPRODeck lists keep the members YGOPRODeck gives. Returns the number of memberships added."""
    members = collections.defaultdict(list)  # YGOJSON card uuid -> slugs
    for a in archetypes:
        if a["source"] == SOURCE and a["slug"] in matched:
            for uuid in matched[a["slug"]].get("members") or []:
                members[uuid].append(a["slug"])
    count = 0
    for card in cards:
        slugs = members.get(card["identifiers"].get("ygojsonId"))
        if slugs:
            merged = sorted({*card.get("archetypes", []), *slugs})
            count += len(merged) - len(card.get("archetypes", []))
            card["archetypes"] = merged
    return count


class _Place(NamedTuple):
    """Where one English printing of a matched set goes: on `target`, or nowhere when the rules leave it unsettled."""
    set: str
    code: str  # the English locale
    locale: dict
    entry: dict  # the YGOJSON printing: {"id", "card", "suffix", "rarity"}
    card: str  # our card
    number: str
    target: dict | None
    prints: int  # our prints of the number
    printings: int  # the locale's printings of the number, colour versions left out


def number_of(locale: dict, entry: dict) -> str:
    """A YGOJSON printing's number: the locale's prefix plus its suffix, the suffix alone when the locale has none."""
    return (locale.get("prefix") or "") + entry["suffix"]


def _is_colour(entry: dict) -> bool:
    """A colour version (rare-blue): YGOJSON writes the colour after a hyphen, the slug our variant prints use."""
    return "-" in (entry.get("rarity") or "")


def _english_places(found: Mapping[str, tuple[dict, str]], card_found: Mapping[str, dict],
                    cards: list[dict]) -> list[_Place]:
    """The English printings of each matched set that have a print of ours at their number, in set, locale and number
    order. A printing goes on the one print of that set, card and number at its rarity (when no other printing of the
    number has it), else on the only print of the number when the locale has only one printing of it there (a rarity
    the two disagree on, or one still unknown). Those prints are YGOPRODeck's: neither a version nor a print
    import_tcgcsv minted. A colour version (rare-blue) goes instead on the print whose variant is that colour at the
    number, whoever minted it, at its rarity when there are several. A number we have no print of is another region's
    printing (AGOV-AE001) and is passed over."""
    card_of = {g["id"]: cid for cid, g in card_found.items()}
    ours: dict[tuple, list[dict]] = collections.defaultdict(list)
    versions: dict[tuple, list[dict]] = collections.defaultdict(list)
    for c in cards:
        for p in c["prints"]:
            key = (p["set"], c["id"], p.get("number"))
            if p.get("variant"):
                versions[key].append(p)
            elif p.get("source") != "tcgplayer" and ygjson.has_english(p):
                ours[key].append(p)
    out = []
    for sid, (g, _) in sorted(found.items()):
        for code, locale in sorted((g.get("locales") or {}).items()):
            if code not in ENGLISH_LOCALES:
                continue
            printings: dict[tuple, list[dict]] = collections.defaultdict(list)
            for content in g.get("contents", []):
                for e in content.get("cards", []) if code in content.get("locales", []) else ():
                    if e.get("card") in card_of and e.get("suffix"):
                        printings[(sid, card_of[e["card"]], number_of(locale, e))].append(e)
            for key, entries in sorted(printings.items()):
                plain = [e for e in entries if not _is_colour(e)]
                prints = ours.get(key, [])
                for e in entries:
                    if _is_colour(e):
                        base, colour = e["rarity"].split("-", 1)
                        found_ = [p for p in versions.get(key, []) if p["variant"] == colour]
                        if len(found_) > 1:
                            found_ = [p for p in found_ if p["rarity"] == rarities.YGOJSON.get(base)]
                        if found_:
                            out.append(_Place(sid, code, locale, e, key[1], key[2],
                                              found_[0] if len(found_) == 1 else None, len(found_), 1))
                        continue
                    if not prints:
                        continue
                    rarity = rarities.YGOJSON.get(e.get("rarity") or "")
                    exact = [p for p in prints if p["rarity"] == rarity]
                    twins = [x for x in plain if rarities.YGOJSON.get(x.get("rarity") or "") == rarity]
                    if rarity and len(exact) == 1 and len(twins) == 1:
                        target = exact[0]
                    elif len(prints) == 1 and len(plain) == 1:
                        target = prints[0]
                    else:
                        target = None
                    out.append(_Place(sid, code, locale, e, key[1], key[2], target, len(prints), len(plain)))
    return out


def place_english(found: Mapping[str, tuple[dict, str]], card_found: Mapping[str, dict],
                  cards: list[dict]) -> dict[str, list[dict]]:
    """{YGOJSON printing id: our prints it reaches}, from the English placement of `_english_places` (`found` from
    match_sets, `card_found` from match_cards), whether or not the printing has a scan. One id reaches several prints
    when YGOJSON gives the printing of several English locales one id (LOB-, LOB-E and LOB-EN in the oldest sets);
    each print is listed once, in locale order."""
    placed: dict[str, list[dict]] = collections.defaultdict(list)
    for at in _english_places(found, card_found, cards):
        if at.target is not None and not any(p is at.target for p in placed[at.entry["id"]]):
            placed[at.entry["id"]].append(at.target)
    return dict(placed)


def match_scans(found: Mapping[str, tuple[dict, str]], card_found: Mapping[str, dict],
                cards: list[dict]) -> tuple[dict[str, dict[str, str]], list[dict]]:
    """{print id: {edition: scan url}} from the cardImages of each matched set's English locales, on the print
    `_english_places` puts each printing on, and the printings with a scan that could not be placed. A colour version
    is passed over: its print is a version import_tcgcsv mints, and the scans are YGOPRODeck's prints'."""
    scans: dict[str, dict[str, str]] = collections.defaultdict(dict)
    unplaced = []
    for at in _english_places(found, card_found, cards):
        if _is_colour(at.entry):
            continue
        images = at.locale.get("cardImages") or {}
        scanned = {_EDITIONS[ed]: urls[at.entry["id"]] for ed, urls in images.items()
                   if at.entry["id"] in urls and not str(urls[at.entry["id"]]).lower().endswith(".gif")}
        if not scanned:
            continue
        if at.target is None:
            unplaced.append({"set": at.set, "card": at.card, "number": at.number, "rarity": at.entry.get("rarity"),
                             "ygojsonId": at.entry["id"],
                             "reason": f"{_n(at.prints, 'print')} of the number, "
                                       f"{_n(at.printings, 'YGOJSON printing')}, none settled by rarity"})
            continue
        for edition, url in scanned.items():
            scans[at.target["id"]].setdefault(edition, url)
    return dict(scans), unplaced


# A number with no region whose prefix is letters only (PMT-015): an old European printing, read as a one-letter region.
_LETTERS_ONLY = re.compile(r"^[A-Za-z]+-?[0-9]+$")


def pick_print(prints: list[dict], number: str) -> dict | None:
    """The print, of the English `prints` one printing reaches, that its printing in another language numbered
    `number` (LOB-FR001, LDD-F001) goes on; None when the rule settles none, for review.

    `prints` are the prints of one set, card and rarity that one YGOJSON printing id reaches through the English
    match (place_english), or that one Yugipedia set list row reaches. A single print is the answer. Of several, the
    number's region picks (ygjson.region_of):
      - two letters (LOB-FR001, IOC-DE001) are the modern numbering, which the language shares with the print whose
        region is EN;
      - one letter (LDD-F001, LOB-G001, PMT-I001), or no region after a prefix of letters only (PMT-015), is the
        European release the language was printed with: the print whose region is E, else the one print with none.
    Anything else, or no such print, or two, is None."""
    if len(prints) == 1:
        return prints[0]
    region = ygjson.region_of(number)

    def only(found: list[dict]) -> dict | None:
        return found[0] if len(found) == 1 else None

    if region is not None and len(region) == 2:
        return only([p for p in prints if p.get("region") == "EN"])
    if (region is not None and len(region) == 1) or (region is None and _LETTERS_ONLY.match(number)):
        european = [p for p in prints if p.get("region") == "E"]
        return only(european) if european else only([p for p in prints if not p.get("region")])
    return None


def no_english_sets(ygo_sets: list[dict]) -> list[dict]:
    """The YGOJSON sets with a release in a Western language other than English and none in English: no set of ours
    is one of them (match_sets reads the English release), so their printings go to review."""
    return [s for s in ygo_sets if any(c in (s.get("locales") or {}) for c in WESTERN_LOCALES)
            and not any(c in (s.get("locales") or {}) for c in ENGLISH_LOCALES)]


def _language_entry(locale: dict, content: dict, e: dict) -> dict:
    """A print's entry in one language: the locale's number, the editions of its contents entry (none when YGOJSON
    gives none: the set's apply) and the locale's scans of the printing."""
    editions = {_EDITIONS[ed] for ed in content.get("editions") or [] if ed in _EDITIONS}
    images = locale.get("cardImages") or {}
    scans = {_EDITIONS[ed]: urls[e["id"]] for ed, urls in images.items()
             if ed in _EDITIONS and e["id"] in urls and not str(urls[e["id"]]).lower().endswith(".gif")}
    return {"number": number_of(locale, e),
            **({"editions": [ed for ed in _EDITION_ORDER if ed in editions]} if editions else {}),
            "ygojsonId": e["id"],
            **({"scans": {ed: scans[ed] for ed in _EDITION_ORDER if ed in scans}} if scans else {}),
            "source": SOURCE}


def _western(g: dict) -> Iterator[tuple[str, dict, dict, dict]]:
    """(language, locale, contents entry, printing) of each printing a Western locale of the set lists, in
    WESTERN_LOCALES order."""
    for code, lang in WESTERN_LOCALES.items():
        locale = (g.get("locales") or {}).get(code)
        if not locale:
            continue
        for content in g.get("contents", []):
            if code in content.get("locales", []):
                for e in content.get("cards", []):
                    yield lang, locale, content, e


def held_numbers(prints: Iterable[tuple[str, dict]],
                 languages: Callable[[dict], bool] = lambda p: False) -> dict[tuple[str, str], set[str]]:
    """{(card, number): the sets whose prints hold it} over (card id, print) pairs, for `refusal`: each print's own
    number, and the numbers of its language entries too when `languages(print)`."""
    held: dict[tuple[str, str], set[str]] = collections.defaultdict(set)
    for card, p in prints:
        numbers = [p.get("number"), *(e.get("number") for e in (p.get("languages") or {}).values() if languages(p))]
        for number in numbers:
            if number:
                held[(card, number)].add(p["set"])
    return dict(held)


def hold(held: dict[tuple[str, str], set[str]], card: str, set_id: str, number: str) -> None:
    """Record in `held` (held_numbers') that `set_id` now holds `card`'s `number`, in place."""
    held.setdefault((card, number), set()).add(set_id)


def refusal(held: Mapping[tuple[str, str], set[str]], card: str, set_id: str, number: str) -> str | None:
    """Why a printing in another language numbered `number`, of `card` in `set_id`, that would be written is not:
    number-taken when the same card in another set holds its number (`held`, from held_numbers: the OTS Tournament
    Packs' Portuguese printings, which YGOPRODeck lists as sets of their own). A number a print of its own set holds,
    or another card's, is no obstacle, and so is the English region: the number is the one its source gives (the
    Spanish Power of the Duelist cards carry POTD-EN, as YGOJSON and Yugipedia's Spanish list both say). Which numbers
    `held` holds is the caller's rule (see match_languages). None when it may be written."""
    if held.get((card, number), set()) - {set_id}:
        return "number-taken"
    return None


def match_languages(found: Mapping[str, tuple[dict, str]], placed: Mapping[str, list[dict]],
                    card_found: Mapping[str, dict], cards: list[dict],
                    no_english: Sequence[dict] = (),
                    exclude_sets: Container[str] = frozenset()) -> tuple[dict[str, dict], list[dict], list[dict]]:
    """({print id: {language: entry}}, new prints, review rows) for the printings each matched set (`found`) lists in
    its fr, de, it, sp (es) and pt locales. `placed` is place_english's, `no_english` the YGOJSON sets no_english_sets
    gives.

    A printing whose id reaches our English prints becomes the language entry (`_language_entry`) of the one
    pick_print chooses. One whose id reaches none and no English locale of the set lists becomes, given its card is
    matched and its rarity maps, a print of its own (source ygojson) holding each language that lists the id; its
    number is its first language's (ygjson.LANGUAGES order). The rest goes to review, one row per printing and
    language, with a reason: card-unmatched, no-print (an English printing we hold no print for, or a printing with no
    suffix), ambiguous (pick_print chose none, or the print already has the language, or the new print's id is
    taken), rarity-unknown, no-english-locale. A printing that would be written goes instead to review with the reason
    `refusal` gives, number-taken, when the same card in another set holds its number, so that one physical card
    gets one printing id:
      - an entry on an English print is refused by a print's own number only (the OTS Tournament Packs' Portuguese
        printings, which YGOPRODeck lists as sets of their own). Another entry is no obstacle: English prints of
        different sets share a number (Dark Crisis and its 25th Anniversary Edition, both DCR-EN065), and so do their
        printings in each language, so both entries are written;
      - a new print's language is refused by those prints too, by every entry written in this call, and by every
        language of a new print written before it. The entries are settled first, in every set, so an entry on an
        English print wins over a new print whatever the sets' order (the Italian TSC-I001 is the Sacred Cards
        promo's, not a second print in the Double Pack promos); new prints are settled in set id order, the first
        keeping the number."""
    card_of = {g["id"]: cid for cid, g in card_found.items()}
    kept = [(c["id"], p) for c in cards for p in c["prints"]
            if p.get("source") != SOURCE and p["set"] not in exclude_sets]  # an earlier run's go
    taken = {p["id"] for _, p in kept}
    held = held_numbers(kept)  # the prints' own numbers only: an earlier run's entries are no claim on this one's
    entries: dict[str, dict] = collections.defaultdict(dict)
    new: list[dict] = []
    rows: list[dict] = []

    def row(where: dict, lang: str, number: str, e: dict, reason: str) -> dict:
        return {**where, "card": card_of.get(e.get("card")), "language": lang, "number": number,
                "rarity": e.get("rarity"), "ygojsonId": e["id"], "reason": reason}

    lone: list[tuple[str, dict[str, list[tuple[str, dict, dict]]]]] = []  # (set id, the set's would-be new prints)
    for sid, (g, _) in sorted(found.items()):
        english = {e["id"] for content in g.get("contents", [])
                   if any(code in ENGLISH_LOCALES for code in content.get("locales", []))
                   for e in content.get("cards", [])}
        alone: dict[str, list[tuple[str, dict, dict]]] = collections.defaultdict(list)
        for lang, locale, content, e in _western(g):
            number = number_of(locale, e) if e.get("suffix") else ""
            if e.get("card") not in card_of:
                rows.append(row({"set": sid}, lang, number, e, "card-unmatched"))
                continue
            if not number:
                rows.append(row({"set": sid}, lang, number, e, "no-print"))
                continue
            prints = [p for p in placed.get(e["id"], []) if p["set"] == sid]
            if prints:
                target = pick_print(prints, number)
                if target is None or lang in entries.get(target["id"], {}):
                    rows.append(row({"set": sid}, lang, number, e, "ambiguous"))
                elif reason := refusal(held, card_of[e["card"]], sid, number):
                    rows.append(row({"set": sid}, lang, number, e, reason))
                else:
                    entries[target["id"]][lang] = _language_entry(locale, content, e)
            elif e["id"] in english:
                rows.append(row({"set": sid}, lang, number, e, "no-print"))
            else:
                alone[e["id"]].append((lang, e, _language_entry(locale, content, e)))
        lone.append((sid, alone))
    claimed = {k: set(v) for k, v in held.items()}
    for pid, by_language in entries.items():
        for entry in by_language.values():
            hold(claimed, pid.split(":", 2)[1], pid.split(":", 1)[0], entry["number"])
    for sid, alone in lone:
        for listed in alone.values():
            rarity = rarities.YGOJSON.get(listed[0][1].get("rarity") or "")
            if not rarity:
                rows += [row({"set": sid}, lang, entry["number"], x, "rarity-unknown") for lang, x, entry in listed]
                continue
            fit = []
            for lang, x, entry in listed:
                if reason := refusal(claimed, card_of[x["card"]], sid, entry["number"]):
                    rows.append(row({"set": sid}, lang, entry["number"], x, reason))
                else:
                    fit.append((lang, x, entry))
            if not fit:
                continue
            languages = {lang: entry for lang, _, entry in reversed(fit)}  # the first a language lists
            first = next(lang for lang in ygjson.LANGUAGES if lang in languages)
            e, number = next(x for lang, x, _ in fit if lang == first), languages[first]["number"]
            pid = ygjson.print_id(sid, card_of[e["card"]], number, rarity)
            if pid in taken:
                rows += [row({"set": sid}, lang, entry["number"], x, "ambiguous") for lang, x, entry in fit]
                continue
            taken.add(pid)
            for entry in languages.values():
                hold(claimed, card_of[e["card"]], sid, entry["number"])
            region = ygjson.region_of(number)
            new.append({"id": pid, "set": sid, "number": number, **({"region": region} if region else {}),
                        "rarity": rarity, "source": SOURCE, "languages": dict(sorted(languages.items()))})
    for g in sorted(no_english, key=lambda g: g["id"]):
        name = (g.get("name") or {}).get("en") or next(iter((g.get("name") or {}).values()), None)
        for lang, locale, _, e in _western(g):
            number = number_of(locale, e) if e.get("suffix") else ""
            rows.append(row({"ygojsonSet": g["id"], "setName": name}, lang, number, e, "no-english-locale"))
    rows.sort(key=lambda r: (r.get("set") or "", r.get("ygojsonSet") or "", r["number"], r["language"],
                             r["ygojsonId"]))
    return dict(entries), sorted(new, key=lambda p: p["id"]), rows


def apply_languages(cards: list[dict], entries: Mapping[str, dict], new: list[dict]) -> None:
    """Write the languages afresh, in place: drop the prints and the language entries an earlier run took from
    YGOJSON (source ygojson), keep those another stage wrote (source yugipedia), then add `entries`
    ({print id: {language: entry}}, which win over a kept entry in the same language) and the `new` prints, each on
    the card its id names."""
    by_card = {c["id"]: c for c in cards}
    for c in cards:
        c["prints"] = [p for p in c["prints"] if p.get("source") != SOURCE]
        for p in c["prints"]:
            kept = {lang: e for lang, e in (p.get("languages") or {}).items() if e.get("source") != SOURCE}
            kept.update(entries.get(p["id"], {}))
            if kept:
                p["languages"] = dict(sorted(kept.items()))
            else:
                p.pop("languages", None)
    for p in new:
        by_card[p["id"].split(":", 2)[1]]["prints"].append(p)
    for c in cards:
        c["prints"].sort(key=lambda p: p["id"])


def save_language_review(path: Path, rows: list[dict], ignore: Mapping | None = None, source: str = SOURCE) -> None:
    """Write `rows` as the file's `source` list (ygojson, or yugipedia for Yugipedia's set lists), keeping the other
    source's list with the items ignore.json had moved out of it, which decisions.save_review moves again."""
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    ignored = old.get(decisions.IGNORED, {})
    body = {k: [*v, *ignored.get(k, [])] for k, v in old.items() if k not in (source, decisions.IGNORED)}
    decisions.save_review(path, {**body, source: rows}, ignore)


def _n(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def apply_scans(cards: list[dict], scans: dict[str, dict[str, str]]) -> int:
    """Give each print the scans match_scans found for it and take away any it no longer has. Returns the number of
    prints with scans."""
    n = 0
    for c in cards:
        for p in c["prints"]:
            p.pop("scans", None)
            if p["id"] in scans:
                p["scans"] = {e: scans[p["id"]][e] for e in _EDITION_ORDER if e in scans[p["id"]]}
                n += 1
    return n


def review_body(sets: list[dict], found: dict, theirs: list[dict], cards: list[dict], card_found: dict,
                skipped: list[dict], unplaced: Sequence[dict] = ()) -> dict:
    claimed = {g["id"] for g, _ in found.values()}
    by_id = {s["id"]: s for s in sets}
    return {
        "setsUnmatched": [{"id": s["id"], "name": s["name"], "code": s["code"]}
                          for s in sorted(sets, key=lambda s: s["id"])
                          if s["source"] == "ygoprodeck" and s["id"] not in found],
        "ygojsonSetsUnclaimed": [{"id": g["id"], "name": g["name"]["en"], "prefix": english(g).get("prefix")}
                                 for g in sorted(theirs, key=lambda g: (g["name"]["en"], g["id"]))
                                 if g["id"] not in claimed],
        "cardsUnmatched": [{"id": c["id"], "name": c["name"]} for c in sorted(cards, key=lambda c: int(c["id"]))
                           if c["id"] not in card_found],
        "archetypesSkipped": [{"id": g["id"], "name": g["name"]["en"], "slug": ygjson.slugify(g["name"]["en"])}
                              for g in sorted(skipped, key=lambda g: (g["name"]["en"], g["id"]))],
        # Not asked for by the spec: the matches that were not by exact name, for a human to eyeball.
        "setsMatchedByFallback": [{"id": sid, "name": by_id[sid]["name"], "ygojsonName": g["name"]["en"],
                                   "code": by_id[sid]["code"], "prefix": english(g).get("prefix"), "rule": rule}
                                  for sid, (g, rule) in sorted(found.items()) if rule != "exact_name"],
        "scansUnplaced": list(unplaced),
    }


def _read(name: str) -> list[dict]:
    return json.loads((CACHE / name).read_text(encoding="utf-8"))


def pinned_cache(commit: str | None = None, update: bool = False) -> str:
    """The YGOJSON commit to import, with its files in CACHE: `commit` when given, else with `update` the branch's
    current commit, else the one sources.json pins. It is downloaded when the cache holds another."""
    want = commit or (ygojson_aggregate.head() if update else sources.load().get("ygojson", {}).get("commit"))
    if want is None:
        raise SystemExit("sources.json pins no YGOJSON commit: run with --update to take the branch's current one")
    if ygojson_aggregate.cached_commit(CACHE) != want:
        print(f"downloading YGOJSON {ygojson_aggregate.BRANCH} at {want}")
        ygojson_aggregate.download(want, CACHE)
    return want


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    pick = ap.add_mutually_exclusive_group()
    pick.add_argument("--update", action="store_true", help="import the branch's current commit")
    pick.add_argument("--commit", help="import this commit (a full sha)")
    args = ap.parse_args()
    commit = pinned_cache(args.commit, args.update)
    sets = ygjson.load_sets()
    files = ygjson.load_cards()
    archetypes = ygjson.load_archetypes()
    cards = [c for body in files.values() for c in body["cards"]]

    theirs = en_sets(_read("sets.json"))
    found = match_sets(sets, theirs)
    by_id = {s["id"]: s for s in sets}
    for sid, (g, _) in found.items():
        apply_set(by_id[sid], g)
    unmatch_sets(sets, found)

    card_found = match_cards(cards, _read("cards.json"))
    by_card = {c["id"]: c for c in cards}
    for cid, g in card_found.items():
        apply_card(by_card[cid], g)
    unmatch_cards(cards, card_found)

    scans, unplaced = match_scans(found, card_found, cards)
    with_scans = apply_scans(cards, scans)

    series = _read("series.json")
    matched, added, skipped = sync_archetypes(archetypes["archetypes"], series)
    memberships = add_memberships(cards, archetypes["archetypes"], matched)

    ygjson.save_json(ygjson.SETS, sets)
    for bucket, body in files.items():
        ygjson.save_json(ygjson.CARDS / f"{bucket}.json", body)
    ygjson.save_json(ygjson.ARCHETYPES, archetypes)
    review = review_body(sets, found, theirs, cards, card_found, skipped, unplaced)
    decisions.save_review(REVIEW, review)
    sources.record("ygojson", sources.ygojson(commit, json.loads((CACHE / "meta.json").read_text(encoding="utf-8"))))

    ours = sum(1 for s in sets if s["source"] == "ygoprodeck")
    by_rule = collections.Counter(rule for _, rule in found.values())
    print(f"sets: {len(found)} of {ours} matched ({', '.join(f'{r} {by_rule[r]}' for r in RULES)}); "
          f"{len(review['setsUnmatched'])} of ours unmatched, {len(review['ygojsonSetsUnclaimed'])} of "
          f"{len(theirs)} YGOJSON sets with an English release unclaimed")
    print(f"cards: {len(card_found)} of {len(cards)} matched, {len(review['cardsUnmatched'])} unmatched")
    print(f"prints: {with_scans} with a Yugipedia scan, {len(review['scansUnplaced'])} scans unplaced")
    own = [a for a in archetypes["archetypes"] if a["source"] != SOURCE]
    print(f"archetypes: {sum(1 for a in own if a['slug'] in matched)} of {len(own)} matched, "
          f"{len(added)} added from {len(series)} series, {len(skipped)} skipped, "
          f"{memberships} card memberships added")


if __name__ == "__main__":
    main()
