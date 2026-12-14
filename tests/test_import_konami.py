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
         "kind": "spell", "frame": "spell", "spellTrapSubtype": "Normal", "hasEffect": True, "isTuner": False,
         "identifiers": {"ygoprodeckId": 4031928},
         "text": {"en": {"effect": "Target 1 monster."}, "fr": {"effect": "Old stale YGOJSON text."}},
         "prints": [{"id": "mrd:4031928:MRD-060:ultra_rare", "set": "mrd", "number": "MRD-060", "rarity": "ultra_rare"}]},
        # OCG-only print (region JP) must NOT get a false tcgDate
        {"id": "10000030", "passcode": 10000030, "name": "Magi Magi", "names": {"en": "Magi Magi"},
         "kind": "monster", "frame": "xyz", "hasEffect": True, "isTuner": False,
         "identifiers": {"ygoprodeckId": 10000030, "konamiId": 10113},
         "prints": [{"id": "misc:10000030:WJMP-JP018:ultra_rare", "set": "misc", "number": "WJMP-JP018",
                     "region": "JP", "rarity": "ultra_rare"}]},
        # OCG Spell missing spellTrapSubtype and ocgDate (Capsule Monster Chess)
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
    assert stats["spellTrapSubtypesAdded"] == 1
    assert stats["tcgDatesAdded"] == 1
    assert stats["ocgDatesAdded"] == 1

    coh, magi, cmc = cards
    assert coh["identifiers"]["konamiId"] == 4860
    assert coh["tcgDate"] == "2002-06-26"
    assert coh["names"]["fr"] == "Changement de Cœur"
    assert coh["text"]["fr"] == {"effect": "Ciblez 1 monstre.", "source": "konami"}
    assert "tcgDate" not in magi
    assert cmc["spellTrapSubtype"] == "Field"
    assert "monsterType" not in cmc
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
    assert truncated["skillCharacter"] == "Syrus Truesdale"
    assert "monsterType" not in truncated

    missing = import_ygoprodeck.card_entry({
        "id": 300302044, "name": "Believe in your Bro", "type": "Skill Card", "frameType": "skill",
        "race": "", "misc_info": [{"has_effect": 1}],
    })
    assert missing["skillCharacter"] == "Jaden & Syrus"
    assert "monsterType" not in missing


def test_rarities_konami_maps_numeric_ids_and_falls_back_to_canonical():
    assert rarities.konami(1) == "common"
    assert rarities.konami(47) == "starlight_rare"
    assert rarities.konami(51) == "qc_secret_rare"
    assert rarities.konami(999, "Ultra Rare") == "ultra_rare"
    assert rarities.konami(999, "Unknown Foil") == "unknown"
    assert set(rarities.KONAMI.values()) <= set(rarities.CODES)


def test_enrich_sets_prefers_existing_pid_and_ignores_1990_placeholder():
    sets = [
        {"id": "by-pid", "name": "Different Local Name", "code": "PID", "type": "promo",
         "editions": ["limited"], "source": "ygoprodeck", "identifiers": {"konamiDatabaseIds": [12345]},
         "releases": [{"language": "en", "name": "Different Local Name"}]},
        {"id": "shonen", "name": "Shonen Jump Promo", "code": "JMP", "type": "promo",
         "editions": ["limited"], "source": "ygoprodeck",
         "releases": [{"language": "en", "name": "Shonen Jump Promo"}]},
    ]
    packs = [
        konami_db.PackEntry(12345, "KONAMI OFFICIAL NAME", "2003-05-01", "packc11", "Promos", "2003"),
        konami_db.PackEntry(99999, "SHONEN JUMP PROMO", "1990-01-01", "packc11", "Magazines", "1990"),
    ]
    matched, unclaimed, stats = imp.enrich_sets(sets, ERAS, packs)
    assert matched["by-pid"][1] == "pid"
    assert sets[0]["releases"][0]["releaseDate"] == "2003-05-01" and sets[0]["era"] == "dm"
    assert matched["shonen"][1] == "exact_name"
    assert "releaseDate" not in sets[1]["releases"][0]
    assert "era" not in sets[1]
    assert unclaimed == [] and stats["datesAdded"] == 1


def test_english_fallback_in_cjk_hr_remarks_tokens_and_subset_locales():
    sets = [{"id": "tok", "releases": [{"language": "en", "name": "Tokens", "releaseDate": "2006-07-20"}]}]
    cards = [
        # Prize card with real Japanese name that Konami JA serves only in English.
        {"id": "501000006", "name": "Chimaera, the Master of Beasts",
         "names": {"en": "Chimaera, the Master of Beasts", "ja": "獣王キマイラ"},
         "kind": "monster", "frame": "effect", "hasEffect": True, "isTuner": False,
         "identifiers": {"ygoprodeckId": 501000006, "konamiId": 7374},
         "text": {"de": {"effect": "Bestehender Text.", "source": "konami"}}, "prints": []},
        # Token with dated print must NOT gain tcgDate.
        {"id": "100", "name": "Rose Token", "names": {"en": "Rose Token"},
         "kind": "token", "frame": "token", "hasEffect": False, "isTuner": False,
         "identifiers": {"ygoprodeckId": 100},
         "prints": [{"id": "tok:100:TOK-001:common", "set": "tok", "number": "TOK-001", "rarity": "common"}]},
        # Card with remark-only <hr> text must not overwrite existing text.
        {"id": "200", "name": "Alpha", "names": {"en": "Alpha"},
         "kind": "monster", "frame": "effect", "hasEffect": True, "isTuner": False,
         "identifiers": {"ygoprodeckId": 200, "konamiId": 2000},
         "text": {"es": {"effect": "Real YGOJSON text."}}, "prints": []},
    ]
    by_locale = {
        "en": {7374: _card_row(7374, "Chimaera, the Master of Beasts", effect="Must be Special Summoned.")},
        "ja": {7374: _card_row(7374, "Chimaera, the Master of Beasts", effect="Must be Special Summoned.")},
        "es": {2000: _card_row(2000, "Alfa", effect="<hr>Nombre actualizado.")},
    }
    assert imp.cards_needing_ocg_date(cards, by_locale["ja"], by_locale["en"]) == []

    imp.enrich_cards(cards, sets, by_locale)
    prize, token, alpha = cards
    assert prize["names"]["ja"] == "獣王キマイラ"
    assert "ja" not in prize["text"]
    # de was not in by_locale, so its Konami text was preserved.
    assert prize["text"]["de"] == {"effect": "Bestehender Text.", "source": "konami"}
    assert "tcgDate" not in token
    assert alpha["text"]["es"] == {"effect": "Real YGOJSON text."}


def test_check_locale_counts_refuses_empty_or_severely_truncated_parses():
    cards = [
        {"id": str(i), "text": {"de": {"effect": "x", "source": "konami"}}}
        for i in range(1, 201)
    ]
    assert imp.check_locale_counts(cards, {"de": {i: _card_row(i, f"C{i}") for i in range(1, 201)}}) == []
    assert imp.check_locale_counts(cards, {"de": {}}) != []
    assert imp.check_locale_counts(cards, {"de": {i: _card_row(i, f"C{i}") for i in range(1, 50)}}) != []

    # Full-pipeline scenario: import_ygoprodeck reset card texts to EN only, so cards has 0 Konami texts,
    # yet previous_counts from sources.json still guards against a severe drop.
    en_only = [{"id": str(i), "text": {"en": {"effect": "x"}}} for i in range(1, 201)]
    assert imp.check_locale_counts(
        en_only, {"de": {i: _card_row(i, f"C{i}") for i in range(1, 50)}}, previous_counts={"de": 200}
    ) != []
    assert imp.check_locale_counts(
        en_only, {"de": {i: _card_row(i, f"C{i}") for i in range(1, 180)}}, previous_counts={"de": 200}
    ) == []


def test_pinned_babelcdb_respects_manifest_override_and_update(tmp_path, monkeypatch):
    downloaded: list[str] = []
    sha_manifest = "a" * 40
    sha_head = "b" * 40
    sha_override = "c" * 40

    monkeypatch.setattr(babelcdb, "head", lambda: sha_head)
    monkeypatch.setattr(babelcdb, "cached_commit", lambda cache: downloaded[-1] if downloaded else None)
    monkeypatch.setattr(babelcdb, "download", lambda commit, cache: downloaded.append(commit))

    assert imp.pinned_babelcdb(cache=tmp_path, manifest={"babelcdb": {"commit": sha_manifest}}) == sha_manifest
    assert downloaded == [sha_manifest]
    # Already cached at manifest commit -> no second download.
    assert imp.pinned_babelcdb(cache=tmp_path, manifest={"babelcdb": {"commit": sha_manifest}}) == sha_manifest
    assert downloaded == [sha_manifest]
    # --update-babelcdb takes HEAD.
    assert imp.pinned_babelcdb(update=True, cache=tmp_path, manifest={"babelcdb": {"commit": sha_manifest}}) == sha_head
    assert downloaded == [sha_manifest, sha_head]
    # Explicit commit overrides both.
    assert imp.pinned_babelcdb(commit=sha_override, cache=tmp_path, manifest={"babelcdb": {"commit": sha_manifest}}) == sha_override
    assert downloaded == [sha_manifest, sha_head, sha_override]


def test_konami_aware_import_ygojson_and_import_languages():
    import import_ygojson

    card = {
        "id": "100", "name": "Alpha", "kind": "monster",
        "names": {"en": "Alpha", "de": "Konami DE", "zh-TW": "Stale Yugipedia TW"},
        "identifiers": {"ygoprodeckId": 100, "ygojsonId": "g-1"},
        "text": {
            "de": {"effect": "Konami DE text", "source": "konami"},
            "fr": {"effect": "Konami FR text", "source": "konami"},
            "it": {"effect": "Konami IT text", "source": "konami"},
            "es": {"effect": "Konami ES text", "source": "konami"},
            "pt": {"effect": "Konami PT text", "source": "konami"},
        },
    }
    ygo = {"id": "g-1", "text": {"de": {"name": "Old YGOJSON DE", "effect": "Old"}, "ja": {"name": "YGO JA"}}}
    import_ygojson.apply_card(card, ygo)
    assert card["names"]["de"] == "Konami DE"
    assert card["names"]["ja"] == "YGO JA"
    assert card["text"]["de"] == {"effect": "Konami DE text", "source": "konami"}

    # All 5 Western texts come from Konami and ja comes from YGOJSON -> cards_to_read skips this card.
    assert import_languages.cards_to_read([card], [ygo]) == []
    # Even though it is not in pages, stale Yugipedia-only zh-TW name is cleaned while Konami + YGOJSON stay.
    import_languages.yugipedia_cards([card], [ygo], {})
    assert card["names"]["de"] == "Konami DE"
    assert card["names"]["ja"] == "YGO JA"
    assert "zh-TW" not in card["names"]

    # A non-skill card with all 5 Western texts from Konami but no ja name from Konami or YGOJSON is still read.
    tcg_first = {**card, "id": "101", "identifiers": {"ygoprodeckId": 101}}
    assert import_languages.cards_to_read([tcg_first], [ygo]) == [tcg_first]
    skill_card = {**tcg_first, "id": "102", "kind": "skill"}
    assert import_languages.cards_to_read([skill_card], [ygo]) == []


def test_backfill_monster_fields_from_babelcdb_and_konami_normal_flavor_text():
    cards = [
        # Monster missing monsterType/attribute/level/atk/def/typeline (like Ilios)
        {"id": "19438484", "passcode": 19438484, "name": "Ilios the Black Sun Dragon",
         "names": {"en": "Ilios the Black Sun Dragon"}, "kind": "monster", "frame": "effect",
         "hasEffect": True, "isTuner": False, "identifiers": {"ygoprodeckId": 19438484, "konamiId": 23141},
         "prints": []},
        # Monster with unknown ATK/DEF in BabelCDB (-2)
        {"id": "20000001", "passcode": 20000001, "name": "Mystery", "names": {"en": "Mystery"},
         "kind": "monster", "frame": "effect", "hasEffect": True, "isTuner": False,
         "identifiers": {"ygoprodeckId": 20000001}, "prints": []},
        # Normal Monster receiving Konami DE text -> must land in flavorText
        {"id": "46986414", "passcode": 46986414, "name": "Dark Magician", "names": {"en": "Dark Magician"},
         "kind": "monster", "frame": "normal", "monsterType": "Spellcaster", "atk": 2500, "def": 2100,
         "typeline": ["Spellcaster", "Normal"], "subtypes": ["Normal"], "hasEffect": False, "isTuner": False,
         "identifiers": {"ygoprodeckId": 46986414, "konamiId": 4041}, "prints": []},
    ]
    cdb = {
        19438484: babelcdb.CdbCard(19438484, 1, 0, 0, 0x21, 1500, 0, 4, 0x2000, 0x20, "Ilios", "Effect."),
        20000001: babelcdb.CdbCard(20000001, 1, 0, 0, 0x21, -2, -2, 8, 0x2, 0x10, "Mystery", "Effect."),
    }
    by_locale = {
        "de": {4041: _card_row(4041, "Dunkler Magier", kind="monster", effect="Der ultimative Hexer.")},
    }
    stats = imp.enrich_cards(cards, [], by_locale, cdb)
    assert stats["monsterFieldsBackfilled"] == 2
    ilios, mystery, dm = cards
    assert (ilios["monsterType"], ilios["attribute"], ilios["level"], ilios["atk"], ilios["def"]) == (
        "Dragon", "dark", 4, 1500, 0
    )
    assert ilios["typeline"] == ["Dragon", "Effect"] and ilios["subtypes"] == ["Effect"]
    assert "rulings" in ilios
    assert mystery["atkUnknown"] is True and mystery["defUnknown"] is True
    assert "atk" not in mystery and "def" not in mystery
    assert dm["text"]["de"] == {"flavorText": "Der ultimative Hexer.", "source": "konami"}



