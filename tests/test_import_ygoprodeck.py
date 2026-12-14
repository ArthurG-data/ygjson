import collections

import pytest

import import_ygoprodeck as imp
import ygjson

ERAS = [{"code": "dm", "name": "Duel Monsters", "mechanic": "Fusion", "from": "2002-03-08", "to": "2005-05-31"},
        {"code": "gx", "name": "GX", "mechanic": "Fusion", "from": "2005-06-01"}]
LOB = "Legend of Blue Eyes White Dragon"
LOB_ID = "legend-of-blue-eyes-white-dragon"


def raw_card(**over):
    card = {"id": 46986414, "name": "Dark Magician", "type": "Normal Monster", "frameType": "normal",
            "race": "Spellcaster", "attribute": "DARK", "level": 7, "atk": 2500, "def": 2100,
            "typeline": ["Spellcaster", "Normal"], "misc_info": [{"konami_id": 4041, "has_effect": 0,
                                                                 "tcg_date": "2002-03-08"}],
            "card_images": [{"id": 46986414, "image_url": "https://x/c.jpg", "image_url_small": "https://x/s.jpg",
                             "image_url_cropped": "https://x/a.jpg"}],
            "card_sets": [{"set_name": LOB, "set_code": "LOB-EN005", "set_rarity": "Ultra Rare"}]}
    card.update(over)
    return card


@pytest.mark.parametrize("name, kind", [
    ("Structure Deck: Dragunity Legion", "structure_deck"),
    ("Starter Deck: Kaiba", "starter_deck"),
    ("Yugi's Starter", "starter_deck"),
    ("2014 Mega-Tins", "tin"),
    ("2013 Collectible Tins Wave 1", "tin"),
    ("Absolute Powerforce: Special Edition", "special_edition"),
    ("Crossed Souls: Advance Edition", "special_edition"),
    ("Premiere Sneak Peek Participation Card", "sneak_peek"),
    ("Duel Terminal 7a", "duel_terminal"),
    ("Speed Duel: Battle City Box", "speed_duel"),
    ("Yu-Gi-Oh! 5D's Tag Force 5 Promotional Cards", "promo"),
    ("Shonen Jump Championship Prize Card", "promo"),
    ("Legendary Collection", "box_set"),
    ("Duelist Pack Mega Pack", "box_set"),
    ("Destiny Soldier", "booster"),  # "tin" inside a word is not a tin
    (LOB, "booster"),
])
def test_set_type_rules(name, kind):
    assert imp.set_type(name) == kind


def test_editions_placeholder():
    assert imp.set_editions("Limited Edition 1") == ["limited"]
    assert imp.set_editions(LOB) == ["unlimited"]


def test_era_of():
    assert imp.era_of("2002-03-08", ERAS) == "dm"
    assert imp.era_of("2024-01-01", ERAS) == "gx"
    assert imp.era_of("2001-01-01", ERAS) is None
    assert imp.era_of(None, ERAS) is None


def test_card_kind_level_and_rank():
    card = imp.card_entry(raw_card())
    assert (card["kind"], card["level"], card["attribute"], card["passcode"], card["isTuner"]) == ("monster", 7, "dark", 46986414, False)
    assert card["identifiers"] == {"ygoprodeckId": 46986414, "konamiId": 4041}
    assert card["tcgDate"] == "2002-03-08" and card["hasEffect"] is False
    assert card["images"] == [{"id": 46986414, "card": "https://x/c.jpg", "small": "https://x/s.jpg", "art": "https://x/a.jpg"}]

    xyz = imp.card_entry(raw_card(type="XYZ Monster", frameType="xyz", level=4))
    assert xyz["rank"] == 4 and "level" not in xyz
    xyz_p = imp.card_entry(raw_card(type="XYZ Pendulum Effect Monster", frameType="xyz_pendulum", level=3, scale=2))
    assert xyz_p["rank"] == 3 and xyz_p["scale"] == 2

    link = imp.card_entry(raw_card(type="Link Monster", frameType="link", level=None, linkval=2, linkmarkers=["Top"], **{"def": None}))
    assert link["linkRating"] == 2 and link["linkArrows"] == ["Top"] and "level" not in link and "def" not in link

    assert imp.card_entry(raw_card(type="Spell Card", frameType="spell", race="Normal"))["kind"] == "spell"
    assert imp.card_entry(raw_card(type="Trap Card", frameType="trap", race="Normal"))["kind"] == "trap"
    assert imp.card_entry(raw_card(type="Token", frameType="token"))["kind"] == "token"
    assert imp.card_entry(raw_card(type="Skill Card", frameType="skill", race="Yami Yugi"))["kind"] == "skill"
    assert imp.card_entry(raw_card(type="Tuner Monster", frameType="effect",
                                   typeline=["Spellcaster", "Tuner", "Effect"]))["isTuner"] is True


def test_no_passcode_above_100_million_and_unknown_atk_is_absent():
    card = imp.card_entry(raw_card(id=149694341, atk=-1, **{"def": -1}))
    assert "passcode" not in card and "atk" not in card and "def" not in card
    assert card["atkUnknown"] is True and card["defUnknown"] is True
    assert imp.card_entry(raw_card(atk=0))["atk"] == 0


def test_empty_typeline_token_is_dropped():
    assert "typeline" not in imp.card_entry(raw_card(typeline=[""]))


def test_duplicate_print_rows_are_skipped_and_counted():
    rows = [{"set_name": LOB, "set_code": "LOB-EN005", "set_rarity": "Ultra Rare"},
            {"set_name": LOB, "set_code": "LOB-EN005", "set_rarity": "Ultra Rare"},
            {"set_name": LOB, "set_code": "LOB-EN005", "set_rarity": "Starfoil"},
            {"set_name": LOB, "set_code": "LOB-EN005", "set_rarity": "Starfoil Rare"}]
    prints, duplicates, unknown = imp.build_prints(raw_card(card_sets=rows), {LOB: LOB_ID})
    assert duplicates == 2 and unknown == []
    assert [p["rarity"] for p in prints] == ["starfoil_rare", "ultra_rare"]
    assert prints[1] == {"id": f"{LOB_ID}:46986414:LOB-EN005:ultra_rare", "set": LOB_ID, "number": "LOB-EN005",
                         "region": "EN", "rarity": "ultra_rare"}


def test_unknown_rarity_keeps_the_raw_string():
    rows = [{"set_name": LOB, "set_code": "LOB-001", "set_rarity": "New"}]
    (p,), duplicates, unknown = imp.build_prints(raw_card(card_sets=rows), {LOB: LOB_ID})
    assert p["rarity"] == "unknown" and p["rawRarity"] == "New" and "region" not in p
    assert p["id"] == f"{LOB_ID}:46986414:LOB-001:unknown" and unknown == ["New"]
    assert imp.review_body(collections.Counter(["New", "New", "2"]), 3) == {
        "unknown": [{"rarity": "New", "prints": 2}, {"rarity": "2", "prints": 1}], "duplicateRows": 3}


def test_a_placeholder_set_number_is_no_number():
    rows = [{"set_name": LOB, "set_code": "MF03-EN0??", "set_rarity": "Common"}]
    (p,), _, _ = imp.build_prints(raw_card(card_sets=rows), {LOB: LOB_ID})
    assert "number" not in p and p["id"] == f"{LOB_ID}:46986414::common"


def test_sets_code_dates_art_and_slug_collisions():
    cards = [raw_card(card_sets=[
        {"set_name": LOB, "set_code": "LOB-EN005", "set_rarity": "Common"},
        {"set_name": "Unlisted Set", "set_code": "UNL-EN001", "set_rarity": "Common"},
        {"set_name": "Unlisted Set", "set_code": "UNL-EN002", "set_rarity": "Common"},
        {"set_name": "Tag Force 5 Promotional Cards", "set_code": "TF05-EN001", "set_rarity": "Common"},
        {"set_name": "Tag Force 5 promotional cards", "set_code": "TF05-EN002", "set_rarity": "Common"}])]
    listed = [{"set_name": LOB, "set_code": "LOB", "tcg_date": "2002-03-08", "set_image": "https://x/LOB.jpg"},
              {"set_name": "Listed Only", "set_code": "LO"}]
    sets, ids = imp.build_sets(cards, listed, ERAS, [])
    by_id = {s["id"]: s for s in sets}
    assert [s["id"] for s in sets] == sorted(by_id) and len(sets) == 5
    lob = by_id[LOB_ID]
    assert (lob["code"], lob["era"], lob["type"], lob["source"]) == ("LOB", "dm", "booster", "ygoprodeck")
    assert "editions" not in lob  # YGOPRODeck states none: import_yugipedia and import_tcgcsv do
    assert lob["releases"] == [{"language": "en", "name": LOB, "releaseDate": "2002-03-08",
                                "keyArt": {"url": "https://x/LOB.jpg", "source": "https://ygoprodeck.com/sets/LOB"}}]
    assert by_id["unlisted-set"]["code"] == "UNL" and "era" not in by_id["unlisted-set"]
    assert "keyArt" not in by_id["listed-only"]["releases"][0]
    assert ids["Tag Force 5 Promotional Cards"] == "tag-force-5-promotional-cards"
    assert ids["Tag Force 5 promotional cards"] == "tag-force-5-promotional-cards-2"
    assert imp.collisions(ids) == {"tag-force-5-promotional-cards": ["Tag Force 5 Promotional Cards", "Tag Force 5 promotional cards"]}


def test_a_set_alias_is_not_written_and_its_prints_land_in_the_owner():
    cards = [raw_card(card_sets=[
        {"set_name": LOB, "set_code": "LOB-EN005", "set_rarity": "New artwork"},
        {"set_name": "LOB Second Name", "set_code": "LOB-EN005", "set_rarity": "Ultra Rare"}])]
    aliases = {"lob-second-name": {"set": LOB_ID, "why": "test"}}
    sets, ids = imp.build_sets(cards, [], ERAS, [], aliases)
    assert [s["id"] for s in sets] == [LOB_ID]
    assert ids == {LOB: LOB_ID, "LOB Second Name": LOB_ID}
    prints, _, _ = imp.build_prints(cards[0], ids)
    assert [p["id"] for p in prints] == [f"{LOB_ID}:46986414:LOB-EN005:ultra_rare", f"{LOB_ID}:46986414:LOB-EN005:unknown"]


def test_a_set_alias_whose_owner_is_missing_fails():
    with pytest.raises(ValueError, match="owner nowhere is not a set"):
        imp.build_sets([raw_card()], [], ERAS, [], {"x": {"set": "nowhere", "why": "test"}})


def test_a_language_set_alias_omits_the_set_and_drops_its_prints():
    por = "OTS Tournament Pack 7 (POR)"
    cards = [raw_card(card_sets=[
        {"set_name": LOB, "set_code": "LOB-EN005", "set_rarity": "Ultra Rare"},
        {"set_name": por, "set_code": "OP07-PT005", "set_rarity": "Ultra Rare"}])]
    aliases = {"ots-tournament-pack-7-por": {"set": LOB_ID, "language": "pt", "why": "POR twin"}}
    sets, ids = imp.build_sets(cards, [{"set_name": por, "set_code": "OP07"}], ERAS, [], aliases)
    assert [s["id"] for s in sets] == [LOB_ID]
    assert ids == {LOB: LOB_ID}
    prints, duplicates, unknown = imp.build_prints(cards[0], ids)
    assert [p["id"] for p in prints] == [f"{LOB_ID}:46986414:LOB-EN005:ultra_rare"]
    assert duplicates == 0 and unknown == []


def test_rerun_keeps_what_later_tools_added_to_a_set():
    listed = [{"set_name": LOB, "set_code": "LOB", "tcg_date": "2002-03-08"}]
    first, _ = imp.build_sets([raw_card()], listed, ERAS, [])
    first[0].update({"identifiers": {"yugipediaId": 99, "ygojsonId": "stale"}, "type": "special_edition",
                     "editions": ["first", "unlimited"], "parent": "p", "series": "Core Booster",
                     "tcgplayerGroupIds": [7], "code": "STALE"})
    first[0]["releases"][0]["keyArt"] = {"url": "https://y/a.jpg", "source": "https://y"}
    second, _ = imp.build_sets([raw_card()], listed, ERAS, first)
    s = second[0]
    assert s["identifiers"] == {"yugipediaId": 99} and s["type"] == "special_edition"
    assert s["parent"] == "p" and s["series"] == "Core Booster"
    assert "editions" not in s  # stated afresh on every run, so a guess or a price an earlier run saw cannot stay
    assert s["tcgplayerGroupIds"] == [7] and s["code"] == "LOB"  # code is this tool's
    assert s["releases"][0]["keyArt"]["url"] == "https://y/a.jpg"  # no set_image here, so the other tool's art stays


def test_rerun_keeps_what_later_tools_added_to_a_card_and_its_prints():
    set_ids = {LOB: LOB_ID}
    files, counts = imp.build_cards([raw_card()], set_ids, {}, {})
    assert list(files) == ["046"] and counts["duplicates"] == 0
    card = files["046"]["cards"][0]
    card["names"]["fr"] = "Magicien Sombre"
    card["identifiers"].update({"ygojsonId": "stale", "yugipediaIds": [5]})
    card["prints"][0].update({"identifiers": {"tcgplayerProductIds": [10]}, "tcgplayer": {"name": "x", "match": "number"},
                              "editions": ["first"]})
    again, _ = imp.build_cards([raw_card()], set_ids, {}, files)
    c = again["046"]["cards"][0]
    assert c["names"] == {"en": "Dark Magician", "fr": "Magicien Sombre"}
    assert c["identifiers"] == {"ygoprodeckId": 46986414, "konamiId": 4041, "yugipediaIds": [5]}
    assert c["prints"][0]["identifiers"] == {"tcgplayerProductIds": [10]}
    assert c["prints"][0]["tcgplayer"] == {"name": "x", "match": "number"} and c["prints"][0]["editions"] == ["first"]


def test_a_carried_print_keeps_the_editions_it_had_and_its_sets_when_it_had_none_of_its_own():
    set_ids = {LOB: LOB_ID}
    two = raw_card(card_sets=[{"set_name": LOB, "set_code": "LOB-EN005", "set_rarity": "Ultra Rare"},
                              {"set_name": LOB, "set_code": "LOB-EN005", "set_rarity": "Common"}])
    files, _ = imp.build_cards([two], set_ids, {}, {})
    own, inherits = files["046"]["cards"][0]["prints"]
    own["editions"] = ["first"]
    again, _ = imp.build_cards([two], set_ids, {}, files, set_editions={LOB_ID: ["first", "unlimited"]})
    own, inherits = again["046"]["cards"][0]["prints"]
    # import_tcgcsv takes the editions off again where its prices settle them, or where they are the set's
    assert own["editions"] == ["first"] and inherits["editions"] == ["first", "unlimited"]
    fresh, _ = imp.build_cards([two], set_ids, {}, {}, set_editions={LOB_ID: ["first", "unlimited"]})
    assert all("editions" not in p for p in fresh["046"]["cards"][0]["prints"])  # no earlier print, nothing to keep


def _old_card(cid, prints=()):
    return {"3": {"cards": [{"id": cid, "name": "Gone", "prints": list(prints)}]}}


def test_a_card_ygoprodeck_dropped_leaves_the_data():
    files, _ = imp.build_cards([raw_card()], {LOB: LOB_ID}, {}, _old_card("101403001"))
    assert [c["id"] for b in files.values() for c in b["cards"]] == ["46986414"]


def test_a_deck_list_placeholder_is_not_a_card():
    placeholder = raw_card(id=149694341, name="???", type="Spell Card", frameType="spell", card_sets=[],
                           ygoprodeck_url="https://ygoprodeck.com/card/placeholder-15961")
    files, _ = imp.build_cards([raw_card(), placeholder], {LOB: LOB_ID}, {}, {})
    assert [c["id"] for b in files.values() for c in b["cards"]] == ["46986414"]
    assert not imp.is_placeholder(raw_card(ygoprodeck_url="https://ygoprodeck.com/card/dark-magician-4003"))


def test_a_bucket_left_with_no_card_is_deleted(tmp_path):
    (tmp_path / "149.json").write_text('{"cards": [{"id": "149694341"}]}')
    files, _ = imp.build_cards([raw_card()], {LOB: LOB_ID}, {}, {})
    imp.write_cards(files, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["046.json"]


def test_a_dropped_card_holding_a_tcgplayer_print_stays():
    prints = [{"id": "s:101403001:X-EN001:rare", "set": "s", "source": "tcgplayer"}]
    files, _ = imp.build_cards([raw_card()], {LOB: LOB_ID}, {}, _old_card("101403001", prints))
    assert "101403001" in [c["id"] for b in files.values() for c in b["cards"]]


def test_cards_are_bucketed_and_sorted_by_numeric_id():
    cards = [raw_card(id=100), raw_card(id=46986414), raw_card(id=9), raw_card(id=1_000_000)]
    files, _ = imp.build_cards(cards, {LOB: LOB_ID}, {}, {})
    assert list(files) == ["000", "001", "046"]
    assert [c["id"] for c in files["000"]["cards"]] == ["9", "100"]


def test_archetype_slugs_collide_deterministically_and_reruns_keep_names():
    cards = [raw_card(archetype="D/D"), raw_card(id=2, archetype="D.D."), raw_card(id=3)]
    arch, slugs = imp.build_archetypes(cards, ["Foo", "foo"], {})
    assert slugs == {"D.D.": "d-d", "D/D": "d-d-2", "Foo": "foo", "foo": "foo-2"}
    assert [a["slug"] for a in arch["archetypes"]] == ["d-d", "d-d-2", "foo", "foo-2"]
    assert imp.collisions(slugs) == {"d-d": ["D.D.", "D/D"], "foo": ["Foo", "foo"]}
    files, _ = imp.build_cards(cards, {LOB: LOB_ID}, slugs, {})
    by_id = {c["id"]: c for body in files.values() for c in body["cards"]}
    assert by_id["46986414"]["archetypes"] == ["d-d-2"] and by_id["2"]["archetypes"] == ["d-d"]
    assert "archetypes" not in by_id["3"]

    arch["archetypes"][0].update({"names": {"fr": "x"}, "isArchetype": False,
                                  "identifiers": {"yugipediaId": 77, "ygojsonId": "stale"}})
    again, _ = imp.build_archetypes(cards, ["Foo", "foo"], arch)
    assert again["archetypes"][0]["names"] == {"fr": "x"} and again["archetypes"][0]["isArchetype"] is False
    assert again["archetypes"][0]["identifiers"] == {"yugipediaId": 77}


def test_duplicate_archetype_aliases_merge_into_canonical_name():
    cards = [raw_card(id=1, archetype="roid"), raw_card(id=2, archetype="Assault Mode")]
    arch, slugs = imp.build_archetypes(cards, ["Roid", "roid", "/Assault Mode", "Assault Mode"], {})
    assert slugs == {"/Assault Mode": "assault-mode", "Roid": "roid"}
    assert [a["slug"] for a in arch["archetypes"]] == ["assault-mode", "roid"]
    files, _ = imp.build_cards(cards, {LOB: LOB_ID}, slugs, {})
    by_id = {c["id"]: c for body in files.values() for c in body["cards"]}
    assert by_id["1"]["archetypes"] == ["roid"]
    assert by_id["2"]["archetypes"] == ["assault-mode"]


def test_a_drop_set_alias_omits_the_set_and_drops_its_prints():
    agg = "The Lost Art Promotion (series)"
    cards = [raw_card(card_sets=[
        {"set_name": LOB, "set_code": "LOB-EN005", "set_rarity": "Ultra Rare"},
        {"set_name": agg, "set_code": "LART-EN001", "set_rarity": "Common"}])]
    aliases = {"the-lost-art-promotion-series": {"drop": True, "why": "aggregate duplicate"}}
    sets, ids = imp.build_sets(cards, [{"set_name": agg, "set_code": "LART"}], ERAS, [], aliases)
    assert [s["id"] for s in sets] == [LOB_ID]
    assert ids == {LOB: LOB_ID}
    prints, duplicates, unknown = imp.build_prints(cards[0], ids)
    assert [p["id"] for p in prints] == [f"{LOB_ID}:46986414:LOB-EN005:ultra_rare"]
    assert duplicates == 0 and unknown == []


def test_output_validates():
    listed = [{"set_name": LOB, "set_code": "LOB", "tcg_date": "2002-03-08"}]
    sets, ids = imp.build_sets([raw_card(archetype="Blue-Eyes")], listed, ERAS, [])
    arch, slugs = imp.build_archetypes([raw_card(archetype="Blue-Eyes")], [], {})
    files, _ = imp.build_cards([raw_card(archetype="Blue-Eyes")], ids, slugs, {})
    for s in sets:  # the tools after this one state a set's editions, import_tcgcsv guessing the rest
        s["editions"] = imp.set_editions(s["name"])
    assert ygjson.validate(sets, ERAS, files, arch) == []


def test_build_sets_gives_a_ledger_name_its_slug_after_a_rename():
    listed = [{"set_name": "New Name", "set_code": "NN", "tcg_date": "2002-03-08"}]
    cards = [raw_card(card_sets=[{"set_name": "New Name", "set_code": "NN-EN001", "set_rarity": "Common"}])]
    sets, ids = imp.build_sets(cards, listed, ERAS, [], held={"Old Name": "x", "New Name": "x"}, reserved={"x"})
    assert [s["id"] for s in sets] == ["x"] and ids == {"New Name": "x"}


def test_build_sets_and_archetypes_never_take_a_reserved_slug():
    listed = [{"set_name": LOB, "set_code": "LOB"}]
    sets, ids = imp.build_sets([raw_card()], listed, ERAS, [], reserved={LOB_ID})
    assert [s["id"] for s in sets] == [f"{LOB_ID}-2"]
    arch, slugs = imp.build_archetypes([raw_card(archetype="Roid")], ["ROID"], {}, held={"Roid": "roid"}, reserved={"roid"})
    assert slugs == {"Roid": "roid", "ROID": "roid-2"}


def test_a_beta_name_is_kept_as_betaName_and_as_an_alias():
    beta = imp.card_entry(raw_card(misc_info=[{"beta_name": "Dark Magican", "has_effect": 0}]))
    assert (beta["betaName"], beta["aliases"]) == ("Dark Magican", ["Dark Magican"])
    same = imp.card_entry(raw_card(misc_info=[{"beta_name": "Dark Magician", "has_effect": 0}]))
    assert "betaName" not in same and "aliases" not in same


def test_card_entry_takes_english_text_from_desc():
    assert imp.card_entry(raw_card(desc="The ultimate wizard."))["text"] == {"en": {"flavorText": "The ultimate wizard."}}
    assert imp.card_entry(raw_card(frameType="effect", typeline=["Spellcaster", "Effect"],
                                   desc="Draw 1 card."))["text"] == {"en": {"effect": "Draw 1 card."}}


def test_card_entry_splits_a_pendulum_monsters_text():
    raw = raw_card(type="Pendulum Effect Monster", frameType="effect_pendulum", desc="[ Pendulum Effect ] a\n[ Monster Effect ] b",
                   pend_desc="a", monster_desc="b")
    assert imp.card_entry(raw)["text"] == {"en": {"effect": "b", "pendulumEffect": "a"}}


def test_card_entry_writes_no_text_when_desc_is_empty():
    assert "text" not in imp.card_entry(raw_card(desc=""))
    assert "text" not in imp.card_entry(raw_card())
    assert "text" not in imp.card_entry(raw_card(type="Pendulum Effect Monster", frameType="effect_pendulum"))


def test_card_entry_takes_a_pendulum_monsters_desc_when_it_has_no_split_text():
    raw = raw_card(type="Pendulum Effect Monster", frameType="effect_pendulum", desc="Whole text.")
    assert imp.card_entry(raw)["text"] == {"en": {"effect": "Whole text."}}
    empty = raw_card(type="Pendulum Effect Monster", frameType="effect_pendulum", desc="", pend_desc="", monster_desc="")
    assert "text" not in imp.card_entry(empty)


def test_card_entry_hygiene_wikitext_flavor_type_separation_and_fusion_tuner():
    # Normal Monster with ''...'' italic wrapper and bogus has_effect=1
    norm = imp.card_entry(raw_card(desc="''The ultimate wizard.''", misc_info=[{"konami_id": 4041, "has_effect": 1}]))
    assert norm["text"] == {"en": {"flavorText": "The ultimate wizard."}}
    assert norm["hasEffect"] is False
    assert norm["subtypes"] == ["Normal"] and "abilities" not in norm
    assert norm["rulings"] == ygjson.rulings_for(4041)

    # Normal Pendulum Monster -> flavorText + pendulumEffect, hasEffect=False
    npend = imp.card_entry(raw_card(
        type="Pendulum Normal Monster", frameType="normal_pendulum",
        typeline=["Dragon", "Pendulum", "Normal"],
        pend_desc="Once per turn: draw 1 card.", monster_desc="''Ancient lore.''",
        misc_info=[{"has_effect": 1}],
    ))
    assert npend["text"] == {"en": {"flavorText": "Ancient lore.", "pendulumEffect": "Once per turn: draw 1 card."}}
    assert npend["hasEffect"] is False and npend["subtypes"] == ["Pendulum", "Normal"]

    # Token stray }} cleanup (Fox Token & Mini Mare Mare Token)
    fox = imp.card_entry(raw_card(type="Token", frameType="token", race="Beast", typeline=[],
                                  desc='This card can be used as a "Fox Token".}}'))
    assert fox["text"] == {"en": {"effect": 'This card can be used as a "Fox Token".'}}
    mini = imp.card_entry(raw_card(type="Token", frameType="token", race="Wyrm", typeline=[], desc="}}"))
    assert "text" not in mini

    # Spell / Trap / Skill race routing
    spell = imp.card_entry(raw_card(type="Spell Card", frameType="spell", race="Quick-Play", typeline=[]))
    assert spell["spellTrapSubtype"] == "Quick-Play" and "monsterType" not in spell and "skillCharacter" not in spell
    skill = imp.card_entry(raw_card(type="Skill Card", frameType="skill", race="Yami Yugi", typeline=[]))
    assert skill["skillCharacter"] == "Yami Yugi" and "monsterType" not in skill and "spellTrapSubtype" not in skill

    # Fusion Tuner missing "Tuner" in raw["type"] still gets isTuner=True from typeline
    theseus = imp.card_entry(raw_card(
        id=96334243, name="Sea Monster of Theseus", type="Fusion Monster", frameType="fusion",
        race="Zombie", typeline=["Zombie", "Fusion", "Tuner"], misc_info=[{"has_effect": 0}],
    ))
    assert theseus["isTuner"] is True and theseus["abilities"] == ["Tuner"] and theseus["subtypes"] == ["Fusion"]

