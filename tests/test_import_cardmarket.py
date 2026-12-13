from __future__ import annotations

import import_cardmarket


def test_clean_cardmarket_name_and_skill_parity():
    cards = [
        {"id": "1", "name": '"A" Cell Breeding Device', "kind": "spell"},
        {"id": "2", "name": "Evil★Twin Ki-sikil", "kind": "monster"},
        {"id": "3", "name": "Call of the Haunted", "kind": "trap"},
        {"id": "4", "name": "Destiny Draw", "kind": "spell"},
        {"id": "5", "name": "Destiny Draw", "kind": "skill"},
    ]
    by_exact, by_norm = import_cardmarket.build_card_index(cards)
    assert import_cardmarket.match_single_card('""A"" Cell Breeding Device', by_exact, by_norm) == "1"
    assert import_cardmarket.match_single_card("EvilTwin Ki-sikil", by_exact, by_norm) == "2"
    assert import_cardmarket.match_single_card("Call of the Haunted", by_exact, by_norm) == "3"
    # A (Skill) card must NOT collide with a non-skill trap of the same name, and MUST match its own Skill card.
    assert import_cardmarket.match_single_card("Call of the Haunted (Skill)", by_exact, by_norm) is None
    assert import_cardmarket.match_single_card("Destiny Draw", by_exact, by_norm) == "4"
    assert import_cardmarket.match_single_card("Destiny Draw (Skill)", by_exact, by_norm) == "5"


def test_match_metacards_skips_collisions():
    cards = [
        {"id": "1", "name": "Alpha", "kind": "monster"},
        {"id": "2", "name": "Beta", "kind": "monster"},
    ]
    by_exact, by_norm = import_cardmarket.build_card_index(cards)
    singles = [
        {"idProduct": 10, "name": "Alpha", "idMetacard": 100},
        {"idProduct": 11, "name": "Beta", "idMetacard": 200},
        {"idProduct": 12, "name": "Beta", "idMetacard": 201},
    ]
    assigned, collisions = import_cardmarket.match_metacards(singles, by_exact, by_norm)
    assert assigned == {"1": 100}
    assert len(collisions) == 1 and collisions[0]["card"] == "2"


def test_match_expansions_guards_legacy_ocg_and_25th_reprints():
    sets = [
        {"id": "lob", "name": "Legend of Blue Eyes White Dragon", "market": "tcg"},
        {"id": "lob-25th", "name": "Legend of Blue Eyes White Dragon (25th Anniversary Edition)", "market": "tcg"},
        {"id": "amde", "name": "Amazing Defenders", "market": "tcg"},
        {"id": "dbad-jp", "name": "Deck Build Pack: Amazing Defenders (OCG-JP)", "market": "ocg"},
        {"id": "marik-tcg", "name": "Marik Structure Deck", "market": "tcg"},
        {"id": "marik-jp", "name": "Structure Deck: Marik (OCG-JP)", "market": "ocg"},
    ]
    shared = {f"c{i}" for i in range(10)}
    marik_tcg = {f"m{i}" for i in range(10)}
    marik_jp = {f"m{i}" for i in range(6)} | {f"j{i}" for i in range(6)}
    set_cards = {
        "lob": shared, "lob-25th": shared, "amde": shared, "dbad-jp": shared,
        "marik-tcg": marik_tcg, "marik-jp": marik_jp,
    }
    exp_singles = {1: [], 2: [], 3: [], 4: [], 5: []}
    exp_nonsingles = {
        1: [{"name": "Legend of Blue Eyes White Dragon (LDB) Booster"}],  # legacy German split -> must skip
        2: [{"name": "Amazing Defenders Booster"}],
        3: [{"name": "Deck Build Pack: Amazing Defenders Booster"}],  # OCG-JP by exact OCG set name
        4: [{"name": "Legend of Blue Eyes White Dragon 25th Anniversary Booster"}],
        5: [{"name": "Structure Deck: Marik"}],  # TCG decklist overlaps marik-tcg 1.0 > marik-jp 0.375
    }
    exp_cards = {1: shared, 2: shared, 3: shared, 4: shared, 5: marik_tcg}

    matched, _unmatched = import_cardmarket.match_expansions(
        sets, exp_singles, exp_nonsingles, exp_cards, set_cards, {}
    )
    assert 1 not in matched
    assert matched[2][0] == "amde"
    assert matched[3][0] == "dbad-jp"
    assert matched[4][0] == "lob-25th"
    assert matched[5][0] == "marik-tcg"


def test_match_sealed_global_and_category():
    sealed = [
        {"id": "lob-booster", "set": "lob", "name": "Legend of Blue Eyes White Dragon Booster Pack",
         "category": "booster_pack"},
        {"id": "amde-box", "set": "amde", "name": "Amazing Defenders Display", "category": "booster_box"},
    ]
    nonsingles = [
        {"idProduct": 500, "idExpansion": 10, "idCategory": 6,
         "name": "Legend of Blue Eyes White Dragon Booster"},
        {"idProduct": 501, "idExpansion": 10, "idCategory": 6,
         "name": "Legend of Blue Eyes White Dragon (Japanese) Booster"},
        {"idProduct": 600, "idExpansion": 20, "idCategory": 42,
         "name": "Amazing Defenders Booster Box"},
    ]
    matched = import_cardmarket.match_sealed(sealed, nonsingles, {10: ("lob", "name"), 20: ("amde", "name")})
    assert matched == {"lob-booster": 500, "amde-box": 600}
