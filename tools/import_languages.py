"""Give each TCG print its printings in French, German, Italian, Spanish and Portuguese from Yugipedia's set card lists,
fill non-English card text/names (and missing Konami IDs) from Yugipedia's card pages, and write review/languages.json.

    uv run python tools/import_languages.py

The pipeline stage after import_konami. It runs there so that every English print a printing in another language goes on
exists (including TCGplayer-minted colour variants and 25th Anniversary Editions) and so Yugipedia card fetches skip
cards Konami's Card Database already supplies.

Reads sets/sets.json, data/cards/*.json, and Yugipedia's pages in .cache/yugipedia. Two steps, each written afresh on
every run, rewrite data/cards and sets/sets.json in place:

  1. Set card lists (namespace 3006, source yugipedia): for each TCG set with a Yugipedia page
     (identifiers.yugipediaId) and each Western language (fr, de, it, es, pt), the page
     `Set Card Lists:<the set's page title> (TCG-<FR|DE|IT|SP|PT>)`, fetched 50 titles per request (filtered by
     allpages(3006) for older sets so missing pages are not requested). Each row (`number; English name; rarities`)
     becomes, per rarity, the language entry `{number, editions?, source}` of the English print `place_rows` chooses;
     printings in a set that have no matching English print become a non-English-only print (`source: "yugipedia"`).
     Each set's non-English releases (`releases[1:]`) are built from the set page's infobox and placed prefixes. The
     lists of a set released in English in the last RECENT_DAYS days (or not yet out) are fetched again on every run;
     the others come from the cache. Offline (`pipeline.py --offline`), every page comes from the cache.

  2. Card pages (source yugipedia): for cards lacking Konami Card Database text in one of fr, de, it, es, pt, or
     (non-skill cards) lacking Japanese text from Konami, or lacking a Konami ID, reads `{{CardTable2}}` from
     Yugipedia (`<lang>_text`, `<lang>_pendulum_effect`, `<lang>_name`, `database_id`; `sc` is zh-CN and `tc` zh-TW).
     English, `translated_text`, and romanisations are never read. Pages of cards released in the last RECENT_DAYS
     days (`tcgDate`) are fetched again on every run.

Printings no rule places go to review/languages.json under `yugipedia` with their reason.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import os
import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from pathlib import Path

import decisions
import fetch
import rarities
import sources
import ygjson
import yugipedia

REVIEW = ygjson.ROOT / "review" / "languages.json"
YUGIPEDIA = "yugipedia"
LIST_NAMESPACE = 3006
# Release order for Western non-English languages on sets[i]["releases"][1:].
WESTERN_LOCALES = ("fr", "de", "it", "es", "pt")
# Our language -> the region Yugipedia's set card lists are named by: TCG-SP is the Spanish list.
REGIONS = {"fr": "FR", "de": "DE", "it": "IT", "es": "SP", "pt": "PT"}
# Our language -> its region in the set infobox's release dates and localized images (sp_release_date, sp_image).
_DATE_REGIONS = {lang: region.lower() for lang, region in REGIONS.items()}
_EUROPEAN = ("fr", "de", "it", "es")  # the languages eu_release_date stands for
RECENT_DAYS = 90
_SET_LIST = re.compile(r"\{\{\s*Set list\b", re.IGNORECASE)
_NAMED = re.compile(r"^\s*\$?\w+\s*=")  # a template parameter (region=FR, $columns=...), not a row
_CARD_TABLE = re.compile(r"\{\{\s*CardTable2\b", re.IGNORECASE)
_LINE_BREAK = re.compile(r"<br\s*/?>|\r?\n", re.IGNORECASE)
# A number with no region whose prefix is letters only (PMT-015): an old European printing, read as a one-letter region.
_LETTERS_ONLY = re.compile(r"^[A-Za-z]+-?[0-9]+$")
# Yugipedia's language code -> ours, for the fields <code>_name, <code>_text and <code>_pendulum_effect.
CARD_CODES = {"fr": "fr", "de": "de", "it": "it", "pt": "pt", "es": "es", "ja": "ja", "ko": "ko", "sc": "zh-CN",
              "tc": "zh-TW"}
READ_TEXT = ("fr", "de", "it", "es", "pt")  # a card lacking Konami text in one of these has its page read
_DISAMBIGUATION = re.compile(r"\s*\(card\)$", re.IGNORECASE)  # Mind Scan (card): the page title, not the name

_DESC_RE = re.compile(r"description::\(([^)]+)\)", re.IGNORECASE)
# Yugipedia `// description::(...)` labels that name a distinct TCG artwork/treatment variant.
_DESCRIPTION_VARIANTS: dict[str, str] = {
    "extended art": "extended-art",
    "stamp artwork": "stamp",
    "alternate artwork": "alternate-art",
    "alternate art": "alternate-art",
    "new artwork": "new-art",
}


# --- placement helpers -------------------------------------------------------------------------------------------

def pick_print(prints: list[dict], number: str) -> dict | None:
    """The print, of the English `prints` a row reaches, that a printing in another language numbered `number`
    (LOB-FR001, LDD-F001) goes on; None when the rule settles none, for review.

    A single print is the answer. Of several, the number's region picks (ygjson.region_of):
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
    number-taken when the same card in another set holds its number (`held`, from held_numbers). A number a print of
    its own set holds, or another card's, is no obstacle. None when it may be written."""
    if held.get((card, number), set()) - {set_id}:
        return "number-taken"
    return None


def save_language_review(path: Path, rows: list[dict]) -> None:
    decisions.save_review(path, {YUGIPEDIA: rows})


# --- Yugipedia's set card lists ----------------------------------------------------------------------------------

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


def _slot_of(number: str) -> str:
    """The slot suffix of a set number after its prefix and region letters: MDM-F050 -> 050, LOB-E010 -> 010."""
    unreg = unregioned(number)
    return unreg.split("-", 1)[1] if "-" in unreg else ""


def place_rows(set_id: str, lang: str,
               rows: Sequence[tuple[str, str, list[str]] | tuple[str, str, list[str], str | None]],
               cards: Mapping[str, list[str]], prints: Iterable[dict],
               held: Mapping[tuple[str, str], set[str]] | None = None,
               alone: Mapping[tuple[str, str], set[str]] | None = None,
               editions: Sequence[str] | None = None,
               mint_candidates: list[dict] | None = None) -> tuple[dict[str, dict], list[dict]]:
    """({print id: language entry}, review rows) for one set card list of the set `set_id` in `lang`. `cards` is
    names_to_cards', `prints` the set's prints and `held` held_numbers' over all of ours; `alone`, the numbers an
    entry on a print with no English printing is refused by instead (`held` when None).

    When `mint_candidates` is given, a row with a valid card, known rarity, and non-empty number whose card has no
    English print in `set_id` is appended to `mint_candidates` instead of `review`, so `yugipedia_languages` can
    group regional printings across languages into a single non-English-only print (`source: "yugipedia"`)."""
    by_number: dict[tuple[str, str], list[dict]] = collections.defaultdict(list)
    by_slot: dict[tuple[str, str], list[dict]] = collections.defaultdict(list)
    by_card: dict[str, list[dict]] = collections.defaultdict(list)
    for p in prints:
        if p["set"] == set_id and p.get("number"):
            cid = p["id"].split(":", 2)[1]
            by_number[(cid, unregioned(p["number"]))].append(p)
            if slot := _slot_of(p["number"]):
                by_slot[(cid, slot)].append(p)
            by_card[cid].append(p)
    entries: dict[str, dict] = {}
    review: list[dict] = []
    for row in rows:
        number, name, listed = row[0], row[1], row[2]
        row_variant = row[3] if len(row) > 3 else None
        ids = cards.get(ygjson.normalise(name), [])
        if len(ids) > 1:  # Ectoplasmic Fortification and the Speed Duel skill Ectoplasmic Fortification!
            ids = [i for i in ids if (i, unregioned(number)) in by_number] or ids
            if len(ids) > 1 and (slot := _slot_of(number)):
                ids = [i for i in ids if (i, slot) in by_slot] or ids
        card = ids[0] if len(ids) == 1 else None
        for raw in listed:
            rarity = rarities.canonical(raw)
            at_num = by_number.get((card or "", unregioned(number)), [])
            if not at_num and card and (slot := _slot_of(number)):
                # Early European releases translated the set prefix (MDM-F050 for SRL-050, LDD-F010 for LOB-E010).
                at_num = by_slot.get((card, slot), [])
            if not at_num and card:
                # Some early European/Spanish prints also renumbered the card within the same set (SDK-E008 vs SDK-009).
                at_num = by_card.get(card, [])
            if row_variant:
                found = [p for p in at_num if p["rarity"] == rarity and p.get("variant") == row_variant]
                if not found:
                    found = [p for p in at_num if p["rarity"] == rarity and not p.get("variant")]
            else:
                found = [p for p in at_num if p["rarity"] == rarity and not p.get("variant")]
            target = pick_print(found, number) if found else None
            if not ids:
                reason: str | None = "card-unmatched"
            elif card is None:
                reason = "card-ambiguous"
            elif rarity == rarities.UNKNOWN:
                reason = "rarity-unknown"
            elif not number or not found:
                if (mint_candidates is not None and number and card is not None and not by_card.get(card)
                        and row_variant is None):
                    entry_m: dict = {"number": number, "source": YUGIPEDIA}
                    if editions:
                        entry_m["editions"] = list(editions)
                    mint_candidates.append({
                        "set": set_id, "card": card, "name": name, "language": lang,
                        "number": number, "unregioned": unregioned(number),
                        "rarity": rarity, "rawRarity": raw, "entry": entry_m,
                    })
                    continue
                reason = "no-print"
            elif target is None:
                reason = "print-ambiguous"
            elif lang in target.get("languages", {}):
                reason = "already-present"
            elif target["id"] in entries:
                reason = "duplicate-row"
            else:
                claims = held if ygjson.has_english(target) or alone is None else alone
                reason = refusal(claims or {}, card, set_id, number)
            if reason:
                review.append({"set": set_id, "card": card, "name": name, "language": lang, "number": number,
                               "rarity": raw, "reason": reason})
            elif target is not None:
                entry: dict = {"number": number, "source": YUGIPEDIA}
                if editions:
                    entry["editions"] = list(editions)
                entries[target["id"]] = entry
    return entries, review


def set_pages(sets: list[dict], cache: Path = yugipedia.DEFAULT_CACHE) -> dict[str, dict]:
    """{set id: its Yugipedia page} for the TCG sets with identifiers.yugipediaId whose page exists, which
    import_yugipedia cached."""
    ids = {s["id"]: s["identifiers"]["yugipediaId"] for s in sets
           if not ygjson.is_ocg_set(s) and "yugipediaId" in (s.get("identifiers") or {})}
    pages = yugipedia.pages_by_id(ids.values(), cache)
    return {sid: page for sid, pid in ids.items() if (page := pages[pid])}


def list_titles(sets: list[dict], pages: Mapping[str, dict],
                available: Collection[str] | None = None,
                today: datetime.date | None = None) -> dict[tuple[str, str], str]:
    """{(set id, language): the title of its set card list} for each TCG set with a page (`pages`, from set_pages) and
    each Western language. When `available` (allpages(3006)) is given, non-recent sets whose list title is not in
    `available` are skipped so missing pages are not queried."""
    out = {}
    for s in sorted(sets, key=lambda s: s["id"]):
        if s["id"] not in pages:
            continue
        recent = today is not None and is_recent(s, today)
        for lang, region in REGIONS.items():
            title = f"Set Card Lists:{pages[s['id']]['title']} (TCG-{region})"
            if available is None or title in available or recent:
                out[(s["id"], lang)] = title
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


def _release_key_art(ib: Mapping[str, str], lang: str, page_title: str | None) -> dict | None:
    if not page_title:
        return None
    region = _DATE_REGIONS[lang]
    for key in (f"{region}_image", f"{lang}_image"):
        image = ib.get(key, "").split(";")[0].strip()
        if image:
            return {"url": yugipedia.file_url(image), "source": yugipedia.page_url(page_title)}
    return None


def yugipedia_release(lang: str, ib: Mapping[str, str], en_name: str, numbers: Collection[str],
                      page_title: str | None = None) -> dict:
    """The release in `lang` of a set Yugipedia's list gave printings in (`numbers`), `ib` its page's infobox:
      - name: the infobox's <lang>_name, else the English one;
      - releaseDate: the infobox's in that language (release_date), else eu_release_date for fr, de, it and es;
      - prefix: the region part of the numbers (BPRO-FR001 -> BPRO-FR), the most common when they differ;
      - keyArt: the infobox's localized image (<region>_image), when present."""
    name = ygjson.clean_name(ib.get(f"{lang}_name", "")) or en_name
    date = release_date(ib, lang)
    if not date and lang in _EUROPEAN:
        date = yugipedia.parse_date(ib.get("eu_release_date"))
    prefixes = collections.Counter(f"{n.split('-', 1)[0]}-{r}" for n in numbers if (r := ygjson.region_of(n)))
    release: dict = {"language": lang, "name": name}
    if date:
        release["releaseDate"] = date
    if prefixes:
        release["prefix"] = min(prefixes, key=lambda k: (-prefixes[k], k))
    if art := _release_key_art(ib, lang, page_title):
        release["keyArt"] = art
    return release


def write_releases(sets: list[dict], pages: Mapping[str, dict],
                   placed: Mapping[tuple[str, str], list[str]]) -> None:
    """Rewrite every TCG set's non-English releases (`releases[1:]`) afresh from `placed`
    ({(set id, language): numbers placed}) and the set's Yugipedia infobox."""
    for s in sets:
        if ygjson.is_ocg_set(s):
            continue
        en_name = s["releases"][0]["name"]
        page = pages.get(s["id"])
        page_title = page.get("title") if page else None
        ib = (yugipedia.infobox(yugipedia.wikitext(page)) if page else None) or {}
        releases: list[dict] = []
        for lang in WESTERN_LOCALES:
            nums = placed.get((s["id"], lang))
            if nums:
                releases.append(yugipedia_release(lang, ib, en_name, nums, page_title))
        s["releases"][1:] = releases


def _mint_non_english(candidates: list[dict], taken: set[str],
                      claimed: dict[tuple[str, str], set[str]]) -> tuple[list[dict], list[dict]]:
    """Group non-English-only candidate rows by `(set, card, unregioned_number, rarity)` and mint one
    `source: "yugipedia"` print per group, refusing numbers already claimed by another set."""
    grouped: dict[tuple[str, str, str, str], list[dict]] = collections.defaultdict(list)
    for row in candidates:
        grouped[(row["set"], row["card"], row["unregioned"], row["rarity"])].append(row)

    new_prints: list[dict] = []
    review: list[dict] = []
    for (sid, card, _unreg, rarity), items in sorted(grouped.items()):
        fit: list[dict] = []
        for item in items:
            if reason := refusal(claimed, card, sid, item["number"]):
                review.append({"set": sid, "card": card, "name": item["name"], "language": item["language"],
                               "number": item["number"], "rarity": item["rawRarity"], "reason": reason})
            else:
                fit.append(item)
        if not fit:
            continue
        languages: dict[str, dict] = {}
        for item in fit:
            languages.setdefault(item["language"], item["entry"])
        first = next(lang for lang in ygjson.LANGUAGES if lang in languages)
        number = languages[first]["number"]
        pid = ygjson.print_id(sid, card, number, rarity)
        if pid in taken:
            for item in fit:
                review.append({"set": sid, "card": card, "name": item["name"], "language": item["language"],
                               "number": item["number"], "rarity": item["rawRarity"], "reason": "print-ambiguous"})
            continue
        taken.add(pid)
        for entry in languages.values():
            hold(claimed, card, sid, entry["number"])
        region = ygjson.region_of(number)
        new_prints.append({
            "id": pid, "set": sid, "number": number,
            **({"region": region} if region else {}),
            "rarity": rarity, "source": YUGIPEDIA,
            "languages": dict(sorted(languages.items())),
        })
    return sorted(new_prints, key=lambda p: p["id"]), review


def yugipedia_languages(sets: list[dict], cards: list[dict], pages: Mapping[str, dict],
                        lists: Mapping[tuple[str, str], dict | None]) -> tuple[dict[str, dict], list[dict], list[dict]]:
    """Give `cards` their languages from Yugipedia's set card lists (`lists`, from set_card_lists; None for a page that
    does not exist), mint non-English-only prints where a card has no English print at that slot, and write `sets`'
    non-English releases, in place and afresh. Returns ({print id: {language: entry}}, new prints, review rows)."""
    ocg_sets = {s["id"] for s in sets if ygjson.is_ocg_set(s)}
    for c in cards:
        c["prints"] = [p for p in c["prints"] if p["set"] in ocg_sets or p.get("source") not in (YUGIPEDIA, "ygojson")]
        for p in c["prints"]:
            if p["set"] in ocg_sets:
                continue
            p.pop("languages", None)

    names = names_to_cards(cards)
    in_set: dict[str, list[dict]] = collections.defaultdict(list)
    for c in cards:
        for p in c["prints"]:
            if p["set"] not in ocg_sets:
                in_set[p["set"]].append(p)
    ours = [(c["id"], p) for c in cards for p in c["prints"] if p["set"] not in ocg_sets]
    taken = {p["id"] for _, p in ours}
    held = held_numbers(ours)
    claimed = {k: set(v) for k, v in held.items()}
    listed = {key: set_list_rows(yugipedia.wikitext(page)) for key, page in sorted(lists.items()) if page is not None}

    entries: dict[str, dict] = collections.defaultdict(dict)
    placed: dict[tuple[str, str], list[str]] = collections.defaultdict(list)
    mint_candidates: list[dict] = []
    rows: list[dict] = []

    for (sid, lang), page in sorted(lists.items()):
        set_page = pages.get(sid)
        editions = yugipedia.language_editions(yugipedia.wikitext(set_page), lang) if set_page else []
        found, review = ({}, []) if page is None else place_rows(
            sid, lang, listed[(sid, lang)], names, in_set[sid], held, claimed,
            editions=editions, mint_candidates=mint_candidates,
        )
        for pid, entry in found.items():
            entries[pid][lang] = entry
            hold(claimed, pid.split(":", 2)[1], sid, entry["number"])
            placed[(sid, lang)].append(entry["number"])
        rows += review

    new_prints, mint_review = _mint_non_english(mint_candidates, taken, claimed)
    rows += mint_review
    for p in new_prints:
        for lang, entry in p["languages"].items():
            placed[(p["set"], lang)].append(entry["number"])

    by_card = {c["id"]: c for c in cards}
    for c in cards:
        for p in c["prints"]:
            if p["id"] in entries:
                p["languages"] = dict(sorted(entries[p["id"]].items()))
    for p in new_prints:
        card = by_card[p["id"].split(":", 2)[1]]
        card["prints"].append(p)
        card["prints"].sort(key=lambda x: x["id"])
        ygjson.sync_playability(card, keep_illegal=True)

    write_releases(sets, pages, placed)
    rows.sort(key=lambda r: (r["set"], r["language"], r["number"], r["rarity"], r["name"]))
    return dict(entries), new_prints, rows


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


def cards_to_read(cards: list[dict]) -> list[dict]:
    """The cards whose Yugipedia page is read: those missing Konami DB text in one of READ_TEXT, or (for non-skill
    cards) missing a Japanese text from Konami DB, or missing a Konami ID. Measured against Konami's own fields, so a
    card filled by Yugipedia on one run is still read on the next."""
    out = []
    for c in cards:
        konami_langs = {lang for lang, t in (c.get("text") or {}).items() if t.get("source") == "konami"}
        missing_kid = "konamiId" not in (c.get("identifiers") or {})
        if not set(READ_TEXT) <= konami_langs or (c.get("kind") != "skill" and "ja" not in konami_langs) or missing_kid:
            out.append(c)
    return out


def _card_page_key(c: dict, cache: Path | None = None) -> tuple[int | None, str]:
    """(yugipediaIds[0] or None, card name): single decision shared by page_path and card_pages.
    When `cache` already holds the title file but not `page_<id>.json` (for example on an offline rerun after
    `yugipedia_cards` backfilled `yugipediaIds`), keep using the cached title file."""
    ids = (c.get("identifiers") or {}).get("yugipediaIds")
    if ids:
        pid = ids[0]
        if (cache is None or (cache / f"page_{pid}.json").exists()
                or not yugipedia.title_path(c["name"], cache).exists()):
            return pid, c["name"]
    return None, c["name"]


def page_path(c: dict, cache: Path) -> Path:
    """The cache file of the card's Yugipedia page: by its first yugipediaId, else by its English name."""
    pid, title = _card_page_key(c, cache)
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
        pid, title = _card_page_key(c, cache)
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


def yugipedia_cards(cards: list[dict], pages: Mapping[str, dict | None]) -> dict[str, dict]:
    """Give `cards` the text, names, and missing Konami IDs Konami DB lacks, from `pages` ({card id: page or None},
    from card_pages), in place and afresh. Returns {"texts": {lang: count}, "names": {lang: count}}."""
    given: dict[str, collections.Counter] = {"texts": collections.Counter(), "names": collections.Counter()}
    claimed = {c["identifiers"]["konamiId"] for c in cards if "konamiId" in c["identifiers"]}
    for c in cards:
        kept = {lang: t for lang, t in (c.get("text") or {}).items()
                if lang == "en" or t.get("source") == "konami"}
        if kept:
            c["text"] = kept
        else:
            c.pop("text", None)
        konami_langs = {lang for lang, t in kept.items() if t.get("source") == "konami"}
        if c["id"] not in pages:
            for lang in CARD_CODES.values():
                if lang not in konami_langs:
                    c["names"].pop(lang, None)
            continue
        page = pages[c["id"]]
        wikitext = yugipedia.wikitext(page) if page else ""
        fields = card_fields(wikitext) if wikitext else {}
        if page and "pageid" in page and "yugipediaIds" not in c["identifiers"] and fields:
            c["identifiers"]["yugipediaIds"] = [int(page["pageid"])]
        if "konamiId" not in c["identifiers"] and fields:
            if (kid := _parse_int(fields.get("database_id"))) is not None and kid not in claimed:
                c["identifiers"]["konamiId"] = kid
                claimed.add(kid)
                ygjson.sync_card_mechanics(c)
        for lang, t in card_texts(wikitext, c.get("frame", "")).items():
            if lang not in kept:
                c.setdefault("text", {})[lang] = {**t, "source": YUGIPEDIA}
                given["texts"][lang] += 1
        names = card_names(wikitext)
        for lang in CARD_CODES.values():
            if lang in konami_langs:
                continue
            if lang in names:
                c["names"][lang] = names[lang]
                given["names"][lang] += 1
            else:
                c["names"].pop(lang, None)
    return {kind: dict(sorted(counts.items())) for kind, counts in given.items()}


def main() -> None:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    offline = bool(os.environ.get(fetch.OFFLINE))
    today = datetime.datetime.now(datetime.UTC).date()
    sets = ygjson.load_sets()
    files = ygjson.load_cards()
    cards = [c for body in files.values() for c in body["cards"]]

    pages = set_pages(sets)
    available = set(yugipedia.allpages(LIST_NAMESPACE, cache=yugipedia.DEFAULT_CACHE))
    titles = list_titles(sets, pages, available=available, today=today)
    lists_uncached = sum(not yugipedia.title_path(t, yugipedia.DEFAULT_CACHE).exists() for t in titles.values())
    lists = set_card_lists(sets, titles, today, offline=offline)
    entries, new_prints, wiki_rows = yugipedia_languages(sets, cards, pages, lists)

    to_read = cards_to_read(cards)
    pages_uncached = sum(not page_path(c, yugipedia.DEFAULT_CACHE).exists() for c in to_read)
    card_pages_found = card_pages(to_read, today, offline=offline)
    gave = yugipedia_cards(cards, card_pages_found)

    ygjson.save_json(ygjson.SETS, sets)
    for bucket, body in files.items():
        ygjson.save_json(ygjson.CARDS / f"{bucket}.json", body)
    save_language_review(REVIEW, wiki_rows)
    if (pages_read := sources.yugipedia(yugipedia.DEFAULT_CACHE)) is not None:
        sources.record("yugipedia", pages_read)

    by_language = collections.Counter(lang for c in cards for p in c["prints"]
                                      for lang, e in (p.get("languages") or {}).items() if e["source"] == YUGIPEDIA)
    by_reason = collections.Counter(r["reason"] for r in wiki_rows)
    print(f"languages: {sum(by_language.values())} entries from Yugipedia's set card lists "
          f"({', '.join(f'{lang} {by_language[lang]}' for lang in ygjson.LANGUAGES)}), "
          f"{len(new_prints)} prints in other languages only; {len(wiki_rows)} "
          f"printings to review ({', '.join(f'{r} {n}' for r, n in sorted(by_reason.items()))})")
    given = collections.Counter(lang for lang, _ in {(lang, pid.split(":", 1)[0]) for pid, by_lang in
                                                       entries.items() for lang in by_lang})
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
