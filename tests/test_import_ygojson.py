import copy
import json

import import_ygojson as imp
import ygjson


def our_set(set_id, name, code, **over):
    s = {"id": set_id, "code": code, "name": name, "market": "tcg", "type": "booster", "editions": ["unlimited"],
         "source": "ygoprodeck", "releases": [{"language": "en", "name": name}]}
    s.update(over)
    return s


def their_set(uuid, name, prefix=None, locale="en", yugipedia=None, **locale_over):
    body = {"language": locale, **({"prefix": prefix} if prefix else {}), **locale_over}
    g = {"id": uuid, "name": {"en": name}, "locales": {locale: body}}
    if yugipedia:
        g["externalIDs"] = {"yugipedia": {"name": yugipedia, "id": 7}}
    return g


def matched(ours, theirs):
    return {sid: (g["id"], rule) for sid, (g, rule) in imp.match_sets(ours, theirs).items()}


def test_exact_name_wins_before_any_looser_rule():
    ours = [our_set("a", "Pack", "AAA")]
    theirs = [their_set("exact", "Pack", "ZZZ-EN"), their_set("loose", "pack!", "AAA-EN")]
    assert matched(ours, theirs) == {"a": ("exact", "exact_name")}


def test_name_and_prefix_beats_name_alone():
    ours = [our_set("a", "Magician's Force", "MFC")]
    theirs = [their_set("u1", "Magician&apos;s Force", "MFC-EN")]
    assert matched(ours, theirs) == {"a": ("u1", "name_and_prefix")}


def test_name_alone_needs_uniqueness_on_both_sides():
    theirs = [their_set("u1", "Duelist Pack: Kaiba", "ONE-EN")]
    assert matched([our_set("a", "Duelist Pack Kaiba", "DPK")], theirs) == {"a": ("u1", "name")}
    twice = [our_set("a", "Duelist Pack Kaiba", "DPK"), our_set("b", "duelist pack kaiba", "DPK")]
    assert matched(twice, theirs) == {}
    assert matched([our_set("a", "Duelist Pack Kaiba", "DPK")],
                   theirs + [their_set("u2", "Duelist-Pack Kaiba", "TWO-EN")]) == {}


def test_prefix_rule_needs_exactly_one_set_on_each_side():
    theirs = [their_set("u1", "Totally Different", "SDY-EN")]
    assert matched([our_set("a", "Starter Deck Yugi", "SDY")], theirs) == {"a": ("u1", "prefix")}
    assert matched([our_set("a", "Starter Deck Yugi", "SDY"), our_set("b", "Other", "SDY")], theirs) == {}
    assert matched([our_set("a", "Starter Deck Yugi", "SDY")], theirs + [their_set("u2", "Else", "SDY-EN")]) == {}


def test_a_claimed_set_is_not_offered_to_a_later_rule():
    ours = [our_set("a", "Pack", "AAA"), our_set("b", "Pack Reprint", "AAA")]
    theirs = [their_set("u1", "Pack", "AAA-EN")]
    assert matched(ours, theirs) == {"a": ("u1", "exact_name")}


def test_same_english_name_twice_is_told_apart_by_the_yugipedia_title():
    ours = [our_set("base", "Dark Crisis", "DCR"),
            our_set("anniv", "Dark Crisis (25th Anniversary Edition)", "DCR")]
    theirs = [their_set("u-anniv", "Dark Crisis", "DCR-EN", yugipedia="Dark Crisis (25th Anniversary Edition)"),
              their_set("u-base", "Dark Crisis", "DCR-EN", yugipedia="Dark Crisis")]
    assert matched(ours, theirs) == {"base": ("u-base", "yugipedia_name"), "anniv": ("u-anniv", "yugipedia_name")}


def test_regional_english_locale_counts_and_en_wins():
    ancient = their_set("u-na", "Ancient Sanctuary", "AST-", locale="na")
    assert imp.en_sets([ancient, their_set("u-jp", "Magic Ruler", locale="jp")]) == [ancient]
    assert matched([our_set("a", "Ancient Sanctuary", "AST")], [ancient]) == {"a": ("u-na", "exact_name")}
    both = {"id": "u", "name": {"en": "X"}, "locales": {"na": {"prefix": "NA-"}, "en": {"prefix": "EN-EN"}}}
    assert imp.en_prefix(both) == "EN"


def test_tcgplayer_sets_are_never_matched():
    ours = [our_set("a", "Pack", "AAA", source="tcgplayer")]
    assert matched(ours, [their_set("u1", "Pack", "AAA-EN")]) == {}


def test_apply_set_writes_identifiers_editions_date_and_art():
    s = our_set("lob", "Legend of Blue Eyes", "LOB")
    g = their_set("u-lob", "Legend of Blue Eyes", "LOB-EN", yugipedia="Legend of Blue Eyes: Test/x",
                  date="2002-03-08", image="https://ms.yugipedia.com/a.png", editions=["unlimited", "1st"],
                  externalIDs={"dbIDs": [11101000, "11101001"]})
    imp.apply_set(s, g)
    assert s["identifiers"] == {"ygojsonId": "u-lob", "yugipediaId": 7, "konamiDatabaseIds": [11101000, 11101001]}
    assert s["editions"] == ["first", "unlimited"]
    assert s["releases"][0]["releaseDate"] == "2002-03-08"
    assert s["releases"][0]["keyArt"] == {"url": "https://ms.yugipedia.com/a.png",
                                          "source": "https://yugipedia.com/wiki/Legend_of_Blue_Eyes:_Test/x"}


def test_apply_set_keeps_what_the_set_has():
    s = our_set("a", "A", "AAA", editions=["limited"], identifiers={"konamiDatabaseIds": [5]})
    s["releases"][0].update(releaseDate="2000-01-01", keyArt={"url": "https://y/x.jpg", "source": "https://y/"})
    g = their_set("u", "A", "AAA-EN", yugipedia="A", date="2010-01-01", image="https://ms/a.png",
                  externalIDs={"dbIDs": [6]})
    imp.apply_set(s, g)  # no editions on the YGOJSON side
    assert s["editions"] == ["limited"]
    assert s["releases"][0]["releaseDate"] == "2000-01-01"
    assert s["releases"][0]["keyArt"]["url"] == "https://y/x.jpg"
    assert s["identifiers"]["konamiDatabaseIds"] == [5, 6]


def test_apply_set_without_a_yugipedia_page_writes_no_art():
    s = our_set("a", "A", "AAA")
    imp.apply_set(s, their_set("u", "A", "AAA-EN", image="https://ms/a.png"))
    assert "keyArt" not in s["releases"][0]
    assert s["identifiers"] == {"ygojsonId": "u"}



def our_card(card_id, name="Dark Magician", **ids):
    return {"id": card_id, "name": name, "names": {"en": name}, "identifiers": {"ygoprodeckId": int(card_id), **ids}}


def their_card(uuid, ygoprodeck=None, passwords=(), **over):
    g = {"id": uuid, "passwords": list(passwords), "text": {"en": {"name": "Dark Magician"}}, "externalIDs": {}}
    if ygoprodeck is not None:
        g["externalIDs"]["ygoprodeck"] = {"id": ygoprodeck, "name": "x"}
    g.update(over)
    return g


def test_cards_match_by_ygoprodeck_id_then_by_password():
    ours = [our_card("46986414"), our_card("46986415"), our_card("1"), our_card("2")]
    theirs = [their_card("g1", ygoprodeck=46986414), their_card("g2", passwords=["46986415"]),
              their_card("g3", ygoprodeck=999, passwords=["1"])]
    assert {k: v["id"] for k, v in imp.match_cards(ours, theirs).items()} == {
        "46986414": "g1", "46986415": "g2", "1": "g3"}


def test_a_zero_padded_password_matches_the_card_id_without_the_zeros():
    ours = [our_card("6850209")]
    theirs = [their_card("g1", passwords=["06850209"])]
    assert {k: v["id"] for k, v in imp.match_cards(ours, theirs).items()} == {"6850209": "g1"}


def test_a_password_does_not_steal_a_card_another_id_matched():
    ours = [our_card("100"), our_card("101")]
    theirs = [their_card("g1", ygoprodeck=100, passwords=["100", "101"])]
    assert {k: v["id"] for k, v in imp.match_cards(ours, theirs).items()} == {"100": "g1"}


def test_an_ambiguous_password_matches_nothing():
    ours = [our_card("7")]
    theirs = [their_card("g1", passwords=["7"]), their_card("g2", passwords=["7"])]
    assert imp.match_cards(ours, theirs) == {}


def test_apply_card_writes_ids_and_other_language_names():
    card = our_card("46986414")
    g = their_card("g1", ygoprodeck=46986414, text={
        "en": {"name": "Dark Magician (YGOJSON spelling)"}, "fr": {"name": "Magicien Sombre"},
        "zh-CN": {"name": "黑魔导"}, "ja_romaji": {"name": "Burakku"}, "de": {"name": ""}},
        externalIDs={"ygoprodeck": {"id": 46986414}, "dbID": 4041,
                     "yugipedia": [{"id": 20, "name": "a"}, {"id": 10, "name": "b"}]})
    imp.apply_card(card, g)
    assert card["names"] == {"en": "Dark Magician", "fr": "Magicien Sombre", "zh-CN": "黑魔导"}
    assert card["identifiers"] == {"ygoprodeckId": 46986414, "ygojsonId": "g1", "konamiId": 4041,
                                   "yugipediaIds": [10, 20]}


def test_apply_card_keeps_an_existing_konami_id_and_tolerates_missing_external_ids():
    card = our_card("5", konamiId=111)
    imp.apply_card(card, their_card("g", externalIDs={"dbID": 222, "yugipedia": None}))
    assert card["identifiers"]["konamiId"] == 111
    assert "yugipediaIds" not in card["identifiers"]
    bare = our_card("6")
    imp.apply_card(bare, {"id": "g", "text": {"en": {"name": "x"}}})
    assert bare["identifiers"] == {"ygoprodeckId": 6, "ygojsonId": "g"}


def arch(slug, name, source="ygoprodeck", **over):
    return {"slug": slug, "name": name, "source": source, **over}


def series(uuid, name, archetype=True, members=(), yugipedia=None):
    names = {"en": name, "ja": "魔導獣", "ja_romaji": "Majikku", "ko_rr": "x", "zh-TW": "繁"}
    g = {"id": uuid, "name": names, "archetype": archetype, "members": list(members), "externalIDs": {}}
    if yugipedia:
        g["externalIDs"]["yugipedia"] = {"name": name, "id": yugipedia}
    return g


def test_series_match_exact_name_then_unique_case_insensitive_name():
    ours = [arch("mythical-beast", "Mythical Beast"), arch("roid", "Roid"), arch("roid-2", "roid"),
            arch("hero", "HERO")]
    sers = [series("s1", "Mythical Beast"), series("s2", "roid"), series("s3", "Roid"), series("s4", "Hero"),
            series("s5", "Elsewhere")]
    found = imp.match_series(ours, sers)
    assert {slug: g["id"] for slug, g in found.items()} == {
        "mythical-beast": "s1", "roid-2": "s2", "roid": "s3", "hero": "s4"}


def test_case_insensitive_name_is_skipped_when_it_is_not_unique():
    ours = [arch("a", "Hero"), arch("b", "HERO")]
    assert imp.match_series(ours, [series("s", "hero")]) == {}


def test_two_series_with_one_name_keep_their_archetype_across_runs():
    ours = [arch("sprout", "sprout", identifiers={"ygojsonId": "b"})]
    twin = [series("a", "sprout", archetype=False), series("b", "sprout")]
    assert imp.match_series(ours, twin)["sprout"]["id"] == "b"
    assert imp.match_series([arch("sprout", "sprout")], twin)["sprout"]["id"] == "b"  # the flagged one first


def test_sync_matches_adds_and_defaults():
    archetypes = [arch("mythical-beast", "Mythical Beast"), arch("unlisted", "Unlisted")]
    sers = [series("s1", "Mythical Beast", archetype=False, yugipedia=520411),
            series("s2", "Blue-Eyes", members=["g1"], yugipedia=9),
            series("s3", "Not An Archetype", archetype=False)]
    matched_, added, skipped = imp.sync_archetypes(archetypes, sers)
    by_slug = {a["slug"]: a for a in archetypes}
    mb = by_slug["mythical-beast"]
    assert mb["isArchetype"] is False
    assert mb["names"] == {"en": "Mythical Beast", "ja": "魔導獣", "zh-TW": "繁"}  # no romanisations
    assert mb["identifiers"] == {"ygojsonId": "s1", "yugipediaId": 520411}
    assert by_slug["unlisted"]["isArchetype"] is True
    assert [a["slug"] for a in added] == ["blue-eyes"] and skipped == []
    assert by_slug["blue-eyes"] == {"slug": "blue-eyes", "name": "Blue-Eyes", "source": "ygojson", "isArchetype": True,
                                    "names": {"en": "Blue-Eyes", "ja": "魔導獣", "zh-TW": "繁"},
                                    "identifiers": {"ygojsonId": "s2", "yugipediaId": 9}}
    assert "not-an-archetype" not in by_slug
    assert [a["slug"] for a in archetypes] == sorted(by_slug)
    assert set(matched_) == {"mythical-beast", "blue-eyes"}


def test_a_series_whose_slug_is_taken_is_skipped_and_listed():
    archetypes = [arch("magnet-warrior", "Magnet Warrior")]
    _, added, skipped = imp.sync_archetypes(archetypes, [series("s1", "Magnet Warrior Σ")])
    assert added == [] and [g["id"] for g in skipped] == ["s1"]
    assert len(archetypes) == 1


def test_memberships_only_for_ygojson_archetypes():
    archetypes = [arch("listed", "Listed"), arch("blue-eyes", "Blue-Eyes", source="ygojson")]
    sers = {"listed": series("s1", "Listed", members=["g1", "g2"]),
            "blue-eyes": series("s2", "Blue-Eyes", members=["g1", "g3"])}
    cards = [our_card("1", ygojsonId="g1"), our_card("2", ygojsonId="g2"), our_card("3", ygojsonId="g3"),
             our_card("4")]
    cards[0]["archetypes"] = ["listed"]
    assert imp.add_memberships(cards, archetypes, sers) == 2
    assert cards[0]["archetypes"] == ["blue-eyes", "listed"]
    assert "archetypes" not in cards[1]
    assert cards[2]["archetypes"] == ["blue-eyes"]
    assert "archetypes" not in cards[3]
    assert imp.add_memberships(cards, archetypes, sers) == 0  # idempotent


def test_review_body_is_sorted_and_complete():
    sets = [our_set("b", "B", "BBB"), our_set("a", "A", "AAA"), our_set("c", "C", "CCC")]
    theirs = [their_set("u-c", "C", "CCC-EN"), their_set("u-z", "Zed", "ZZZ-EN"), their_set("u-y", "Why", "YYY-EN")]
    found = imp.match_sets(sets, theirs)
    cards = [our_card("20", "Twenty"), our_card("3", "Three")]
    body = imp.review_body(sets, found, theirs, cards, {"3": {}}, [series("sk", "Skipped")])
    assert body["setsUnmatched"] == [{"id": "a", "name": "A", "code": "AAA"}, {"id": "b", "name": "B", "code": "BBB"}]
    assert [g["name"] for g in body["ygojsonSetsUnclaimed"]] == ["Why", "Zed"]
    assert body["cardsUnmatched"] == [{"id": "20", "name": "Twenty"}]
    assert body["archetypesSkipped"] == [{"id": "sk", "name": "Skipped", "slug": "skipped"}]
    assert body["setsMatchedByFallback"] == []


def test_applying_everything_twice_changes_nothing():
    s = our_set("lob", "Legend of Blue Eyes", "LOB")
    g = their_set("u", "Legend of Blue Eyes", "LOB-EN", yugipedia="Legend of Blue Eyes", date="2002-03-08",
                  image="https://ms/a.png", editions=["1st"], externalIDs={"dbIDs": [1]})
    imp.apply_set(s, g)
    once = copy.deepcopy(s)
    imp.apply_set(s, g)
    assert s == once
    card = our_card("1")
    c = their_card("c", ygoprodeck=1, text={"en": {"name": "x"}, "fr": {"name": "y"}})
    imp.apply_card(card, c)
    once = copy.deepcopy(card)
    imp.apply_card(card, c)
    assert card == once


def test_a_set_no_longer_matched_loses_its_ygojson_id_and_its_other_releases():
    en, fr = {"language": "en", "name": "Pack"}, {"language": "fr", "name": "Paquet"}
    gone = our_set("gone", "Pack", "PAK", identifiers={"ygojsonId": "old", "yugipediaId": 5}, releases=[en, fr])
    bare = our_set("bare", "Other", "OTH", identifiers={"ygojsonId": "old2"}, releases=[en, fr])
    kept = our_set("kept", "Kept", "KEP", identifiers={"ygojsonId": "g"}, releases=[en, fr])
    minted = our_set("minted", "Minted", "MIN", source="tcgplayer", releases=[en, fr])
    imp.unmatch_sets([gone, bare, kept, minted], {"kept": (their_set("g", "Kept"), "exact_name")})
    assert (gone["identifiers"], gone["releases"]) == ({"yugipediaId": 5}, [en])
    assert ("identifiers" not in bare, bare["releases"]) == (True, [en])
    assert (kept["identifiers"], kept["releases"]) == ({"ygojsonId": "g"}, [en, fr])
    assert minted["releases"] == [en, fr]  # import_ygojson matches YGOPRODeck's sets only


def test_a_card_no_longer_matched_loses_its_ygojson_id():
    gone, kept = our_card("1", ygojsonId="old", konamiId=9), our_card("2", ygojsonId="c")
    imp.unmatch_cards([gone, kept], {"2": their_card("c")})
    assert gone["identifiers"] == {"ygoprodeckId": 1, "konamiId": 9}
    assert kept["identifiers"] == {"ygoprodeckId": 2, "ygojsonId": "c"}


def test_results_validate_against_the_schemas():
    s = our_set("lob", "Legend of Blue Eyes", "LOB", era="dm")  # import_yugipedia gives the era of the date
    imp.apply_set(s, their_set("u", "Legend of Blue Eyes", "LOB-EN", yugipedia="Legend of Blue Eyes",
                               date="2002-03-08", image="https://ms.yugipedia.com/a.png", editions=["1st", "limited"],
                               externalIDs={"dbIDs": [1]}))
    card = {**our_card("46986414"), "kind": "monster", "frame": "normal", "monsterType": "Spellcaster",
            "atk": 2500, "def": 2100, "typeline": ["Spellcaster", "Normal"], "subtypes": ["Normal"],
            "hasEffect": False, "isTuner": False,
            "isTournamentLegal": False, "isMatchWinner": False, "isPhysical": False, "games": [],
            "prints": []}
    imp.apply_card(card, their_card("c", ygoprodeck=46986414, text={"en": {"name": "x"}, "zh-CN": {"name": "黑"}}))
    archetypes = {"archetypes": [arch("hero", "HERO")]}
    imp.sync_archetypes(archetypes["archetypes"], [series("s", "Hero")])
    eras = [{"code": "dm", "name": "Duel Monsters", "mechanic": "Fusion", "from": "2002-03-08"}]
    assert ygjson.validate([s], eras, {"046": {"cards": [card]}}, archetypes) == []


def test_an_archetype_keeps_its_own_english_name_when_ygojson_spells_it_in_lower_case():
    archetypes = [arch("roid", "Roid")]
    imp.sync_archetypes(archetypes, [series("s", "roid")])
    assert archetypes[0]["names"]["en"] == "Roid" and archetypes[0]["names"]["ja"] == "魔導獣"


def test_names_from_ygojson_lose_stray_spaces_but_keep_ideographic_ones():
    card = our_card("54749427", "Destiny HERO - Defender")
    imp.apply_card(card, their_card("c", text={"en": {"name": "Destiny HERO - Defender"},
                                              "es": {"name": "HÉROE del Destino - Defender "},
                                              "ja": {"name": "Ｄ－ＨＥＲＯ　ディフェンドガイ"},
                                              "fr": {"name": "  "}}))
    assert card["names"] == {"en": "Destiny HERO - Defender", "es": "HÉROE del Destino - Defender",
                             "ja": "Ｄ－ＨＥＲＯ　ディフェンドガイ"}


# --- scans ------------------------------------------------------------------------------------------------------

def scan_world(entries, images, prints):
    """One matched set (LOB, locale en, prefix LOB-EN) holding Dark Magician (card 46986414, YGOJSON card "dm")."""
    g = their_set("g", "Legend of Blue Eyes White Dragon", "LOB-EN", cardImages=images)
    g["contents"] = [{"locales": ["en"], "cards": [{"card": "dm", **e} for e in entries]}]
    card = {**our_card("46986414"), "prints": [{"set": "lob", "number": "LOB-EN005", **p} for p in prints]}
    return {"lob": (g, "exact_name")}, {"46986414": {"id": "dm"}}, [card]


def test_a_scan_lands_on_the_print_of_its_number_and_rarity():
    found, card_found, cards = scan_world(
        [{"id": "p1", "suffix": "005", "rarity": "ultra"}, {"id": "p2", "suffix": "005", "rarity": "secret"}],
        {"1st": {"p1": "https://y/1st.png", "p2": "https://y/s.png"}, "unlimited": {"p1": "https://y/unl.png"}},
        [{"id": "u", "rarity": "ultra_rare"}, {"id": "s", "rarity": "secret_rare"}])
    scans, unplaced = imp.match_scans(found, card_found, cards)
    assert scans == {"u": {"first": "https://y/1st.png", "unlimited": "https://y/unl.png"},
                     "s": {"first": "https://y/s.png"}}
    assert unplaced == []
    assert imp.apply_scans(cards, scans) == 2
    assert list(cards[0]["prints"][0]["scans"]) == ["first", "unlimited"]  # in edition order


def test_one_printing_and_one_print_of_a_number_match_whatever_the_rarity():
    found, card_found, cards = scan_world([{"id": "p1", "suffix": "005", "rarity": "ultra"}],
                                          {"1st": {"p1": "https://y/1.png"}}, [{"id": "u", "rarity": "unknown"}])
    assert imp.match_scans(found, card_found, cards)[0] == {"u": {"first": "https://y/1.png"}}


def test_an_unsettled_number_goes_to_review_and_other_regions_and_minted_prints_are_passed_over():
    found, card_found, cards = scan_world(
        [{"id": "p1", "suffix": "005", "rarity": "ultra"}, {"id": "p2", "suffix": "005", "rarity": "super"},
         {"id": "p3", "suffix": "005", "rarity": "rare-blue"}, {"id": "p4", "suffix": "099", "rarity": "rare"}],
        {"1st": {"p1": "https://y/1.png", "p2": "https://y/2.png", "p3": "https://y/3.png", "p4": "https://y/4.png"}},
        [{"id": "a", "rarity": "rare"}, {"id": "b", "rarity": "common"},
         {"id": "v", "rarity": "rare", "variant": "blue", "source": "tcgplayer"}])
    scans, unplaced = imp.match_scans(found, card_found, cards)
    assert scans == {}
    assert [(u["ygojsonId"], u["number"]) for u in unplaced] == [("p1", "LOB-EN005"), ("p2", "LOB-EN005")]


def test_apply_scans_takes_away_a_scan_no_longer_found():
    cards = [{"prints": [{"id": "u", "scans": {"first": "https://y/old.png"}}]}]
    assert imp.apply_scans(cards, {}) == 0 and "scans" not in cards[0]["prints"][0]


def test_apply_card_writes_official_text_per_language():
    card = our_card("1")
    g = their_card("g", text={"en": {"name": "x"}, "fr": {"name": "y", "effect": "Effet.", "pendulumEffect": "Pendule.",
                                                          "official": True},
                              "ja_romaji": {"effect": "romaji"}})
    imp.apply_card(card, g)
    assert card["text"] == {"fr": {"effect": "Effet.", "pendulumEffect": "Pendule."}}


def test_apply_card_never_writes_unofficial_or_empty_text():
    card = our_card("1")
    imp.apply_card(card, their_card("g", text={"en": {"effect": "Fan.", "official": False},
                                               "de": {"effect": "", "official": True},
                                               "it": {"effect": "Fan.", "official": False}}))
    assert "text" not in card


def test_a_null_language_entry_gives_no_text_or_name():
    # import_languages.cards_to_read reads every YGOJSON card's text, so one null entry must not fail the stage.
    g = their_card("g", text={"fr": None, "de": {"name": "Name", "effect": "Effekt.", "official": True}})
    assert imp.ygojson_text(g) == {"de": {"effect": "Effekt."}}
    assert imp.ygojson_names(g) == {"de": "Name"}
    card = our_card("1")
    imp.apply_card(card, g)
    assert card["text"] == {"de": {"effect": "Effekt."}}


def test_apply_card_never_overwrites_english_text():
    card = {**our_card("1"), "text": {"en": {"effect": "Ours."}}}
    imp.apply_card(card, their_card("g", text={"en": {"effect": "Theirs.", "official": True}}))
    assert card["text"] == {"en": {"effect": "Ours."}}


def test_apply_card_drops_text_ygojson_no_longer_has_but_keeps_yugipedias():
    card = {**our_card("1"), "text": {"en": {"effect": "Ours."}, "fr": {"effect": "Vieux."},
                                      "de": {"effect": "Yugi.", "source": "yugipedia"}}}
    imp.apply_card(card, their_card("g", text={"es": {"effect": "Nuevo.", "official": True}}))
    assert card["text"] == {"en": {"effect": "Ours."}, "de": {"effect": "Yugi.", "source": "yugipedia"},
                            "es": {"effect": "Nuevo."}}
    imp.apply_card(card, their_card("g", text={}))
    assert card["text"] == {"en": {"effect": "Ours."}, "de": {"effect": "Yugi.", "source": "yugipedia"}}


def western(**over):
    g = their_set("u", "Legend", "LOB-EN", yugipedia="Legend", date="2002-03-08", image="https://ms/en.png")
    g["name"].update(fr="Legende", es="Leyenda")
    g["locales"]["fr"] = {"language": "fr", "prefix": "LOB-FR", "date": "2023-04-20", "image": "https://ms/fr.png"}
    g["locales"]["sp"] = {"language": "es", "prefix": "LOB-SP", "date": "2023-05-01"}
    g["locales"].update(over)
    return g


def test_apply_set_adds_a_release_per_western_locale():
    s = our_set("lob", "Legend", "LOB")
    imp.apply_set(s, western())
    assert s["releases"][1] == {"language": "fr", "name": "Legende", "releaseDate": "2023-04-20", "prefix": "LOB-FR",
                                "keyArt": {"url": "https://ms/fr.png", "source": "https://yugipedia.com/wiki/Legend"}}


def test_apply_set_maps_sp_to_es():
    s = our_set("lob", "Legend", "LOB")
    imp.apply_set(s, western())
    es = s["releases"][2]
    assert es == {"language": "es", "name": "Leyenda", "releaseDate": "2023-05-01", "prefix": "LOB-SP"}


def test_a_release_without_a_translated_name_takes_the_english_one():
    s = our_set("lob", "Legend", "LOB")
    imp.apply_set(s, western(de={"language": "de", "prefix": "LOB-DE"}))
    assert {"language": "de", "name": "Legend", "prefix": "LOB-DE"} in s["releases"]


def test_apply_set_keeps_english_first_and_untouched():
    s = our_set("lob", "Legend", "LOB")
    s["releases"][0].update(releaseDate="2000-01-01")
    imp.apply_set(s, western())
    assert [r["language"] for r in s["releases"]] == ["en", "fr", "es"]
    assert s["releases"][0] == {"language": "en", "name": "Legend", "releaseDate": "2000-01-01",
                                "keyArt": {"url": "https://ms/en.png", "source": "https://yugipedia.com/wiki/Legend"}}


def test_apply_set_drops_a_language_ygojson_no_longer_gives():
    s = our_set("lob", "Legend", "LOB")
    imp.apply_set(s, western())
    g = western()
    del g["locales"]["fr"]
    imp.apply_set(s, g)
    assert [r["language"] for r in s["releases"]] == ["en", "es"]
    s["releases"].append({"language": "de", "name": "x"})  # another stage's release goes too
    imp.apply_set(s, g)
    assert [r["language"] for r in s["releases"]] == ["en", "es"]


# --- English placement and the other languages --------------------------------------------------------------------

DM = "46986414"


def ygo_set(locales, contents, name="Legend of Blue Eyes White Dragon"):
    """A YGOJSON set: `locales` is {code: prefix or None}, `contents` is [(locale code, editions, entries)] with
    entries {"id", "suffix", "rarity"} for Dark Magician (YGOJSON card "dm") unless an entry names its own card."""
    language = {"en": "en", "na": "en", "eu": "en", "ae": "en", "oc": "en", "sp": "es"}
    return {"id": "g", "name": {"en": name},
            "locales": {code: {"language": language.get(code, code), **({"prefix": prefix} if prefix else {})}
                        for code, prefix in locales.items()},
            "contents": [{"locales": [code], "editions": list(editions), "cards": [{"card": "dm", **e} for e in entries]}
                         for code, editions, entries in contents]}


def our_print(number, rarity, **over):
    p = {"id": ygjson.print_id("lob", DM, number, rarity, over.get("variant")), "set": "lob", "number": number,
         "rarity": rarity}
    region = ygjson.region_of(number)
    return {**p, **({"region": region} if region else {}), **over}


def lang_world(g, prints):
    card = {**our_card(DM), "prints": prints}
    return {"lob": (g, "exact_name")}, {DM: {"id": "dm"}}, [card]


def languages_of(g, prints):
    found, card_found, cards = lang_world(g, prints)
    return imp.match_languages(found, imp.place_english(found, card_found, cards), card_found, cards)


def test_place_english_reads_a_locale_without_prefix_as_the_whole_number():
    g = ygo_set({"en": None}, [("en", ["unlimited"], [{"id": "p1", "suffix": "LOB-EN005", "rarity": "ultra"}])])
    found, card_found, cards = lang_world(g, [our_print("LOB-EN005", "ultra_rare")])
    assert imp.place_english(found, card_found, cards) == {"p1": [cards[0]["prints"][0]]}


def test_place_english_places_a_colour_rarity_on_its_colour_variant():
    g = ygo_set({"en": "LOB-EN"}, [("en", ["unlimited"], [{"id": "p1", "suffix": "005", "rarity": "rare"},
                                                          {"id": "p2", "suffix": "005", "rarity": "rare-blue"}])])
    plain = our_print("LOB-EN005", "rare")
    blue = our_print("LOB-EN005", "rare", variant="blue", source="tcgplayer")
    found, card_found, cards = lang_world(g, [plain, blue])
    assert imp.place_english(found, card_found, cards) == {"p1": [plain], "p2": [blue]}


def test_match_scans_is_unchanged_by_place_english():
    # The three scan fixtures above, and what match_scans gave for them before place_english took over its placement.
    worlds = [
        ([{"id": "p1", "suffix": "005", "rarity": "ultra"}, {"id": "p2", "suffix": "005", "rarity": "secret"}],
         {"1st": {"p1": "https://y/1st.png", "p2": "https://y/s.png"}, "unlimited": {"p1": "https://y/unl.png"}},
         [{"id": "u", "rarity": "ultra_rare"}, {"id": "s", "rarity": "secret_rare"}],
         {"u": {"first": "https://y/1st.png", "unlimited": "https://y/unl.png"}, "s": {"first": "https://y/s.png"}}, []),
        ([{"id": "p1", "suffix": "005", "rarity": "ultra"}], {"1st": {"p1": "https://y/1.png"}},
         [{"id": "u", "rarity": "unknown"}], {"u": {"first": "https://y/1.png"}}, []),
        ([{"id": "p1", "suffix": "005", "rarity": "ultra"}, {"id": "p2", "suffix": "005", "rarity": "super"},
          {"id": "p3", "suffix": "005", "rarity": "rare-blue"}, {"id": "p4", "suffix": "099", "rarity": "rare"}],
         {"1st": {"p1": "https://y/1.png", "p2": "https://y/2.png", "p3": "https://y/3.png", "p4": "https://y/4.png"}},
         [{"id": "a", "rarity": "rare"}, {"id": "b", "rarity": "common"},
          {"id": "v", "rarity": "rare", "variant": "blue", "source": "tcgplayer"}],
         {}, [("p1", "LOB-EN005"), ("p2", "LOB-EN005")]),
    ]
    for entries, images, prints, scans, unplaced in worlds:
        found, card_found, cards = scan_world(entries, images, prints)
        got, left = imp.match_scans(found, card_found, cards)
        assert got == scans
        assert [(u["ygojsonId"], u["number"]) for u in left] == unplaced
        placed = imp.place_english(found, card_found, cards)
        assert {p["id"] for e in entries if e["id"] in placed for p in placed[e["id"]]} >= set(scans)


FR = {"number": "LOB-FR001", "editions": ["unlimited"], "ygojsonId": "p1",
      "scans": {"unlimited": "https://y/fr.png"}, "source": "ygojson"}


def test_a_twin_becomes_the_prints_language_entry():
    g = ygo_set({"en": "LOB-EN", "fr": "LOB-FR"}, [("en", ["unlimited"], [{"id": "p1", "suffix": "001", "rarity": "ultra"}]),
                                                  ("fr", ["unlimited"], [{"id": "p1", "suffix": "001", "rarity": "ultra"}])])
    g["locales"]["fr"]["cardImages"] = {"unlimited": {"p1": "https://y/fr.png"}}
    p = our_print("LOB-EN001", "ultra_rare")
    assert languages_of(g, [p]) == ({p["id"]: {"fr": FR}}, [], [])


def test_a_language_entry_takes_its_own_editions_and_has_none_when_ygojson_gives_none():
    g = ygo_set({"en": "LOB-EN", "de": "LOB-DE", "sp": "LOB-SP"},
                [("en", ["unlimited"], [{"id": "p1", "suffix": "001", "rarity": "ultra"}]),
                 ("de", ["unlimited", "1st"], [{"id": "p1", "suffix": "001", "rarity": "ultra"}]),
                 ("sp", [], [{"id": "p1", "suffix": "001", "rarity": "ultra"}])])
    p = our_print("LOB-EN001", "ultra_rare")
    entries = languages_of(g, [p])[0][p["id"]]
    assert entries == {"de": {"number": "LOB-DE001", "editions": ["first", "unlimited"], "ygojsonId": "p1",
                              "source": "ygojson"},
                       "es": {"number": "LOB-SP001", "ygojsonId": "p1", "source": "ygojson"}}  # sp is es


OLD = [our_print("LOB-001", "ultra_rare"), our_print("LOB-EN001", "ultra_rare"), our_print("LOB-E001", "ultra_rare")]


def test_pick_print_takes_the_one_print_and_none_of_no_print():
    assert imp.pick_print([OLD[0]], "LDD-F001") is OLD[0]
    assert imp.pick_print([], "LOB-FR001") is None


def test_a_two_letter_region_goes_to_the_en_print():
    assert imp.pick_print(OLD, "LOB-FR001") is OLD[1]
    assert imp.pick_print([OLD[0], OLD[2]], "LOB-DE001") is None  # no EN print
    g = ygo_set({"en": "LOB-EN", "na": "LOB-", "eu": "LOB-E", "it": "LOB-IT"},
                [(code, ["unlimited"], [{"id": "p1", "suffix": "001", "rarity": "ultra"}])
                 for code in ("en", "na", "eu", "it")])
    assert languages_of(g, OLD)[0] == {OLD[1]["id"]: {"it": {"number": "LOB-IT001", "editions": ["unlimited"],
                                                             "ygojsonId": "p1", "source": "ygojson"}}}


def test_a_one_letter_region_goes_to_the_e_print_else_the_unregioned_one():
    assert imp.pick_print(OLD, "LDD-F001") is OLD[2]
    assert imp.pick_print(OLD, "PMT-015") is OLD[2]  # a prefix of letters only reads as a one-letter region
    assert imp.pick_print(OLD[:2], "LDD-S002") is OLD[0]  # no E print: the one with no region
    assert imp.pick_print([OLD[1], our_print("LOB-A001", "ultra_rare")], "LOB-G001") is None


def test_an_id_reaching_several_prints_with_no_rule_goes_to_review():
    assert imp.pick_print(OLD, "SR04-DETKN") is None  # no region, and not letters only
    prints = [our_print("LOB-001", "ultra_rare"), our_print("LOB-A001", "ultra_rare")]
    g = ygo_set({"na": "LOB-", "oc": "LOB-A", "fr": "LOB-FR"},
                [(code, ["1st"], [{"id": "p1", "suffix": "001", "rarity": "ultra"}]) for code in ("na", "oc", "fr")])
    assert languages_of(g, prints) == ({}, [], [{"set": "lob", "card": DM, "language": "fr", "number": "LOB-FR001",
                                                 "rarity": "ultra", "ygojsonId": "p1", "reason": "ambiguous"}])


def test_a_printing_only_one_language_has_becomes_its_own_print():
    g = ygo_set({"en": "LOB-EN", "pt": "LOB-PT"},
                [("en", ["1st"], [{"id": "p1", "suffix": "001", "rarity": "ultra"}]),
                 ("pt", ["1st"], [{"id": "p1", "suffix": "001", "rarity": "ultra"},
                                  {"id": "p9", "suffix": "001", "rarity": "super"}])])
    english = our_print("LOB-EN001", "ultra_rare")
    entries, new, review = languages_of(g, [english])
    assert set(entries) == {english["id"]} and review == []
    assert new == [{"id": f"lob:{DM}:LOB-PT001:super_rare", "set": "lob", "number": "LOB-PT001", "region": "PT",
                    "rarity": "super_rare", "source": "ygojson",
                    "languages": {"pt": {"number": "LOB-PT001", "editions": ["first"], "ygojsonId": "p9",
                                         "source": "ygojson"}}}]
    sets = [our_set("lob", "Legend of Blue Eyes White Dragon", "LOB", editions=["first"])]
    card = {**our_card(DM), "kind": "monster", "frame": "normal", "hasEffect": False, "isTuner": False,
            "prints": [english, *new]}
    printings = ygjson.flatten(sets, {"046": {"cards": [card]}}, {"archetypes": []})["printings"]
    assert sorted(printings) == [f"lob:{DM}:LOB-EN001:ultra_rare:en:first",
                                 f"lob:{DM}:LOB-PT001:super_rare:pt:first"]  # no English printing of the new print


def test_a_new_print_takes_the_number_of_its_first_language():
    g = ygo_set({"en": "LOB-EN", "pt": "LOB-PT", "sp": "LOB-SP", "it": "LOB-IT"},
                [("en", ["1st"], []), *[(code, ["1st"], [{"id": "p9", "suffix": "001", "rarity": "super"}])
                                        for code in ("pt", "sp", "it")]])
    _, new, _ = languages_of(g, [])
    assert [(p["id"], p["number"], sorted(p["languages"])) for p in new] == [
        (f"lob:{DM}:LOB-SP001:super_rare", "LOB-SP001", ["es", "it", "pt"])]  # es before it and pt


def test_a_colour_rarity_with_no_colour_variant_print_goes_to_review():
    g = ygo_set({"en": "LOB-EN", "fr": "LOB-FR"},
                [(code, ["1st"], [{"id": "p2", "suffix": "005", "rarity": "rare-blue"}]) for code in ("en", "fr")])
    entries, new, review = languages_of(g, [our_print("LOB-EN005", "rare")])
    assert (entries, new) == ({}, [])
    assert [(r["ygojsonId"], r["language"], r["reason"]) for r in review] == [("p2", "fr", "no-print")]


def test_the_other_review_reasons():
    g = ygo_set({"en": "LOB-EN", "de": "LOB-DE"},
                [("en", ["1st"], [{"id": "p1", "suffix": "001", "rarity": "ultra"},
                                  {"id": "p2", "suffix": "002", "rarity": "rare", "card": "stranger"}]),
                 ("de", ["1st"], [{"id": "p1", "suffix": "001", "rarity": "ultra"},
                                  {"id": "p2", "suffix": "002", "rarity": "rare", "card": "stranger"},
                                  {"id": "p3", "suffix": "003", "rarity": "not-a-rarity"}])])
    entries, new, review = languages_of(g, [])  # no print of ours at LOB-EN001
    assert (entries, new) == ({}, [])
    assert [(r["ygojsonId"], r["card"], r["reason"]) for r in review] == [
        ("p1", DM, "no-print"), ("p2", None, "card-unmatched"), ("p3", DM, "rarity-unknown")]


def test_match_series_prefers_archetype_true_on_case_insensitive_match():
    ours = [{"slug": "roid", "name": "Roid", "isArchetype": True}]
    sers = [series("s-false", "roid", archetype=False, yugipedia=1),
            series("s-true", "ROID", archetype=True, yugipedia=2)]
    matched = imp.match_series(ours, sers)
    assert matched["roid"]["id"] == "s-true"


def test_gif_scans_are_ignored_in_language_entries():
    g = ygo_set({"en": "LOB-EN", "sp": "LOB-SP"},
                [("en", ["1st"], [{"id": "p1", "suffix": "001", "rarity": "ultra"}]),
                 ("sp", ["1st"], [{"id": "p1", "suffix": "001", "rarity": "ultra"}])])
    g["locales"]["sp"]["cardImages"] = {"1st": {"p1": "https://ms.yugipedia.com/foo.gif"}}
    entries, _, _ = languages_of(g, [our_print("LOB-EN001", "ultra_rare")])
    assert "scans" not in entries[f"lob:{DM}:LOB-EN001:ultra_rare"]["es"]


def test_a_set_with_no_english_locale_goes_to_review():
    lone = ygo_set({"fr": "BAN-FR"}, [("fr", ["1st"], [{"id": "p1", "suffix": "001", "rarity": "ultra"}])],
                   name="Banzai!")
    lone["id"] = "banzai"
    found, card_found, cards = lang_world(ygo_set({"en": "LOB-EN"}, []), [])
    entries, new, review = imp.match_languages(found, {}, card_found, cards, no_english=[lone])
    assert (entries, new) == ({}, [])
    assert review == [{"ygojsonSet": "banzai", "setName": "Banzai!", "card": DM, "language": "fr",
                       "number": "BAN-FR001", "rarity": "ultra", "ygojsonId": "p1", "reason": "no-english-locale"}]


def test_no_english_sets_are_the_ones_with_a_western_language_and_no_english_one():
    sets = [ygo_set({"fr": "A-FR"}, []), ygo_set({"en": "B-EN", "fr": "B-FR"}, []), ygo_set({"jp": None}, [])]
    assert imp.no_english_sets(sets) == [sets[0]]


def test_a_rerun_rewrites_ygojsons_languages_and_keeps_yugipedias():
    yugi = {"number": "LOB-IT001", "source": "yugipedia"}
    kept = our_print("LOB-EN001", "ultra_rare", languages={"fr": {**FR, "number": "OLD-FR001"}, "it": yugi})
    gone = our_print("LOB-EN002", "rare", languages={"fr": FR})
    minted = our_print("LOB-PT009", "rare", source="ygojson", languages={"pt": FR})
    theirs = our_print("LOB-SP009", "rare", source="yugipedia", languages={"es": yugi})
    cards = [{**our_card(DM), "prints": [kept, gone, minted, theirs]}]
    new = our_print("LOB-PT008", "rare", source="ygojson", languages={"pt": FR})
    imp.apply_languages(cards, {kept["id"]: {"fr": FR}}, [new])
    by_id = {p["id"]: p for p in cards[0]["prints"]}
    assert sorted(by_id) == sorted([kept["id"], gone["id"], theirs["id"], new["id"]])
    assert by_id[kept["id"]]["languages"] == {"fr": FR, "it": yugi}
    assert "languages" not in by_id[gone["id"]]
    assert by_id[theirs["id"]]["languages"] == {"es": yugi}
    assert [p["id"] for p in cards[0]["prints"]] == sorted(by_id)


def test_languages_validate_against_the_schema():
    g = ygo_set({"en": "LOB-EN", "fr": "LOB-FR", "pt": "LOB-PT"},
                [("en", ["1st"], [{"id": "p1", "suffix": "001", "rarity": "ultra"}]),
                 ("fr", ["1st"], [{"id": "p1", "suffix": "001", "rarity": "ultra"}]),
                 ("pt", ["1st"], [{"id": "p9", "suffix": "001", "rarity": "super"}])])
    g["locales"]["fr"]["cardImages"] = {"1st": {"p1": "https://y/fr.png"}}
    found, card_found, cards = lang_world(g, [our_print("LOB-EN001", "ultra_rare")])
    entries, new, _ = imp.match_languages(found, imp.place_english(found, card_found, cards), card_found, cards)
    imp.apply_languages(cards, entries, new)
    card = {**cards[0], "kind": "monster", "frame": "normal", "monsterType": "Spellcaster",
            "atk": 2500, "def": 2100, "typeline": ["Spellcaster", "Normal"], "subtypes": ["Normal"],
            "hasEffect": False, "isTuner": False,
            "isTournamentLegal": True, "isMatchWinner": False, "isPhysical": True, "games": ["paper"]}
    eras = [{"code": "dm", "name": "Duel Monsters", "mechanic": "Fusion", "from": "2002-03-08"}]
    sets = [our_set("lob", "Legend of Blue Eyes White Dragon", "LOB", editions=["first"])]
    assert ygjson.validate(sets, eras, {"046": {"cards": [card]}}, {"archetypes": []}) == []


def test_the_review_file_keeps_what_another_stage_wrote(tmp_path):
    path = tmp_path / "languages.json"
    ygjson.save_json(path, {"ygojson": [{"old": 1}], "yugipedia": [{"row": 1}, {"row": 2}],
                            "ignored": {"yugipedia": [{"row": 3}]}})
    imp.save_language_review(path, [{"new": 1}], ignore={"languages": {"yugipedia": [{"match": {"row": 3}, "why": "x"}]}})
    assert json.loads(path.read_text(encoding="utf-8")) == {"ygojson": [{"new": 1}], "yugipedia": [{"row": 1}, {"row": 2}],
                                      "ignored": {"yugipedia": [{"row": 3}]}}


def test_running_the_languages_twice_changes_nothing():
    g = ygo_set({"en": "LOB-EN", "fr": "LOB-FR", "pt": "LOB-PT"},
                [("en", ["1st"], [{"id": "p1", "suffix": "001", "rarity": "ultra"}]),
                 ("fr", ["1st"], [{"id": "p1", "suffix": "001", "rarity": "ultra"}]),
                 ("pt", ["1st"], [{"id": "p9", "suffix": "001", "rarity": "super"}])])
    found, card_found, cards = lang_world(g, [our_print("LOB-EN001", "ultra_rare")])
    runs = []
    for _ in range(2):  # the second run meets the print the first one added
        entries, new, review = imp.match_languages(found, imp.place_english(found, card_found, cards), card_found,
                                                   cards)
        imp.apply_languages(cards, entries, new)
        assert review == []
        runs.append(copy.deepcopy(cards))
    assert runs[0] == runs[1]
    assert [p["id"] for p in cards[0]["prints"]] == [f"lob:{DM}:LOB-EN001:ultra_rare", f"lob:{DM}:LOB-PT001:super_rare"]


def test_a_number_the_card_holds_in_another_set_goes_to_review():
    g = ygo_set({"en": "OP19-EN", "pt": "OP19-PT", "de": "OP19-DE"},
                [(code, ["unlimited"], [{"id": "p1", "suffix": "001", "rarity": "common"},
                                        {"id": "p9", "suffix": "002", "rarity": "rare"}]) for code in ("en", "pt", "de")])
    g["contents"][0]["cards"].pop()  # p9 only in pt and de: a print of its own
    english = our_print("OP19-EN001", "common")
    por = {"id": f"lob-por:{DM}:OP19-PT001:common", "set": "lob-por", "number": "OP19-PT001", "region": "PT",
           "rarity": "common"}  # YGOPRODeck's Portuguese set holds the Portuguese number as a print of its own
    por2 = {**por, "id": f"lob-por:{DM}:OP19-PT002:rare", "number": "OP19-PT002", "rarity": "rare"}
    entries, new, review = languages_of(g, [english, por, por2])
    assert set(entries[english["id"]]) == {"de"}
    assert [(p["number"], sorted(p["languages"])) for p in new] == [("OP19-DE002", ["de"])]
    assert [(r["ygojsonId"], r["language"], r["number"], r["reason"]) for r in review] == [
        ("p1", "pt", "OP19-PT001", "number-taken"), ("p9", "pt", "OP19-PT002", "number-taken")]


def two_sets_languages(sets, prints):
    """match_languages over our sets {set id: YGOJSON set} (each given its own YGOJSON id) and Dark Magician's
    `prints`."""
    found = {sid: ({**g, "id": f"g-{sid}"}, "exact_name") for sid, g in sets.items()}
    card_found = {DM: {"id": "dm"}}
    cards = [{**our_card(DM), "prints": prints}]
    return imp.match_languages(found, imp.place_english(found, card_found, cards), card_found, cards)


def set_print(sid, number, rarity):
    return {"id": ygjson.print_id(sid, DM, number, rarity), "set": sid, "number": number,
            "region": ygjson.region_of(number), "rarity": rarity}


def test_an_entry_on_an_english_print_wins_over_a_new_print_of_its_number_in_another_set():
    # Exchange in Italian, TSC-I001, unlimited: YGOJSON lists it on the Sacred Cards promo print TSC-E001, and again as
    # an Italian-only printing of the Double Pack promos. One physical card: the entry stays, the new print goes to
    # review, whichever of the two sets is settled first.
    double = ygo_set({"en": "DP-EN", "it": "TSC-I"},
                     [("en", ["unlimited"], []), ("it", ["unlimited"], [{"id": "x1", "suffix": "001", "rarity": "ultra"}])])
    sacred = ygo_set({"eu": "TSC-E", "it": "TSC-I"},
                     [(code, ["unlimited"], [{"id": "x2", "suffix": "001", "rarity": "ultra"}]) for code in ("eu", "it")])
    for double_id, sacred_id in (("a-double", "b-sacred"), ("b-double", "a-sacred")):
        english = set_print(sacred_id, "TSC-E001", "ultra_rare")
        entries, new, review = two_sets_languages({double_id: double, sacred_id: sacred}, [english])
        assert entries == {english["id"]: {"it": {"number": "TSC-I001", "editions": ["unlimited"], "ygojsonId": "x2",
                                                  "source": "ygojson"}}}
        assert new == []
        assert review == [{"set": double_id, "card": DM, "language": "it", "number": "TSC-I001", "rarity": "ultra",
                           "ygojsonId": "x1", "reason": "number-taken"}]


def test_a_new_print_loses_a_language_whose_number_an_earlier_new_print_took_in_another_set():
    first = ygo_set({"en": "A-EN", "it": "TSC-I", "de": "TSC-G"},
                    [("en", ["unlimited"], []),
                     *[(code, ["unlimited"], [{"id": "x1", "suffix": "001", "rarity": "ultra"}]) for code in ("it", "de")]])
    second = ygo_set({"en": "B-EN", "de": "TSC-G", "fr": "TSC-F"},
                     [("en", ["unlimited"], []),
                      *[(code, ["unlimited"], [{"id": "x2", "suffix": "001", "rarity": "ultra"}]) for code in ("de", "fr")]])
    entries, new, review = two_sets_languages({"a": first, "b": second}, [])
    assert entries == {}
    assert [(p["id"], sorted(p["languages"])) for p in new] == [
        (f"a:{DM}:TSC-G001:ultra_rare", ["de", "it"]), (f"b:{DM}:TSC-F001:ultra_rare", ["fr"])]
    assert [(r["set"], r["language"], r["number"], r["reason"]) for r in review] == [
        ("b", "de", "TSC-G001", "number-taken")]


def test_entries_on_english_prints_of_two_sets_may_share_a_number():
    # Dark Crisis and its 25th Anniversary Edition: two English prints numbered DCR-EN065, each with its German
    # printing DCR-DE065. An entry is refused only by a print's own number, never by another entry.
    dcr = ygo_set({"en": "DCR-EN", "de": "DCR-DE"},
                  [(code, ["unlimited"], [{"id": "x1", "suffix": "065", "rarity": "ultra"}]) for code in ("en", "de")])
    prints = [set_print(sid, "DCR-EN065", "ultra_rare") for sid in ("dark-crisis", "dark-crisis-25th")]
    entries, new, review = two_sets_languages({"dark-crisis": dcr, "dark-crisis-25th": dcr}, prints)
    assert {pid: by_lang["de"]["number"] for pid, by_lang in entries.items()} == {p["id"]: "DCR-DE065" for p in prints}
    assert (new, review) == ([], [])


def test_a_number_shared_with_its_own_print_or_another_card_is_not_taken():
    g = ygo_set({"na": "LOB-", "de": "LOB-"}, [(code, ["1st"], [{"id": "p1", "suffix": "001", "rarity": "ultra"}])
                                                for code in ("na", "de")])
    p = our_print("LOB-001", "ultra_rare")
    other = {"id": "lob-por:89631139:LOB-001:ultra_rare", "set": "lob-por", "number": "LOB-001", "rarity": "ultra_rare"}
    found, card_found, cards = lang_world(g, [p])
    cards.append({**our_card("89631139", "Blue-Eyes White Dragon"), "prints": [other]})
    entries, _, review = imp.match_languages(found, imp.place_english(found, card_found, cards), card_found, cards)
    assert entries == {p["id"]: {"de": {"number": "LOB-001", "editions": ["first"], "ygojsonId": "p1",
                                        "source": "ygojson"}}} and review == []


def test_an_entry_numbered_in_english_keeps_the_number_ygojson_gives():
    # YGOJSON and Yugipedia's Spanish list agree: the Spanish Power of the Duelist cards carry POTD-EN.
    g = ygo_set({"en": "POTD-EN", "sp": "POTD-EN", "it": "POTD-IT"},
                [(code, ["1st"], [{"id": "p1", "suffix": "042", "rarity": "ultra"}]) for code in ("en", "sp", "it")])
    p = our_print("POTD-EN042", "ultra_rare")
    found, card_found, cards = lang_world(g, [p])
    entries, new, review = imp.match_languages(found, imp.place_english(found, card_found, cards), card_found, cards)
    assert entries[p["id"]]["es"] == {"number": "POTD-EN042", "editions": ["first"], "ygojsonId": "p1",
                                      "source": "ygojson"}
    assert (set(entries[p["id"]]), new, review) == ({"es", "it"}, [], [])
    imp.apply_languages(cards, entries, new)
    card = {**cards[0], "kind": "monster", "frame": "normal", "hasEffect": False, "isTuner": False}
    sets = [our_set("lob", "Power of the Duelist", "POTD", editions=["first"])]
    spanish = ygjson.flatten(sets, {"046": {"cards": [card]}}, {"archetypes": []})["printings"][f"{p['id']}:es:first"]
    assert (spanish["number"], spanish["region"], spanish["language"]) == ("POTD-EN042", "EN", "es")
