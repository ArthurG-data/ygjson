import import_languages as lang
import ygjson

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
