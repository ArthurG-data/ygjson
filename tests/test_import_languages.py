import copy
import datetime
import json
from pathlib import Path

import import_languages as lang
import import_ygojson as imp
import reconcile
import ygjson
import yugipedia

DM = "46986414"


def world():
    """Our LOB (matched to YGOJSON set "g") and a TCGplayer reprint of it, Dark Magician (YGOJSON card "dm") with an
    English print in each, and YGOJSON's LOB listing the printing in English and French."""
    ours = [{"id": "lob", "source": "ygoprodeck", "identifiers": {"ygojsonId": "g"}},
            {"id": "lob-2020", "source": "tcgplayer", "identifiers": {"ygojsonId": "g"}},
            {"id": "gone", "source": "ygoprodeck", "identifiers": {"ygojsonId": "not-in-the-cache"}}]
    prints = [{"id": ygjson.print_id(s, DM, "LOB-EN001", "ultra_rare"), "set": s, "number": "LOB-EN001",
               "region": "EN", "rarity": "ultra_rare"} for s in ("lob", "lob-2020")]
    cards = [{"id": DM, "identifiers": {"ygoprodeckId": int(DM), "ygojsonId": "dm"}, "prints": prints},
             {"id": "1", "identifiers": {"ygoprodeckId": 1}, "prints": []}]
    g = {"id": "g", "name": {"en": "LOB"}, "locales": {"en": {"prefix": "LOB-EN"}, "fr": {"prefix": "LOB-FR"}},
         "contents": [{"locales": [code], "editions": ["1st"],
                       "cards": [{"id": "p1", "card": "dm", "suffix": "001", "rarity": "ultra"}]}
                      for code in ("en", "fr")]}
    lone = {"id": "banzai", "name": {"en": "Banzai!"}, "locales": {"de": {"prefix": "BAN-DE"}},
            "contents": [{"locales": ["de"], "cards": [{"id": "b1", "card": "dm", "suffix": "001", "rarity": "rare"}]}]}
    return ours, cards, [g, lone]


def test_the_matches_are_the_ygojson_ids_import_ygojson_gave_our_sets_and_cards():
    ours, cards, ygo_sets = world()
    found, card_found = lang.matched(ours, cards, ygo_sets)
    assert {sid: (g["id"], rule) for sid, (g, rule) in found.items()} == {"lob": ("g", "ygojsonId")}
    assert card_found == {DM: {"id": "dm"}}


def test_run_gives_the_prints_their_languages_and_returns_the_review_rows():
    ours, cards, ygo_sets = world()
    entries, new, rows = lang.run(ours, cards, ygo_sets)
    by_set = {p["set"]: p for p in cards[0]["prints"]}
    assert by_set["lob"]["languages"] == {"fr": {"number": "LOB-FR001", "editions": ["first"], "ygojsonId": "p1",
                                                 "source": "ygojson"}}
    assert "languages" not in by_set["lob-2020"]  # the reprint set is no YGOJSON set of ours
    assert (len(entries), new) == (1, [])
    assert [(r["ygojsonSet"], r["reason"]) for r in rows] == [("banzai", "no-english-locale")]


def test_the_stage_refuses_a_cache_of_another_commit_than_sources_json_pins():
    assert lang.cache_problem("abc", {"ygojson": {"commit": "abc"}}) is None
    assert "run import_ygojson" in lang.cache_problem("abc", {"ygojson": {"commit": "def"}})
    assert "run import_ygojson" in lang.cache_problem(None, {})


# --- Yugipedia's set card lists --------------------------------------------------------------------------------

FIXTURES = Path(__file__).parent / "fixtures" / "yugipedia"
BPRO_FR = json.loads((FIXTURES / "set-card-list-bpro-fr.json").read_text(encoding="utf-8"))
BPRO = "burst-protocol"
ROKKET, HOLLOW = "1001", "1002"
WESTERN = ("fr", "de", "it", "es", "pt")


def page(title, text):
    return {"pageid": 1, "title": title, "revisions": [{"slots": {"main": {"content": text}}}]}


def set_list(region, rarities, *rows):
    return page(f"Set Card Lists:Burst Protocol (TCG-{region})",
                f"{{{{Set page header}}}}\n\n{{{{Set list|region={region}|rarities={rarities}|\n" + "\n".join(rows) + "\n}}")


SET_PAGES = {BPRO: page("Burst Protocol", "{{Infobox set\n| en_name = Burst Protocol\n| fr_name = Protocole d'Explosion\n"
                                          "| de_name = \n| eu_release_date = February 5, 2026\n"
                                          "| fr/de/it/sp_release_date = February 5, 2026\n| prefix = BPRO\n}}")}


def bpro_print(card, number, rarity, **over):
    p = {"id": ygjson.print_id(BPRO, card, number, rarity, over.get("variant")), "set": BPRO, "number": number,
         "rarity": rarity}
    region = ygjson.region_of(number)
    return {**p, **({"region": region} if region else {}), **over}


def card(card_id, name, *prints, **over):
    return {"id": card_id, "name": name, "names": {"en": name}, "identifiers": {"ygoprodeckId": int(card_id)},
            "prints": list(prints), **over}


def bpro_cards():
    return [card(ROKKET, "Rokket Loader", bpro_print(ROKKET, "BPRO-EN001", "starlight_rare"),
                 bpro_print(ROKKET, "BPRO-EN001", "ultra_rare")),
            card(HOLLOW, "Hollowrokket Dragon", bpro_print(HOLLOW, "BPRO-EN002", "common"))]


def bpro_world(fr=None, de=None):
    """Our Burst Protocol, matched to YGOJSON's, which lists English printings only: its fr and de locales list none
    (`fr`, `de` add to them), and it has no it, sp or pt locale. The set's releases are those import_ygojson gives."""
    g = {"id": "g-bpro", "name": {"en": "Burst Protocol"},
         "locales": {"en": {"language": "en", "prefix": "BPRO-EN"}, "fr": {"language": "fr", **(fr or {})},
                     "de": {"language": "de", **(de or {"date": "2026-02-06", "image": "https://ms.y/de.png"})}},
         "contents": [{"locales": ["en"], "cards": [{"id": "y1", "card": "c1", "suffix": "001", "rarity": "ultra"}]},
                      {"locales": ["fr"], "cards": []}],
         "externalIDs": {"yugipedia": {"name": "Burst Protocol", "id": 1135204}}}
    s = {"id": BPRO, "code": "BPRO", "name": "Burst Protocol", "type": "booster", "editions": ["first"],
         "source": "ygoprodeck", "identifiers": {"ygojsonId": "g-bpro", "yugipediaId": 1135204},
         "releases": [{"language": "en", "name": "Burst Protocol", "releaseDate": "2026-02-05"}]}
    s["releases"] += imp.western_releases(g, en_name="Burst Protocol", page="Burst Protocol")
    return [s], bpro_cards(), [g]


def place(rows, cards, language="fr", held=None):
    prints = [p for c in cards for p in c["prints"] if p["set"] == BPRO]
    return lang.place_rows(BPRO, language, rows, lang.card_names(cards), prints, held)


def bpro_lists(fr=BPRO_FR):
    return {(BPRO, language): fr if language == "fr" else None for language in WESTERN}


def test_set_list_rows_reads_number_name_and_rarities_with_the_default():
    rows = lang.set_list_rows(yugipedia.wikitext(BPRO_FR))
    assert len(rows) == 20
    assert rows[1] == ("BPRO-FR002", "Hollowrokket Dragon", ["Common"])
    assert rows[0] == ("BPRO-FR001", "Rokket Loader", ["Ultra Rare", "Starlight Rare"])
    text = ("{{Set list|region=DE|rarities=Rare|\n// the reprints\n\nX-DE001; A; ; New // description::(alternate)\n"
            "X-DE002;  B ;Super Rare , Ultra Rare\n}}\n== Bonus ==\n{{Set list|region=DE|rarities=Common|\nX-DE003; C\n}}")
    assert lang.set_list_rows(text) == [("X-DE001", "A", ["Rare"]), ("X-DE002", "B", ["Super Rare", "Ultra Rare"]),
                                        ("X-DE003", "C", ["Common"])]
    assert lang.set_list_rows("{{Set page header}}") == []


def test_set_list_rows_skip_any_template_parameter_and_drop_yugipedias_card_disambiguation():
    text = ("{{Set list|region=FR|print=Reprint|rarities=Ultra Rare|$columns=Pool::Pool $1|\n"
            "MAMS-FR045; Mind Scan (card); Secret Rare\nMAMS-FR046; Mind Scan Card\n}}")
    assert lang.set_list_rows(text) == [("MAMS-FR045", "Mind Scan", ["Secret Rare"]),
                                        ("MAMS-FR046", "Mind Scan Card", ["Ultra Rare"])]


def test_place_rows_puts_a_row_on_the_english_print_of_its_number_and_rarity():
    cards = bpro_cards()
    entries, review = place(lang.set_list_rows(yugipedia.wikitext(BPRO_FR))[:2], cards)
    slr, ur = cards[0]["prints"]
    assert entries == {ur["id"]: {"number": "BPRO-FR001", "source": "yugipedia"},
                       slr["id"]: {"number": "BPRO-FR001", "source": "yugipedia"},
                       cards[1]["prints"][0]["id"]: {"number": "BPRO-FR002", "source": "yugipedia"}}
    assert review == []


def test_a_rows_card_is_its_english_name_or_an_alias_compared_loosely():
    cards = bpro_cards()
    cards[1]["aliases"] = ["Hollow Rokket Dragon"]
    entries, review = place([("BPRO-FR001", "ROKKET LOADER", ["Ultra Rare"]),
                             ("BPRO-FR002", "Hollow-Rokket Dragon!", ["Common"])], cards)
    assert set(entries) == {cards[0]["prints"][1]["id"], cards[1]["prints"][0]["id"]} and review == []


def test_of_two_cards_whose_names_compare_alike_the_one_with_a_print_at_the_number_is_the_rows():
    cards = bpro_cards()
    skill = card("300101001", "Rokket Loader!", bpro_print("300101001", "SBLS-ENS01", "super_rare", set="other"))
    entries, review = place([("BPRO-FR001", "Rokket Loader", ["Ultra Rare"]),
                             ("BPRO-FR099", "Rokket Loader", ["Ultra Rare"])], [*cards, skill])
    assert list(entries) == [cards[0]["prints"][1]["id"]]
    assert [(r["card"], r["reason"]) for r in review] == [(None, "ambiguous")]  # neither has a print at 099


def test_place_rows_picks_the_print_of_the_rows_region():
    old = [bpro_print(ROKKET, "BPRO-EN005", "ultra_rare"), bpro_print(ROKKET, "BPRO-E005", "ultra_rare")]
    cards = [card(ROKKET, "Rokket Loader", *old)]
    assert list(place([("BPRO-F005", "Rokket Loader", ["Ultra Rare"])], cards)[0]) == [old[1]["id"]]
    assert list(place([("BPRO-FR005", "Rokket Loader", ["Ultra Rare"])], cards)[0]) == [old[0]["id"]]


def test_place_rows_sends_an_unknown_card_name_to_review():
    cards = bpro_cards()
    cards[1]["prints"][0]["languages"] = {"fr": {"number": "BPRO-FR002", "source": "ygojson"}}
    rows = [("BPRO-FR001", "Rokket Loader", ["Ultra Rare"]), ("BPRO-FR098", "Nobody Here", ["Common"]),
            ("BPRO-FR001", "Rokket Loader", ["Mystery Rare"]), ("BPRO-FR003", "Rokket Loader", ["Common"]),
            ("BPRO-FR002", "Hollowrokket Dragon", ["Common"]), ("BPRO-FR001", "Rokket Loader", ["Ultra Rare"])]
    entries, review = place(rows, cards)
    assert list(entries) == [cards[0]["prints"][1]["id"]]

    def why(card_id, name, number, rarity, reason):
        return {"set": BPRO, "card": card_id, "name": name, "language": "fr", "number": number, "rarity": rarity,
                "reason": reason}

    assert review == [why(None, "Nobody Here", "BPRO-FR098", "Common", "card-unmatched"),
                      why(ROKKET, "Rokket Loader", "BPRO-FR001", "Mystery Rare", "rarity-unknown"),
                      why(ROKKET, "Rokket Loader", "BPRO-FR003", "Common", "no-print"),
                      why(HOLLOW, "Hollowrokket Dragon", "BPRO-FR002", "Common", "ambiguous"),  # it has fr already
                      why(ROKKET, "Rokket Loader", "BPRO-FR001", "Ultra Rare", "ambiguous")]  # listed twice


def test_a_row_numbered_in_english_or_held_by_another_set_goes_to_review_as_ygojsons_do():
    cards = bpro_cards()
    por = {"id": f"bpro-por:{HOLLOW}:BPRO-PT002:common", "set": "bpro-por", "number": "BPRO-PT002", "region": "PT",
           "rarity": "common"}
    cards[1]["prints"].append(por)
    held = imp.held_numbers((c["id"], p) for c in cards for p in c["prints"])
    entries, review = place([("BPRO-E001", "Rokket Loader", ["Ultra Rare"]),
                             ("BPRO-PT002", "Hollowrokket Dragon", ["Common"])], cards, "pt", held)
    assert entries == {}
    assert [(r["number"], r["reason"]) for r in review] == [("BPRO-E001", "english-number"),
                                                            ("BPRO-PT002", "number-taken")]


def test_a_language_is_read_from_yugipedia_only_where_ygojson_lists_no_printing_in_it():
    sets, _, ygo_sets = bpro_world()
    ygo_sets[0]["contents"].append({"locales": ["de"], "cards": [{"id": "y1", "card": "c1", "suffix": "001",
                                                                  "rarity": "ultra"}]})
    solo = {**sets[0], "id": "solo", "identifiers": {"yugipediaId": 7}}
    unknown = {**sets[0], "id": "unknown", "identifiers": {"ygojsonId": "g-bpro"}}
    pages = {**SET_PAGES, "solo": page("Solo Pack", "")}
    assert lang.list_titles([*sets, solo, unknown], ygo_sets, pages) == {
        **{(BPRO, language): f"Set Card Lists:Burst Protocol (TCG-{region})"
           for language, region in (("fr", "FR"), ("it", "IT"), ("es", "SP"), ("pt", "PT"))},
        **{("solo", language): f"Set Card Lists:Solo Pack (TCG-{region})"
           for language, region in (("fr", "FR"), ("de", "DE"), ("it", "IT"), ("es", "SP"), ("pt", "PT"))}}


def test_a_recent_sets_page_is_fetched_again_and_an_old_ones_is_not(monkeypatch, tmp_path):
    asked = []

    def fake(params):
        titles = params["titles"].split("|")
        asked.append(sorted(titles))
        return {"query": {"pages": [{"title": t, "missing": True} for t in titles]}}

    monkeypatch.setattr(yugipedia, "_query", fake)
    today = datetime.date(2026, 11, 28)

    def released(set_id, days_ago):
        date = {"releaseDate": (today - datetime.timedelta(days=days_ago)).isoformat()} if days_ago is not None else {}
        return {"id": set_id, "releases": [{"language": "en", "name": set_id, **date}]}

    sets = [released("new", 89), released("old", 90), released("soon", -5), released("undated", None)]
    titles = {(s["id"], "fr"): s["id"].upper() for s in sets}
    assert lang.set_card_lists(sets, titles, today, tmp_path) == {k: None for k in titles}
    assert asked == [["NEW", "OLD", "SOON", "UNDATED"]]
    assert lang.set_card_lists(sets, titles, today, tmp_path) == {k: None for k in titles}
    assert asked[1:] == [["NEW", "SOON"]]
    lang.set_card_lists(sets, titles, today, tmp_path, offline=True)  # offline, the cache serves every page
    assert len(asked) == 2


def test_a_missing_set_card_list_page_gives_no_printing_and_no_error():
    sets, cards, ygo_sets = bpro_world()
    before = copy.deepcopy((sets, cards))
    assert lang.yugipedia_languages(sets, cards, ygo_sets, SET_PAGES, bpro_lists(fr=None)) == ({}, [])
    assert (sets, cards) == before


def test_a_set_with_a_yugipedia_printing_gets_a_release_in_that_language():
    sets, cards, ygo_sets = bpro_world()
    entries, review = lang.yugipedia_languages(sets, cards, ygo_sets, SET_PAGES, bpro_lists())
    # The fixture's 18 other rows, three of them in two rarities, name cards we lack: one review row per printing.
    assert len(entries) == 3 and [r["reason"] for r in review] == ["card-unmatched"] * 21
    assert sets[0]["releases"][:2] == [
        {"language": "en", "name": "Burst Protocol", "releaseDate": "2026-02-05"},
        {"language": "fr", "name": "Protocole d'Explosion", "releaseDate": "2026-02-05", "prefix": "BPRO-FR"}]
    assert cards[0]["prints"][1]["languages"] == {"fr": {"number": "BPRO-FR001", "source": "yugipedia"}}


def test_a_set_whose_page_is_missing_keeps_ygojsons_bare_release():
    sets, cards, ygo_sets = bpro_world()
    lang.yugipedia_languages(sets, cards, ygo_sets, SET_PAGES, bpro_lists())
    # de: YGOJSON's locale lists nothing and Yugipedia has no page, so YGOJSON's release stays; it, es, pt: neither
    # source gives one.
    assert [r["language"] for r in sets[0]["releases"]] == ["en", "fr", "de"]
    assert sets[0]["releases"][2] == {"language": "de", "name": "Burst Protocol", "releaseDate": "2026-02-06",
                                      "keyArt": {"url": "https://ms.y/de.png",
                                                 "source": "https://yugipedia.com/wiki/Burst_Protocol"}}


def test_a_release_falls_back_to_ygojsons_name_date_and_art_then_the_english_name_and_european_date():
    sets, cards, ygo_sets = bpro_world(fr={"date": "2026-02-07", "image": "https://ms.y/fr.png"})
    ygo_sets[0]["name"]["fr"] = "Protocole  Explosif"
    bare = {BPRO: page("Burst Protocol", "{{Infobox set\n| en_name = Burst Protocol\n"
                                         "| eu_release_date = February 4, 2026\n}}")}
    de = set_list("DE", "Common", "BPRO-DE002; Hollowrokket Dragon")
    lang.yugipedia_languages(sets, cards, ygo_sets, bare, {**bpro_lists(), (BPRO, "de"): de})
    assert sets[0]["releases"][1:] == [
        {"language": "fr", "name": "Protocole Explosif", "releaseDate": "2026-02-07", "prefix": "BPRO-FR",
         "keyArt": {"url": "https://ms.y/fr.png", "source": "https://yugipedia.com/wiki/Burst_Protocol"}},
        {"language": "de", "name": "Burst Protocol", "releaseDate": "2026-02-06", "prefix": "BPRO-DE",
         "keyArt": {"url": "https://ms.y/de.png", "source": "https://yugipedia.com/wiki/Burst_Protocol"}}]
    pt = set_list("PT", "Common", "BPRO-PT002; Hollowrokket Dragon")
    lang.yugipedia_languages(sets, cards, ygo_sets, bare, {**bpro_lists(), (BPRO, "pt"): pt})
    assert sets[0]["releases"][-1] == {"language": "pt", "name": "Burst Protocol", "prefix": "BPRO-PT"}  # no eu date


def test_a_whole_run_and_a_partial_run_give_the_same_releases_and_languages():
    sets, cards, ygo_sets = bpro_world()
    lang.yugipedia_languages(sets, cards, ygo_sets, SET_PAGES, bpro_lists())
    whole = copy.deepcopy((sets, cards))
    # A run --from import_tcgcsv meets the last run's output: Yugipedia's entries and releases are already there.
    lang.yugipedia_languages(sets, cards, ygo_sets, SET_PAGES, bpro_lists())
    assert (sets, cards) == whole
    # A page that no longer places anything takes its release away, and restores YGOJSON's.
    lang.yugipedia_languages(sets, cards, ygo_sets, SET_PAGES, bpro_lists(fr=None))
    assert sets[0]["releases"][1] == {"language": "fr", "name": "Burst Protocol"}
    assert not any("languages" in p for c in cards for p in c["prints"])


def test_a_pt_only_ygojson_print_that_gains_a_de_entry_keeps_its_number_key_and_printing_ids():
    pid = ygjson.print_id(BPRO, ROKKET, "BPRO-PT001", "ultra_rare")
    pt = {"id": pid, "set": BPRO, "number": "BPRO-PT001", "region": "PT", "rarity": "ultra_rare", "source": "ygojson",
          "languages": {"pt": {"number": "BPRO-PT001", "ygojsonId": "y9", "source": "ygojson"}}}
    sets, cards = bpro_world()[0], [card(ROKKET, "Rokket Loader", pt)]
    before = reconcile.printings_of(sets, {"001": {"cards": cards}})
    de = set_list("DE", "Ultra Rare", "BPRO-DE001; Rokket Loader")
    lang.yugipedia_languages(sets, cards, [], SET_PAGES, {(BPRO, "de"): de})
    (p,) = cards[0]["prints"]
    assert (p["id"], p["number"]) == (pid, "BPRO-PT001")
    assert p["languages"]["de"] == {"number": "BPRO-DE001", "source": "yugipedia"}
    after = reconcile.printings_of(sets, {"001": {"cards": cards}})
    assert [x for x in after if x not in before] == [(pid, "de", "first")] and set(before) <= set(after)
    assert ygjson._no_english_errors(p, []) == []


def test_the_review_file_lists_yugipedias_rows_beside_ygojsons(tmp_path):
    path = tmp_path / "languages.json"
    imp.save_language_review(path, [{"a": 1}], ignore={})
    imp.save_language_review(path, [{"b": 2}], ignore={}, source="yugipedia")
    imp.save_language_review(path, [{"a": 3}], ignore={})
    assert json.loads(path.read_text(encoding="utf-8")) == {"ygojson": [{"a": 3}], "yugipedia": [{"b": 2}]}


def english_numbered_world():
    """Three sets YGOJSON numbers in Spanish with the English region: POTD's every printing (its sp prefix is
    POTD-EN), HALF's one of two (no prefix: the suffix is the number), and ODD's one, beside one of a card YGOJSON
    does not match."""
    def g(gid, prefix, suffixes):
        return {"id": gid, "name": {"en": gid.upper()},
                "locales": {"en": {"language": "en", "prefix": f"{gid.upper()}-EN"},
                            "sp": {"language": "es", **({"prefix": prefix} if prefix else {})}},
                "contents": [{"locales": ["en"], "cards": [{"id": f"{gid}{i}", "card": "dm", "suffix": f"00{i}",
                                                            "rarity": "ultra"} for i in (1, 2)]},
                             {"locales": ["sp"], "cards": [{"id": f"{gid}{i}", "card": card, "suffix": suffix,
                                                            "rarity": "ultra"} for i, card, suffix in suffixes]}]}
    ygo_sets = [g("potd", "POTD-EN", [(1, "dm", "001"), (2, "dm", "002")]),
                g("half", None, [(1, "dm", "HALF-EN001"), (2, "dm", "HALF-SP002")]),
                g("odd", "ODD-EN", [(1, "dm", "001"), (2, "unmatched", "002")])]
    sets = [{"id": x["id"], "source": "ygoprodeck", "editions": ["first"],
             "identifiers": {"ygojsonId": x["id"], "yugipediaId": i},
             "releases": [{"language": "en", "name": x["id"].upper()},
                          *imp.western_releases(x, en_name=x["id"].upper(), page=None)]}
            for i, x in enumerate(ygo_sets, 1)]
    prints = [{"id": ygjson.print_id(s["id"], DM, number, "ultra_rare"), "set": s["id"], "number": number,
               "region": "EN", "rarity": "ultra_rare"} for s in sets for number in (f"{s['id'].upper()}-EN001",
                                                                                   f"{s['id'].upper()}-EN002")]
    cards = [card(DM, "Dark Magician", *prints, identifiers={"ygoprodeckId": int(DM), "ygojsonId": "dm"})]
    pages = {s["id"]: page(s["id"].upper(), "{{Infobox set\n| es_name = Poder\n| sp_release_date = August 16, 2006\n}}")
             for s in sets}
    return sets, cards, ygo_sets, pages


def test_a_locale_whose_every_printing_is_refused_as_english_numbered_is_read_from_yugipedia():
    sets, cards, ygo_sets, pages = english_numbered_world()
    _, _, rows = lang.run(sets, cards, ygo_sets)
    assert sorted((r["set"], r["reason"]) for r in rows) == [
        ("half", "english-number"), ("odd", "card-unmatched"), ("odd", "english-number"),
        ("potd", "english-number"), ("potd", "english-number")]
    titles = lang.list_titles(sets, ygo_sets, pages, lang.english_numbered(rows))
    assert {sid for sid, language in titles if language == "es"} == {"potd"}  # half and odd list some printing still
    assert titles[("potd", "es")] == "Set Card Lists:POTD (TCG-SP)"
    assert {sid for sid, language in lang.list_titles(sets, ygo_sets, pages) if language == "es"} == set()


def test_a_list_read_for_an_english_numbered_locale_replaces_ygojsons_release_or_restores_it():
    sets, cards, ygo_sets, pages = english_numbered_world()
    lang.run(sets, cards, ygo_sets)
    potd = [s for s in sets if s["id"] == "potd"][0]
    assert potd["releases"][1] == {"language": "es", "name": "POTD", "prefix": "POTD-EN"}  # YGOJSON's
    sp = set_list("SP", "Ultra Rare", "POTD-SP001; Dark Magician", "POTD-SP002; Dark Magician")
    entries, review = lang.yugipedia_languages(sets, cards, ygo_sets, pages, {("potd", "es"): sp})
    assert len(entries) == 2 and review == []
    assert potd["releases"][1] == {"language": "es", "name": "Poder", "releaseDate": "2006-08-16", "prefix": "POTD-SP"}
    lang.yugipedia_languages(sets, cards, ygo_sets, pages, {("potd", "es"): None})
    assert potd["releases"][1] == {"language": "es", "name": "POTD", "prefix": "POTD-EN"}
