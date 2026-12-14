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
    return lang.place_rows(BPRO, language, rows, lang.names_to_cards(cards), prints, held)


def bpro_lists(fr=BPRO_FR):
    return {(BPRO, language): fr if language == "fr" else None for language in WESTERN}


def test_set_list_rows_reads_number_name_and_rarities_with_the_default():
    rows = lang.set_list_rows(yugipedia.wikitext(BPRO_FR))
    assert len(rows) == 20
    assert rows[1] == ("BPRO-FR002", "Hollowrokket Dragon", ["Common"], None)
    assert rows[0] == ("BPRO-FR001", "Rokket Loader", ["Ultra Rare", "Starlight Rare"], None)
    text = ("{{Set list|region=DE|rarities=Rare|\n// the reprints\n\nX-DE001; A; ; New // description::(alternate)\n"
            "X-DE002;  B ;Super Rare , Ultra Rare // description::(extended art)\n"
            "X-DE004; D; Common // description::(stamp artwork)\n"
            "X-DE005; E; Common // description::(alternate artwork)\n"
            "}}\n== Bonus ==\n{{Set list|region=DE|rarities=Common|\nX-DE003; C\n}}")
    assert lang.set_list_rows(text) == [
        ("X-DE001", "A", ["Rare"], None),
        ("X-DE002", "B", ["Super Rare", "Ultra Rare"], "extended-art"),
        ("X-DE004", "D", ["Common"], "stamp"),
        ("X-DE005", "E", ["Common"], "alternate-art"),
        ("X-DE003", "C", ["Common"], None),
    ]
    assert lang.set_list_rows("{{Set page header}}") == []


def test_set_list_rows_skip_any_template_parameter_and_drop_yugipedias_card_disambiguation():
    text = ("{{Set list|region=FR|print=Reprint|rarities=Ultra Rare|$columns=Pool::Pool $1|\n"
            "MAMS-FR045; Mind Scan (card); Secret Rare\nMAMS-FR046; Mind Scan Card\n}}")
    assert lang.set_list_rows(text) == [("MAMS-FR045", "Mind Scan", ["Secret Rare"], None),
                                        ("MAMS-FR046", "Mind Scan Card", ["Ultra Rare"], None)]


def test_place_rows_puts_a_row_on_the_english_print_of_its_number_and_rarity():
    cards = bpro_cards()
    entries, review = place(lang.set_list_rows(yugipedia.wikitext(BPRO_FR))[:2], cards)
    slr, ur = cards[0]["prints"]
    assert entries == {ur["id"]: {"number": "BPRO-FR001", "source": "yugipedia"},
                       slr["id"]: {"number": "BPRO-FR001", "source": "yugipedia"},
                       cards[1]["prints"][0]["id"]: {"number": "BPRO-FR002", "source": "yugipedia"}}
    assert review == []


def test_place_rows_matches_variant_annotations_and_falls_back_to_base_print():
    base = bpro_print(ROKKET, "BPRO-EN001", "ultra_rare")
    ext = {**bpro_print(ROKKET, "BPRO-EN001", "ultra_rare"),
           "id": f"{BPRO}:{ROKKET}:BPRO-EN001:ultra_rare:extended-art", "variant": "extended-art"}
    alt_only_base = bpro_print(HOLLOW, "BPRO-EN002", "common")
    cards = [card(ROKKET, "Rokket Loader", base, ext), card(HOLLOW, "Hollowrokket Dragon", alt_only_base)]
    rows = [
        ("BPRO-FR001", "Rokket Loader", ["Ultra Rare"], None),
        ("BPRO-FR001", "Rokket Loader", ["Ultra Rare"], "extended-art"),
        ("BPRO-FR002", "Hollowrokket Dragon", ["Common"], "alternate-art"),
    ]
    entries, review = place(rows, cards)
    assert entries == {
        base["id"]: {"number": "BPRO-FR001", "source": "yugipedia"},
        ext["id"]: {"number": "BPRO-FR001", "source": "yugipedia"},
        alt_only_base["id"]: {"number": "BPRO-FR002", "source": "yugipedia"},
    }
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
    assert [(r["card"], r["reason"]) for r in review] == [(None, "card-ambiguous")]  # neither has a print at 099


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
                      why(HOLLOW, "Hollowrokket Dragon", "BPRO-FR002", "Common", "already-present"),
                      why(ROKKET, "Rokket Loader", "BPRO-FR001", "Ultra Rare", "duplicate-row")]


def test_a_row_keeps_an_english_number_and_one_held_by_another_set_goes_to_review_as_ygojsons_do():
    cards = bpro_cards()
    por = {"id": f"bpro-por:{HOLLOW}:BPRO-PT002:common", "set": "bpro-por", "number": "BPRO-PT002", "region": "PT",
           "rarity": "common"}
    cards[1]["prints"].append(por)
    held = imp.held_numbers((c["id"], p) for c in cards for p in c["prints"])
    entries, review = place([("BPRO-EN001", "Rokket Loader", ["Ultra Rare"])], cards, "es", held)
    assert (entries, review) == ({cards[0]["prints"][1]["id"]: {"number": "BPRO-EN001", "source": "yugipedia"}}, [])
    entries, review = place([("BPRO-PT002", "Hollowrokket Dragon", ["Common"])], cards, "pt", held)
    assert entries == {}
    assert [(r["number"], r["reason"]) for r in review] == [("BPRO-PT002", "number-taken")]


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


def test_unregioned_handles_se_region_and_no_region():
    assert lang.unregioned("BPRO-FR001") == "BPRO-001"
    assert lang.unregioned("EXPP-SEKR1") == "EXPP-SE1"
    assert lang.unregioned("IOC-SE1") == "IOC-SE1"
    assert lang.unregioned("LOB-001") == "LOB-001"


def test_yugipedia_languages_attaches_editions_from_set_page_gallery():
    sets, cards, ygo_sets = bpro_world()
    sets[0]["editions"] = ["limited"]  # wrong placeholder edition on the set
    pages = {BPRO: page("Burst Protocol",
                        "{{Infobox set\n| en_name = Burst Protocol\n| fr_name = Protocole d'Explosion\n}}\n"
                        "<gallery>\nBPRO-FR.png | French<br />[[Set Card Galleries:Burst Protocol (TCG-FR-1E)|1st Edition]]\n</gallery>")}
    lang.yugipedia_languages(sets, cards, ygo_sets, pages, bpro_lists())
    assert cards[0]["prints"][1]["languages"] == {
        "fr": {"number": "BPRO-FR001", "editions": ["first"], "source": "yugipedia"}}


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


def reprint_set(sid):
    """A set of ours with no Yugipedia page and no YGOJSON match, holding a reprint of Burst Protocol's numbers."""
    return {"id": sid, "code": "BPRO", "name": sid, "type": "booster", "editions": ["first"], "source": "ygoprodeck",
            "identifiers": {}, "releases": [{"language": "en", "name": sid, "releaseDate": "2026-02-05"}]}


def no_english_print(sid, number, **languages):
    """A YGOJSON print of Rokket Loader with no English printing, numbered `number` (its first language's)."""
    return {"id": ygjson.print_id(sid, ROKKET, number, "ultra_rare"), "set": sid, "number": number,
            "region": ygjson.region_of(number), "rarity": "ultra_rare", "source": "ygojson",
            "languages": {lang: {"number": n, "source": "ygojson"} for lang, n in languages.items()}}


DE001 = set_list("DE", "Ultra Rare", "BPRO-DE001; Rokket Loader")


def test_a_yugipedia_entry_never_takes_a_number_a_ygojson_print_with_no_english_printing_holds():
    # The YGOJSON step's prints are settled first and this step never changes one (R15), so its German BPRO-DE001
    # keeps the number, though only as a language of a print numbered in Portuguese.
    sets, cards, ygo_sets = bpro_world()
    lone = no_english_print("bpro-promo", "BPRO-PT001", pt="BPRO-PT001", de="BPRO-DE001")
    cards[0]["prints"].append(lone)
    entries, review = lang.yugipedia_languages(sets, cards, ygo_sets, SET_PAGES, {(BPRO, "de"): DE001})
    assert entries == {}
    assert [(r["set"], r["number"], r["reason"]) for r in review] == [(BPRO, "BPRO-DE001", "number-taken")]


def test_an_entry_on_an_english_print_wins_over_one_on_a_print_with_no_english_printing():
    # BPRO-DE001 is the reprint's English print's in German, from YGOJSON or from the reprint's own Yugipedia list
    # (which this step reads after Burst Protocol's): the entry Burst Protocol's list would put on its Portuguese-only
    # print goes to review instead.
    for source in ("ygojson", "yugipedia"):
        sets, _, ygo_sets = bpro_world()
        sets.append(reprint_set("zz-reprint"))
        lone = no_english_print(BPRO, "BPRO-PT001", pt="BPRO-PT001")
        reprint = {**bpro_print(ROKKET, "BPRO-EN001", "ultra_rare"), "set": "zz-reprint",
                   "id": ygjson.print_id("zz-reprint", ROKKET, "BPRO-EN001", "ultra_rare")}
        lists = {(BPRO, "de"): DE001}
        if source == "ygojson":
            reprint["languages"] = {"de": {"number": "BPRO-DE001", "ygojsonId": "y1", "source": "ygojson"}}
        else:
            lists[("zz-reprint", "de")] = DE001
        cards = [card(ROKKET, "Rokket Loader", lone, reprint)]
        entries, review = lang.yugipedia_languages(sets, cards, ygo_sets, SET_PAGES, lists)
        assert entries == ({} if source == "ygojson" else
                           {reprint["id"]: {"de": {"number": "BPRO-DE001", "source": "yugipedia"}}})
        assert [(r["set"], r["number"], r["reason"]) for r in review] == [(BPRO, "BPRO-DE001", "number-taken")]
        assert "de" not in cards[0]["prints"][0]["languages"]


def test_yugipedia_entries_on_english_prints_of_two_sets_may_share_a_number():
    # The Lost Art promotions: two English prints numbered alike in two sets, each with its own German printing.
    sets, cards, ygo_sets = bpro_world()
    sets.append(reprint_set("zz-reprint"))
    reprint = {**bpro_print(ROKKET, "BPRO-EN001", "ultra_rare"), "set": "zz-reprint",
               "id": ygjson.print_id("zz-reprint", ROKKET, "BPRO-EN001", "ultra_rare")}
    cards[0]["prints"].append(reprint)
    entries, review = lang.yugipedia_languages(sets, cards, ygo_sets, SET_PAGES,
                                               {(BPRO, "de"): DE001, ("zz-reprint", "de"): DE001})
    assert sorted(entries) == sorted([cards[0]["prints"][1]["id"], reprint["id"]]) and review == []


def test_the_review_file_lists_yugipedias_rows_beside_ygojsons(tmp_path):
    path = tmp_path / "languages.json"
    imp.save_language_review(path, [{"a": 1}], ignore={})
    imp.save_language_review(path, [{"b": 2}], ignore={}, source="yugipedia")
    imp.save_language_review(path, [{"a": 3}], ignore={})
    assert json.loads(path.read_text(encoding="utf-8")) == {"ygojson": [{"a": 3}], "yugipedia": [{"b": 2}]}



# --- Yugipedia's card pages --------------------------------------------------------------------------------------

ASH = json.loads((FIXTURES / "card-ash-blossom.json").read_text(encoding="utf-8"))
ASH_ID = 480286


def card_page(*fields, title="Some Card"):
    return page(title, "{{CardTable2\n" + "\n".join(f"| {k} = {v}" for k, v in fields) + "\n}}")


def test_card_texts_reads_each_language_and_maps_sc_and_tc():
    texts = lang.card_texts(yugipedia.wikitext(ASH))
    assert sorted(texts) == ["de", "es", "fr", "it", "ja", "ko", "pt", "zh-CN"]
    assert texts["fr"] == {"effect": "Lorsqu'une carte ou un effet qui inclut n'importe lequel de ces effets est activé "
                                     "(Effet Rapide) : vous pouvez défausser cette carte ; annulez l'effet.\n"
                                     "● Ajouter une carte depuis le Deck à la main.\n"
                                     "● Invoquer Spécialement depuis le Deck.\n"
                                     "● Envoyer une carte depuis le Deck au Cimetière.\n"
                                     "Vous ne pouvez utiliser cet effet de \"Floraison de Cendres et Joyeux Printemps\" "
                                     "qu'une fois par tour."}
    assert texts["zh-CN"]["effect"].startswith("此卡名的效果1回合仅可使用1次。")
    tc = card_page(("tc_text", "繁體"), ("tc_pendulum_effect", "<br />靈擺"), ("fr_text", "  "), ("de_text", ""))
    assert lang.card_texts(yugipedia.wikitext(tc)) == {"zh-TW": {"effect": "繁體", "pendulumEffect": "靈擺"}}


def test_card_texts_gives_a_pendulum_monsters_effect_and_pendulum_effect_and_cleans_the_markup():
    pend = card_page(("fr_pendulum_effect", "Vous pouvez [[cibler|viser]] 1 [[Monstre Pendule]].<ref>x</ref>"),
                     ("fr_text", "Si ce monstre [[Attaque]] :<br />● ''Gagne'' 1000 ATK.<br>● Rien."),
                     ("de_pendulum_effect", "Nur Pendel"))
    assert lang.card_texts(yugipedia.wikitext(pend)) == {
        "fr": {"effect": "Si ce monstre Attaque :\n● Gagne 1000 ATK.\n● Rien.",
               "pendulumEffect": "Vous pouvez viser 1 Monstre Pendule."},
        "de": {"pendulumEffect": "Nur Pendel"}}


def test_card_texts_never_reads_translated_text_or_english():
    texts = lang.card_texts(yugipedia.wikitext(ASH))
    assert "en" not in texts and not any("Special Summon" in t["effect"] for t in texts.values())
    only = card_page(("text", "English"), ("translated_text", "Unofficial"), ("en_pendulum_effect", "x"))
    assert lang.card_texts(yugipedia.wikitext(only)) == {}
    assert lang.card_texts("no card table here") == {}


def test_card_names_skips_romanisations():
    names = lang.card_names(yugipedia.wikitext(ASH))
    assert names == {"fr": "Floraison de Cendres et Joyeux Printemps", "de": "Aschenblüte & Freudiger Frühling",
                     "it": "Fioritura di Cenere & Gioiosa Primavera", "pt": "Florescer de Cinzas & Primavera Feliz",
                     "es": "Flor de Ceniza & Primavera Feliz", "ja": "灰流うらら", "ko": "하루 우라라", "zh-CN": "灰流丽"}
    more = card_page(("tc_name", "繁名"), ("en_name", "English"), ("romaji_name", "R"), ("ko_rr_name", "K"),
                     ("sc_pinyin_name", "P"), ("fr_name", " "))
    assert lang.card_names(yugipedia.wikitext(more)) == {"zh-TW": "繁名"}


def ygo_card(gid, **texts):
    """A YGOJSON card: `texts` is {language: {name?, effect?, ...}}."""
    return {"id": gid, "text": {"en": {"name": "N", "effect": "e"}, **texts}}


def our_card(card_id, name="Ash", ygojson=None, **over):
    ids = {"ygoprodeckId": int(card_id), **({"ygojsonId": ygojson} if ygojson else {}), **over.pop("identifiers", {})}
    return {"id": card_id, "name": name, "names": {"en": name}, "identifiers": ids, "prints": [],
            "text": {"en": {"effect": "English"}}, **over}


def fr_only():
    return ygo_card("g1", fr={"name": "Cendre", "effect": "Texte"})


def test_which_cards_are_read_those_with_no_ygojson_card_or_missing_text_in_a_western_language():
    full = {**{lang_: {"name": "n", "effect": "t"} for lang_ in ("fr", "de", "it", "es", "pt")}, "ja": {"name": "j"}}
    ygo = [ygo_card("full", **full), ygo_card("official", **{**full, "de": {"name": "n", "effect": "t", "official": False}}),
           ygo_card("empty", **{**full, "it": {"name": "n", "effect": "  "}}),
           ygo_card("nopt", **{k: v for k, v in full.items() if k != "pt"}),
           ygo_card("pendulum", **{**full, "es": {"pendulumEffect": "p"}})]
    cards = [our_card("1", ygojson="full"), our_card("2", ygojson="official"), our_card("3", ygojson="empty"),
             our_card("4", ygojson="nopt"), our_card("5", ygojson="pendulum"), our_card("6"),
             our_card("7", ygojson="not-in-the-cache")]
    assert [c["id"] for c in lang.cards_to_read(cards, ygo)] == ["2", "3", "4", "6", "7"]
    # It is YGOJSON's coverage that counts, not the card's: a language Yugipedia filled does not take it out.
    cards[3]["text"]["pt"] = {"effect": "filled", "source": "yugipedia"}
    assert [c["id"] for c in lang.cards_to_read(cards, ygo)] == ["2", "3", "4", "6", "7"]


def test_a_card_with_ygojson_text_keeps_it_and_gains_only_missing_languages():
    cards = [our_card("1", ygojson="g1", text={"en": {"effect": "English"}, "fr": {"effect": "Texte"}}),
             our_card("2")]
    cards[0]["names"]["fr"] = "Cendre"
    ygo = [fr_only()]
    pages = {"1": ASH, "2": ASH}
    counts = lang.yugipedia_cards(cards, ygo, pages)
    ash_fr = lang.card_texts(yugipedia.wikitext(ASH))["fr"]
    assert cards[0]["text"]["fr"] == {"effect": "Texte"}  # YGOJSON's, with no source
    assert cards[0]["text"]["de"] == {**lang.card_texts(yugipedia.wikitext(ASH))["de"], "source": "yugipedia"}
    assert sorted(cards[0]["text"]) == ["de", "en", "es", "fr", "it", "ja", "ko", "pt", "zh-CN"]
    assert cards[1]["text"]["fr"] == {**ash_fr, "source": "yugipedia"}
    assert cards[0]["text"]["en"] == {"effect": "English"}  # English is never read
    # YGOJSON gives the fr name of card 1, so it stays; card 2 gets every name.
    assert cards[0]["names"]["fr"] == "Cendre" and cards[0]["names"]["de"] == "Aschenblüte & Freudiger Frühling"
    assert cards[1]["names"]["fr"] == "Floraison de Cendres et Joyeux Printemps"
    assert counts == {"texts": {"de": 2, "es": 2, "fr": 1, "it": 2, "ja": 2, "ko": 2, "pt": 2, "zh-CN": 2},
                      "names": {"de": 2, "es": 2, "fr": 1, "it": 2, "ja": 2, "ko": 2, "pt": 2, "zh-CN": 2}}


def test_a_second_run_changes_nothing_and_what_yugipedia_stops_giving_disappears():
    cards = [our_card("1", ygojson="g1", text={"en": {"effect": "English"}, "fr": {"effect": "Texte"}}),
             our_card("2")]
    cards[0]["names"]["fr"] = "Cendre"
    ygo = [fr_only()]
    pages = {"1": ASH, "2": ASH}
    lang.yugipedia_cards(cards, ygo, pages)
    once = copy.deepcopy(cards)
    lang.yugipedia_cards(cards, ygo, pages)
    assert cards == once
    # The page of card 2 stops giving its German text and name, and gives French text with a pendulum effect.
    shrunk = card_page(("fr_text", "Nouveau"), ("fr_pendulum_effect", "Pendule"), ("fr_name", "Nouveau nom"))
    lang.yugipedia_cards(cards, ygo, {"1": ASH, "2": shrunk})
    assert cards[1]["text"] == {"en": {"effect": "English"},
                                "fr": {"effect": "Nouveau", "pendulumEffect": "Pendule", "source": "yugipedia"}}
    assert cards[1]["names"] == {"en": "Ash", "fr": "Nouveau nom"}
    # The page is gone: nothing of Yugipedia's stays, and a card with no text at all keeps its English.
    lang.yugipedia_cards(cards, ygo, {"1": ASH, "2": None})
    assert cards[1]["text"] == {"en": {"effect": "English"}} and cards[1]["names"] == {"en": "Ash"}
    assert cards[0]["names"]["fr"] == "Cendre" and cards[0]["text"]["fr"] == {"effect": "Texte"}  # YGOJSON's stay


def test_a_name_ygojson_gives_is_never_overwritten_or_removed():
    cards = [our_card("1", ygojson="g1")]
    cards[0]["names"]["ja"] = "YGOJSON"
    ygo = [ygo_card("g1", ja={"name": "YGOJSON"})]  # gives a ja name but no text
    lang.yugipedia_cards(cards, ygo, {"1": ASH})
    assert cards[0]["names"]["ja"] == "YGOJSON"
    assert cards[0]["text"]["ja"]["source"] == "yugipedia"
    lang.yugipedia_cards(cards, ygo, {"1": None})
    assert cards[0]["names"] == {"en": "Ash", "ja": "YGOJSON"} and "ja" not in cards[0]["text"]
    cards[0].pop("text")
    lang.yugipedia_cards(cards, ygo, {"1": None})
    assert "text" not in cards[0]


def test_yugipedia_text_of_a_card_ygojson_now_covers_is_dropped():
    cards = [our_card("1", ygojson="g1", text={"en": {"effect": "E"}, "fr": {"effect": "Texte"},
                                               "de": {"effect": "alt", "source": "yugipedia"}})]
    full = {lang_: {"name": "n", "effect": "t"} for lang_ in ("fr", "de", "it", "es", "pt")}
    lang.yugipedia_cards(cards, [ygo_card("g1", **full)], {})
    assert cards[0]["text"] == {"en": {"effect": "E"}, "fr": {"effect": "Texte"}}


def test_a_recent_cards_page_is_fetched_again(monkeypatch, tmp_path):
    by_id, by_title = [], []

    def fake(params):
        if "pageids" in params:
            ids = params["pageids"].split("|")
            by_id.append(sorted(ids))
            return {"query": {"pages": [{"pageid": int(i), "title": f"T{i}", "revisions": [{"slots": {"main": {"content": ""}}}]} for i in ids]}}
        titles = params["titles"].split("|")
        by_title.append(sorted(titles))
        return {"query": {"pages": [{"title": t, "missing": True} for t in titles]}}

    monkeypatch.setattr(yugipedia, "_query", fake)
    today = datetime.date(2026, 11, 28)

    def dated(card_id, days_ago, **ids):
        date = {"tcgDate": (today - datetime.timedelta(days=days_ago)).isoformat()} if days_ago is not None else {}
        return our_card(card_id, name=f"Card {card_id}", identifiers=ids, **date)

    cards = [dated("1", 89, yugipediaIds=[101, 102]), dated("2", 90, yugipediaIds=[103]), dated("3", -5),
             dated("4", 10), dated("5", 400), dated("6", None)]
    found = lang.card_pages(cards, today, tmp_path)
    assert by_id == [["101", "103"]] and by_title == [["Card 3", "Card 4", "Card 5", "Card 6"]]
    assert sorted(k for k, v in found.items() if v) == ["1", "2"]
    lang.card_pages(cards, today, tmp_path)
    assert by_id[1:] == [["101"]] and by_title[1:] == [["Card 3", "Card 4"]]  # only the recent ones, again
    lang.card_pages(cards, today, tmp_path, offline=True)  # offline, the cache serves every page
    assert len(by_id) == 2 and len(by_title) == 2


def test_main_prints_each_steps_own_uncached_count(monkeypatch, tmp_path, capsys):
    cache = tmp_path / "yugipedia"
    cache.mkdir()
    (cache / "page_7.json").write_text("{}")  # card 2's page is cached, card 1's is not
    sets = [{"id": "s", "releases": [{"language": "en", "name": "S"}]}]
    cards = [our_card("1"), our_card("2", identifiers={"yugipediaIds": [7]})]
    monkeypatch.setattr(yugipedia, "DEFAULT_CACHE", cache)
    monkeypatch.setattr(lang.sources, "load", lambda: {})
    monkeypatch.setattr(lang, "cache_problem", lambda *_: None)
    monkeypatch.setattr(lang.ygojson_aggregate, "cached_commit", lambda _: "c")
    monkeypatch.setattr(lang.ygjson, "load_sets", lambda: sets)
    monkeypatch.setattr(lang.ygjson, "load_cards", lambda: {"000": {"cards": cards}})
    monkeypatch.setattr(lang.ygjson, "save_json", lambda *_: None)
    monkeypatch.setattr(imp, "CACHE", tmp_path)
    monkeypatch.setattr(imp, "save_language_review", lambda *a, **k: None)
    (tmp_path / "sets.json").write_text("[]")
    (tmp_path / "cards.json").write_text("[]")
    monkeypatch.setattr(lang, "run", lambda *_: ({}, [], []))
    monkeypatch.setattr(lang, "set_pages", lambda _: {})
    titles = {("s", language): f"List {language}" for language in ("fr", "de", "it")}
    (cache / yugipedia.title_path("List fr", cache).name).write_text("{}")  # one of the three lists is cached
    monkeypatch.setattr(lang, "list_titles", lambda *_: titles)
    monkeypatch.setattr(lang, "set_card_lists", lambda *_, **__: {k: None for k in titles})
    monkeypatch.setattr(lang, "yugipedia_languages", lambda *_: ({}, []))
    monkeypatch.setattr(lang, "card_pages", lambda *_, **__: {"1": None, "2": None})
    monkeypatch.setattr(lang.sources, "yugipedia", lambda _: None)
    monkeypatch.setattr("sys.argv", ["import_languages.py"])
    lang.main()
    out = capsys.readouterr().out
    assert "set card lists: 3 asked for in 1 sets, 2 of them not cached" in out
    assert "card pages: 2 cards read, 1 of their pages not cached" in out


def test_card_texts_preserves_plain_newlines_and_routes_normal_flavor_text():
    page = card_page(
        ("fr_text", "Première ligne\nDeuxième ligne<br />● Troisième<!-- note\nmultiline --><ref>r\n2</ref>"),
        ("fr_pendulum_effect", "Pendule 1\nPendule 2"),
    )
    wt = yugipedia.wikitext(page)
    assert lang.card_texts(wt) == {
        "fr": {"effect": "Première ligne\nDeuxième ligne\n● Troisième", "pendulumEffect": "Pendule 1\nPendule 2"}
    }
    assert lang.card_texts(wt, frame="normal_pendulum") == {
        "fr": {"flavorText": "Première ligne\nDeuxième ligne\n● Troisième", "pendulumEffect": "Pendule 1\nPendule 2"}
    }


def test_card_pages_disambiguation_fallback_verified_by_id_or_skill(monkeypatch, tmp_path):
    store = {
        # Base title lands on a set/mechanics page (no CardTable2)
        "Power of the Duelist": {"pageid": 10, "title": "Power of the Duelist",
                                 "revisions": [{"slots": {"main": {"content": "{{Infobox set|name=POTD}}"}}}]},
        "Power of the Duelist (card)": card_page(("password", "71599345"), ("database_id", "23878"),
                                                 ("ja_name", "パワー・オブ・ザ・デュエリスト")),
        # Mismatched passcode must be rejected
        "Wrong Card": {"pageid": 11, "title": "Wrong Card",
                       "revisions": [{"slots": {"main": {"content": "Disambiguation page"}}}]},
        "Wrong Card (card)": card_page(("password", "99999999"), ("ja_name", "別カード")),
        # Skill card fallback verified by Skill types
        "Spell of Mask": {"pageid": 12, "title": "Spell of Mask",
                          "revisions": [{"slots": {"main": {"content": "{{Infobox set|name=SM}}"}}}]},
        "Spell of Mask (Skill Card)": card_page(("types", "Umbra & Lumis / Skill"), ("fr_name", "Magie du Masque")),
    }
    fetched: list[str] = []

    def fake(params):
        titles = params["titles"].split("|")
        fetched.extend(titles)
        pages = []
        for t in titles:
            if t in store:
                pages.append({**store[t], "title": t})
            else:
                pages.append({"title": t, "missing": True})
        return {"query": {"pages": pages}}

    monkeypatch.setattr(yugipedia, "_query", fake)
    today = datetime.date(2026, 11, 28)
    cards = [
        our_card("71599345", name="Power of the Duelist", passcode=71599345, identifiers={"konamiId": 23878}),
        our_card("12345678", name="Wrong Card", passcode=12345678),
        our_card("300302018", name="Spell of Mask", kind="skill"),
        our_card("44444444", name="No Page At All", passcode=44444444),
    ]
    found = lang.card_pages(cards, today, tmp_path)
    # Power of the Duelist -> adopted disambiguated page
    assert lang.card_names(yugipedia.wikitext(found["71599345"])) == {"ja": "パワー・オブ・ザ・デュエリスト"}
    # Wrong Card -> passcode mismatch, stays on base non-card page (gives no card names)
    assert lang.card_names(yugipedia.wikitext(found["12345678"])) == {}
    # Spell of Mask (Skill Card) -> adopted Skill Card page
    assert lang.card_names(yugipedia.wikitext(found["300302018"])) == {"fr": "Magie du Masque"}
    # Missing base page did NOT trigger a spurious `(card)` lookup
    assert "No Page At All (card)" not in fetched

