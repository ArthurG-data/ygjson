"""Give each print its printings in French, German, Italian, Spanish and Portuguese, and write review/languages.json.

    uv run python tools/import_languages.py

The pipeline stage after import_tcgcsv. It runs there so that every English print a printing in another language goes
on exists: the colour versions (:blue) and the reprint copies (the 25th Anniversary Editions) that import_tcgcsv
mints, as well as YGOPRODeck's prints. So a whole run and a run --from import_tcgcsv give the same languages.

Reads sets/sets.json, data/cards/*.json, the YGOJSON sets in .cache/ygojson (the aggregate import_ygojson downloads,
refused when it is another commit than the one sources.json pins) and Yugipedia's pages in .cache/yugipedia. A set or
card of ours is the YGOJSON one whose id import_ygojson gave it (identifiers.ygojsonId, which import_ygojson takes away
from a set or card it no longer matches; YGOPRODeck's sets only, as import_ygojson matches no other). Two steps, each
written afresh on every run, rewrite data/cards and sets/sets.json in place, adding only:

  1. YGOJSON (source ygojson): prints' languages: {language: {number, editions, ygojsonId, scans, source}}, the print in
     fr, de, it, es (YGOJSON's sp) and pt, from those locales of its YGOJSON set, and a print of its own for a printing
     only other languages have (see import_ygojson.match_languages).
  2. Yugipedia (source yugipedia), for each set with a Yugipedia page (identifiers.yugipediaId) and each language
     YGOJSON lists no printing of the set in (no locale, or one that lists none, as for Burst Protocol, which YGOJSON
     knew before its cards): the page `Set Card Lists:<the set's page title> (TCG-<FR|DE|IT|SP|PT>)`, fetched 50
     titles per request. A missing page means no printing in that language. Each row (`number; English name;
     rarities`) becomes, per rarity, the language entry {number, source} of the print place_rows chooses; with no
     editions of its own, the set's apply. Then the set's release in each of those languages is Yugipedia's when the
     page placed a printing (yugipedia_release), else YGOJSON's when YGOJSON has the locale, else none. The pages of
     a set released in English in the last RECENT_DAYS days (or not yet out) are fetched again on every run, as their
     lists still change; the others come from the cache. Offline (pipeline.py --offline), every page comes from the
     cache, and one not cached fails the stage.

The printings no rule places go to review/languages.json, under ygojson and yugipedia, with their reason.

A third step gives cards what YGOJSON lacks, from their Yugipedia pages (the CardTable2 fields <lang>_text,
<lang>_pendulum_effect and <lang>_name; `sc` is zh-CN and `tc` zh-TW; English, translated_text and the romanisations
are never read):
  3. Card text (`text.<lang>`, marked source yugipedia) in each language the card has no YGOJSON text in, and names
     (`names.<lang>`) in each language YGOJSON gives the card no name in. The card is read when YGOJSON has no such
     card, or lacks text in one of fr, de, it, es and pt (cards_to_read). Its page is found by
     identifiers.yugipediaIds[0], else by its English name. Everything is measured against YGOJSON's coverage and
     written afresh from the cached pages on every run (what an earlier run took from Yugipedia is dropped first), so
     a card filled on one run is read on the next, and a text or name a page no longer gives goes. The pages of cards
     first released in the last RECENT_DAYS days (tcgDate) are fetched again on every run.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import json
import os
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from pathlib import Path

import fetch
import import_ygojson as imp
import rarities
import sources
import ygjson
import ygojson_aggregate
import yugipedia

REVIEW = ygjson.ROOT / "review" / "languages.json"
YUGIPEDIA = "yugipedia"
# Our language -> the region Yugipedia's set card lists are named by: TCG-SP is the Spanish list.
REGIONS = {"fr": "FR", "de": "DE", "it": "IT", "es": "SP", "pt": "PT"}
# Our language -> its region in the set infobox's release dates (sp_release_date, fr/de/it/sp_release_date).
_DATE_REGIONS = {lang: region.lower() for lang, region in REGIONS.items()}
_EUROPEAN = ("fr", "de", "it", "es")  # the languages eu_release_date stands for
RECENT_DAYS = 90
_SET_LIST = re.compile(r"\{\{\s*Set list\b", re.IGNORECASE)
_NAMED = re.compile(r"^\s*\$?\w+\s*=")  # a template parameter (region=FR, $columns=...), not a row
_CARD_TABLE = re.compile(r"\{\{\s*CardTable2\b", re.IGNORECASE)
_LINE_BREAK = re.compile(r"<br\s*/?>|\r?\n", re.IGNORECASE)
# Yugipedia's language code -> ours, for the fields <code>_name, <code>_text and <code>_pendulum_effect.
CARD_CODES = {"fr": "fr", "de": "de", "it": "it", "pt": "pt", "es": "es", "ja": "ja", "ko": "ko", "sc": "zh-CN",
              "tc": "zh-TW"}
READ_TEXT = ("fr", "de", "it", "es", "pt")  # a card lacking text in one of these has its page read
_DISAMBIGUATION = re.compile(r"\s*\(card\)$", re.IGNORECASE)  # Mind Scan (card): the page title, not the name


def cache_problem(cached: str | None, manifest: Mapping) -> str | None:
    """Why the YGOJSON cache cannot be read (`cached` is the commit it holds, `manifest` sources.json), else None."""
    pinned = (manifest.get("ygojson") or {}).get("commit")
    if cached is None or cached != pinned:
        return (f".cache/ygojson holds YGOJSON {cached or 'nothing'}, but sources.json pins {pinned}: "
                f"run import_ygojson first")
    return None


def matched(sets: list[dict], cards: list[dict],
            ygo_sets: list[dict]) -> tuple[dict[str, tuple[dict, str]], dict[str, dict]]:
    """(found, card_found) in the shapes import_ygojson.match_sets and match_cards give, from the YGOJSON ids
    import_ygojson wrote on our YGOPRODeck sets and our cards. A set whose id the cache lacks is left out."""
    by_id = {g["id"]: g for g in ygo_sets}
    found = {s["id"]: (by_id[gid], "ygojsonId") for s in sets
             if s["source"] == "ygoprodeck" and (gid := (s.get("identifiers") or {}).get("ygojsonId")) in by_id}
    card_found = {c["id"]: {"id": gid} for c in cards if (gid := (c.get("identifiers") or {}).get("ygojsonId"))}
    return found, card_found


def run(sets: list[dict], cards: list[dict], ygo_sets: list[dict]) -> tuple[dict[str, dict], list[dict], list[dict]]:
    """Give `cards` their languages from YGOJSON, in place: (language entries, new prints, review rows), as
    import_ygojson.match_languages gives them."""
    ocg_sets = {s["id"] for s in sets if ygjson.is_ocg_set(s)}
    found, card_found = matched(sets, cards, ygo_sets)
    placed = imp.place_english(found, card_found, cards)
    entries, new, rows = imp.match_languages(found, placed, card_found, cards, imp.no_english_sets(ygo_sets),
                                             exclude_sets=ocg_sets)
    imp.apply_languages(cards, entries, new)
    return entries, new, rows


# --- Yugipedia's set card lists ----------------------------------------------------------------------------------

_DESC_RE = re.compile(r"description::\(([^)]+)\)", re.IGNORECASE)
# Yugipedia `// description::(...)` labels that name a distinct TCG artwork/treatment variant.
_DESCRIPTION_VARIANTS: dict[str, str] = {
    "extended art": "extended-art",
    "stamp artwork": "stamp",
    "alternate artwork": "alternate-art",
    "alternate art": "alternate-art",
    "new artwork": "new-art",
}


def set_list_rows(text: str) -> list[tuple[str, str, list[str], str | None]]:
    """(number, English name, rarities, variant) of each row of the page's {{Set list}} templates, in page order. A row
    is `number; name; rarities; ...`, its rarities split on commas; a row without rarities takes the template's
    `rarities=` default. A `//` comment line and blank lines are skipped, a `// description::(...)` naming a known art
    or treatment variant (`extended art`, `stamp artwork`, `alternate artwork`) becomes its canonical variant slug, and
    a name loses the ` (card)` Yugipedia gives a card whose name another page has."""
    rows: list[tuple[str, str, list[str], str | None]] = []
    for fields in yugipedia.templates(text, _SET_LIST):
        named = {k.strip().lower(): v.strip() for f in fields if _NAMED.match(f) for k, _, v in [f.partition("=")]}
        default = named.get("rarities", "")
        for field in (f for f in fields if not _NAMED.match(f)):
            for line in field.splitlines():
                head, _, comment = line.partition("//")
                parts = [part.strip() for part in head.split(";")]
                if not parts[0] and len(parts) == 1:
                    continue
                listed = parts[2] if len(parts) > 2 and parts[2] else default
                m_desc = _DESC_RE.search(comment)
                variant = _DESCRIPTION_VARIANTS.get(ygjson.fold_name(m_desc.group(1))) if m_desc else None
                rows.append((parts[0], _DISAMBIGUATION.sub("", parts[1]) if len(parts) > 1 else "",
                             [r.strip() for r in listed.split(",") if r.strip()], variant))
    return rows


def names_to_cards(cards: Iterable[dict]) -> dict[str, list[str]]:
    """{English name or alias, compared by ygjson.normalise: the card ids it names}, for place_rows. An alias never
    shadows a card's name: one that normalises to a name is left out."""
    names: dict[str, set[str]] = collections.defaultdict(set)
    aliases: dict[str, set[str]] = collections.defaultdict(set)
    for c in cards:
        names[ygjson.normalise(c["name"])].add(c["id"])
        for alias in c.get("aliases", []):
            aliases[ygjson.normalise(alias)].add(c["id"])
    return {**{k: sorted(v) for k, v in aliases.items()}, **{k: sorted(v) for k, v in names.items()}}


def unregioned(number: str) -> str:
    """A number without its region letters, which a printing's languages share: BPRO-FR001 and BPRO-EN001 are
    BPRO-001, LAVD-ENS05 is LAVD-S05 (the slot letter stays), LOB-001 has no region and stays."""
    region = ygjson.region_of(number)
    if region is None:
        return number
    code, rest = number.split("-", 1)
    if rest.startswith(region):
        return f"{code}-{rest[len(region):]}"
    if rest.startswith(f"SE{region}"):
        return f"{code}-SE{rest[2 + len(region):]}"
    return number


def place_rows(set_id: str, lang: str,
               rows: Sequence[tuple[str, str, list[str]] | tuple[str, str, list[str], str | None]],
               cards: Mapping[str, list[str]], prints: Iterable[dict],
               held: Mapping[tuple[str, str], set[str]] | None = None,
               alone: Mapping[tuple[str, str], set[str]] | None = None,
               editions: Sequence[str] | None = None) -> tuple[dict[str, dict], list[dict]]:
    """({print id: language entry}, review rows) for one set card list of the set `set_id` in `lang`. `cards` is
    names_to_cards', `prints` the set's prints and `held` import_ygojson.held_numbers' over all of ours; `alone`, the
    numbers an entry on a print with no English printing is refused by instead (`held` when None).

    A row's card is the one card its name names, or of several, the one card of them with a print of the set at the
    row's number. Each of its rarities (rarities.canonical) is one printing, which goes on our print of the set with
    that card, that rarity and the same number but for the region (unregioned: BPRO-FR001 on BPRO-EN001),
    import_ygojson.pick_print choosing among several (LOB-EN001, LOB-E001). When the row carries a variant slug from
    `// description::(...)` (e.g. `extended-art`, `stamp`, `alternate-art`), the matching variant print is chosen
    first, falling back to the base print when no variant print exists at that rarity. The entry is {number, source}
    plus `editions` when `editions` is given (from the set page's Yugipedia card galleries); otherwise the print's/set's
    editions apply. The rest goes to review, one row per printing, with an explicit reason: `card-unmatched`,
    `card-ambiguous` (several cards have the name), `rarity-unknown`, `no-print` (no number, or no such print),
    `print-ambiguous` (pick_print chose none), `already-present` (the print already has `lang`), `duplicate-row` (the
    list gives the print twice), and the one import_ygojson.refusal gives (`number-taken`). A number keeps the region
    the list gives, English or not."""
    by_number: dict[tuple[str, str], list[dict]] = collections.defaultdict(list)
    for p in prints:
        if p["set"] == set_id and p.get("number"):
            by_number[(p["id"].split(":", 2)[1], unregioned(p["number"]))].append(p)
    entries: dict[str, dict] = {}
    review: list[dict] = []
    for row in rows:
        number, name, listed = row[0], row[1], row[2]
        row_variant = row[3] if len(row) > 3 else None
        ids = cards.get(ygjson.normalise(name), [])
        if len(ids) > 1:  # Ectoplasmic Fortification and the Speed Duel skill Ectoplasmic Fortification!
            ids = [i for i in ids if (i, unregioned(number)) in by_number] or ids
        card = ids[0] if len(ids) == 1 else None
        for raw in listed:
            rarity = rarities.canonical(raw)
            at_num = by_number.get((card or "", unregioned(number)), [])
            if row_variant:
                found = [p for p in at_num if p["rarity"] == rarity and p.get("variant") == row_variant]
                if not found:
                    found = [p for p in at_num if p["rarity"] == rarity and not p.get("variant")]
            else:
                found = [p for p in at_num if p["rarity"] == rarity and not p.get("variant")]
            target = imp.pick_print(found, number) if found else None
            if not ids:
                reason: str | None = "card-unmatched"
            elif card is None:
                reason = "card-ambiguous"
            elif rarity == rarities.UNKNOWN:
                reason = "rarity-unknown"
            elif not number or not found:
                reason = "no-print"
            elif target is None:
                reason = "print-ambiguous"
            elif lang in target.get("languages", {}):
                reason = "already-present"
            elif target["id"] in entries:
                reason = "duplicate-row"
            else:
                claims = held if ygjson.has_english(target) or alone is None else alone
                reason = imp.refusal(claims or {}, card, set_id, number)
            if reason:
                review.append({"set": set_id, "card": card, "name": name, "language": lang, "number": number,
                               "rarity": raw, "reason": reason})
            elif target is not None:
                entry: dict = {"number": number, "source": YUGIPEDIA}
                if editions:
                    entry["editions"] = list(editions)
                entries[target["id"]] = entry
    return entries, review


def listed_languages(g: dict | None) -> set[str]:
    """Our languages YGOJSON's set `g` lists a printing in. A locale that lists none (Burst Protocol's, made before
    its cards were known) counts as not given."""
    if g is None:
        return set()
    listed = {code for content in g.get("contents", []) if content.get("cards") for code in content.get("locales", [])}
    return {lang for code, lang in imp.WESTERN_LOCALES.items() if code in listed and (g.get("locales") or {}).get(code)}


def set_pages(sets: list[dict], cache: Path = yugipedia.DEFAULT_CACHE) -> dict[str, dict]:
    """{set id: its Yugipedia page} for the TCG sets with identifiers.yugipediaId whose page exists, which
    import_yugipedia cached."""
    ids = {s["id"]: s["identifiers"]["yugipediaId"] for s in sets
           if not ygjson.is_ocg_set(s) and "yugipediaId" in (s.get("identifiers") or {})}
    pages = yugipedia.pages_by_id(ids.values(), cache)
    return {sid: page for sid, pid in ids.items() if (page := pages[pid])}


def list_titles(sets: list[dict], ygo_sets: list[dict], pages: Mapping[str, dict]) -> dict[tuple[str, str], str]:
    """{(set id, language): the title of its set card list} for each set with a page (`pages`, from set_pages) and
    each language YGOJSON lists no printing of it in (listed_languages)."""
    by_id = {g["id"]: g for g in ygo_sets}
    out = {}
    for s in sorted(sets, key=lambda s: s["id"]):
        if s["id"] not in pages:
            continue
        listed = listed_languages(by_id.get((s.get("identifiers") or {}).get("ygojsonId")))
        for lang, region in REGIONS.items():
            if lang not in listed:
                out[(s["id"], lang)] = f"Set Card Lists:{pages[s['id']]['title']} (TCG-{region})"
    return out


def recent_date(date: str | None, today: datetime.date) -> bool:
    """Whether the ISO `date` is less than RECENT_DAYS days before `today`, or later."""
    return date is not None and (today - datetime.date.fromisoformat(date)).days < RECENT_DAYS


def is_recent(s: dict, today: datetime.date) -> bool:
    """Whether the set came out in English less than RECENT_DAYS days before `today`, or comes out later."""
    return recent_date(s["releases"][0].get("releaseDate"), today)


def set_card_lists(sets: list[dict], titles: Mapping[tuple[str, str], str], today: datetime.date,
                   cache: Path = yugipedia.DEFAULT_CACHE, offline: bool = False) -> dict[tuple[str, str], dict | None]:
    """{(set id, language): the page of each title in `titles`, or None when it does not exist}: from the cache, but
    a recent set's (is_recent) is fetched again, unless `offline`."""
    recent = {s["id"] for s in sets if is_recent(s, today)}
    refresh = set() if offline else {t for (sid, _), t in titles.items() if sid in recent}
    pages = yugipedia.pages_by_title(titles.values(), cache, refresh)
    return {key: pages[t] for key, t in titles.items()}


def release_date(ib: Mapping[str, str], lang: str) -> str | None:
    """The infobox's release date in `lang`: its own key (fr_release_date, sp_release_date for es) first, then a key it
    shares with others (fr/de/it/sp_release_date)."""
    region = _DATE_REGIONS[lang]
    keys = [k for k in ib if k.endswith("_release_date") and region in k.removesuffix("_release_date").split("/")]
    for key in sorted(keys, key=lambda k: ("/" in k, k)):
        if date := yugipedia.parse_date(ib[key]):
            return date
    return None


def yugipedia_release(lang: str, ib: Mapping[str, str], theirs: Mapping | None, en_name: str,
                      numbers: Collection[str]) -> dict:
    """The release in `lang` of a set Yugipedia's list gave printings in (`numbers`), `ib` its page's infobox and
    `theirs` YGOJSON's release in that language, if it has the locale (import_ygojson.western_releases):
      - name: the infobox's <lang>_name, else YGOJSON's (whose own name, else the English one);
      - releaseDate: the infobox's in that language (release_date), else YGOJSON's, else eu_release_date for fr, de,
        it and es;
      - prefix: the region part of the numbers (BPRO-FR001 -> BPRO-FR), the most common when they differ;
      - keyArt: YGOJSON's, when it has one."""
    theirs = theirs or {}
    name = ygjson.clean_name(ib.get(f"{lang}_name", "")) or theirs.get("name") or en_name
    date = release_date(ib, lang) or theirs.get("releaseDate")
    if not date and lang in _EUROPEAN:
        date = yugipedia.parse_date(ib.get("eu_release_date"))
    prefixes = collections.Counter(f"{n.split('-', 1)[0]}-{r}" for n in numbers if (r := ygjson.region_of(n)))
    release: dict = {"language": lang, "name": name}
    if date:
        release["releaseDate"] = date
    if prefixes:
        release["prefix"] = min(prefixes, key=lambda k: (-prefixes[k], k))
    if theirs.get("keyArt"):
        release["keyArt"] = theirs["keyArt"]
    return release


def write_releases(sets: list[dict], ygo_sets: list[dict], pages: Mapping[str, dict],
                   placed: Mapping[tuple[str, str], list[str]]) -> None:
    """Rewrite each set's release in each language of `placed` ({(set id, language): the numbers Yugipedia's list
    placed, empty when it placed none}), in place: Yugipedia's (yugipedia_release) when the list placed a printing,
    else YGOJSON's when YGOJSON has the locale, even one that lists no printing, else none. Worked out afresh from the
    caches on every run, so a whole run and a run --from import_tcgcsv give the same releases."""
    by_id = {g["id"]: g for g in ygo_sets}
    languages: dict[str, list[str]] = collections.defaultdict(list)
    for sid, lang in placed:
        languages[sid].append(lang)
    order = list(imp.WESTERN_LOCALES.values())
    for s in sets:
        if s["id"] not in languages:
            continue
        g = by_id.get((s.get("identifiers") or {}).get("ygojsonId"))
        en_name = s["releases"][0]["name"]
        theirs = {r["language"]: r for r in imp.western_releases(g, en_name, imp.yugipedia_name(g))} if g else {}
        page = pages.get(s["id"])
        ib = (yugipedia.infobox(yugipedia.wikitext(page)) if page else None) or {}
        releases = {r["language"]: r for r in s["releases"][1:]}
        for lang in languages[s["id"]]:
            if placed[(s["id"], lang)]:
                releases[lang] = yugipedia_release(lang, ib, theirs.get(lang), en_name, placed[(s["id"], lang)])
            elif lang in theirs:
                releases[lang] = theirs[lang]
            else:
                releases.pop(lang, None)
        s["releases"][1:] = [releases[lang] for lang in order if lang in releases]


def yugipedia_languages(sets: list[dict], cards: list[dict], ygo_sets: list[dict], pages: Mapping[str, dict],
                        lists: Mapping[tuple[str, str], dict | None]) -> tuple[dict[str, dict], list[dict]]:
    """Give `cards` their languages from Yugipedia's set card lists (`lists`, from set_card_lists; None for a page that
    does not exist), and `sets` their releases in those languages (write_releases), in place, afresh: the entries and
    prints an earlier run took from Yugipedia go first. `pages` are the sets' own pages (set_pages). Returns
    ({print id: {language: entry}}, review rows).

    So that one physical card gets one printing id, an entry goes to review as number-taken (import_ygojson.refusal)
    when the same card in another set holds its number:
      - an entry on an English print is refused by a print's own number, and by every number a print with no English
        printing holds in any language: the YGOJSON step settled those prints, and this step never changes one (it
        never renumbers a print or takes a language from it). Another entry on an English print, YGOJSON's or this
        step's, is no obstacle: English prints of different sets share a number (the Lost Art promotions), and so do
        their printings in each language;
      - an entry on a print with no English printing is refused by those numbers, by every entry on an English print
        (YGOJSON's, and this step's from every list, which are settled first, so they win whatever the sets' order),
        and by such entries this step wrote before it, in (set, language) order."""
    ocg_sets = {s["id"] for s in sets if ygjson.is_ocg_set(s)}
    for c in cards:
        c["prints"] = [p for p in c["prints"] if p["set"] in ocg_sets or p.get("source") != YUGIPEDIA]
        for p in c["prints"]:
            if p["set"] in ocg_sets:
                continue
            kept = {lang: e for lang, e in (p.get("languages") or {}).items() if e["source"] != YUGIPEDIA}
            if kept:
                p["languages"] = kept
            else:
                p.pop("languages", None)
    names = names_to_cards(cards)
    in_set: dict[str, list[dict]] = collections.defaultdict(list)
    for c in cards:
        for p in c["prints"]:
            if p["set"] not in ocg_sets:
                in_set[p["set"]].append(p)
    ours = [(c["id"], p) for c in cards for p in c["prints"] if p["set"] not in ocg_sets]
    english = {p["id"] for _, p in ours if ygjson.has_english(p)}
    held = imp.held_numbers(ours, languages=lambda p: not ygjson.has_english(p))
    claimed = imp.held_numbers(ours, languages=lambda p: True)
    listed = {key: set_list_rows(yugipedia.wikitext(page)) for key, page in sorted(lists.items()) if page is not None}
    for (sid, lang), set_rows in listed.items():  # the entries on English prints, which no other entry refuses
        for pid, entry in place_rows(sid, lang, set_rows, names, in_set[sid], held)[0].items():
            if pid in english:
                imp.hold(claimed, pid.split(":", 2)[1], sid, entry["number"])
    entries: dict[str, dict] = collections.defaultdict(dict)
    placed: dict[tuple[str, str], list[str]] = {}
    rows: list[dict] = []
    for (sid, lang), page in sorted(lists.items()):
        set_page = pages.get(sid)
        editions = yugipedia.language_editions(yugipedia.wikitext(set_page), lang) if set_page else []
        found, review = ({}, []) if page is None else place_rows(
            sid, lang, listed[(sid, lang)], names, in_set[sid], held, claimed, editions=editions)
        for pid, entry in found.items():
            entries[pid][lang] = entry
            if pid not in english:
                imp.hold(claimed, pid.split(":", 2)[1], sid, entry["number"])
        placed[(sid, lang)] = [entry["number"] for entry in found.values()]
        rows += review
    for c in cards:
        for p in c["prints"]:
            if p["id"] in entries:
                p["languages"] = dict(sorted({**p.get("languages", {}), **entries[p["id"]]}.items()))
    write_releases(sets, ygo_sets, pages, placed)
    rows.sort(key=lambda r: (r["set"], r["language"], r["number"], r["rarity"], r["name"]))
    return dict(entries), rows


# --- Yugipedia's card pages --------------------------------------------------------------------------------------

def card_fields(text: str) -> dict[str, str]:
    """The first {{CardTable2}} of a card page as {key: value}, keys lower-cased and values as written; empty when the
    page has none."""
    tables = yugipedia.templates(text, _CARD_TABLE)
    fields: dict[str, str] = {}
    for field in tables[0] if tables else []:
        key, eq, value = field.partition("=")
        if eq and key.strip():
            fields[key.strip().lower()] = value.strip()
    return fields


def _text(value: str) -> str:
    """A card text without its markup, preserving both <br /> and plain line breaks as newlines."""
    stripped = yugipedia.strip_comments_and_refs(value)
    return "\n".join(
        cleaned for part in _LINE_BREAK.split(stripped)
        if (cleaned := ygjson.clean_card_text(yugipedia.clean(part)))
    )


def card_texts(text: str, frame: str = "") -> dict[str, dict]:
    """{language: {effect?, flavorText?, pendulumEffect?}} from the card page's `<code>_text` and
    `<code>_pendulum_effect`, an empty one left out. English (`text`) and translated_text, an unofficial translation,
    are not read. Normal / Normal Pendulum lore goes into `flavorText`."""
    fields = card_fields(text)
    main_field = ygjson.text_field_for(frame)
    out: dict[str, dict] = {}
    for code, lang in CARD_CODES.items():
        found = {key: cleaned for key, suffix in ((main_field, "text"), ("pendulumEffect", "pendulum_effect"))
                 if (cleaned := _text(fields.get(f"{code}_{suffix}", "")))}
        if found:
            out[lang] = found
    return out


def card_names(text: str) -> dict[str, str]:
    """{language: name} from the card page's `<code>_name`, an empty one left out. `ko_rr_name`, `romaji_name` and
    `sc_pinyin_name` are romanisations, not names."""
    fields = card_fields(text)
    return {lang: name for code, lang in CARD_CODES.items()
            if (name := ygjson.clean_name(yugipedia.clean(fields.get(f"{code}_name", ""))))}


def cards_to_read(cards: list[dict], ygo_cards: list[dict]) -> list[dict]:
    """The cards whose Yugipedia page is read: those missing text in one of READ_TEXT from both Konami DB and
    YGOJSON, or (for non-skill cards) missing a Japanese name from both Konami DB and YGOJSON. Measured against
    Konami and YGOJSON, not Yugipedia's own fields, so a card filled by Yugipedia on one run is still read on the
    next."""
    by_id = {g["id"]: g for g in ygo_cards}
    out = []
    for c in cards:
        konami_langs = {lang for lang, t in (c.get("text") or {}).items() if t.get("source") == "konami"}
        g = by_id.get((c.get("identifiers") or {}).get("ygojsonId"))
        ygo_langs = set(imp.ygojson_text(g, c.get("frame", ""))) if g is not None else set()
        ygo_names = set(imp.ygojson_names(g)) if g is not None else set()
        has_ja = "ja" in konami_langs or "ja" in ygo_names
        if not set(READ_TEXT) <= (konami_langs | ygo_langs) or (c.get("kind") != "skill" and not has_ja):
            out.append(c)
    return out


def _card_page_key(c: dict) -> tuple[int | None, str]:
    """(yugipediaIds[0] or None, card name): single decision shared by page_path and card_pages."""
    ids = (c.get("identifiers") or {}).get("yugipediaIds")
    return (ids[0], c["name"]) if ids else (None, c["name"])


def page_path(c: dict, cache: Path) -> Path:
    """The cache file of the card's Yugipedia page: by its first yugipediaId, else by its English name."""
    pid, title = _card_page_key(c)
    return cache / f"page_{pid}.json" if pid is not None else yugipedia.title_path(title, cache)


def disambiguation_title(c: dict) -> str | None:
    """The Yugipedia disambiguation title to retry when `<name>` is not a CardTable2 page."""
    name = c["name"]
    if name.endswith((" (card)", " (Skill Card)")):
        return None
    return f"{name} (Skill Card)" if c.get("kind") == "skill" else f"{name} (card)"


def _parse_int(raw: str | None) -> int | None:
    digits = re.sub(r"[^0-9]", "", yugipedia.clean(raw or ""))
    return int(digits) if digits else None


def card_page_matches(c: dict, fields: Mapping[str, str]) -> bool:
    """True when a disambiguated CardTable2 page positively matches `c` by passcode or konamiId (with no conflict),
    or for Skill Cards (which have neither) by declaring a Skill card."""
    if not fields:
        return False
    card_pc = c.get("passcode")
    card_kid = (c.get("identifiers") or {}).get("konamiId")
    page_pc = _parse_int(fields.get("password"))
    page_kid = _parse_int(fields.get("database_id"))
    matched_any = False
    if isinstance(card_pc, int) and page_pc is not None:
        if card_pc != page_pc:
            return False
        matched_any = True
    if isinstance(card_kid, int) and page_kid is not None:
        if card_kid != page_kid:
            return False
        matched_any = True
    if not matched_any and c.get("kind") == "skill":
        return "skill" in fields.get("types", "").lower() or bool(fields.get("skill_activation"))
    return matched_any


def card_pages(cards: list[dict], today: datetime.date, cache: Path = yugipedia.DEFAULT_CACHE,
               offline: bool = False) -> dict[str, dict | None]:
    """{card id: its Yugipedia page, or None when it does not exist} for `cards`: by identifiers.yugipediaIds[0], else
    by the English name, 50 per request. When a title lookup lands on a non-card page (missing CardTable2), retries
    `<name> (card)` (or `<name> (Skill Card)` for skills) and adopts it only when its passcode or Konami ID matches."""
    page_ids: dict[str, int] = {}
    titled: dict[str, str] = {}
    for c in cards:
        pid, title = _card_page_key(c)
        if pid is not None:
            page_ids[c["id"]] = pid
        else:
            titled[c["id"]] = title
    recent = {c["id"] for c in cards if recent_date(c.get("tcgDate"), today)} if not offline else set()
    cached = {i for i in page_ids.values() if (cache / f"page_{i}.json").exists()}
    by_id = yugipedia.pages_by_id(page_ids.values(), cache)
    again = [page_ids[cid] for cid in recent if cid in page_ids and page_ids[cid] in cached]
    by_id.update(yugipedia.pages_by_id(again, cache, refresh=True))
    by_title = yugipedia.pages_by_title(titled.values(), cache, {titled[cid] for cid in recent if cid in titled})
    found = {**{cid: by_id[pid] for cid, pid in page_ids.items()}, **{cid: by_title[t] for cid, t in titled.items()}}

    # Retry `<name> (card)` only when a title lookup landed on an existing non-card page (lacking CardTable2).
    by_cid = {c["id"]: c for c in cards}
    fallbacks: dict[str, str] = {}
    for cid in titled:
        page = found.get(cid)
        if page is None or card_fields(yugipedia.wikitext(page)):
            continue
        alt = disambiguation_title(by_cid[cid])
        if alt and (not offline or yugipedia.title_path(alt, cache).exists()):
            fallbacks[cid] = alt
    if fallbacks:
        alt_pages = yugipedia.pages_by_title(
            fallbacks.values(), cache, {fallbacks[cid] for cid in recent if cid in fallbacks}
        )
        for cid, alt in fallbacks.items():
            alt_page = alt_pages.get(alt)
            if alt_page is not None and card_page_matches(by_cid[cid], card_fields(yugipedia.wikitext(alt_page))):
                found[cid] = alt_page
    return found


def yugipedia_cards(cards: list[dict], ygo_cards: list[dict], pages: Mapping[str, dict | None]) -> dict[str, dict]:
    """Give `cards` the text and names Konami and YGOJSON lack, from `pages` ({card id: page or None}, from
    card_pages), in place and afresh. The text an earlier run took from Yugipedia is dropped from every card. Then
    each card in `pages` gains, in each language it has no text in, the page's text marked source yugipedia; and its
    names in the languages neither Konami nor YGOJSON gave it are the page's, a name the page does not give being
    removed. Returns {"texts": {language: count}, "names": {language: count}} of what Yugipedia gave."""
    by_id = {g["id"]: g for g in ygo_cards}
    given: dict[str, collections.Counter] = {"texts": collections.Counter(), "names": collections.Counter()}
    for c in cards:
        kept = {lang: t for lang, t in (c.get("text") or {}).items() if t.get("source") != YUGIPEDIA}
        if kept:
            c["text"] = kept
        else:
            c.pop("text", None)
        g = by_id.get((c.get("identifiers") or {}).get("ygojsonId"))
        konami_langs = {lang for lang, t in kept.items() if t.get("source") == "konami"}
        theirs = imp.ygojson_names(g) if g else {}
        if c["id"] not in pages:
            for lang in CARD_CODES.values():
                if lang not in konami_langs and lang not in theirs:
                    c["names"].pop(lang, None)
            continue
        page = pages[c["id"]]
        wikitext = yugipedia.wikitext(page) if page else ""
        for lang, t in card_texts(wikitext, c.get("frame", "")).items():
            if lang not in kept:
                c.setdefault("text", {})[lang] = {**t, "source": YUGIPEDIA}
                given["texts"][lang] += 1
        names = card_names(wikitext)
        for lang in CARD_CODES.values():
            if lang in konami_langs or lang in theirs:
                continue
            if lang in names:
                c["names"][lang] = names[lang]
                given["names"][lang] += 1
            else:
                c["names"].pop(lang, None)
    return {kind: dict(sorted(counts.items())) for kind, counts in given.items()}


def main() -> None:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    problem = cache_problem(ygojson_aggregate.cached_commit(imp.CACHE), sources.load())
    if problem:
        raise SystemExit(problem)
    sets = ygjson.load_sets()
    files = ygjson.load_cards()
    cards = [c for body in files.values() for c in body["cards"]]
    ygo_sets = json.loads((imp.CACHE / "sets.json").read_text(encoding="utf-8"))
    ygo_cards = json.loads((imp.CACHE / "cards.json").read_text(encoding="utf-8"))
    _, new, rows = run(sets, cards, ygo_sets)

    pages = set_pages(sets)
    titles = list_titles(sets, ygo_sets, pages)
    lists_uncached = sum(not yugipedia.title_path(t, yugipedia.DEFAULT_CACHE).exists() for t in titles.values())
    lists = set_card_lists(sets, titles, datetime.datetime.now(datetime.UTC).date(),
                           offline=bool(os.environ.get(fetch.OFFLINE)))
    entries, wiki_rows = yugipedia_languages(sets, cards, ygo_sets, pages, lists)

    to_read = cards_to_read(cards, ygo_cards)
    today = datetime.datetime.now(datetime.UTC).date()
    pages_uncached = sum(not page_path(c, yugipedia.DEFAULT_CACHE).exists() for c in to_read)
    card_pages_found = card_pages(to_read, today, offline=bool(os.environ.get(fetch.OFFLINE)))
    gave = yugipedia_cards(cards, ygo_cards, card_pages_found)

    ygjson.save_json(ygjson.SETS, sets)
    for bucket, body in files.items():
        ygjson.save_json(ygjson.CARDS / f"{bucket}.json", body)
    imp.save_language_review(REVIEW, rows)
    imp.save_language_review(REVIEW, wiki_rows, source=YUGIPEDIA)
    if (pages_read := sources.yugipedia(yugipedia.DEFAULT_CACHE)) is not None:
        sources.record("yugipedia", pages_read)

    for source, label, review, extra in ((imp.SOURCE, "YGOJSON", rows, f", {len(new)} prints in other languages only"),
                                         (YUGIPEDIA, "Yugipedia's set card lists", wiki_rows, "")):
        by_language = collections.Counter(lang for c in cards for p in c["prints"]
                                          for lang, e in (p.get("languages") or {}).items() if e["source"] == source)
        by_reason = collections.Counter(r["reason"] for r in review)
        print(f"languages: {sum(by_language.values())} entries from {label} "
              f"({', '.join(f'{lang} {by_language[lang]}' for lang in ygjson.LANGUAGES)}){extra}; {len(review)} "
              f"printings to review ({', '.join(f'{r} {n}' for r, n in sorted(by_reason.items()))})")
    given = collections.Counter(lang for lang, _ in {(lang, pid.split(":", 1)[0]) for pid, by_language in
                                                       entries.items() for lang in by_language})
    print(f"set card lists: {len(titles)} asked for in {len({sid for sid, _ in titles})} sets, "
          f"{lists_uncached} of them not cached before this run, {sum(page is not None for page in lists.values())} "
          f"exist; sets given a printing "
          f"({', '.join(f'{lang} {given[lang]}' for lang in ygjson.LANGUAGES)})")
    print(f"card pages: {len(to_read)} cards read, {pages_uncached} of their pages not cached before this run, "
          f"{sum(page is not None for page in card_pages_found.values())} exist; text from Yugipedia "
          f"({', '.join(f'{lang} {n}' for lang, n in gave['texts'].items())}); names "
          f"({', '.join(f'{lang} {n}' for lang, n in gave['names'].items())})")


if __name__ == "__main__":
    main()
