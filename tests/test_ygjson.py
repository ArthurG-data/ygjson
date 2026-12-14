import copy

import pytest

import ygjson


def test_print_id_adds_a_variant_only_when_there_is_one():
    assert ygjson.print_id("lob", "1", "LOB-EN001", "rare") == "lob:1:LOB-EN001:rare"
    assert ygjson.print_id("lob", "1", "LOB-EN001", "rare", "blue") == "lob:1:LOB-EN001:rare:blue"

SET = "legend-of-blue-eyes-white-dragon"
PRINT_A = f"{SET}:46986414:LOB-EN005:ultra_rare"
PRINT_B = f"{SET}:46986414:LOB-EN005:common"

SETS = [{"id": SET, "code": "LOB", "name": "Legend of Blue Eyes White Dragon", "market": "tcg", "type": "booster",
         "era": "dm", "editions": ["first", "unlimited"], "tcgplayerGroupIds": [1],
         "source": "ygoprodeck",
         "releases": [{"language": "en", "name": "Legend of Blue Eyes White Dragon", "releaseDate": "2002-03-08"}]}]
ERAS = [{"code": "dm", "name": "Duel Monsters", "mechanic": "Fusion", "from": "2002-03-08", "to": "2005-05-31"},
        {"code": "gx", "name": "GX", "mechanic": "Fusion", "from": "2005-06-01"}]
CARD = {"id": "46986414", "passcode": 46986414, "name": "Dark Magician", "names": {"en": "Dark Magician"},
        "kind": "monster", "frame": "normal", "attribute": "dark", "monsterType": "Spellcaster", "level": 7,
        "atk": 2500, "def": 2100, "hasEffect": False, "isTuner": False, "typeline": ["Spellcaster", "Normal"],
        "subtypes": ["Normal"],
        "isTournamentLegal": True, "isMatchWinner": False, "isPhysical": True, "games": ["paper"],
        "archetypes": ["dark-magician"], "tcgDate": "2002-03-08", "identifiers": {"ygoprodeckId": 46986414},
        "text": {"en": {"flavorText": "The ultimate wizard."}},
        "prints": [{"id": PRINT_A, "set": SET, "number": "LOB-EN005", "region": "EN", "rarity": "ultra_rare",
                    "identifiers": {"tcgplayerProductIds": [10]}},
                   {"id": PRINT_B, "set": SET, "number": "LOB-EN005", "region": "EN", "rarity": "common",
                    "editions": ["unlimited"]}]}
CARDS = {"046": {"cards": [CARD]}}
ARCHETYPES = {"archetypes": [{"slug": "dark-magician", "name": "Dark Magician", "source": "ygoprodeck"}]}
SEALED = {SET: {"products": [{
    "id": "lob-booster-pack", "set": SET, "category": "booster_pack", "name": "LOB Booster Pack",
    "identifiers": {"tcgplayerProductIds": [20]}, "contentsStatus": "partial",
    "contents": {"pool": [{"set": SET}]}, "sources": ["https://example.com/p/20"]}]}}
LEGALITY = {"formats": [{"id": "tcg", "name": "Advanced Format (TCG)", "source": "https://example.com",
                         "pool": {"market": "tcg"}}],
            "events": [{"card": "46986414", "format": "tcg", "status": "limited", "effective": "2005-03-01",
                        "source": "ygojson"}]}
ALL_FORMATS = [
    {"id": "tcg", "name": "Advanced Format (TCG)", "source": "https://example.com", "pool": {"market": "tcg"}},
    {"id": "ocg", "name": "OCG", "source": "https://example.com", "pool": {"market": "ocg"}},
    {"id": "traditional", "name": "Traditional Format (TCG)", "source": "https://example.com",
     "derivesFrom": "tcg", "statusMap": {"banned": "limited"}, "pool": {"market": "tcg"}},
    {"id": "goat", "name": "GOAT Format", "source": "https://example.com",
     "pool": {"market": "tcg", "releaseCutoff": "2005-08-27"}},
    {"id": "edison", "name": "Edison Format", "source": "https://example.com",
     "pool": {"market": "tcg", "releaseCutoff": "2010-04-24"}},
    {"id": "speed_duel", "name": "Speed Duel", "source": "https://example.com",
     "pool": {"allowKinds": ["monster", "spell", "trap", "skill"],
              "requireTournamentLegalExceptKinds": ["skill"], "setTypes": ["speed_duel"]}},
    {"id": "master_duel", "name": "Yu-Gi-Oh! Master Duel", "source": "https://example.com",
     "pool": {"game": "master_duel"}},
]


def errors(sets=SETS, eras=ERAS, cards=CARDS, archetypes=ARCHETYPES, sealed=SEALED, legality=LEGALITY):
    return ygjson.validate(sets, eras, cards, archetypes, sealed, legality)


def edit(**paths):
    """A deep copy of the fixtures as a kwargs dict for errors(), with one change applied by a callable."""
    docs = {"sets": SETS, "eras": ERAS, "cards": CARDS, "archetypes": ARCHETYPES, "sealed": SEALED,
            "legality": LEGALITY}
    docs = copy.deepcopy(docs)
    for name, fn in paths.items():
        fn(docs[name])
    return docs


def test_slugify():
    assert ygjson.slugify("Legend of Blue Eyes White Dragon") == SET
    assert ygjson.slugify("Yu-Gi-Oh! 5D's Tag Force 5 Promotional Cards") == "yu-gi-oh-5d-s-tag-force-5-promotional-cards"
    assert ygjson.slugify("  --D.D.-- ") == "d-d"


def test_slugify_of_a_name_with_nothing_left_is_a_stable_hash():
    slug = ygjson.slugify("ブルーアイズ")
    assert slug.startswith("x-") and len(slug) == 14
    assert slug == ygjson.slugify("ブルーアイズ")
    assert slug != ygjson.slugify("レッドアイズ")


def test_dedupe_keeps_the_first_sorted_name_and_numbers_the_rest():
    a, b = "Yu-Gi-Oh! 5D's Tag Force 5 Promotional Cards", "Yu-Gi-Oh! 5D's Tag Force 5 promotional cards"
    out = ygjson.dedupe_slugs([b, a, "Other"])
    assert out == {a: "yu-gi-oh-5d-s-tag-force-5-promotional-cards",
                   b: "yu-gi-oh-5d-s-tag-force-5-promotional-cards-2", "Other": "other"}


def test_dedupe_punctuation_variants_and_a_literal_suffix():
    out = ygjson.dedupe_slugs(["D/D", "D.D.", "Roid", "roid", "roid 2"])
    assert out["D.D."] == "d-d" and out["D/D"] == "d-d-2"
    assert out["Roid"] == "roid" and out["roid"] == "roid-2"
    assert out["roid 2"] == "roid-2-2"  # -2 is taken by "roid", so a real "roid-2" slug cannot be repeated


def test_dedupe_keeps_held_slugs_when_an_earlier_name_arrives():
    assert ygjson.dedupe_slugs(["Roid", "ROID"], held={"Roid": "roid"}) == {"Roid": "roid", "ROID": "roid-2"}


def test_dedupe_never_reuses_a_reserved_slug():
    assert ygjson.dedupe_slugs(["Foo"], reserved={"foo"}) == {"Foo": "foo-2"}


def test_dedupe_never_hands_a_held_slug_to_another_name():
    # "Bar" is held at "foo"; "Foo" is new and must not take it even though "Bar" is absent this run.
    assert ygjson.dedupe_slugs(["Foo"], held={"Bar": "foo"}) == {"Foo": "foo-2"}
    # Two current names held at one slug: the first in sorted order keeps it, the other gets a free one.
    assert ygjson.dedupe_slugs(["New", "Old"], held={"New": "x", "Old": "x"}) == {"New": "x", "Old": "old"}


def test_dedupe_is_independent_of_input_order():
    names = ["a b", "A-B", "a.b"]
    assert ygjson.dedupe_slugs(names) == ygjson.dedupe_slugs(reversed(names))


@pytest.mark.parametrize("number, region", [("LOB-EN001", "EN"), ("LOB-001", None), ("LAVD-ENS05", "EN"),
                                             ("TKN3-EN005", "EN"),
                                             ("TDIL-ENSE3", "EN"), ("CYHO-ENSP1", "EN"), ("RGBT-ENPP5", "EN"),
                                             ("SS01-ENAS1", "EN"), ("IOC-SE1", None), ("EXPP-SEKR1", "KR"),
                                             ("G4-B2", None), ("SDK-E001", "E"), ("LOB-A001", "A"),
                                             ("RA01-PT012", "PT"), ("2017-JPP01", "JP"),
                                             ("", None), (None, None), ("nohyphen", None)])
def test_region_of(number, region):
    assert ygjson.region_of(number) == region


def test_card_bucket():
    assert ygjson.card_bucket("46986414") == "046"
    assert ygjson.card_bucket("4007") == "000"
    assert ygjson.card_bucket("100000001") == "100"
    assert ygjson.card_bucket("149694341") == "149"


def test_print_and_printing_ids():
    assert ygjson.print_id(SET, "46986414", "LOB-EN005", "ultra_rare") == PRINT_A
    assert ygjson.print_id("promo", "1", None, "common") == "promo:1::common"
    assert ygjson.printing_id(PRINT_A, "en", "first") == f"{PRINT_A}:en:first"


def test_save_json_format(tmp_path):
    path = tmp_path / "sub" / "x.json"
    ygjson.save_json(path, {"b": "é", "a": [1]})
    assert path.read_text(encoding="utf-8") == '{\n "a": [\n  1\n ],\n "b": "é"\n}\n'


def test_valid_data_has_no_errors():
    assert errors() == []
    assert ygjson.validate(SETS, ERAS, CARDS, ARCHETYPES) == []


def test_the_committed_eras_and_formats_are_valid():
    eras, legality = ygjson.load_eras(), ygjson.load_legality()
    assert ygjson._check_eras(eras) == []
    assert ygjson._schema_errors("eras.schema.json", "eras.json", eras) == []
    assert {f["id"] for f in legality["formats"]} == {
        "tcg", "ocg", "traditional", "goat", "edison", "speed_duel", "master_duel"
    }


def test_duplicate_ids_are_errors():
    sets = SETS + [SETS[0]]
    assert any("is listed 2 times" in e for e in errors(sets=sets))
    docs = edit(cards=lambda c: c["046"]["cards"].append(copy.deepcopy(CARD)))
    assert any("card 46986414 is listed 2 times" in e for e in errors(**docs))
    docs = edit(cards=lambda c: c["046"]["cards"][0]["prints"].append(copy.deepcopy(CARD["prints"][0])))
    assert any(f"print {PRINT_A} is listed twice" in e for e in errors(**docs))


@pytest.mark.parametrize("variant, treatment", [(None, False), ("blue", False), ("b", False), ("version-2", False),
                                                ("judge-stamp", True), ("extended-art", True), ("unlimited-misprint", True)])
def test_is_treatment(variant, treatment):
    assert ygjson.is_treatment({"variant": variant} if variant else {}) is treatment


def test_print_id_must_follow_the_rule():
    def rename(c):
        c["046"]["cards"][0]["prints"][0]["id"] = f"{SET}:46986414:LOB-EN006:ultra_rare"
    assert any("id must be" in e for e in errors(**edit(cards=rename)))


def test_rarity_outside_the_enum_is_a_schema_error():
    def bad(c):
        c["046"]["cards"][0]["prints"][1]["rarity"] = "mythic"
    assert any("'mythic' is not one of" in e for e in errors(**edit(cards=bad)))


def test_unknown_set_on_a_print_is_an_error():
    def bad(c):
        c["046"]["cards"][0]["prints"][0]["set"] = "nope"
        c["046"]["cards"][0]["prints"][0]["id"] = "nope:46986414:LOB-EN005:ultra_rare"
    assert any("set nope is not in sets.json" in e for e in errors(**edit(cards=bad)))


def test_set_parent_must_exist_and_not_loop():
    child = {**copy.deepcopy(SETS[0]), "id": "child", "tcgplayerGroupIds": [2], "parent": SET}
    sets = copy.deepcopy(SETS) + [child]
    assert errors(sets=sets) == []
    sets[0]["parent"] = "child"
    assert any("its own ancestor" in e for e in errors(sets=sets))
    sets[0]["parent"] = "nope"
    assert any("parent nope, which is not a set" in e for e in errors(sets=sets))


def test_set_parent_must_stay_within_same_market_and_ocg_language():
    ocg_jp = {
        "id": "phni-jp", "code": "PHNI", "name": "Phantom Nightmare (OCG-JP)", "market": "ocg",
        "type": "booster", "era": "dm", "editions": ["standard"], "source": "yugipedia",
        "releases": [{"language": "ja", "name": "PHANTOM NIGHTMARE", "releaseDate": "2002-03-08"}],
    }
    ocg_jp_child = {
        **copy.deepcopy(ocg_jp),
        "id": "phni-bonus-jp", "name": "Phantom Nightmare +1 Bonus Pack (OCG-JP)", "parent": "phni-jp",
    }
    ocg_kr = {
        **copy.deepcopy(ocg_jp),
        "id": "phni-kr", "name": "Phantom Nightmare (OCG-KR)",
        "releases": [{"language": "ko", "name": "팬텀 나이트메어", "releaseDate": "2002-03-08"}],
    }
    assert errors(sets=copy.deepcopy(SETS) + [ocg_jp, ocg_jp_child]) == []

    # OCG child pointing to TCG parent
    cross_ocg_to_tcg = {**copy.deepcopy(ocg_jp_child), "parent": SET}
    assert any("cross-market parent" in e for e in errors(sets=copy.deepcopy(SETS) + [cross_ocg_to_tcg]))

    # TCG child pointing to OCG parent
    tcg_child = {**copy.deepcopy(SETS[0]), "id": "tcg-child", "tcgplayerGroupIds": [2], "parent": "phni-jp"}
    assert any("cross-market parent" in e for e in errors(sets=copy.deepcopy(SETS) + [ocg_jp, tcg_child]))

    # OCG-KR child pointing to OCG-JP parent
    cross_lang = {**copy.deepcopy(ocg_kr), "parent": "phni-jp"}
    assert any("cross-language parent" in e for e in errors(sets=copy.deepcopy(SETS) + [ocg_jp, cross_lang]))


def test_set_era_must_exist_and_a_group_belongs_to_one_set():
    docs = edit(sets=lambda s: s[0].update(era="vrains"))
    assert any("era vrains" in e for e in errors(**docs))
    twin = {**copy.deepcopy(SETS[0]), "id": "twin"}
    assert any("TCGplayer group 1 is on" in e for e in errors(sets=SETS + [twin]))


def test_counterpart_must_cross_markets_and_standard_edition_is_ocg_only():
    other_tcg = {**copy.deepcopy(SETS[0]), "id": "other-tcg", "tcgplayerGroupIds": [2], "counterpart": SET}
    assert any("same-market counterpart" in e for e in errors(sets=SETS + [other_tcg]))
    bad_tcg = edit(sets=lambda s: s[0].update(editions=["first", "standard"]))
    assert any("cannot use OCG edition 'standard'" in e for e in errors(**bad_tcg))


def test_eras_must_not_overlap():
    eras = copy.deepcopy(ERAS)
    eras[0]["to"] = "2005-06-01"
    assert any("overlap" in e for e in errors(eras=eras))


def test_product_id_on_two_prints_or_a_print_and_a_product_is_an_error():
    def twice(c):
        c["046"]["cards"][0]["prints"][1]["identifiers"] = {"tcgplayerProductIds": [10]}
    assert any(f"TCGplayer product 10 is on {PRINT_A} and {PRINT_B}" in e for e in errors(**edit(cards=twice)))

    def clash(s):
        s[SET]["products"][0]["identifiers"]["tcgplayerProductIds"] = [10]
    assert any("TCGplayer product 10 is on" in e for e in errors(**edit(sealed=clash)))


def test_card_archetype_must_exist():
    docs = edit(archetypes=lambda a: a["archetypes"].clear())
    assert any("archetype dark-magician is not in archetypes.json" in e for e in errors(**docs))


def test_card_must_live_in_its_bucket():
    assert any("belongs in cards/046.json" in e for e in errors(cards={"047": CARDS["046"]}))


def test_empty_edition_lists_are_schema_errors():
    assert any("editions" in e for e in errors(**edit(sets=lambda s: s[0].update(editions=[]))))

    def empty(c):
        c["046"]["cards"][0]["prints"][1]["editions"] = []
    assert any("editions" in e for e in errors(**edit(cards=empty)))


def test_sealed_must_be_filed_under_its_set_and_reference_real_things():
    assert any("filed under other but its set is" in e for e in errors(sealed={"other": SEALED[SET]}))

    def bad(s):
        s[SET]["products"][0]["contents"] = {"cards": [{"print": "nope:1::common"}], "pool": [{"set": "nope"}],
                                             "sealed": [{"product": "ghost"}]}
    found = errors(**edit(sealed=bad))
    assert any("print nope:1::common, which does not exist" in e for e in found)
    assert any("pool set nope" in e for e in found)
    assert any("holds ghost" in e for e in found)


def test_complete_contents_need_counts():
    def bad(s):
        s[SET]["products"][0].update(contentsStatus="complete",
                                     contents={"cards": [{"print": PRINT_A}]})
    assert any("need a count" in e for e in errors(**edit(sealed=bad)))


def test_legality_event_for_a_missing_card_or_format_is_an_error():
    def card(lg):
        lg["events"][0]["card"] = "1"
    assert any("card 1, which does not exist" in e for e in errors(**edit(legality=card)))

    def fmt(lg):
        lg["events"][0]["format"] = "goat"
    assert any("format goat, which is not in formats.json" in e for e in errors(**edit(legality=fmt)))


def test_legality_event_needs_a_date():
    def bad(lg):
        del lg["events"][0]["effective"]
    assert errors(**edit(legality=bad))


def test_schema_errors_come_first_and_skip_the_cross_checks():
    def bad(c):
        c["046"]["cards"][0]["colour"] = "dark"
        c["046"]["cards"][0]["prints"][0]["set"] = "nope"
    found = errors(**edit(cards=bad))
    assert found and all(e.startswith("cards/046.json") for e in found)


def test_flatten_makes_a_printing_per_print_and_edition():
    out = ygjson.flatten(SETS, CARDS, ARCHETYPES, SEALED)
    assert set(out) == {"sets", "cards", "printings", "archetypes", "products"}
    assert out["cards"]["46986414"]["prints"] == [PRINT_A, PRINT_B]
    assert sorted(out["printings"]) == sorted([
        f"{PRINT_A}:en:first", f"{PRINT_A}:en:unlimited", f"{PRINT_B}:en:unlimited"])  # B overrides the set's editions
    first = out["printings"][f"{PRINT_A}:en:first"]
    assert first == {"id": f"{PRINT_A}:en:first", "print": PRINT_A, "card": "46986414", "set": SET, "market": "tcg",
                     "number": "LOB-EN005", "region": "EN", "rarity": "ultra_rare", "rarityTier": 4, "language": "en",
                     "edition": "first", "finish": "foil", "identifiers": {"tcgplayerProductIds": [10]},
                     "tcgplayerPrice": {"productId": 10, "subTypeName": "1st Edition"}}
    assert out["printings"][f"{PRINT_A}:en:unlimited"]["tcgplayerPrice"] == {"productId": 10, "subTypeName": "Unlimited"}
    common = out["printings"][f"{PRINT_B}:en:unlimited"]
    assert common["finish"] == "nonfoil" and common["rarityTier"] == 1 and common["identifiers"] == {}
    assert "tcgplayerPrice" not in common  # no product


def _two_products(edition_products):
    cards = copy.deepcopy(CARDS)
    p = cards["046"]["cards"][0]["prints"][0]
    p["identifiers"] = {"tcgplayerProductIds": [10, 11]}
    p["tcgplayer"] = {"name": "Dark Magician", "match": "number+rarity", "editionProducts": edition_products}
    return cards


def test_a_printing_of_a_print_with_two_products_is_priced_by_the_one_its_edition_names():
    printings = ygjson.flatten(SETS, _two_products({"first": 11}), ARCHETYPES)["printings"]
    first, unlimited = printings[f"{PRINT_A}:en:first"], printings[f"{PRINT_A}:en:unlimited"]
    assert first["tcgplayerPrice"] == {"productId": 11, "subTypeName": "1st Edition"}
    assert "tcgplayerPrice" not in unlimited  # neither product prices it
    assert first["tcgplayer"] == {"name": "Dark Magician", "match": "number+rarity"}  # the map stays in the data


def test_a_printing_links_the_scan_of_its_edition():
    cards = copy.deepcopy(CARDS)
    cards["046"]["cards"][0]["prints"][0]["scans"] = {"first": "https://ms.yugipedia.com/a.png"}
    assert errors(cards=cards) == []
    printings = ygjson.flatten(SETS, cards, ARCHETYPES)["printings"]
    assert printings[f"{PRINT_A}:en:first"]["scan"] == "https://ms.yugipedia.com/a.png"
    assert "scan" not in printings[f"{PRINT_A}:en:unlimited"]


def test_edition_products_must_name_the_prints_own_products_and_editions():
    assert errors(cards=_two_products({"first": 11, "unlimited": 10})) == []
    assert errors(cards=_two_products({"first": 12})) == [
        f"print {PRINT_A}: editionProducts names first 12, which is not one of its products and editions"]
    assert len(errors(cards=_two_products({"limited": 10}))) == 1


def test_flatten_unknown_rarity_has_no_finish_or_tier():
    cards = copy.deepcopy(CARDS)
    cards["046"]["cards"][0]["prints"] = [{"id": f"{SET}:46986414::unknown", "set": SET, "rarity": "unknown",
                                           "rawRarity": "New"}]
    printing = ygjson.flatten(SETS, cards, ARCHETYPES)["printings"][f"{SET}:46986414::unknown:en:first"]
    assert printing["finish"] is None and "rarityTier" not in printing and "number" not in printing


def test_flatten_archetype_members_and_products():
    other = copy.deepcopy(CARD)
    other.update(id="4007", passcode=4007, prints=[], identifiers={"ygoprodeckId": 4007})
    cards = {"000": {"cards": [other]}, "046": CARDS["046"]}
    out = ygjson.flatten(SETS, cards, ARCHETYPES, SEALED)
    assert out["archetypes"]["dark-magician"]["members"] == ["4007", "46986414"]
    assert out["products"]["lob-booster-pack"]["set"] == SET
    assert ygjson.flatten(SETS, CARDS, ARCHETYPES)["products"] == {}



FRENCH = {"number": "LOB-FR005", "editions": ["unlimited"], "ygojsonId": "y1",
          "scans": {"unlimited": "https://ms.yugipedia.com/fr.png"},
          "source": "ygojson"}


def test_validate_refuses_out_of_edition_and_gif_scans():
    bad_primary = edit(cards=lambda c: c["046"]["cards"][0]["prints"][1].update(
        scans={"first": "https://ms.yugipedia.com/a.png"}))
    assert any("scan edition 'first' is not in its editions" in e for e in errors(**bad_primary))
    bad_gif = edit(cards=lambda c: c["046"]["cards"][0]["prints"][1].update(
        scans={"unlimited": "https://ms.yugipedia.com/a.gif"}))
    assert any("must not be a .gif" in e for e in errors(**bad_gif))
    bad_lang_ed = edit(cards=_french({"scans": {"unlimited": "https://ms.yugipedia.com/fr.png",
                                                "first": "https://ms.yugipedia.com/x.png"}}))
    assert any("(fr): scan edition 'first' is not in its editions" in e for e in errors(**bad_lang_ed))
    bad_lang_gif = edit(cards=_french({"scans": {"unlimited": "https://ms.yugipedia.com/fr.GIF"}}))
    assert any("(fr): scan URL" in e and "must not be a .gif" in e for e in errors(**bad_lang_gif))


def _with_french(print_fields=None):
    cards = copy.deepcopy(CARDS)
    p = cards["046"]["cards"][0]["prints"][0]
    p["tcgplayer"] = {"name": "Dark Magician", "match": "number+rarity"}
    p["languages"] = {"fr": dict(FRENCH)}
    p.update(print_fields or {})
    return cards


def test_flatten_gives_a_french_printing_no_tcgplayer_data_and_its_own_number():
    cards = _with_french()
    assert errors(cards=cards) == []
    printings = ygjson.flatten(SETS, cards, ARCHETYPES)["printings"]
    assert sorted(printings) == sorted([f"{PRINT_A}:en:first", f"{PRINT_A}:en:unlimited", f"{PRINT_A}:fr:unlimited",
                                        f"{PRINT_B}:en:unlimited"])
    assert printings[f"{PRINT_A}:fr:unlimited"] == {
        "id": f"{PRINT_A}:fr:unlimited", "print": PRINT_A, "card": "46986414", "set": SET, "market": "tcg",
        "number": "LOB-FR005",
        "region": "FR", "rarity": "ultra_rare", "rarityTier": 4, "language": "fr", "edition": "unlimited",
        "finish": "foil", "identifiers": {"ygojsonId": "y1"}, "scan": "https://ms.yugipedia.com/fr.png"}
    no_ygojson = copy.deepcopy(cards)
    no_ygojson["046"]["cards"][0]["prints"][0]["languages"]["fr"] = {"number": "LOB-FR005", "source": "yugipedia"}
    assert ygjson.flatten(SETS, no_ygojson, ARCHETYPES)["printings"][f"{PRINT_A}:fr:first"]["identifiers"] == {}
    english = printings[f"{PRINT_A}:en:unlimited"]
    assert english["number"] == "LOB-EN005" and "tcgplayer" in english and "tcgplayerPrice" in english
    ledger = _ledger_for(cards=cards)
    uuids = {e["key"]: e["id"] for e in ledger["prints"].values()}
    pid = f"{uuids[PRINT_A]}:fr:unlimited"
    french = ygjson.flatten(SETS, cards, ARCHETYPES, ledger=ledger)["printings"][pid]
    assert french["key"] == f"{PRINT_A}:fr:unlimited" and french["printKey"] == PRINT_A
    assert french["uuid"] == ygjson.printing_uuid(pid)
    assert french["oracleId"] == next(i for i, o in ledger["oracles"].items() if "46986414" in o["cards"])


def test_flatten_gives_a_print_with_no_english_printing_its_languages_only():
    cards = _with_french({"id": f"{SET}:46986414:LOB-FR005:ultra_rare", "number": "LOB-FR005", "region": "FR",
                          "source": "ygojson", "identifiers": {}})
    del cards["046"]["cards"][0]["prints"][0]["tcgplayer"], cards["046"]["cards"][0]["prints"][0]["identifiers"]
    assert errors(cards=cards) == []
    printings = ygjson.flatten(SETS, cards, ARCHETYPES)["printings"]
    assert sorted(printings) == sorted([f"{SET}:46986414:LOB-FR005:ultra_rare:fr:unlimited", f"{PRINT_B}:en:unlimited"])
    assert printings[f"{SET}:46986414:LOB-FR005:ultra_rare:fr:unlimited"]["source"] == "ygojson"


def _french(entry_fields=None, languages=None):
    def change(c):
        p = c["046"]["cards"][0]["prints"][0]
        p["languages"] = languages if languages is not None else {"fr": {**FRENCH, **(entry_fields or {})}}
    return change


def test_validate_refuses_an_unknown_language_or_an_empty_number():
    assert errors(**edit(cards=_french())) == []
    for change in (_french(languages={"en": FRENCH}), _french(languages={"ja": FRENCH}),
                   _french(languages={"sp": FRENCH}), _french({"number": ""}), _french(languages={})):
        found = errors(**edit(cards=change))
        assert found and all(e.startswith("cards/046.json: ") for e in found), found
    no_number = _french(languages={"fr": {k: v for k, v in FRENCH.items() if k != "number"}})
    assert errors(**edit(cards=no_number))
    assert errors(**edit(cards=_french({"source": "tcgplayer"})))
    assert errors(**edit(cards=_french({"editions": ["second"]})))


def _no_english(print_fields=None, languages=None):
    def change(c):
        p = c["046"]["cards"][0]["prints"][1]
        number = "LOB-FR005"
        p.update(id=f"{SET}:46986414:{number}:common", number=number, region="FR", source="ygojson",
                 languages=languages if languages is not None else {"fr": {**FRENCH, "number": number}})
        p.update(print_fields or {})
    return change


def test_a_print_with_no_english_printing_needs_a_language_and_its_first_languages_number():
    assert errors(**edit(cards=_no_english())) == []
    assert errors(**edit(cards=lambda c: _no_english()(c) or c["046"]["cards"][0]["prints"][1].pop("languages"))) == [
        f"print {SET}:46986414:LOB-FR005:common: has no English printing, so it needs a language"]
    two = {"fr": {**FRENCH, "number": "LOB-FR005"}, "de": {**FRENCH, "number": "LOB-DE005"}}
    assert errors(**edit(cards=_no_english(languages=two))) == [
        f"print {SET}:46986414:LOB-FR005:common: its number must be LOB-DE005, the number of its first language"]
    yugipedia = _no_english({"source": "yugipedia"}, {"fr": {"number": "LOB-FR005", "source": "yugipedia"}})
    assert errors(**edit(cards=yugipedia)) == []


def test_the_number_of_a_print_with_no_english_printing_is_its_own_sources_first_language():
    # A Portuguese print from YGOJSON keeps its number when Yugipedia's German set list adds a German printing.
    later = {"pt": {**FRENCH, "number": "LOB-PT005"}, "de": {"number": "LOB-DE005", "source": "yugipedia"}}
    portuguese = _no_english({"id": f"{SET}:46986414:LOB-PT005:common", "number": "LOB-PT005", "region": "PT"}, later)
    assert errors(**edit(cards=portuguese)) == []
    alone = _no_english(languages={"fr": {"number": "LOB-FR005", "source": "yugipedia"}})
    assert errors(**edit(cards=alone)) == [
        f"print {SET}:46986414:LOB-FR005:common: has no English printing, so it needs a language from ygojson"]


def test_a_print_with_no_english_printing_holds_no_tcgplayer_product():
    sold = _no_english({"identifiers": {"tcgplayerProductIds": [99]}, "tcgplayer": {"name": "x", "match": "number"}})
    assert errors(**edit(cards=sold)) == [
        f"print {SET}:46986414:LOB-FR005:common: has no English printing, so TCGplayer sells none of it"]

def _ledger_for(sealed=SEALED, cards=CARDS):
    import ids
    return ids.run({k: {} for k in ids.KINDS}, SETS, cards, ARCHETYPES, sealed, ({}, {}), {})[0]


def test_flatten_with_a_ledger_uses_print_uuids():
    before = copy.deepcopy(CARDS)
    ledger = _ledger_for()
    uuids = {e["key"]: e["id"] for e in ledger["prints"].values()}
    out = ygjson.flatten(SETS, CARDS, ARCHETYPES, SEALED, ledger=ledger)
    assert CARDS == before
    assert out["cards"]["46986414"]["prints"] == [uuids[PRINT_A], uuids[PRINT_B]]
    pid = f"{uuids[PRINT_A]}:en:first"
    assert sorted(out["printings"]) == sorted([
        pid, f"{uuids[PRINT_A]}:en:unlimited", f"{uuids[PRINT_B]}:en:unlimited"])
    rec = out["printings"][pid]
    assert rec["id"] == pid and rec["print"] == uuids[PRINT_A]
    assert rec["key"] == f"{PRINT_A}:en:first" and rec["printKey"] == PRINT_A
    old = ygjson.flatten(SETS, CARDS, ARCHETYPES, SEALED)["printings"][f"{PRINT_A}:en:first"]
    assert {k: v for k, v in rec.items() if k not in ("id", "key", "print", "printKey", "uuid", "oracleId")} == \
        {k: v for k, v in old.items() if k not in ("id", "print")}


def test_flatten_puts_uuids_and_oracle_ids_on_every_record():
    import uuid
    ledger = _ledger_for()
    out = ygjson.flatten(SETS, CARDS, ARCHETYPES, SEALED, ledger=ledger)
    card = out["cards"]["46986414"]
    oracle = next(i for i, o in ledger["oracles"].items() if "46986414" in o["cards"])
    assert card["uuid"] == ledger["cards"]["46986414"]["uuid"] and card["oracleId"] == oracle
    assert out["sets"][SET]["uuid"] == ledger["sets"][SET]["uuid"]
    assert out["archetypes"]["dark-magician"]["uuid"] == ledger["archetypes"]["dark-magician"]["uuid"]
    assert out["products"]["lob-booster-pack"]["uuid"] == ledger["sealed"]["lob-booster-pack"]["uuid"]
    for pid, printing in out["printings"].items():
        assert printing["uuid"] == str(uuid.uuid5(ygjson.YGJSON_NAMESPACE, f"printing:{pid}"))
        assert printing["oracleId"] == oracle
    plain = ygjson.flatten(SETS, CARDS, ARCHETYPES, SEALED)
    assert "uuid" not in plain["cards"]["46986414"] and "oracleId" not in next(iter(plain["printings"].values()))


def test_flatten_sealed_contents_point_at_print_uuids():
    sealed = copy.deepcopy(SEALED)
    sealed[SET]["products"][0]["contents"]["cards"] = [{"print": PRINT_A, "count": 1}]
    before = copy.deepcopy(sealed)
    ledger = _ledger_for(sealed)
    out = ygjson.flatten(SETS, CARDS, ARCHETYPES, sealed, ledger=ledger)
    assert sealed == before
    got = out["products"]["lob-booster-pack"]["contents"]["cards"]
    assert got == [{"print": ledger["prints"][got[0]["print"]]["id"], "count": 1}]
    assert ledger["prints"][got[0]["print"]]["key"] == PRINT_A


# --- tighter schemas (#17) ----------------------------------------------------------------------------------------

def _print(cards, **fields):
    cards["046"]["cards"][0]["prints"][0].update(fields)


@pytest.mark.parametrize("change, where", [
    (dict(cards=lambda c: _print(c, tcgplayer={"name": "Dark Magician", "match": "number+rarity "})), "cards/046.json"),
    (dict(cards=lambda c: c["046"]["cards"][0]["names"].update({"xx": "?"})), "cards/046.json"),
    (dict(cards=lambda c: c["046"]["cards"][0].update(linkArrows=["Up"])), "cards/046.json"),
    (dict(cards=lambda c: _print(c, rarity="unknown", id=f"{SET}:46986414:LOB-EN005:unknown")), "cards/046.json"),
    (dict(archetypes=lambda a: a["archetypes"][0].update(names={"en": "Dark Magician", "jp": "?"})), "archetypes.json"),
    (dict(sets=lambda s: s[0].update(parent="Not A Slug")), "sets.json"),
    (dict(sets=lambda s: s[0].update(era="Duel Monsters")), "sets.json"),
    (dict(sealed=lambda s: s[SET]["products"][0].update(category="accessory")), f"sealed/{SET}.json"),
    (dict(sealed=lambda s: s[SET]["products"][0]["contents"].update(pool=[{"set": "LOB"}])), f"sealed/{SET}.json"),
    (dict(sealed=lambda s: s[SET]["products"][0]["contents"].update(cards=[{"print": "Dark Magician"}])),
     f"sealed/{SET}.json"),
    (dict(sealed=lambda s: s[SET]["products"][0]["contents"].update(sealed=[{"product": "LOB Box"}])),
     f"sealed/{SET}.json"),
    (dict(legality=lambda g: g["formats"].append(
        {"id": "rush_duel", "name": "Rush Duel", "source": "https://x", "pool": {"market": "ocg"}})),
     "formats.json"),
])
def test_a_value_outside_the_tighter_schemas_is_a_schema_error(change, where):
    found = errors(**edit(**change))
    assert found and all(e.startswith(f"{where}: ") for e in found), found


def test_an_unknown_rarity_with_its_raw_string_is_valid():
    def unknown(c):
        _print(c, rarity="unknown", rawRarity="New", id=f"{SET}:46986414:LOB-EN005:unknown")
    assert errors(**edit(cards=unknown)) == []


def test_an_archetype_name_must_be_its_english_name():
    docs = edit(archetypes=lambda a: a["archetypes"][0].update(names={"en": "dark magician"}))
    assert errors(**docs) == ["archetypes.json: archetype dark-magician: name 'Dark Magician' is not names.en "
                              "'dark magician'"]


def test_a_set_s_era_must_hold_its_release_date():
    assert errors(**edit(sets=lambda s: s[0].update(era="gx"))) == [
        f"sets.json: set {SET} has era gx, but its release date 2002-03-08 is in dm"]


def test_a_set_without_a_date_takes_its_parent_s_era():
    child = {**copy.deepcopy(SETS[0]), "id": "lob-promo", "name": "LOB Promo", "parent": SET, "era": "gx",
             "releases": [{"language": "en", "name": "LOB Promo"}], "tcgplayerGroupIds": []}
    assert errors(**edit(sets=lambda s: s.append(child))) == [
        "sets.json: set lob-promo has era gx, but its parent's is dm"]
    child["era"] = "dm"
    assert errors(**edit(sets=lambda s: s.append(child))) == []


@pytest.mark.parametrize("change, label", [
    (dict(sets=lambda s: s[0].update(name="Legend of Blue Eyes  White Dragon")), f"sets.json: set {SET}"),
    (dict(cards=lambda c: c["046"]["cards"][0]["names"].update(es="Mago Oscuro ")), "card 46986414 (es)"),
    (dict(archetypes=lambda a: a["archetypes"][0].update(name=" Dark Magician")), "archetypes.json: archetype dark-magician"),
    (dict(sealed=lambda s: s[SET]["products"][0].update(name="LOB\tBooster Pack")), f"sealed/{SET}.json: lob-booster-pack"),
])
def test_a_name_with_a_stray_space_is_an_error(change, label):
    found = errors(**edit(**change))
    assert any(e.startswith(label) and "leading, trailing or doubled space" in e for e in found), found


def test_a_japanese_name_keeps_its_ideographic_spaces():
    name = "ユベル－Ｄａｓ　Ａｂｓｃｈｅｕｌｉｃｈ　Ｒｉｔｔｅｒ"
    assert ygjson.clean_name(name) == name
    assert errors(**edit(cards=lambda c: c["046"]["cards"][0]["names"].update(ja=name))) == []


@pytest.mark.parametrize("raw, clean", [
    ("Crossover Breakers  - Booster Pack", "Crossover Breakers - Booster Pack"),
    (" Mago Oscuro \n", "Mago Oscuro"),
])
def test_clean_name(raw, clean):
    assert ygjson.clean_name(raw) == clean


def test_clean_archetype_name_drops_a_leaked_template_key():
    assert ygjson.clean_archetype_name("| supports_archetypes    Power Patron") == "Power Patron"
    assert ygjson.clean_archetype_name("Power Patron") == "Power Patron"
    assert ygjson.clean_archetype_name('"C"') == '"C"'


@pytest.mark.parametrize("a, b", [
    ("Magician&apos;s Force", "Magician’s Force"),
    ("Magician's  Force", "magician's force"),
    ("Yu-Gi-Oh! 5D's", "yu gi oh 5d s"),
    ("  Dark Crisis ", "Dark Crisis"),
])
def test_normalise_unifies_case_apostrophes_and_punctuation(a, b):
    assert ygjson.normalise(a) == ygjson.normalise(b)


def test_normalise_keeps_different_words_apart():
    assert ygjson.normalise("Dark Crisis") != ygjson.normalise("Dark Crisis 2")


def test_fold_name_folds_case_apostrophes_and_spaces_but_keeps_punctuation():
    assert ygjson.fold_name("  Magician’s   FORCE ") == "magician's force"
    assert ygjson.fold_name("Yu-Gi-Oh! 5D's") != ygjson.fold_name("Yu Gi Oh 5D's")


def test_card_text_needs_an_effect_or_a_pendulum_effect_and_allows_a_yugipedia_source():
    ok = edit(cards=lambda c: c["046"]["cards"][0].update(text={
        "en": {"flavorText": "a"}, "fr": {"pendulumEffect": "b", "source": "yugipedia"}}))
    assert errors(**ok) == []
    for bad in ({"en": {}}, {"en": {"flavorText": ""}}, {"xx": {"flavorText": "a"}},
                {"en": {"flavorText": "a", "source": "x"}}):
        assert errors(**edit(cards=lambda c, bad=bad: c["046"]["cards"][0].update(text=bad)))


def test_validate_refuses_a_set_whose_first_release_is_not_english():
    fr = {"language": "fr", "name": "Legende"}
    out = errors(**edit(sets=lambda s: s[0].update(releases=[fr, s[0]["releases"][0]])))
    assert out == [f"sets.json: set {SET} must list its English release first"]


def test_validate_refuses_two_releases_in_one_language():
    fr = {"language": "fr", "name": "Legende"}
    out = errors(**edit(sets=lambda s: s[0]["releases"].extend([fr, dict(fr)])))
    assert out == [f"sets.json: set {SET} has two fr releases"]


def test_sync_playability_handles_match_winners_biko_illegal_ids_and_keep_illegal():
    # Match winner with "the controller of this card wins the Match" + Konami biko remark -> not tournament legal
    wcs = {"id": "501000000", "kind": "monster", "tcgDate": "2008-08-10", "prints": [],
           "text": {"en": {"effect": "If this card attacks directly, the controller of this card wins the Match."}}}
    ygjson.sync_playability(wcs, cannot_use_in_official_duels=True)
    assert wcs["isMatchWinner"] is True and wcs["isPhysical"] is True and wcs["isTournamentLegal"] is False
    assert wcs["games"] == ["paper"]
    # Later stage (import_ocg) calling keep_illegal=True preserves Konami biko illegality
    ygjson.sync_playability(wcs, keep_illegal=True)
    assert wcs["isTournamentLegal"] is False

    # Victory Dragon is the only tournament-legal Match Winner; WCS match winners are not tournament legal
    vd = {"id": "44910027", "kind": "monster", "tcgDate": "2007-01-01", "prints": [],
          "text": {"en": {"effect": "If this card attacks your opponent directly, you win the Match."}}}
    ygjson.sync_playability(vd)
    assert vd["isMatchWinner"] is True and vd["isTournamentLegal"] is True
    wcs = {"id": "501000002", "kind": "monster", "tcgDate": "2005-08-07", "prints": [],
           "text": {"en": {"effect": "If this card attacks your opponent directly, you win the Match."}}}
    ygjson.sync_playability(wcs)
    assert wcs["isMatchWinner"] is True and wcs["isTournamentLegal"] is False

    # Digital-only card becoming physical after OCG import (was_physical=False -> True flips to legal)
    ocg = {"id": "999999", "kind": "monster", "prints": [], "text": {"en": {"effect": "Normal."}}}
    ygjson.sync_playability(ocg, digital_games=("master_duel",))
    assert ocg["isPhysical"] is False and ocg["isTournamentLegal"] is False and ocg["games"] == ["master_duel"]
    ocg["ocgDate"] = "2026-10-01"
    ygjson.sync_playability(ocg, keep_illegal=True)
    assert ocg["isPhysical"] is True and ocg["isTournamentLegal"] is True and ocg["games"] == ["paper", "master_duel"]

    # Hardcoded 1-of-1 gifts & illegal text
    for cid, text in (("68811206", "Normal."), ("20240828", "Normal."), ("111000561", "This card cannot be used in a Duel.")):
        c = {"id": cid, "kind": "monster", "tcgDate": "2005-01-01", "prints": [], "text": {"en": {"effect": text}}}
        ygjson.sync_playability(c)
        assert c["isPhysical"] is True and c["isTournamentLegal"] is False


def test_validate_catches_playability_and_format_pool_invariants():
    bad_paper = edit(cards=lambda c: c["046"]["cards"][0].update(isPhysical=False, isTournamentLegal=False, games=["paper"]))
    assert any("disagrees with isPhysical=False" in e for e in errors(**bad_paper))

    bad_token = edit(cards=lambda c: c["046"]["cards"][0].update(kind="token", isTournamentLegal=True))
    assert any("token cannot be tournament legal" in e for e in errors(**bad_token))

    bad_mw = edit(cards=lambda c: c["046"]["cards"][0].update(isMatchWinner=True, isTournamentLegal=True))
    assert any("match winner cannot be tournament legal" in e for e in errors(**bad_mw))

    bad_derive = edit(legality=lambda g: g["formats"].append(
        {"id": "traditional", "name": "Traditional", "source": "https://x", "derivesFrom": "ocg",
         "pool": {"market": "tcg"}}))
    assert any("derivesFrom ocg" in e for e in errors(**bad_derive))

    bad_derived_event = edit(legality=lambda g: (
        g["formats"].append({"id": "traditional", "name": "Traditional", "source": "https://x",
                             "derivesFrom": "tcg", "pool": {"market": "tcg"}}),
        g["events"].append({"card": "46986414", "format": "traditional", "status": "limited",
                            "effective": "2026-01-01", "source": "yugipedia"}),
    ))
    assert any("event for derived format traditional" in e for e in errors(**bad_derived_event))

    bad_exclude = edit(legality=lambda g: g["formats"][0]["pool"].update(excludePrintSets=["no-such-set"]))
    assert any("excludePrintSets names unknown set no-such-set" in e for e in errors(**bad_exclude))

    bad_exclude_card = edit(legality=lambda g: g["formats"][0]["pool"].update(excludeCards=["99999999"]))
    assert any("excludeCards names unknown card 99999999" in e for e in errors(**bad_exclude_card))


def test_flatten_emits_evaluated_legalities_when_legality_is_passed():
    out = ygjson.flatten(SETS, CARDS, ARCHETYPES, SEALED, legality={"formats": ALL_FORMATS, "events": LEGALITY["events"]},
                         as_of="2026-11-28")
    assert out["cards"]["46986414"]["legalities"] == {
        "tcg": "limited", "ocg": "not_legal", "traditional": "limited",
        "goat": "legal", "edison": "legal", "speed_duel": "not_legal", "master_duel": "not_legal",
    }


def test_validate_enforces_region_consistency_and_language_alignment():
    # Region must match region_of(number)
    wrong_region = edit(cards=lambda c: _print(c, number="IOC-SE1", region="SE", id=f"{SET}:46986414:IOC-SE1:ultra_rare"))
    assert any("region is 'SE', expected None" in e for e in errors(**wrong_region))

    # Non-English regions cannot be emitted as English prints
    for num, reg in (("OP07-PT005", "PT"), ("WJMP-JP018", "JP"), ("TFK-SP001", "SP")):
        bad = edit(cards=lambda c, num=num, reg=reg: _print(
            c, number=num, region=reg, id=f"{SET}:46986414:{num}:ultra_rare"))
        assert any(f"region '{reg}' disagrees with language 'en'" in e for e in errors(**bad))

    # Non-English language entry with mismatched region
    bad_fr = edit(cards=_french({"number": "LOB-EN005"}))
    assert any("region 'EN' disagrees with language 'fr'" in e for e in errors(**bad_fr))

    # OCG set region mismatch
    def add_ocg(s):
        s.append({"id": "ocg-jp", "code": "OCG", "name": "OCG Set (OCG-JP)", "market": "ocg", "type": "booster",
                  "editions": ["standard"], "source": "yugipedia",
                  "releases": [{"language": "ja", "name": "OCG Set"}]})

    def add_ocg_print(c):
        c["046"]["cards"][0]["prints"].append(
            {"id": "ocg-jp:46986414:OCG-KR001:rare", "set": "ocg-jp", "number": "OCG-KR001", "region": "KR",
             "rarity": "rare", "source": "yugipedia"})

    assert any("region 'KR' disagrees with language 'ja'" in e for e in errors(**edit(sets=add_ocg, cards=add_ocg_print)))

    # Documented Konami allowlist exceptions pass
    potd = {**copy.deepcopy(SETS[0]), "id": "power-of-the-duelist", "code": "POTD", "name": "Power of the Duelist",
            "tcgplayerGroupIds": []}
    wcs_ae = {"id": "yu-gi-oh-world-championship-2015-attendance-cards-ae", "code": "2015",
              "name": "WCS 2015 Attendance Cards (OCG-AE)", "market": "ocg", "type": "promo",
              "editions": ["standard"], "source": "yugipedia",
              "releases": [{"language": "en-AE", "name": "WCS 2015"}]}
    allow_sets = edit(
        sets=lambda s: s.extend([potd, wcs_ae]),
        cards=lambda c: c["046"]["cards"][0]["prints"].extend([
            {"id": "power-of-the-duelist:46986414:POTD-EN001:rare", "set": "power-of-the-duelist",
             "number": "POTD-EN001", "region": "EN", "rarity": "rare",
             "languages": {"es": {"number": "POTD-EN001", "source": "ygojson"}}},
            {"id": "yu-gi-oh-world-championship-2015-attendance-cards-ae:46986414:2015-JPP01:secret_rare",
             "set": "yu-gi-oh-world-championship-2015-attendance-cards-ae",
             "number": "2015-JPP01", "region": "JP", "rarity": "secret_rare", "source": "yugipedia"},
        ]),
    )
    assert errors(**allow_sets) == []


def test_artwork_and_cardmarket_validation():
    img = {"id": 46986414, "card": "https://example.com/1.jpg",
           "small": "https://example.com/1s.jpg", "art": "https://example.com/1c.jpg"}

    # Unknown artworkId fails
    def bad_art(c):
        c["046"]["cards"][0]["images"] = [dict(img)]
        c["046"]["cards"][0]["prints"][0]["artworkId"] = 99999999

    assert any("artworkId 99999999 is not in card 46986414 images" in e for e in errors(**edit(cards=bad_art)))

    # Conflicting konamiIllustrationId between print and image fails
    def bad_ciid(c):
        c["046"]["cards"][0]["images"] = [{**img, "konamiIllustrationId": 1}]
        c["046"]["cards"][0]["prints"][0]["artworkId"] = 46986414
        c["046"]["cards"][0]["prints"][0]["konamiIllustrationId"] = 2

    assert any("links to ciid 1, not 2" in e for e in errors(**edit(cards=bad_ciid)))

    # Duplicate cardmarketProductId across print and sealed product fails
    def dup_cm_print(c):
        c["046"]["cards"][0]["prints"][0]["identifiers"]["cardmarketProductId"] = 555

    def dup_cm_sealed(s):
        s[SET]["products"][0]["identifiers"]["cardmarketProductId"] = 555

    assert any(
        "Cardmarket product 555" in e
        for e in errors(**edit(cards=dup_cm_print, sealed=dup_cm_sealed))
    )

    # Duplicate cardmarketMetacardId across cards fails
    def dup_meta(c):
        c["046"]["cards"][0]["identifiers"]["cardmarketMetacardId"] = 1234
        second = copy.deepcopy(c["046"]["cards"][0])
        second["id"] = "46986415"
        second["passcode"] = 46986415
        second["prints"] = []
        second["isPhysical"] = False
        second["isTournamentLegal"] = False
        second["games"] = []
        second.pop("tcgDate", None)
        c["046"]["cards"].append(second)

    assert any("Cardmarket metacard 1234" in e for e in errors(**edit(cards=dup_meta)))


def test_card_hygiene_flavor_text_wikitext_and_maliss():
    # Normal monster with effect instead of flavorText fails
    bad_norm = edit(cards=lambda c: c["046"]["cards"][0].update(text={"en": {"effect": "Lore."}}))
    assert any("Normal monster must store lore in flavorText" in e for e in errors(**bad_norm))

    # Normal monster with hasEffect=True fails
    bad_has_eff = edit(cards=lambda c: c["046"]["cards"][0].update(hasEffect=True))
    assert any("Normal monster cannot have hasEffect=True" in e for e in errors(**bad_has_eff))

    # Wikitext leaks are rejected
    for leaked in ("''Italic lore.''", "See [[Dark Magician]]", "{{Card}}", "Trailing }}", "Line<br />break",
                   "Note<ref>1</ref>", "Hidden<!-- c -->"):
        bad = edit(cards=lambda c, t=leaked: c["046"]["cards"][0].update(text={"en": {"flavorText": t}}))
        assert any("wikitext markup" in e for e in errors(**bad)), leaked

    # Maliss angle-bracket names (<C>, <P>, <Q>) are NOT flagged as wikitext
    maliss = edit(cards=lambda c: c["046"]["cards"][0].update(
        frame="effect", monsterType="Cyberse", hasEffect=True, typeline=["Cyberse", "Effect"], subtypes=["Effect"],
        text={"en": {"effect": 'You can banish 1 "Maliss <C> GWC-06" or "Maliss <P> White Rabbit" from your GY.'}},
    ))
    assert errors(**maliss) == []


def test_card_hygiene_type_separation_unknown_stats_typeline_and_rulings():
    # Spell with monsterType instead of spellTrapSubtype fails
    def as_spell(c, **over):
        card = c["046"]["cards"][0]
        for k in ("attribute", "monsterType", "level", "atk", "def", "typeline", "subtypes", "abilities"):
            card.pop(k, None)
        card.update(kind="spell", frame="spell", hasEffect=True, text={"en": {"effect": "Draw 2 cards."}}, **over)

    assert errors(**edit(cards=lambda c: as_spell(c, spellTrapSubtype="Normal"))) == []
    assert errors(**edit(cards=lambda c: as_spell(c, monsterType="Normal")))
    assert any("spell must have spellTrapSubtype" in e for e in errors(**edit(cards=lambda c: as_spell(c))))

    # Skill with skillCharacter passes; Skill with monsterType fails
    def as_skill(c, **over):
        card = c["046"]["cards"][0]
        for k in ("attribute", "monsterType", "level", "atk", "def", "typeline", "subtypes", "abilities", "passcode"):
            card.pop(k, None)
        card.update(kind="skill", frame="skill", hasEffect=True, isTournamentLegal=False,
                    text={"en": {"effect": "Flip this card over."}}, **over)

    assert errors(**edit(cards=lambda c: as_skill(c, skillCharacter="Yami Yugi"))) == []
    assert any("skill must declare skillCharacter" in e for e in errors(**edit(cards=lambda c: as_skill(c))))

    # Unknown ATK/DEF mutual exclusion & Link defUnknown refusal
    def unknown_atk_def(c):
        card = c["046"]["cards"][0]
        card.pop("atk")
        card.pop("def")
        card.update(atkUnknown=True, defUnknown=True)

    assert errors(**edit(cards=unknown_atk_def)) == []
    assert any("both atk and atkUnknown" in e for e in errors(**edit(
        cards=lambda c: c["046"]["cards"][0].update(atkUnknown=True))))

    # Typeline / subtypes / abilities / isTuner consistency
    bad_tuner = edit(cards=lambda c: c["046"]["cards"][0].update(
        frame="fusion", typeline=["Zombie", "Fusion", "Tuner"], subtypes=["Fusion"], abilities=["Tuner"], isTuner=False,
    ))
    assert any("isTuner=False disagrees with typeline" in e for e in errors(**bad_tuner))

    # Rulings must match identifiers.konamiId
    with_kid = edit(cards=lambda c: c["046"]["cards"][0]["identifiers"].update(konamiId=4041))
    assert any("rulings" in e for e in errors(**with_kid))
    with_rulings = edit(cards=lambda c: (
        c["046"]["cards"][0]["identifiers"].update(konamiId=4041),
        c["046"]["cards"][0].update(rulings=ygjson.rulings_for(4041)),
    ))
    assert errors(**with_rulings) == []


def test_parse_always_treated_as_and_sync_card_mechanics():
    assert ygjson.parse_always_treated_as('(This card\'s name is always treated as "Umi".)') == ("Umi", [])
    assert ygjson.parse_always_treated_as(
        '(This card is also always treated as "Legendary Dragon Timaeus".)'
    ) == ("Legendary Dragon Timaeus", [])
    assert ygjson.parse_always_treated_as(
        '(This card is always treated as an "Archfiend" card.)'
    ) == (None, ["Archfiend"])
    assert ygjson.parse_always_treated_as(
        '(This card is always treated as an "X-Saber" and "Umi" card.)'
    ) == (None, ["X-Saber", "Umi"])
    assert ygjson.parse_always_treated_as(
        '(This card is always treated as a card "Fur Hire".)'
    ) == (None, ["Fur Hire"])
    assert ygjson.parse_always_treated_as(
        "(This card's original Level is always treated as 12.)"
    ) == (None, [])

    # Normal Monster archetype condition in flavorText (Summoned Skull)
    skull = {
        "kind": "monster", "frame": "normal", "monsterType": "Fiend", "typeline": ["Fiend", "Normal"],
        "hasEffect": True, "isTuner": False, "identifiers": {"ygoprodeckId": 70781052, "konamiId": 4027},
        "text": {"en": {"flavorText": 'A fiend.\n\n(This card is always treated as an "Archfiend" card.)'}},
    }
    ygjson.sync_card_mechanics(skull)
    assert skull["subtypes"] == ["Normal"] and "abilities" not in skull
    assert skull["hasEffect"] is False and skull["isTuner"] is False
    assert skull["treatedAsArchetypes"] == ["Archfiend"]
    assert skull["rulings"] == ygjson.rulings_for(4027)

    # Fusion Tuner (Sea Monster of Theseus)
    theseus = {
        "kind": "monster", "frame": "fusion", "monsterType": "Zombie",
        "typeline": ["Zombie", "Fusion", "Tuner"], "hasEffect": False, "isTuner": False,
        "identifiers": {"ygoprodeckId": 96334243},
    }
    ygjson.sync_card_mechanics(theseus)
    assert theseus["subtypes"] == ["Fusion"] and theseus["abilities"] == ["Tuner"]
    assert theseus["isTuner"] is True and theseus["hasEffect"] is False


