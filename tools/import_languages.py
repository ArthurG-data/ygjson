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
     YGOJSON lists no printing of the set in (no locale, one that lists none, as for Burst Protocol, which YGOJSON knew
     before its cards, or one whose every printing step 1 refused as english-number, as POTD's Spanish): the page
     `Set Card Lists:<the set's page title> (TCG-<FR|DE|IT|SP|PT>)`, fetched 50 titles per request. A missing page
     means no printing in that language. Each row (`number; English name; rarities`) becomes, per rarity, the language
     entry {number, source} of the print place_rows chooses; with no editions of its own, the set's apply. Then the
     set's release in each of those languages is Yugipedia's when the page placed a printing (yugipedia_release), else
     YGOJSON's when YGOJSON has the locale, else none. The pages of a set released in English in the last RECENT_DAYS
     days (or not yet out) are fetched again on every run, as their lists still change; the others come from the cache.
     Offline (pipeline.py --offline), every page comes from the cache, and one not cached fails the stage.

The printings no rule places go to review/languages.json, under ygojson and yugipedia, with their reason.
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
_DATE_REGIONS = {"fr": "fr", "de": "de", "it": "it", "es": "sp", "pt": "pt"}
_EUROPEAN = ("fr", "de", "it", "es")  # the languages eu_release_date stands for
RECENT_DAYS = 90
_SET_LIST = re.compile(r"\{\{\s*Set list\b", re.IGNORECASE)
_NAMED = re.compile(r"^\s*\$?\w+\s*=")  # a template parameter (region=FR, $columns=...), not a row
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
    found, card_found = matched(sets, cards, ygo_sets)
    placed = imp.place_english(found, card_found, cards)
    entries, new, rows = imp.match_languages(found, placed, card_found, cards, imp.no_english_sets(ygo_sets))
    imp.apply_languages(cards, entries, new)
    return entries, new, rows


# --- Yugipedia's set card lists ----------------------------------------------------------------------------------

def set_list_rows(text: str) -> list[tuple[str, str, list[str]]]:
    """(number, English name, rarities) of each row of the page's {{Set list}} templates, in page order. A row is
    `number; name; rarities; ...`, its rarities split on commas; a row without rarities takes the template's
    `rarities=` default. A `//` comment line, the `// options` after a row and blank lines are skipped, and a name
    loses the ` (card)` Yugipedia gives a card whose name another page has."""
    rows = []
    for fields in yugipedia.templates(text, _SET_LIST):
        named = {k.strip().lower(): v.strip() for f in fields if _NAMED.match(f) for k, _, v in [f.partition("=")]}
        default = named.get("rarities", "")
        for field in (f for f in fields if not _NAMED.match(f)):
            for line in field.splitlines():
                parts = [part.strip() for part in line.split("//", 1)[0].split(";")]
                if not parts[0] and len(parts) == 1:
                    continue
                listed = parts[2] if len(parts) > 2 and parts[2] else default
                rows.append((parts[0], _DISAMBIGUATION.sub("", parts[1]) if len(parts) > 1 else "",
                             [r.strip() for r in listed.split(",") if r.strip()]))
    return rows


def card_names(cards: Iterable[dict]) -> dict[str, list[str]]:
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
    return f"{code}-{rest[len(region):]}"


def place_rows(set_id: str, lang: str, rows: Sequence[tuple[str, str, list[str]]], cards: Mapping[str, list[str]],
               prints: Iterable[dict],
               held: Mapping[tuple[str, str], set[str]] | None = None) -> tuple[dict[str, dict], list[dict]]:
    """({print id: language entry}, review rows) for one set card list of the set `set_id` in `lang`. `cards` is
    card_names', `prints` the set's prints and `held` import_ygojson.held_numbers' over all of ours.

    A row's card is the one card its name names, or of several, the one card of them with a print of the set at the
    row's number. Each of its rarities (rarities.canonical) is one printing, which goes on our print of the set with
    that card, that rarity and the same number but for the region (unregioned: BPRO-FR001 on BPRO-EN001),
    import_ygojson.pick_print choosing among several (LOB-EN001, LOB-E001). The entry is {number, source}; the set's
    editions apply. Our versions of a print (a colour, an art) are passed over: a list names no colour, and gives an
    art version as a row of its own (`// description::(extended art)`), which lands on the plain print when no other
    row of the number gives its rarity, else goes to review as given twice. The rest goes to review, one row per
    printing, with a reason: card-unmatched, ambiguous (several cards have the name, pick_print chose none, the print
    has the language already, or the list gives it twice), no-print (no number, or no such print), rarity-unknown, and
    those import_ygojson.refusal gives (english-number, number-taken)."""
    by_number: dict[tuple[str, str], list[dict]] = collections.defaultdict(list)
    for p in prints:
        if p["set"] == set_id and p.get("number") and not p.get("variant"):
            by_number[(p["id"].split(":", 2)[1], unregioned(p["number"]))].append(p)
    entries: dict[str, dict] = {}
    review: list[dict] = []
    for number, name, listed in rows:
        ids = cards.get(ygjson.normalise(name), [])
        if len(ids) > 1:  # Ectoplasmic Fortification and the Speed Duel skill Ectoplasmic Fortification!
            ids = [i for i in ids if (i, unregioned(number)) in by_number] or ids
        card = ids[0] if len(ids) == 1 else None
        for raw in listed:
            rarity = rarities.canonical(raw)
            found = [p for p in by_number.get((card or "", unregioned(number)), []) if p["rarity"] == rarity]
            target = imp.pick_print(found, number) if found else None
            if not ids:
                reason: str | None = "card-unmatched"
            elif card is None:
                reason = "ambiguous"
            elif rarity == rarities.UNKNOWN:
                reason = "rarity-unknown"
            elif not number or not found:
                reason = "no-print"
            elif target is None or lang in target.get("languages", {}) or target["id"] in entries:
                reason = "ambiguous"
            else:
                reason = imp.refusal(held or {}, card, set_id, number)
            if reason:
                review.append({"set": set_id, "card": card, "name": name, "language": lang, "number": number,
                               "rarity": raw, "reason": reason})
            elif target is not None:
                entries[target["id"]] = {"number": number, "source": YUGIPEDIA}
    return entries, review


def english_numbered(rows: Iterable[dict]) -> dict[tuple[str, str], set[str]]:
    """{(set id, language): the YGOJSON printing ids the YGOJSON step refused as english-number}, from its review
    rows, for list_titles."""
    out: dict[tuple[str, str], set[str]] = collections.defaultdict(set)
    for r in rows:
        if r["reason"] == "english-number" and r.get("set"):
            out[(r["set"], r["language"])].add(r["ygojsonId"])
    return dict(out)


def listed_languages(g: dict | None, refused: Mapping[str, Collection[str]] | None = None) -> set[str]:
    """Our languages YGOJSON's set `g` lists a printing in that the YGOJSON step did not refuse as english-number
    (`refused`: {language: printing ids}). A locale that lists none (Burst Protocol's, made before its cards were
    known), or whose every printing has the English region (POTD's Spanish, numbered POTD-EN), counts as not given; one
    with only some printings refused, or refused for another reason, counts as given."""
    if g is None:
        return set()
    out = set()
    for code, lang in imp.WESTERN_LOCALES.items():
        if not (g.get("locales") or {}).get(code):
            continue
        ids = {e["id"] for content in g.get("contents", []) if code in content.get("locales", [])
               for e in content.get("cards", [])}
        if ids - set((refused or {}).get(lang, ())):
            out.add(lang)
    return out


def set_pages(sets: list[dict], cache: Path = yugipedia.DEFAULT_CACHE) -> dict[str, dict]:
    """{set id: its Yugipedia page} for the sets with identifiers.yugipediaId whose page exists, which import_yugipedia
    cached."""
    ids = {s["id"]: s["identifiers"]["yugipediaId"] for s in sets if "yugipediaId" in (s.get("identifiers") or {})}
    pages = yugipedia.pages_by_id(ids.values(), cache)
    return {sid: page for sid, pid in ids.items() if (page := pages[pid])}


def list_titles(sets: list[dict], ygo_sets: list[dict], pages: Mapping[str, dict],
                refused: Mapping[tuple[str, str], Collection[str]] | None = None) -> dict[tuple[str, str], str]:
    """{(set id, language): the title of its set card list} for each set with a page (`pages`, from set_pages) and
    each language YGOJSON lists no printing of it in (listed_languages; `refused` is english_numbered's)."""
    by_id = {g["id"]: g for g in ygo_sets}
    by_set: dict[str, dict[str, Collection[str]]] = collections.defaultdict(dict)
    for (sid, lang), ids in (refused or {}).items():
        by_set[sid][lang] = ids
    out = {}
    for s in sorted(sets, key=lambda s: s["id"]):
        if s["id"] not in pages:
            continue
        listed = listed_languages(by_id.get((s.get("identifiers") or {}).get("ygojsonId")), by_set.get(s["id"]))
        for lang, region in REGIONS.items():
            if lang not in listed:
                out[(s["id"], lang)] = f"Set Card Lists:{pages[s['id']]['title']} (TCG-{region})"
    return out


def is_recent(s: dict, today: datetime.date) -> bool:
    """Whether the set came out in English less than RECENT_DAYS days before `today`, or comes out later."""
    date = s["releases"][0].get("releaseDate")
    return date is not None and (today - datetime.date.fromisoformat(date)).days < RECENT_DAYS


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
    ({print id: {language: entry}}, review rows)."""
    for c in cards:
        c["prints"] = [p for p in c["prints"] if p.get("source") != YUGIPEDIA]
        for p in c["prints"]:
            kept = {lang: e for lang, e in (p.get("languages") or {}).items() if e["source"] != YUGIPEDIA}
            if kept:
                p["languages"] = kept
            else:
                p.pop("languages", None)
    names = card_names(cards)
    in_set: dict[str, list[dict]] = collections.defaultdict(list)
    for c in cards:
        for p in c["prints"]:
            in_set[p["set"]].append(p)
    held = imp.held_numbers((c["id"], p) for c in cards for p in c["prints"])
    entries: dict[str, dict] = collections.defaultdict(dict)
    placed: dict[tuple[str, str], list[str]] = {}
    rows: list[dict] = []
    for (sid, lang), page in sorted(lists.items()):
        found, review = ({}, []) if page is None else place_rows(
            sid, lang, set_list_rows(yugipedia.wikitext(page)), names, in_set[sid], held)
        for pid, entry in found.items():
            entries[pid][lang] = entry
        placed[(sid, lang)] = [entry["number"] for entry in found.values()]
        rows += review
    for c in cards:
        for p in c["prints"]:
            if p["id"] in entries:
                p["languages"] = dict(sorted({**p.get("languages", {}), **entries[p["id"]]}.items()))
    write_releases(sets, ygo_sets, pages, placed)
    rows.sort(key=lambda r: (r["set"], r["language"], r["number"], r["rarity"], r["name"]))
    return dict(entries), rows


def main() -> None:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    problem = cache_problem(ygojson_aggregate.cached_commit(imp.CACHE), sources.load())
    if problem:
        raise SystemExit(problem)
    sets = ygjson.load_sets()
    files = ygjson.load_cards()
    cards = [c for body in files.values() for c in body["cards"]]
    ygo_sets = json.loads((imp.CACHE / "sets.json").read_text(encoding="utf-8"))
    _, new, rows = run(sets, cards, ygo_sets)

    pages = set_pages(sets)
    titles = list_titles(sets, ygo_sets, pages, english_numbered(rows))
    uncached = sum(not yugipedia.title_path(t, yugipedia.DEFAULT_CACHE).exists() for t in titles.values())
    lists = set_card_lists(sets, titles, datetime.datetime.now(datetime.UTC).date(),
                           offline=bool(os.environ.get(fetch.OFFLINE)))
    entries, wiki_rows = yugipedia_languages(sets, cards, ygo_sets, pages, lists)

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
    print(f"set card lists: {len(titles)} asked for in {len({sid for sid, _ in titles})} sets, {uncached} of them not "
          f"cached before this run, {sum(page is not None for page in lists.values())} exist; sets given a printing "
          f"({', '.join(f'{lang} {given[lang]}' for lang in ygjson.LANGUAGES)})")


if __name__ == "__main__":
    main()
