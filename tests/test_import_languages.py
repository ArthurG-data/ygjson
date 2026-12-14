import copy
import datetime
import json
from pathlib import Path

import import_languages as lang
import reconcile
import ygjson
import yugipedia

FIXTURES = Path(__file__).parent / "fixtures" / "yugipedia"
BPRO_FR = json.loads((FIXTURES / "set-card-list-bpro-fr.json").read_text(encoding="utf-8"))
BPRO = "burst-protocol"
ROKKET, HOLLOW, SOLO = "1001", "1002", "1003"
WESTERN = ("fr", "de", "it", "es", "pt")


def page(title, text, pageid=1):
    return {"pageid": pageid, "title": title, "revisions": [{"slots": {"main": {"content": text}}}]}


def set_list(region, rarities, *rows):
    return page(f"Set Card Lists:Burst Protocol (TCG-{region})",
                f"{{{{Set page header}}}}\n\n{{{{Set list|region={region}|rarities={rarities}|\n" + "\n".join(rows) + "\n}}")


SET_PAGES = {BPRO: page("Burst Protocol", "{{Infobox set\n| en_name = Burst Protocol\n| fr_name = Protocole d'Explosion\n"
                                          "| de_name = \n| eu_release_date = February 5, 2026\n"
                                          "| fr/de/it/sp_release_date = February 5, 2026\n"
                                          "| fr_image = BPRO-BoosterFR.png\n| prefix = BPRO\n}}", pageid=1135204)}


def bpro_print(card_id, number, rarity, **over):
    p = {"id": ygjson.print_id(BPRO, card_id, number, rarity, over.get("variant")), "set": BPRO, "number": number,
         "rarity": rarity}
    region = ygjson.region_of(number)
    return {**p, **({"region": region} if region else {}), **over}


def card(card_id, name, *prints, **over):
    return {"id": card_id, "name": name, "names": {"en": name}, "kind": "monster", "frame": "effect",
            "hasEffect": True, "isTuner": False, "isTournamentLegal": True, "isMatchWinner": False,
            "isPhysical": bool(prints), "games": ["paper"] if prints else [],
            "identifiers": {"ygoprodeckId": int(card_id)}, "prints": list(prints), **over}


def bpro_cards():
    return [card(ROKKET, "Rokket Loader", bpro_print(ROKKET, "BPRO-EN001", "starlight_rare"),
                 bpro_print(ROKKET, "BPRO-EN001", "ultra_rare")),
            card(HOLLOW, "Hollowrokket Dragon", bpro_print(HOLLOW, "BPRO-EN002", "common"))]


def bpro_world():
    s = {"id": BPRO, "code": "BPRO", "name": "Burst Protocol", "market": "tcg", "type": "booster",
         "editions": ["first"], "source": "ygoprodeck", "identifiers": {"yugipediaId": 1135204},
         "releases": [{"language": "en", "name": "Burst Protocol", "releaseDate": "2026-02-05"}]}
    return [s], bpro_cards()


def place(rows, cards, language="fr", held=None, mint_candidates=None):
    prints = [p for c in cards for p in c["prints"] if p["set"] == BPRO]
    return lang.place_rows(BPRO, language, rows, lang.names_to_cards(cards), prints, held,
                           mint_candidates=mint_candidates)


def bpro_lists(fr=BPRO_FR):
    return {(BPRO, language): fr if language == "fr" else None for language in WESTERN}


def reprint_set(sid):
    return {"id": sid, "code": "BPRO", "name": sid, "market": "tcg", "type": "booster", "editions": ["first"],
            "source": "ygoprodeck", "identifiers": {},
            "releases": [{"language": "en", "name": sid, "releaseDate": "2026-02-05"}]}


DE001 = set_list("DE", "Ultra Rare", "BPRO-DE001; Rokket Loader")


# --- Yugipedia's set card lists ----------------------------------------------------------------------------------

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


def test_place_rows_matches_translated_early_european_prefixes_by_slot_and_card():
    # Early European sets translated the prefix (MDM-F050 for SRL-050; LDD-F010 for LOB-E010) and sometimes renumbered.
    en_slot = bpro_print(ROKKET, "LOB-E010", "ultra_rare")
    en_renum = bpro_print(HOLLOW, "SDK-E008", "common")
    cards = [card(ROKKET, "Rokket Loader", en_slot), card(HOLLOW, "Hollowrokket Dragon", en_renum)]
    entries, review = place([("LDD-F010", "Rokket Loader", ["Ultra Rare"]),
                             ("DDK-F009", "Hollowrokket Dragon", ["Common"])], cards)
    assert entries == {
        en_slot["id"]: {"number": "LDD-F010", "source": "yugipedia"},
        en_renum["id"]: {"number": "DDK-F009", "source": "yugipedia"},
    }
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


def test_place_rows_sends_unplaced_rows_to_review():
    cards = bpro_cards()
    cards[1]["prints"][0]["languages"] = {"fr": {"number": "BPRO-FR002", "source": "yugipedia"}}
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


def test_a_row_keeps_an_english_number_and_one_held_by_another_set_goes_to_review():
    cards = bpro_cards()
    por = {"id": f"bpro-por:{HOLLOW}:BPRO-PT002:common", "set": "bpro-por", "number": "BPRO-PT002", "region": "PT",
           "rarity": "common"}
    cards[1]["prints"].append(por)
    held = lang.held_numbers((c["id"], p) for c in cards for p in c["prints"])
    entries, review = place([("BPRO-EN001", "Rokket Loader", ["Ultra Rare"])], cards, "es", held)
    assert (entries, review) == ({cards[0]["prints"][1]["id"]: {"number": "BPRO-EN001", "source": "yugipedia"}}, [])
    entries, review = place([("BPRO-PT002", "Hollowrokket Dragon", ["Common"])], cards, "pt", held)
    assert entries == {}
    assert [(r["number"], r["reason"]) for r in review] == [("BPRO-PT002", "number-taken")]


def test_list_titles_filters_older_sets_by_available_allpages_and_always_checks_recent():
    today = datetime.date(2026, 11, 28)
    old = {"id": "old", "releases": [{"language": "en", "name": "Old", "releaseDate": "2020-01-01"}]}
    new = {"id": "new", "releases": [{"language": "en", "name": "New", "releaseDate": "2026-10-01"}]}
    pages = {"old": page("Old Pack", ""), "new": page("New Pack", "")}
    available = {"Set Card Lists:Old Pack (TCG-FR)"}
    got = lang.list_titles([old, new], pages, available=available, today=today)
    assert got == {
        ("old", "fr"): "Set Card Lists:Old Pack (TCG-FR)",
        **{("new", language): f"Set Card Lists:New Pack (TCG-{region})"
           for language, region in lang.REGIONS.items()},
    }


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
    sets, cards = bpro_world()
    before = copy.deepcopy((sets, cards))
    assert lang.yugipedia_languages(sets, cards, SET_PAGES, bpro_lists(fr=None)) == ({}, [], [])
    assert (sets, cards) == before


def test_a_set_with_a_yugipedia_printing_gets_a_release_in_that_language():
    sets, cards = bpro_world()
    entries, new_prints, review = lang.yugipedia_languages(sets, cards, SET_PAGES, bpro_lists())
    # The fixture's 18 other rows, three of them in two rarities, name cards we lack: one review row per printing.
    assert len(entries) == 3 and new_prints == [] and [r["reason"] for r in review] == ["card-unmatched"] * 21
    assert sets[0]["releases"] == [
        {"language": "en", "name": "Burst Protocol", "releaseDate": "2026-02-05"},
        {"language": "fr", "name": "Protocole d'Explosion", "releaseDate": "2026-02-05", "prefix": "BPRO-FR",
         "keyArt": {"url": "https://yugipedia.com/wiki/Special:FilePath/BPRO-BoosterFR.png",
                    "source": "https://yugipedia.com/wiki/Burst_Protocol"}}]
    assert cards[0]["prints"][1]["languages"] == {"fr": {"number": "BPRO-FR001", "source": "yugipedia"}}


def test_unregioned_handles_se_region_and_no_region():
    assert lang.unregioned("BPRO-FR001") == "BPRO-001"
    assert lang.unregioned("EXPP-SEKR1") == "EXPP-SE1"
    assert lang.unregioned("IOC-SE1") == "IOC-SE1"
    assert lang.unregioned("LOB-001") == "LOB-001"


def test_yugipedia_languages_attaches_editions_from_set_page_gallery():
    sets, cards = bpro_world()
    sets[0]["editions"] = ["limited"]  # wrong placeholder edition on the set
    pages = {BPRO: page("Burst Protocol",
                        "{{Infobox set\n| en_name = Burst Protocol\n| fr_name = Protocole d'Explosion\n}}\n"
                        "<gallery>\nBPRO-FR.png | French<br />[[Set Card Galleries:Burst Protocol (TCG-FR-1E)|1st Edition]]\n</gallery>")}
    lang.yugipedia_languages(sets, cards, pages, bpro_lists())
    assert cards[0]["prints"][1]["languages"] == {
        "fr": {"number": "BPRO-FR001", "editions": ["first"], "source": "yugipedia"}}


def test_a_release_falls_back_to_english_name_and_european_date():
    sets, cards = bpro_world()
    bare = {BPRO: page("Burst Protocol", "{{Infobox set\n| en_name = Burst Protocol\n"
                                         "| eu_release_date = February 4, 2026\n}}")}
    de = set_list("DE", "Common", "BPRO-DE002; Hollowrokket Dragon")
    pt = set_list("PT", "Common", "BPRO-PT002; Hollowrokket Dragon")
    lang.yugipedia_languages(sets, cards, bare, {**bpro_lists(), (BPRO, "de"): de, (BPRO, "pt"): pt})
    assert sets[0]["releases"][1:] == [
        {"language": "fr", "name": "Burst Protocol", "releaseDate": "2026-02-04", "prefix": "BPRO-FR"},
        {"language": "de", "name": "Burst Protocol", "releaseDate": "2026-02-04", "prefix": "BPRO-DE"},
        {"language": "pt", "name": "Burst Protocol", "prefix": "BPRO-PT"}]  # pt does not take eu_release_date


def test_a_whole_run_and_a_rerun_give_the_same_releases_and_languages():
    sets, cards = bpro_world()
    lang.yugipedia_languages(sets, cards, SET_PAGES, bpro_lists())
    whole = copy.deepcopy((sets, cards))
    lang.yugipedia_languages(sets, cards, SET_PAGES, bpro_lists())
    assert (sets, cards) == whole
    # A page that no longer places anything removes its release and language entries.
    lang.yugipedia_languages(sets, cards, SET_PAGES, bpro_lists(fr=None))
    assert sets[0]["releases"] == [{"language": "en", "name": "Burst Protocol", "releaseDate": "2026-02-05"}]
    assert not any("languages" in p for c in cards for p in c["prints"])


def test_yugipedia_languages_mints_non_english_only_print_and_syncs_playability():
    sets, cards = bpro_world()
    # SOLO has no prints at all (isPhysical=False until the non-EN print is minted).
    cards.append(card(SOLO, "European Exclusive"))
    lists = {
        (BPRO, "pt"): set_list("PT", "Ultra Rare", "BPRO-PT099; European Exclusive"),
        (BPRO, "de"): set_list("DE", "Ultra Rare", "BPRO-DE099; European Exclusive"),
    }
    entries, new_prints, review = lang.yugipedia_languages(sets, cards, SET_PAGES, lists)
    assert entries == {} and review == [] and len(new_prints) == 1
    p = new_prints[0]
    # First language in ygjson.LANGUAGES order (de before pt) gives the print's number and ID.
    assert p["id"] == ygjson.print_id(BPRO, SOLO, "BPRO-DE099", "ultra_rare")
    assert p["source"] == "yugipedia" and p["number"] == "BPRO-DE099" and p["region"] == "DE"
    assert sorted(p["languages"]) == ["de", "pt"]
    assert cards[-1]["isPhysical"] is True and cards[-1]["games"] == ["paper"]
    assert ygjson._no_english_errors(p, []) == []
    # Printing IDs expand to both non-EN languages.
    printings = reconcile.printings_of(sets, {"001": {"cards": cards}})
    assert (p["id"], "de", "first") in printings and (p["id"], "pt", "first") in printings
    # Rerunning is idempotent.
    before = copy.deepcopy((sets, cards))
    lang.yugipedia_languages(sets, cards, SET_PAGES, lists)
    assert (sets, cards) == before


def test_an_english_print_wins_over_a_non_english_only_mint_for_the_same_number():
    sets, _ = bpro_world()
    sets.append(reprint_set("zz-reprint"))
    reprint = {**bpro_print(ROKKET, "BPRO-EN001", "ultra_rare"), "set": "zz-reprint",
               "id": ygjson.print_id("zz-reprint", ROKKET, "BPRO-EN001", "ultra_rare")}
    cards = [card(ROKKET, "Rokket Loader", reprint)]
    # Burst Protocol has no English print of Rokket Loader, while zz-reprint does: zz-reprint takes BPRO-DE001.
    entries, new_prints, review = lang.yugipedia_languages(
        sets, cards, SET_PAGES, {(BPRO, "de"): DE001, ("zz-reprint", "de"): DE001},
    )
    assert entries == {reprint["id"]: {"de": {"number": "BPRO-DE001", "source": "yugipedia"}}}
    assert new_prints == []
    assert [(r["set"], r["number"], r["reason"]) for r in review] == [(BPRO, "BPRO-DE001", "number-taken")]


def test_yugipedia_entries_on_english_prints_of_two_sets_may_share_a_number():
    # The Lost Art promotions: two English prints numbered alike in two sets, each with its own German printing.
    sets, cards = bpro_world()
    sets.append(reprint_set("zz-reprint"))
    reprint = {**bpro_print(ROKKET, "BPRO-EN001", "ultra_rare"), "set": "zz-reprint",
               "id": ygjson.print_id("zz-reprint", ROKKET, "BPRO-EN001", "ultra_rare")}
    cards[0]["prints"].append(reprint)
    entries, new_prints, review = lang.yugipedia_languages(
        sets, cards, SET_PAGES, {(BPRO, "de"): DE001, ("zz-reprint", "de"): DE001},
    )
    assert sorted(entries) == sorted([cards[0]["prints"][1]["id"], reprint["id"]])
    assert new_prints == [] and review == []


def test_save_language_review_writes_yugipedia_key(tmp_path):
    path = tmp_path / "languages.json"
    lang.save_language_review(path, [{"b": 2}])
    assert json.loads(path.read_text(encoding="utf-8")) == {"yugipedia": [{"b": 2}]}


# --- Yugipedia's card pages --------------------------------------------------------------------------------------

ASH = json.loads((FIXTURES / "card-ash-blossom.json").read_text(encoding="utf-8"))


def card_page(*fields, title="Some Card", pageid=1):
    return page(title, "{{CardTable2\n" + "\n".join(f"| {k} = {v}" for k, v in fields) + "\n}}", pageid=pageid)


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


def our_card(card_id, name="Ash", **over):
    ids = {"ygoprodeckId": int(card_id), **over.pop("identifiers", {})}
    return {"id": card_id, "name": name, "names": {"en": name}, "kind": over.pop("kind", "monster"),
            "frame": over.pop("frame", "effect"), "identifiers": ids, "prints": [],
            "text": {"en": {"effect": "English"}}, **over}


def test_which_cards_are_read_those_missing_konami_western_ja_or_konami_id():
    full_konami = {lang_: {"effect": "t", "source": "konami"} for lang_ in ("fr", "de", "it", "es", "pt", "ja")}
    cards = [
        our_card("1", identifiers={"konamiId": 100}, text={"en": {"effect": "e"}, **full_konami}),
        our_card("2", identifiers={"konamiId": 101},
                 text={"en": {"effect": "e"}, **{k: v for k, v in full_konami.items() if k != "pt"}}),
        our_card("3", identifiers={"konamiId": 102},
                 text={"en": {"effect": "e"}, **{k: v for k, v in full_konami.items() if k != "ja"}}),
        our_card("4", kind="skill", identifiers={"konamiId": 103},
                 text={"en": {"effect": "e"}, **{k: v for k, v in full_konami.items() if k != "ja"}}),
        our_card("5", text={"en": {"effect": "e"}, **full_konami}),  # missing konamiId
    ]
    assert [c["id"] for c in lang.cards_to_read(cards)] == ["2", "3", "5"]
    # A language filled by Yugipedia does not satisfy Konami coverage, so card 2 is still read on reruns.
    cards[1]["text"]["pt"] = {"effect": "filled", "source": "yugipedia"}
    assert [c["id"] for c in lang.cards_to_read(cards)] == ["2", "3", "5"]


def test_a_card_with_konami_text_keeps_it_and_gains_only_missing_languages():
    cards = [our_card("1", identifiers={"konamiId": 100},
                      text={"en": {"effect": "English"}, "fr": {"effect": "Texte", "source": "konami"}}),
             our_card("2")]
    cards[0]["names"]["fr"] = "Cendre"
    pages = {"1": ASH, "2": ASH}
    counts = lang.yugipedia_cards(cards, pages)
    ash_fr = lang.card_texts(yugipedia.wikitext(ASH))["fr"]
    assert cards[0]["text"]["fr"] == {"effect": "Texte", "source": "konami"}
    assert cards[0]["text"]["de"] == {**lang.card_texts(yugipedia.wikitext(ASH))["de"], "source": "yugipedia"}
    assert sorted(cards[0]["text"]) == ["de", "en", "es", "fr", "it", "ja", "ko", "pt", "zh-CN"]
    assert cards[1]["text"]["fr"] == {**ash_fr, "source": "yugipedia"}
    assert cards[0]["text"]["en"] == {"effect": "English"}  # English is never read
    assert cards[0]["names"]["fr"] == "Cendre" and cards[0]["names"]["de"] == "Aschenblüte & Freudiger Frühling"
    assert cards[1]["names"]["fr"] == "Floraison de Cendres et Joyeux Printemps"
    assert counts == {"texts": {"de": 2, "es": 2, "fr": 1, "it": 2, "ja": 2, "ko": 2, "pt": 2, "zh-CN": 2},
                      "names": {"de": 2, "es": 2, "fr": 1, "it": 2, "ja": 2, "ko": 2, "pt": 2, "zh-CN": 2}}


def test_yugipedia_cards_backfills_yugipedia_id_and_unique_konami_id_with_rulings():
    c1 = our_card("1", identifiers={"konamiId": 4041})
    c2 = our_card("2")
    c3 = our_card("3")
    pages = {
        "1": card_page(("database_id", "4041"), ("fr_name", "Un"), pageid=101),
        "2": card_page(("database_id", "4041"), ("fr_name", "Doublon"), pageid=102),  # duplicate konamiId -> skip
        "3": card_page(("database_id", "12950"), ("fr_name", "Trois"), pageid=103),
    }
    lang.yugipedia_cards([c1, c2, c3], pages)
    assert c1["identifiers"]["yugipediaIds"] == [101]
    assert "konamiId" not in c2["identifiers"] and c2["identifiers"]["yugipediaIds"] == [102]
    assert c3["identifiers"]["konamiId"] == 12950 and c3["identifiers"]["yugipediaIds"] == [103]
    assert c3["rulings"] == ygjson.rulings_for(12950)


def test_a_second_run_changes_nothing_and_what_yugipedia_stops_giving_disappears():
    cards = [our_card("1", identifiers={"konamiId": 100},
                      text={"en": {"effect": "English"}, "fr": {"effect": "Texte", "source": "konami"}}),
             our_card("2")]
    cards[0]["names"]["fr"] = "Cendre"
    pages = {"1": ASH, "2": ASH}
    lang.yugipedia_cards(cards, pages)
    once = copy.deepcopy(cards)
    lang.yugipedia_cards(cards, pages)
    assert cards == once
    shrunk = card_page(("fr_text", "Nouveau"), ("fr_pendulum_effect", "Pendule"), ("fr_name", "Nouveau nom"))
    lang.yugipedia_cards(cards, {"1": ASH, "2": shrunk})
    assert cards[1]["text"] == {"en": {"effect": "English"},
                                "fr": {"effect": "Nouveau", "pendulumEffect": "Pendule", "source": "yugipedia"}}
    assert cards[1]["names"] == {"en": "Ash", "fr": "Nouveau nom"}
    lang.yugipedia_cards(cards, {"1": ASH, "2": None})
    assert cards[1]["text"] == {"en": {"effect": "English"}} and cards[1]["names"] == {"en": "Ash"}
    assert cards[0]["names"]["fr"] == "Cendre" and cards[0]["text"]["fr"] == {"effect": "Texte", "source": "konami"}


def test_a_recent_cards_page_is_fetched_again(monkeypatch, tmp_path):
    by_id, by_title = [], []

    def fake(params):
        if "pageids" in params:
            ids = params["pageids"].split("|")
            by_id.append(sorted(ids))
            return {"query": {"pages": [{"pageid": int(i), "title": f"T{i}",
                                         "revisions": [{"slots": {"main": {"content": ""}}}]} for i in ids]}}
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


def test_card_page_key_keeps_cached_title_file_after_yugipedia_id_backfill(tmp_path):
    c = our_card("1", name="Backfilled Card", identifiers={"yugipediaIds": [555]})
    title_file = yugipedia.title_path("Backfilled Card", tmp_path)
    title_file.write_text("{}", encoding="utf-8")
    # page_555.json does not exist yet, while the title file does -> keep reading the cached title file offline.
    assert lang._card_page_key(c, tmp_path) == (None, "Backfilled Card")
    assert lang.page_path(c, tmp_path) == title_file
    # Once page_555.json exists, prefer the page id.
    (tmp_path / "page_555.json").write_text("{}", encoding="utf-8")
    assert lang._card_page_key(c, tmp_path) == (555, "Backfilled Card")
    assert lang.page_path(c, tmp_path) == tmp_path / "page_555.json"


def test_main_prints_each_steps_own_uncached_count(monkeypatch, tmp_path, capsys):
    cache = tmp_path / "yugipedia"
    cache.mkdir()
    (cache / "page_7.json").write_text("{}")  # card 2's page is cached, card 1's is not
    sets = [{"id": "s", "market": "tcg", "releases": [{"language": "en", "name": "S"}]}]
    cards = [our_card("1"), our_card("2", identifiers={"yugipediaIds": [7]})]
    monkeypatch.setattr(yugipedia, "DEFAULT_CACHE", cache)
    monkeypatch.setattr(yugipedia, "allpages", lambda *a, **k: [])
    monkeypatch.setattr(lang.ygjson, "load_sets", lambda: sets)
    monkeypatch.setattr(lang.ygjson, "load_cards", lambda: {"000": {"cards": cards}})
    monkeypatch.setattr(lang.ygjson, "save_json", lambda *_: None)
    monkeypatch.setattr(lang, "save_language_review", lambda *a, **k: None)
    monkeypatch.setattr(lang, "set_pages", lambda _: {})
    titles = {("s", language): f"List {language}" for language in ("fr", "de", "it")}
    (cache / yugipedia.title_path("List fr", cache).name).write_text("{}")  # one of the three lists is cached
    monkeypatch.setattr(lang, "list_titles", lambda *a, **k: titles)
    monkeypatch.setattr(lang, "set_card_lists", lambda *_, **__: {k: None for k in titles})
    monkeypatch.setattr(lang, "yugipedia_languages", lambda *_: ({}, [], []))
    monkeypatch.setattr(lang, "card_pages", lambda *_, **__: {"1": None, "2": None})
    monkeypatch.setattr(lang.sources, "yugipedia", lambda _: None)
    monkeypatch.setattr("sys.argv", ["import_languages.py"])
    lang.main()
    out = capsys.readouterr().out
    assert "set card lists: 3 asked for in 1 sets, 2 of them not cached" in out
    assert "card pages: 2 cards read, 1 of their pages not cached" in out


def test_card_texts_preserves_plain_newlines_and_routes_normal_flavor_text():
    p = card_page(
        ("fr_text", "Première ligne\nDeuxième ligne<br />● Troisième<!-- note\nmultiline --><ref>r\n2</ref>"),
        ("fr_pendulum_effect", "Pendule 1\nPendule 2"),
    )
    wt = yugipedia.wikitext(p)
    assert lang.card_texts(wt) == {
        "fr": {"effect": "Première ligne\nDeuxième ligne\n● Troisième", "pendulumEffect": "Pendule 1\nPendule 2"}
    }
    assert lang.card_texts(wt, frame="normal_pendulum") == {
        "fr": {"flavorText": "Première ligne\nDeuxième ligne\n● Troisième", "pendulumEffect": "Pendule 1\nPendule 2"}
    }


def test_card_pages_disambiguation_fallback_verified_by_id_or_skill(monkeypatch, tmp_path):
    store = {
        "Power of the Duelist": {"pageid": 10, "title": "Power of the Duelist",
                                 "revisions": [{"slots": {"main": {"content": "{{Infobox set|name=POTD}}"}}}]},
        "Power of the Duelist (card)": card_page(("password", "71599345"), ("database_id", "23878"),
                                                 ("ja_name", "パワー・オブ・ザ・デュエリスト")),
        "Wrong Card": {"pageid": 11, "title": "Wrong Card",
                       "revisions": [{"slots": {"main": {"content": "Disambiguation page"}}}]},
        "Wrong Card (card)": card_page(("password", "99999999"), ("ja_name", "別カード")),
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
    assert lang.card_names(yugipedia.wikitext(found["71599345"])) == {"ja": "パワー・オブ・ザ・デュエリスト"}
    assert lang.card_names(yugipedia.wikitext(found["12345678"])) == {}
    assert lang.card_names(yugipedia.wikitext(found["300302018"])) == {"fr": "Magie du Masque"}
    assert "No Page At All (card)" not in fetched
