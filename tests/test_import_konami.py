import babelcdb
import import_konami as imp
import import_languages
import import_ygoprodeck
import konami_db
import rarities

ERAS = [
    {"code": "dm", "name": "Duel Monsters", "mechanic": "Fusion", "from": "2002-03-08", "to": "2005-05-31"},
    {"code": "vrains", "name": "VRAINS", "mechanic": "Link", "from": "2017-07-21"},
]


def _card_row(cid: int, name: str, *, kind: str = "monster", prop: str | None = None,
              effect: str | None = "Effect.", pend: str | None = None) -> konami_db.CardRow:
    return konami_db.CardRow(
        cid=cid, name=name, ruby=None, kind=kind, attribute="dark" if kind == "monster" else None,
        level=None, rank=None, link_rating=None, link_arrows=(), scale=None,
        atk=None, atk_unknown=False, def_=None, def_unknown=False,
        typeline=(), spell_trap_property=prop, effect=effect, pendulum_effect=pend,
        rarity_ids=(), default_iid=1,
    )


def test_enrich_sets_matches_by_pid_exact_and_normalised_name_and_backfills_date():
    sets = [
        {"id": "lob", "name": "Legend of Blue Eyes White Dragon", "code": "LOB", "type": "booster",
         "editions": ["first"], "source": "ygoprodeck",
         "releases": [{"language": "en", "name": "Legend of Blue Eyes White Dragon"}]},
        {"id": "duad", "name": "Duelist's Advance", "code": "DUAD", "type": "booster",
         "editions": ["first"], "source": "ygoprodeck",
         "releases": [{"language": "en", "name": "Duelist's Advance"}]},
    ]
    packs = [
        konami_db.PackEntry(1111001, "LEGEND OF BLUE EYES WHITE DRAGON", "2002-03-08", "packc1", "Booster Packs", "2002"),
        konami_db.PackEntry(2000001500000, "DUELIST’S ADVANCE!", "2025-07-03", "packc1", "Booster Packs", "2025"),
        konami_db.PackEntry(9999999, "UNCLAIMED PACK", "2026-01-01", "packc1", "Booster Packs", "2026"),
    ]
    matched, unclaimed, stats = imp.enrich_sets(sets, ERAS, packs)
    assert stats == {"matched": 2, "pidsAdded": 2, "datesAdded": 2}
    assert matched["lob"][1] == "exact_name"
    assert matched["duad"][1] == "normalised_name"
    assert sets[0]["identifiers"]["konamiDatabaseIds"] == [1111001]
    assert sets[0]["releases"][0]["releaseDate"] == "2002-03-08" and sets[0]["era"] == "dm"
    assert sets[1]["releases"][0]["releaseDate"] == "2025-07-03" and sets[1]["era"] == "vrains"
    assert [p.pid for p in unclaimed] == [9999999]


def test_enrich_cards_updates_multilingual_text_backfills_dates_and_fixes_spell_property():
    sets = [
        {"id": "mrd", "releases": [{"language": "en", "name": "Metal Raiders", "releaseDate": "2002-06-26"}]},
        {"id": "misc", "releases": [{"language": "en", "name": "Misc", "releaseDate": "2020-09-22"}]},
    ]
    cards = [
        # Missing konamiId + missing tcgDate despite dated TCG print
        {"id": "4031928", "passcode": 4031928, "name": "Change of Heart", "names": {"en": "Change of Heart"},
         "kind": "spell", "frame": "spell", "monsterType": "Normal", "hasEffect": True, "isTuner": False,
         "identifiers": {"ygoprodeckId": 4031928},
         "text": {"en": {"effect": "Target 1 monster."}, "fr": {"effect": "Old stale YGOJSON text."}},
         "prints": [{"id": "mrd:4031928:MRD-060:ultra_rare", "set": "mrd", "number": "MRD-060", "rarity": "ultra_rare"}]},
        # OCG-only print (region JP) must NOT get a false tcgDate
        {"id": "10000030", "passcode": 10000030, "name": "Magi Magi", "names": {"en": "Magi Magi"},
         "kind": "monster", "frame": "xyz", "hasEffect": True, "isTuner": False,
         "identifiers": {"ygoprodeckId": 10000030, "konamiId": 10113},
         "prints": [{"id": "misc:10000030:WJMP-JP018:ultra_rare", "set": "misc", "number": "WJMP-JP018",
                     "region": "JP", "rarity": "ultra_rare"}]},
        # OCG Spell missing monsterType and ocgDate (Capsule Monster Chess)
        {"id": "24056179", "passcode": 24056179, "name": "Capsule Monster Chess", "names": {"en": "Capsule Monster Chess"},
         "kind": "spell", "frame": "spell", "hasEffect": True, "isTuner": False,
         "identifiers": {"ygoprodeckId": 24056179, "konamiId": 23409}, "prints": []},
    ]
    by_locale = {
        "en": {4860: _card_row(4860, "Change of Heart", kind="spell", prop=None, effect="Target 1 monster.")},
        "fr": {4860: _card_row(4860, "Changement de Cœur", kind="spell", effect="Ciblez 1 monstre.")},
        "ja": {23409: _card_row(23409, "カプセル・モンスター・チェス", kind="spell", prop="Field", effect="効果")},
    }
    cdb = {
        24056179: babelcdb.CdbCard(24056179, 1, 0, 0, 0x80002, 0, 0, 0, 0, 0, "Capsule Monster Chess", "Field spell."),
    }
    ja_details = {
        23409: konami_db.CardDetail(
            cid=23409, name="カプセル・モンスター・チェス", ruby=None, locales=("ja",), illustration_ids=(1,),
            prints=(konami_db.CardPrint(1000009599000, "VJMP", "VJMP-JP291", "2026-06-19", 1, 4, "UR", "UR"),),
        )
    }

    stats = imp.enrich_cards(cards, sets, by_locale, cdb, ja_details)
    assert stats["konamiIdsAdded"] == 1
    assert stats["monsterTypesAdded"] == 1
    assert stats["tcgDatesAdded"] == 1
    assert stats["ocgDatesAdded"] == 1

    coh, magi, cmc = cards
    assert coh["identifiers"]["konamiId"] == 4860
    assert coh["tcgDate"] == "2002-06-26"
    assert coh["names"]["fr"] == "Changement de Cœur"
    assert coh["text"]["fr"] == {"effect": "Ciblez 1 monstre.", "source": "konami"}
    assert "tcgDate" not in magi
    assert cmc["monsterType"] == "Field"
    assert cmc["ocgDate"] == "2026-06-19"
    assert cmc["names"]["ja"] == "カプセル・モンスター・チェス"

    # import_languages must preserve Konami names & text when Yugipedia lacks them.
    ygo_cards = []
    import_languages.yugipedia_cards(cards, ygo_cards, {"4031928": None})
    assert coh["names"]["fr"] == "Changement de Cœur"
    assert coh["text"]["fr"] == {"effect": "Ciblez 1 monstre.", "source": "konami"}


def test_skill_character_truncation_and_missing_character_are_fixed():
    truncated = import_ygoprodeck.card_entry({
        "id": 300101001, "name": "Test Skill", "type": "Skill Card", "frameType": "skill",
        "race": "Syrus Truesda", "misc_info": [{"has_effect": 1}],
    })
    assert truncated["monsterType"] == "Syrus Truesdale"

    missing = import_ygoprodeck.card_entry({
        "id": 300302044, "name": "Believe in your Bro", "type": "Skill Card", "frameType": "skill",
        "race": "", "misc_info": [{"has_effect": 1}],
    })
    assert missing["monsterType"] == "Jaden & Syrus"


def test_rarities_konami_maps_numeric_ids_and_falls_back_to_canonical():
    assert rarities.konami(1) == "common"
    assert rarities.konami(47) == "starlight_rare"
    assert rarities.konami(51) == "qc_secret_rare"
    assert rarities.konami(999, "Ultra Rare") == "ultra_rare"
    assert rarities.konami(999, "Unknown Foil") == "unknown"
    assert set(rarities.KONAMI.values()) <= set(rarities.CODES)
