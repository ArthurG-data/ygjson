"""Give each print its printings in French, German, Italian, Spanish and Portuguese, and write review/languages.json.

    uv run python tools/import_languages.py

The pipeline stage after import_tcgcsv. It runs there so that every English print a printing in another language goes
on exists: the colour versions (:blue) and the reprint copies (the 25th Anniversary Editions) that import_tcgcsv
mints, as well as YGOPRODeck's prints. So a whole run and a run --from import_tcgcsv give the same languages.

Reads sets/sets.json, data/cards/*.json and the YGOJSON sets in .cache/ygojson, the aggregate import_ygojson
downloads. This stage downloads nothing, and refuses a cache of another commit than the one sources.json pins. A set
or card of ours is the YGOJSON one whose id import_ygojson gave it (identifiers.ygojsonId; YGOPRODeck's sets only, as
import_ygojson matches no other). It rewrites data/cards in place, adding only:

  prints  languages: {language: {number, editions, ygojsonId, scans, source}}, the print in fr, de, it, es (YGOJSON's
          sp) and pt, from those locales of its YGOJSON set; and a print of its own (source ygojson) for a printing
          only other languages have (see import_ygojson.match_languages). Written afresh on every run: the entries and
          prints an earlier run took from YGOJSON go first, those from Yugipedia's set lists (source yugipedia) stay.

The printings no rule places go to review/languages.json, under ygojson, with their reason.
"""
from __future__ import annotations

import argparse
import collections
import json
from collections.abc import Mapping

import import_ygojson as imp
import sources
import ygjson
import ygojson_aggregate

REVIEW = ygjson.ROOT / "review" / "languages.json"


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


def main() -> None:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    problem = cache_problem(ygojson_aggregate.cached_commit(imp.CACHE), sources.load())
    if problem:
        raise SystemExit(problem)
    sets = ygjson.load_sets()
    files = ygjson.load_cards()
    cards = [c for body in files.values() for c in body["cards"]]
    _, new, rows = run(sets, cards, json.loads((imp.CACHE / "sets.json").read_text(encoding="utf-8")))
    for bucket, body in files.items():
        ygjson.save_json(ygjson.CARDS / f"{bucket}.json", body)
    imp.save_language_review(REVIEW, rows)

    by_language = collections.Counter(lang for c in cards for p in c["prints"]
                                      for lang, e in (p.get("languages") or {}).items() if e["source"] == imp.SOURCE)
    by_reason = collections.Counter(r["reason"] for r in rows)
    print(f"languages: {sum(by_language.values())} entries from YGOJSON "
          f"({', '.join(f'{lang} {by_language[lang]}' for lang in ygjson.LANGUAGES)}), {len(new)} prints in other "
          f"languages only; {len(rows)} printings to review "
          f"({', '.join(f'{r} {n}' for r, n in sorted(by_reason.items()))})")


if __name__ == "__main__":
    main()
