import copy

import pytest

import ids
import import_tcgcsv as imp
import rarities
import tcgcsv
import ygjson

ERAS = [{"code": "dm", "name": "Duel Monsters", "mechanic": "Fusion", "from": "2002-03-08"}]


def mkset(set_id, name, code, kind="booster", editions=("unlimited",), source="ygoprodeck", **over):
    s = {"id": set_id, "code": code, "name": name, "market": "tcg", "type": kind, "editions": list(editions),
         "source": source, "releases": [{"language": "en", "name": name}]}
    s.update(over)
    return s


def mkprint(set_id, card_id, number, rarity, **over):
    region = ygjson.region_of(number)
    p = {"id": ygjson.print_id(set_id, card_id, number, rarity), "set": set_id, "number": number,
         **({"region": region} if region else {}), "rarity": rarity}
    p.update(over)
    return p


def mkcard(card_id, name, prints, **over):
    c = {"id": card_id, "name": name, "names": {"en": name}, "kind": "monster", "frame": "normal",
         "monsterType": "Spellcaster", "atk": 2500, "def": 2100, "typeline": ["Spellcaster", "Normal"],
         "subtypes": ["Normal"], "hasEffect": False,
         "isTuner": False, "isTournamentLegal": True, "isMatchWinner": False, "isPhysical": True, "games": ["paper"],
         "identifiers": {"ygoprodeckId": int(card_id)}, "prints": prints}
    c.update(over)
    return c


def mkgroup(group_id, name, abbreviation="", published="2002-03-08T00:00:00"):
    return {"groupId": group_id, "name": name, "abbreviation": abbreviation, "publishedOn": published}


_next_id = iter(range(1000, 10_000))


def single(group_id, name, number, rarity, product_id=None):
    return tcgcsv.Product(product_id=product_id or next(_next_id), group_id=group_id, name=name, clean_name=name,
                          image_url="", url="", extended={"Number": number, "Rarity": rarity})


def sealed(group_id, name, product_id=None):
    return tcgcsv.Product(product_id=product_id or next(_next_id), group_id=group_id, name=name, clean_name=name,
                          image_url="", url="https://tcg/x", extended={"Description": "x"})


def go(groups=(), products=None, prices=None, sets=(), cards=(), mapping=None, product_mapping=None,
       set_overrides=None):
    files = {"000": {"cards": copy.deepcopy(list(cards))}}
    out = imp.run(list(groups), products or {}, prices or {}, copy.deepcopy(list(sets)), files, mapping or {},
                  product_mapping=product_mapping or {}, set_overrides=set_overrides or {})
    out["cards"] = {c["id"]: c for c in out["files"]["000"]["cards"]}
    out["sets_by_id"] = {s["id"]: s for s in out["sets"]}
    return out


def prints_of(out, card_id):
    return {p["id"]: p for p in out["cards"][card_id]["prints"]}


# --- groups -----------------------------------------------------------------------------------------------------

def test_groups_match_by_five_rules_in_order():
    sets = [mkset("a", "Alpha Pack", "ALP"), mkset("b", "Beta Pack!", "BET"), mkset("c", "Gamma Pack", "GAM"),
            mkset("d", "Delta Pack", "DEL"), mkset("e", "Epsilon Pack", "EPS")]
    groups = [mkgroup(1, "Alpha Pack", "ALP"), mkgroup(2, "beta pack", "BET"), mkgroup(3, "Gamma Pack (Worldwide English)"),
              mkgroup(4, "The Delta Set", "XXX"), mkgroup(5, "Epsilon Booster", "EPS-EN")]
    found = imp.match_groups(groups, sets, {"4": {"set": "d", "why": "x"}})
    assert found["matches"] == {1: ("a", "exact_name"), 2: ("b", "normalised_name"), 3: ("c", "worldwide_english"),
                                4: ("d", "mapping"), 5: ("e", "abbreviation")}
    assert found["unmatched"] == [] and found["reprints"] == {}


def test_a_worldwide_english_group_joins_a_set_that_another_group_took():
    sets = [mkset("mr", "Metal Raiders", "MRD")]
    groups = [mkgroup(1, "Metal Raiders"), mkgroup(2, "Metal Raiders (Worldwide English)", "MRD-EN")]
    found = imp.match_groups(groups, sets, {})
    assert found["matches"] == {1: ("mr", "exact_name"), 2: ("mr", "worldwide_english")}
    out = go(groups, {}, {}, sets)
    assert out["sets_by_id"]["mr"]["tcgplayerGroupIds"] == [1, 2]


def test_rules_only_use_sets_and_groups_still_free():
    sets = [mkset("a", "Alpha", "ALP"), mkset("a2", "Alpha Two", "ALP")]
    groups = [mkgroup(1, "Alpha", "ALP"), mkgroup(2, "Other", "ALP")]
    found = imp.match_groups(groups, sets, {})
    # Group 1 takes "Alpha" by name; group 2's code ALP is now held by one free set, so it matches that.
    assert found["matches"] == {1: ("a", "exact_name"), 2: ("a2", "abbreviation")}


def test_abbreviation_needs_exactly_one_group_and_one_set_and_the_same_special_edition_kind():
    sets = [mkset("lob", "Legend", "LOB"), mkset("cb", "Cosmo Blazer", "CBLZ"),
            mkset("cbse", "Cosmo Blazer Special", "CBLZ", kind="special_edition"),
            mkset("x1", "X One", "XXX"), mkset("x2", "X Two", "XXX"), mkset("y", "Y", "YYY")]
    groups = [mkgroup(1, "Legend EN", "LOB-EN"), mkgroup(2, "Cosmo", "CBLZ-EN"), mkgroup(3, "Cosmo SE", "CBLZ-ENSE"),
              mkgroup(4, "Shared code", "XXX"), mkgroup(5, "Twin A", "YYY"), mkgroup(6, "Twin B", "YYY"),
              mkgroup(7, "No code", "")]
    found = imp.match_groups(groups, sets, {})
    assert found["matches"] == {1: ("lob", "abbreviation"), 2: ("cb", "abbreviation"), 3: ("cbse", "abbreviation")}
    assert [g["groupId"] for g in found["unmatched"]] == [4, 5, 6, 7]


def test_unmatched_groups_are_reviewed_with_the_sets_that_share_their_code():
    sets = [mkset("x1", "X One", "XXX"), mkset("x2", "X Two", "XXX")]
    out = go([mkgroup(4, "Shared code", "XXX-EN"), mkgroup(5, "Lonely", "")], sets=sets)
    assert out["review"]["groups"] == [
        {"groupId": 4, "name": "Shared code", "abbreviation": "XXX-EN", "candidates": ["x1", "x2"]},
        {"groupId": 5, "name": "Lonely", "abbreviation": "", "candidates": []}]


def test_a_reprint_group_mints_a_set_and_copies_the_prints_its_singles_name():
    parent = mkset("ret", "Retro Pack", "RP01", editions=("first", "unlimited"), era="dm", **{"tcgplayerGroupIds": [1]})
    cards = [mkcard("100", "Alpha", [mkprint("ret", "100", "RP01-EN001", "ultra_rare"),
                                      mkprint("ret", "100", "RP01-EN001", "common")]),
             mkcard("200", "Beta", [mkprint("ret", "200", "RP01-EN002", "rare")])]
    groups = [mkgroup(1, "Retro Pack", "RP01"), mkgroup(2, "Retro Pack (2020 Date Reprint)", "RP01", "2024-08-23T00:00:00")]
    products = {1: [], 2: [single(2, "Alpha", "RP01-EN001", "Ultra Rare"), single(2, "Beta", "RP01-EN002", "Rare")]}
    out = go(groups, products, {}, [parent], cards)
    new = out["sets_by_id"]["ret-2020-reprint"]
    assert new == {"id": "ret-2020-reprint", "code": "RP01", "name": "Retro Pack (2020 Date Reprint)", "market": "tcg",
                   "type": "booster", "editions": ["first", "unlimited"], "parent": "ret", "source": "tcgplayer",
                   "era": "dm", "tcgplayerGroupIds": [2],
                   "releases": [{"language": "en", "name": "Retro Pack (2020 Date Reprint)",
                                 "releaseDate": "2024-08-23"}]}
    alpha = prints_of(out, "100")
    # The common print is not named by a single, so it is not copied; the parent keeps all its prints.
    assert set(alpha) == {"ret:100:RP01-EN001:ultra_rare", "ret:100:RP01-EN001:common",
                          "ret-2020-reprint:100:RP01-EN001:ultra_rare"}
    copy_ = alpha["ret-2020-reprint:100:RP01-EN001:ultra_rare"]
    assert copy_["set"] == "ret-2020-reprint" and copy_["identifiers"]["tcgplayerProductIds"] == [products[2][0].product_id]
    assert "identifiers" not in alpha["ret:100:RP01-EN001:ultra_rare"]
    assert out["stats"]["groupRules"]["reprint"] == 1 and out["stats"]["minted"] == 2
    assert out["sets_by_id"]["ret"]["tcgplayerGroupIds"] == [1]


def test_a_reprint_set_takes_the_era_of_its_own_release_date_not_its_parents():
    eras = [{"code": "dm", "from": "2002-03-08", "to": "2005-05-31"}, {"code": "sevens", "from": "2020-08-07"}]
    parent = mkset("ret", "Retro Pack", "RP01", era="dm", **{"tcgplayerGroupIds": [1]})
    groups = [mkgroup(1, "Retro Pack", "RP01"), mkgroup(2, "Retro Pack (2020 Date Reprint)", "RP01", "2024-08-23T00:00:00")]
    files = {"000": {"cards": [mkcard("100", "Alpha", [mkprint("ret", "100", "RP01-EN001", "ultra_rare")])]}}
    out = imp.run(groups, {1: [], 2: [single(2, "Alpha", "RP01-EN001", "Ultra Rare")]}, {}, [parent], files, {}, eras)
    assert {s["id"]: s["era"] for s in out["sets"]} == {"ret": "dm", "ret-2020-reprint": "sevens"}


def test_a_reprint_hangs_off_the_candidate_that_holds_its_numbers():
    small = mkset("plain", "Collection", "LCK", kind="box_set")
    mega = mkset("mega", "Collection Mega Pack", "LCK")
    cards = [mkcard("100", "Alpha", [mkprint("mega", "100", "LCK-EN001", "rare")])]
    groups = [mkgroup(1, "Collection", "LCK"), mkgroup(2, "Collection (2020 Date Reprint)", "LCK")]
    out = go(groups, {2: [single(2, "Alpha", "LCK-EN001", "Rare")]}, {}, [small, mega], cards)
    assert out["sets_by_id"]["mega-2020-reprint"]["parent"] == "mega"
    assert "plain-2020-reprint" not in out["sets_by_id"]


def test_reprint_ids_do_not_collide_and_an_existing_reprint_set_keeps_its_identifiers_not_its_editions():
    parent = mkset("ret", "Retro Pack", "RP01", editions=("first", "unlimited"))
    old = mkset("ret-2020-reprint", "Retro Pack (2020 Date Reprint)", "RP01", source="tcgplayer", parent="ret",
                editions=["limited"], tcgplayerGroupIds=[2], identifiers={"yugipediaId": 7})
    groups = [mkgroup(2, "Retro Pack (2020 Date Reprint)", "RP01")]
    out = go(groups, {2: []}, {2: []}, [parent, old])
    assert [s["id"] for s in out["sets"]] == ["ret", "ret-2020-reprint"]
    assert out["sets_by_id"]["ret-2020-reprint"]["editions"] == ["first", "unlimited"]
    assert out["sets_by_id"]["ret-2020-reprint"]["identifiers"] == {"yugipediaId": 7}


def reprint_editions_world(reprint_subtypes):
    """Retro Pack, unlimited until its own group's 1st Edition price comes in, and its 2020 reprint."""
    parent = mkset("ret", "Retro Pack", "RP01", editions=("unlimited",))
    cards = [mkcard("100", "Alpha", [mkprint("ret", "100", "RP01-EN001", "rare")])]
    groups = [mkgroup(1, "Retro Pack", "RP01"), mkgroup(2, "Retro Pack (2020 Date Reprint)", "RP01")]
    products = {1: [single(1, "Alpha", "RP01-EN001", "Rare", 11)], 2: [single(2, "Alpha", "RP01-EN001", "Rare", 21)]}
    prices = {1: [price(11, "1st Edition"), price(11, "Unlimited")], 2: [price(21, sub) for sub in reprint_subtypes]}
    return groups, products, prices, [parent], cards


@pytest.mark.parametrize("reprint_subtypes, editions", [(["Unlimited"], ["unlimited"]), ([], ["first", "unlimited"])])
def test_a_reprint_sets_editions_are_its_groups_prices_else_its_parents_after_the_run(reprint_subtypes, editions):
    groups, products, prices, sets, cards = reprint_editions_world(reprint_subtypes)
    out = go(groups, products, prices, sets, cards)
    assert out["sets_by_id"]["ret"]["editions"] == ["first", "unlimited"]
    assert out["sets_by_id"]["ret-2020-reprint"]["editions"] == editions
    again = imp.run(groups, products, prices, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {})
    assert again["sets"] == out["sets"] and again["files"] == out["files"]


def test_a_reprint_sets_editions_leave_out_another_groups_product_and_that_print_keeps_its_own():
    # Product 12 of the original group lands on a print only the reprint set has, by number-other-set, priced in 1st
    # Edition: the reprint set stays at its own group's Unlimited, and only that print says 1st Edition.
    groups, products, prices, sets, cards = reprint_editions_world(["Unlimited"])
    cards[0]["prints"].append(mkprint("ret", "100", "RP01-EN002", "rare"))
    cards[0]["prints"].append(mkprint("ret-2020-reprint", "100", "RP01-EN099", "rare"))
    sets.append(mkset("ret-2020-reprint", "Retro Pack (2020 Date Reprint)", "RP01", source="tcgplayer", parent="ret",
                      tcgplayerGroupIds=[2]))
    products[1].append(single(1, "Alpha", "RP01-EN099", "Rare", 12))
    products[2].append(single(2, "Alpha", "RP01-EN002", "Rare", 22))  # priced in nothing
    prices[1] += [price(12, "1st Edition"), price(12, "Unlimited")]
    out = go(groups, products, prices, sets, cards)
    assert out["sets_by_id"]["ret-2020-reprint"]["editions"] == ["unlimited"]
    prints = prints_of(out, "100")
    assert prints["ret-2020-reprint:100:RP01-EN099:rare"]["tcgplayer"]["match"] == "number-other-set"
    assert prints["ret-2020-reprint:100:RP01-EN099:rare"]["editions"] == ["first", "unlimited"]
    assert "editions" not in prints["ret-2020-reprint:100:RP01-EN001:rare"]
    assert "editions" not in prints["ret-2020-reprint:100:RP01-EN002:rare"]  # no priced product: the set's Unlimited
    again = imp.run(groups, products, prices, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {})
    assert again["sets"] == out["sets"] and again["files"] == out["files"]


def anniversary_world(with_set):
    parent = mkset("doc", "Dark of Chaos", "DOC", editions=("unlimited",), era="dm", tcgplayerGroupIds=[1])
    sets = [parent]
    if with_set:
        sets.append(mkset("doc-25", "Dark of Chaos (25th Anniversary Edition)", "DOC", editions=("unlimited",)))
    cards = [mkcard("100", "Alpha", [mkprint("doc", "100", "DOC-EN001", "ultra_rare")]),
             mkcard("200", "Beta", [mkprint("doc", "200", "DOC-EN002", "common"), mkprint("doc", "200", "DOC-EN002", "rare")])]
    groups = [mkgroup(1, "Dark of Chaos", "DOC"),
              mkgroup(2, "Dark of Chaos (25th Anniversary Edition)", "DOC", "2023-04-21T00:00:00")]
    products = {1: [single(1, "Alpha", "DOC-EN001", "Ultra Rare", 11)],
                2: [single(2, "Alpha (QCSR)", "DOC-EN001", "Quarter Century Secret Rare", 21),
                    single(2, "Beta", "DOC-EN002", "Rare", 22), single(2, "Beta", "DOC-EN002", "Super Rare", 23),
                    single(2, "Gamma", "DOC-EN009", "Rare", 24)]}
    prices = {1: [price(11, "Unlimited")], 2: [price(21, "1st Edition"), price(22, "Unlimited"), price(23, "Unlimited")]}
    return go(groups, products, prices, sets, cards)


def price(product_id, sub):
    return {"productId": product_id, "subTypeName": sub}


def test_an_anniversary_group_with_no_set_of_its_name_mints_a_child_set():
    out = anniversary_world(with_set=False)
    child = out["sets_by_id"]["doc-25th-anniversary-edition"]
    assert child == {"id": "doc-25th-anniversary-edition", "code": "DOC", "name": "Dark of Chaos (25th Anniversary Edition)",
                     "market": "tcg", "type": "booster", "editions": ["first", "unlimited"], "parent": "doc",
                     "source": "tcgplayer", "era": "dm", "tcgplayerGroupIds": [2],
                     "releases": [{"language": "en", "name": "Dark of Chaos (25th Anniversary Edition)",
                                   "releaseDate": "2023-04-21"}]}
    assert out["stats"]["groupRules"]["reprint"] == 1 and out["review"]["groupAliases"] == []


def test_the_anniversary_children_hold_the_products_and_the_originals_do_not():
    for with_set in (False, True):
        out = anniversary_world(with_set)
        child = "doc-25" if with_set else "doc-25th-anniversary-edition"
        alpha, beta = prints_of(out, "100"), prints_of(out, "200")
        # A rarity the parent lacks is minted at TCGplayer's rarity, from the one card that holds the number.
        assert alpha[f"{child}:100:DOC-EN001:qc_secret_rare"]["identifiers"] == {"tcgplayerProductIds": [21]}
        assert beta[f"{child}:200:DOC-EN002:rare"]["identifiers"] == {"tcgplayerProductIds": [22]}
        assert beta[f"{child}:200:DOC-EN002:super_rare"]["identifiers"] == {"tcgplayerProductIds": [23]}
        assert alpha["doc:100:DOC-EN001:ultra_rare"]["identifiers"] == {"tcgplayerProductIds": [11]}
        for p in beta.values():
            if p["set"] == "doc":
                assert "identifiers" not in p
        assert out["review"]["groupAliases"] == []
        assert [r["productId"] for r in out["review"]["unmatched"]] == [24]


def test_a_childs_editions_come_from_its_own_group_and_not_the_parents():
    out = anniversary_world(with_set=False)
    # The 1st Edition is priced on the anniversary group only: the new set gets it, the parent does not.
    assert out["sets_by_id"]["doc"]["editions"] == ["unlimited"]
    assert out["sets_by_id"]["doc-25th-anniversary-edition"]["editions"] == ["first", "unlimited"]
    out = anniversary_world(with_set=True)
    assert out["sets_by_id"]["doc"]["editions"] == ["unlimited"]
    assert out["sets_by_id"]["doc-25"]["editions"] == ["first", "unlimited"]
    assert out["sets_by_id"]["doc-25"]["tcgplayerGroupIds"] == [2] and out["sets_by_id"]["doc"]["tcgplayerGroupIds"] == [1]


def test_a_group_this_run_matches_elsewhere_leaves_the_set_an_earlier_run_gave_it():
    # An earlier run put group 5 on "old"; today a set has the group's exact name, and group 6 is pinned by the mapping.
    sets = [mkset("old", "Old Pack", "OLD", tcgplayerGroupIds=[5, 6]), mkset("sdf", "Speed Duel: Finals", "SBC2"),
            mkset("pin", "Pinned Pack", "PIN")]
    groups = [mkgroup(5, "Speed Duel: Finals", "SBC2"), mkgroup(6, "Nothing Alike", "XYZ")]
    mapping = {"6": {"set": "pin", "why": "x"}}
    out = go(groups, {5: [], 6: []}, {}, sets, [], mapping)
    assert {s["id"]: s.get("tcgplayerGroupIds") for s in out["sets"]} == {"old": None, "sdf": [5], "pin": [6]}
    assert ygjson.validate(out["sets"], ERAS, out["files"], {"archetypes": []}) == []
    again = imp.run(groups, {5: [], 6: []}, {}, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), mapping)
    assert again["sets"] == out["sets"]


def test_a_group_whose_products_are_missing_or_that_the_listing_lacks_keeps_its_set():
    # Group 2 is listed, but its products are not in the input; group 3, which a set holds, is not listed.
    sets = [mkset("old", "Old Pack", "OLD", tcgplayerGroupIds=[2]), mkset("new", "New Pack", "NEW"),
            mkset("held", "Held Pack", "HLD", tcgplayerGroupIds=[3]), mkset("one", "One Pack", "ONE")]
    groups = [mkgroup(1, "One Pack", "ONE"), mkgroup(2, "New Pack", "NEW")]
    partial = go(groups, {1: []}, {}, sets)
    assert {s["id"]: s.get("tcgplayerGroupIds") for s in partial["sets"]} == {"old": [2], "new": None, "held": [3],
                                                                           "one": [1]}
    with_products = go(groups, {1: [], 2: []}, {}, sets)
    assert {s["id"]: s.get("tcgplayerGroupIds") for s in with_products["sets"]} == {"old": None, "new": [2],
                                                                                 "held": [3], "one": [1]}


def partial_listing_world():
    """Retro Pack (group 1), its 2020 reprint (group 2), a TCGplayer-minted set (group 3), and a set group 4 is pinned
    to by the mapping, each holding a product."""
    sets = [mkset("ret", "Retro Pack", "RP01", editions=("first", "unlimited")), mkset("pin", "Pinned Pack", "PIN")]
    cards = [mkcard("100", "Alpha", [mkprint("ret", "100", "RP01-EN001", "rare"), mkprint("pin", "100", "PIN-EN001", "rare")])]
    groups = [mkgroup(1, "Retro Pack", "RP01"), mkgroup(2, "Retro Pack (2020 Date Reprint)", "RP01"),
              mkgroup(3, "Speed Duel: Finals", "SBC2"), mkgroup(4, "Nothing Alike", "XYZ")]
    products = {1: [single(1, "Alpha", "RP01-EN001", "Rare", 11)], 2: [single(2, "Alpha", "RP01-EN001", "Rare", 21)],
                3: [single(3, "Alpha", "SBC2-EN001", "Rare", 31)], 4: [single(4, "Alpha", "PIN-EN001", "Rare", 41)]}
    prices = {1: [price(11, "1st Edition"), price(11, "Unlimited")], 2: [price(21, "Unlimited")],
              3: [price(31, "Unlimited")], 4: [price(41, "Unlimited")]}
    return groups, products, prices, sets, cards, {"4": {"set": "pin", "why": "x"}}


def test_a_listing_that_lacks_groups_the_data_holds_changes_nothing():
    groups, products, prices, sets, cards, mapping = partial_listing_world()
    full = go(groups, products, prices, sets, cards, mapping)
    assert {s["id"]: s.get("tcgplayerGroupIds") for s in full["sets"]} == {
        "pin": [4], "ret": [1], "ret-2020-reprint": [2], "speed-duel-finals": [3]}
    assert len(full["cards"]["100"]["prints"]) == 4
    # Groups 2, 3 and 4 drop out of the listing, as from a short or failed listing: their products stay where they were,
    # and so do their sets, the reprint set's copied print and the minted print.
    short = [g for g in groups if g["groupId"] == 1]
    again = imp.run(short, {1: products[1]}, {1: prices[1]}, copy.deepcopy(full["sets"]), copy.deepcopy(full["files"]),
                    mapping)
    assert again["sets"] == full["sets"] and again["files"] == full["files"]


@pytest.mark.parametrize("missing", ["listing", "products", "prices"])
def test_editions_stay_as_they_were_while_a_groups_products_or_prices_are_missing(missing):
    groups, products, prices, sets, cards, mapping = partial_listing_world()
    # An earlier run made the reprint set, and product 12 of the original group lands on a print only it has.
    sets.append(mkset("ret-2020-reprint", "Retro Pack (2020 Date Reprint)", "RP01", source="tcgplayer", parent="ret",
                      tcgplayerGroupIds=[2]))
    cards[0]["prints"].append(mkprint("ret-2020-reprint", "100", "RP01-EN099", "rare"))
    products[1].append(single(1, "Alpha", "RP01-EN099", "Rare", 12))
    prices[1] += [price(12, "1st Edition"), price(12, "Unlimited")]
    prices[4] = [price(41, "Limited")]
    full = go(groups, products, prices, sets, cards, mapping)
    editions = {s["id"]: s["editions"] for s in full["sets"]}
    assert editions["ret"] == ["first", "unlimited"] and editions["ret-2020-reprint"] == ["unlimited"]
    assert editions["pin"] == ["unlimited", "limited"]
    prints = prints_of(full, "100")
    assert prints["pin:100:PIN-EN001:rare"]["editions"] == ["limited"]
    assert prints["ret-2020-reprint:100:RP01-EN099:rare"]["editions"] == ["first", "unlimited"]
    # Groups 2 and 4 are missing from the listing, or listed without their products, or without their prices.
    if missing == "listing":
        groups = [g for g in groups if g["groupId"] not in (2, 4)]
    if missing in ("listing", "products"):
        products = {gid: ps for gid, ps in products.items() if gid not in (2, 4)}
    prices = {gid: rows for gid, rows in prices.items() if gid not in (2, 4)}
    again = imp.run(groups, products, prices, copy.deepcopy(full["sets"]), copy.deepcopy(full["files"]), mapping)
    assert again["sets"] == full["sets"] and again["files"] == full["files"]


@pytest.mark.parametrize("groups, products", [([], {}), ([mkgroup(1, "Retro Pack", "RP01")], {1: []})])
def test_main_refuses_an_empty_listing_and_writes_nothing(monkeypatch, groups, products):
    written = []
    monkeypatch.setattr("sys.argv", ["import_tcgcsv.py"])
    monkeypatch.setattr(imp.tcgcsv, "groups", lambda cache, refresh=False: groups)
    monkeypatch.setattr(imp.tcgcsv, "products", lambda gid, cache, refresh=False: products[gid])
    monkeypatch.setattr(imp.tcgcsv, "prices", lambda gid, cache, refresh=False: [])
    monkeypatch.setattr(imp.ygjson, "save_json", lambda path, body: written.append(path))
    with pytest.raises(SystemExit) as exit_:
        imp.main()
    assert exit_.value.code not in (None, 0) and "TCGCSV" in str(exit_.value.code)
    assert written == []


def test_a_set_tcgplayer_minted_for_a_group_that_now_matches_a_set_leaves():
    card = mkcard("100", "Alpha", [mkprint("lob", "100", "LOB-EN001", "rare")])
    group = mkgroup(9, "Speed Duel: Finals", "SBC2")
    products = {9: [single(9, "Alpha", "SBC2-EN001", "Rare", 7)]}
    out = go([group], products, {}, [LOB], [card])
    assert out["sets_by_id"]["speed-duel-finals"]["tcgplayerGroupIds"] == [9]
    # YGOPRODeck now lists the set and the print, under a slug of its own.
    sets = [*copy.deepcopy(out["sets"]), mkset("sdf", "Speed Duel: Finals", "SBC2")]
    files = copy.deepcopy(out["files"])
    files["000"]["cards"][0]["prints"].append(mkprint("sdf", "100", "SBC2-EN001", "rare"))
    again = imp.run([group], products, {}, sets, files, {})
    assert {s["id"]: s.get("tcgplayerGroupIds") for s in again["sets"]} == {"lob": None, "sdf": [9]}
    prints = {p["id"]: p for p in again["files"]["000"]["cards"][0]["prints"]}
    assert set(prints) == {"lob:100:LOB-EN001:rare", "sdf:100:SBC2-EN001:rare"}
    assert prints["sdf:100:SBC2-EN001:rare"]["identifiers"]["tcgplayerProductIds"] == [7]


def test_a_reprint_set_whose_group_now_matches_a_set_by_name_leaves_with_its_prints():
    parent = mkset("ret", "Retro Pack", "RP01", tcgplayerGroupIds=[1])
    reprint = mkset("ret-2020-reprint", "Retro Pack (2020 Date Reprint)", "RP01", source="tcgplayer", parent="ret",
                    tcgplayerGroupIds=[2])
    named = mkset("ret-dr", "Retro Pack (2020 Date Reprint)", "RP01")
    card = mkcard("100", "Alpha", [mkprint("ret", "100", "RP01-EN001", "rare"),
                                   mkprint("ret-2020-reprint", "100", "RP01-EN001", "rare")])
    groups = [mkgroup(1, "Retro Pack", "RP01"), mkgroup(2, "Retro Pack (2020 Date Reprint)", "RP01")]
    out = go(groups, {1: [], 2: []}, {}, [parent, reprint, named], [card])
    assert [s["id"] for s in out["sets"]] == ["ret", "ret-dr"] and out["sets_by_id"]["ret-dr"]["tcgplayerGroupIds"] == [2]
    assert [p["id"] for p in out["cards"]["100"]["prints"]] == ["ret:100:RP01-EN001:rare"]
    # While the group's products are missing, or the listing lacks it, nothing says it moved or went.
    for listed, products in ((groups, {1: []}), (groups[:1], {1: []})):
        kept = go(listed, products, {}, [parent, reprint], [card])
        assert [s["id"] for s in kept["sets"]] == ["ret", "ret-2020-reprint"] and len(kept["cards"]["100"]["prints"]) == 2


# --- singles ----------------------------------------------------------------------------------------------------

LOB = mkset("lob", "Legend of Blue Eyes", "LOB", **{"tcgplayerGroupIds": []})


def world(prints, extra_sets=(), card_name="Alpha"):
    """Set 'lob' matched to group 1, one card (id 100) holding the given prints."""
    return dict(groups=[mkgroup(1, "Legend of Blue Eyes", "LOB")], sets=[LOB, *extra_sets],
                cards=[mkcard("100", card_name, prints)])


def test_rule_1_number_and_rarity():
    w = world([mkprint("lob", "100", "LOB-EN001", "ultra_rare"), mkprint("lob", "100", "LOB-EN001", "common")])
    p = single(1, "Alpha (Ultra Rare)", "LOB-EN001", "Ultra Rare", 7)
    out = go(products={1: [p]}, **w)
    hit = prints_of(out, "100")["lob:100:LOB-EN001:ultra_rare"]
    assert hit["identifiers"] == {"tcgplayerProductIds": [7]}
    assert hit["tcgplayer"] == {"name": "Alpha (Ultra Rare)", "match": "number+rarity"}
    assert "identifiers" not in prints_of(out, "100")["lob:100:LOB-EN001:common"]
    assert out["stats"]["matches"] == {"number+rarity": 1}


def test_rule_2_number_alone_when_the_set_has_one_print_of_it():
    w = world([mkprint("lob", "100", "LOB-EN001", "rare")])
    out = go(products={1: [single(1, "Alpha", "LOB-EN001", "Ultra Rare", 7)]}, **w)
    assert prints_of(out, "100")["lob:100:LOB-EN001:rare"]["tcgplayer"]["match"] == "number"


def test_two_prints_of_the_number_and_none_at_the_rarity_is_ambiguous():
    w = world([mkprint("lob", "100", "LOB-EN001", "rare"), mkprint("lob", "100", "LOB-EN001", "common")])
    out = go(products={1: [single(1, "Alpha", "LOB-EN001", "Ultra Rare", 7)]}, **w)
    (r,) = out["review"]["unmatched"]
    assert r["productId"] == 7 and r["reason"].startswith("ambiguous: 2 prints of LOB-EN001")
    assert all("identifiers" not in p for p in out["cards"]["100"]["prints"])


def test_rule_3_an_unknown_rarity_print_takes_tcgplayers_rarity():
    w = world([mkprint("lob", "100", "LOB-EN001", "unknown", rawRarity="New", region="EN")])
    out = go(products={1: [single(1, "Alpha", "LOB-EN001", "Secret Rare", 7)]}, **w)
    (key, p), = prints_of(out, "100").items()
    assert key == "lob:100:LOB-EN001:secret_rare" == p["id"]
    # YGOPRODeck's string stays: it is what tells a later run alone that the rarity is TCGplayer's.
    assert p["rarity"] == "secret_rare" and p["rawRarity"] == "New" and p["region"] == "EN"
    assert p["tcgplayer"]["match"] == "number+rarity-from-tcgplayer" and p["identifiers"]["tcgplayerProductIds"] == [7]
    assert out["stats"]["rekeyed"] == 1


def test_a_print_whose_rarity_ygoprodeck_now_gives_matches_by_number_and_rarity_as_a_fresh_build_does():
    w = world([mkprint("lob", "100", "LOB-EN001", "unknown", rawRarity="New")])
    products = {1: [single(1, "Alpha", "LOB-EN001", "Secret Rare", 7)]}
    out = go(products=products, **w)
    # YGOPRODeck now lists the print at secret_rare, so it has no rawRarity, and import_ygoprodeck carries the earlier
    # run's tcgplayer block over to it by id.
    files = copy.deepcopy(out["files"])
    files["000"]["cards"][0]["prints"][0].pop("rawRarity", None)
    again = imp.run(w["groups"], products, {}, copy.deepcopy(out["sets"]), files, {})
    fresh = go(products=products, **world([mkprint("lob", "100", "LOB-EN001", "secret_rare")]))
    assert again["files"] == fresh["files"]
    assert again["files"]["000"]["cards"][0]["prints"][0]["tcgplayer"]["match"] == "number+rarity"


def test_the_products_after_a_re_key_match_by_number_and_rarity_on_every_run():
    # The plain product re-keys the print in pass 2. The misprint and a second plain product, later in that pass, then
    # find it at their own rarity: that is a number+rarity match, as it is on a rerun, where pass 1 finds it.
    w = world([mkprint("lob", "100", "LOB-EN001", "unknown", rawRarity="New")])
    products = {1: [single(1, "Alpha", "LOB-EN001", "Common", 7), single(1, "Alpha", "LOB-EN001", "Common", 8),
                    single(1, "Alpha (Unlimited Misprint)", "LOB-EN001", "Common", 9)]}
    prices = {1: [price(7, "1st Edition"), price(8, "Unlimited"), price(9, "Unlimited")]}
    out = go(products=products, prices=prices, **w)
    prints = prints_of(out, "100")
    assert prints["lob:100:LOB-EN001:common"]["tcgplayer"]["match"] == "number+rarity-from-tcgplayer"
    assert prints["lob:100:LOB-EN001:common:unlimited-misprint"]["tcgplayer"]["match"] == "number+rarity"
    again = imp.run(w["groups"], products, prices, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {})
    assert again["files"] == out["files"] and again["stats"]["matches"] == out["stats"]["matches"]


def test_an_exact_match_is_made_before_a_fuzzy_one_can_take_the_print():
    w = world([mkprint("lob", "100", "LOB-EN001", "unknown", rawRarity="2"),
               mkprint("lob", "100", "LOB-EN001", "secret_rare")])
    fuzzy = single(1, "Alpha (Ultra Rare)", "LOB-EN001", "Ultra Rare", 5)  # lower id, goes first within a pass
    exact = single(1, "Alpha (Secret Rare)", "LOB-EN001", "Secret Rare", 9)
    out = go(products={1: [fuzzy, exact]}, **w)
    prints = prints_of(out, "100")
    assert prints["lob:100:LOB-EN001:secret_rare"]["identifiers"]["tcgplayerProductIds"] == [9]
    assert prints["lob:100:LOB-EN001:ultra_rare"]["identifiers"]["tcgplayerProductIds"] == [5]


def test_an_unknown_rarity_print_no_product_takes_goes_beside_a_print_of_its_card_and_number():
    # Magnificent Monsters: YGOPRODeck lists MAMO-EN001 at "New" beside its Grand Master Rare. The note names no print.
    w = world([mkprint("lob", "100", "LOB-EN001", "unknown", rawRarity="New", region="EN"),
               mkprint("lob", "100", "LOB-EN001", "grand_master_rare", region="EN")])
    products = {1: [single(1, "Alpha (GMR)", "LOB-EN001", "Grand Master Rare", 7)]}
    out = go(products=products, **w)
    assert list(prints_of(out, "100")) == ["lob:100:LOB-EN001:grand_master_rare"]
    assert out["stats"]["unknownDropped"] == 1
    again = imp.run(w["groups"], products, {}, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {})
    assert again["files"] == out["files"] and again["stats"]["unknownDropped"] == 0


def test_an_unknown_rarity_print_stays_alone_at_its_number_or_beside_another_cards_print():
    alone = world([mkprint("lob", "100", "LOB-EN001", "unknown", rawRarity="New"),
                   mkprint("lob", "100", "LOB-EN002", "rare")])
    assert "lob:100:LOB-EN001:unknown" in prints_of(go(**alone), "100")
    other_card = dict(alone, cards=[mkcard("100", "Alpha", [mkprint("lob", "100", "LOB-EN001", "unknown",
                                                                    rawRarity="New")]),
                                    mkcard("200", "Beta", [mkprint("lob", "200", "LOB-EN001", "rare")])])
    assert "lob:100:LOB-EN001:unknown" in prints_of(go(**other_card), "100")


def test_an_unknown_rarity_print_stays_while_its_sets_group_is_undecided():
    # Group 1's products are missing from the input, so one of them may yet give the print TCGplayer's rarity.
    lob = mkset("lob", "Legend of Blue Eyes", "LOB", tcgplayerGroupIds=[1])
    w = dict(world([mkprint("lob", "100", "LOB-EN001", "unknown", rawRarity="New"),
                    mkprint("lob", "100", "LOB-EN001", "rare")]), sets=[lob])
    out = go(products={}, **w)
    assert "lob:100:LOB-EN001:unknown" in prints_of(out, "100") and out["stats"]["unknownDropped"] == 0


def test_rule_4_a_number_in_exactly_one_other_set_is_an_alias():
    tins = mkset("tins", "Collectible Tins 2012 Wave 1", "CT09")
    cards = [mkcard("100", "Alpha", [mkprint("tins", "100", "CT09-EN001", "ultra_rare")])]
    groups = [mkgroup(1, "2012 Collectors Tin"), mkgroup(2, "Other", "ZZ")]
    products = {1: [single(1, "Alpha", "CT09-EN001", "Ultra Rare", 7), single(1, "Alpha (Alternate Art)", "CT09-EN001", "Ultra Rare", 8)]}
    out = go(groups, products, {}, [LOB, tins], cards)
    p = prints_of(out, "100")["tins:100:CT09-EN001:ultra_rare"]
    assert p["tcgplayer"]["match"] == "number-other-set" and p["identifiers"]["tcgplayerProductIds"] == [7]
    art = prints_of(out, "100")["tins:100:CT09-EN001:ultra_rare:alternate-art"]
    assert art["identifiers"]["tcgplayerProductIds"] == [8]
    assert out["review"]["groupAliases"] == [{"groupId": 1, "name": "2012 Collectors Tin", "setsHit": {"tins": 2}}]
    assert out["review"]["groups"][0]["groupId"] == 1  # the group itself stays unmatched


def test_rule_4_also_applies_when_the_groups_set_lacks_the_number():
    other = mkset("other", "Other Set", "OTH")
    cards = [mkcard("100", "Alpha", [mkprint("other", "100", "OTH-EN001", "rare")])]
    out = go([mkgroup(1, "Legend of Blue Eyes", "LOB")], {1: [single(1, "Alpha", "OTH-EN001", "Rare", 7)]}, {},
             [LOB, other], cards)
    assert prints_of(out, "100")["other:100:OTH-EN001:rare"]["tcgplayer"]["match"] == "number-other-set"
    assert out["review"]["groupAliases"][0]["setsHit"] == {"other": 1}


def test_rule_5_review_reasons():
    two = [mkset("s1", "S1", "S1"), mkset("s2", "S2", "S2")]
    cards = [mkcard("100", "Alpha", [mkprint("s1", "100", "AAA-EN001", "rare"), mkprint("s2", "100", "AAA-EN001", "rare")])]
    products = {1: [single(1, "A", "AAA-EN001", "Rare", 1), single(1, "B", "ZZZ-EN001", "Rare", 2),
                    tcgcsv.Product(3, 1, "C", "C", "", "", {"Rarity": "Promo"})]}
    out = go([mkgroup(1, "Legend of Blue Eyes", "LOB")], products, {}, [LOB, *two], cards)
    reasons = {r["productId"]: r["reason"] for r in out["review"]["unmatched"]}
    assert reasons[1].startswith("the number is in 2 other sets: s1, s2")
    assert reasons[2] == "no print has this number, and its name is not one card"
    assert reasons[3] == "TCGplayer gives it no card number"
    assert {"productId": 1, "name": "A", "groupId": 1, "number": "AAA-EN001", "rarity": "Rare",
            "reason": reasons[1]} in out["review"]["unmatched"]


def test_a_product_in_a_group_with_no_set_whose_name_is_no_card_goes_to_review_and_mints_no_set():
    out = go([mkgroup(1, "Mystery Promos", "")], {1: [single(1, "A", "ZZZ-EN001", "Rare", 2)]}, {}, [LOB], [])
    assert out["review"]["unmatched"][0]["reason"] == "no print has this number, and its name is not one card"
    assert set(out["sets_by_id"]) == {"lob"}


def test_a_number_no_print_has_mints_a_print_in_the_groups_set():
    w = world([mkprint("lob", "100", "LOB-EN001", "rare")])
    out = go(products={1: [single(1, "Alpha", "LOB-EN999", "Super Rare", 7)]}, **w)
    p = prints_of(out, "100")["lob:100:LOB-EN999:super_rare"]
    assert p["source"] == "tcgplayer" and p["region"] == "EN" and p["number"] == "LOB-EN999"
    assert p["tcgplayer"]["match"] == "minted" and p["identifiers"]["tcgplayerProductIds"] == [7]
    assert out["review"]["unmatched"] == []


def test_mint_refuses_non_english_regions_and_non_english_exclusives():
    w = world([mkprint("lob", "100", "LOB-EN001", "rare")])
    products = {1: [
        single(1, "Alpha", "WJMP-JP018", "Ultra Rare", 7),
        single(1, "Alpha", "TFK-SP001", "Secret Rare", 8),
        single(1, "Alpha (Japanese Exclusive)", "LOB-099", "Ultra Rare", 9),
        single(1, "Alpha (Japanese Artwork)", "LOB-EN099", "Ultra Rare", 10),
    ]}
    out = go(products=products, **w)
    assert set(prints_of(out, "100")) == {"lob:100:LOB-EN001:rare", "lob:100:LOB-EN099:ultra_rare"}
    reasons = {r["productId"]: r["reason"] for r in out["review"]["unmatched"]}
    assert reasons == {
        7: "no print has this number, and its region JP is not English",
        8: "no print has this number, and its region SP is not English",
        9: "no print has this number, and TCGplayer lists it as a non-English exclusive",
    }


def test_a_group_with_no_set_mints_one_set_and_finds_it_again_on_a_rerun():
    card = mkcard("100", "Alpha", [mkprint("lob", "100", "LOB-EN001", "rare")])
    group = mkgroup(23652, "Speed Duel: Battle City Finals", "SBC2", "2026-07-24T00:00:00")
    products = {23652: [single(23652, "Alpha (SR)", "SBC2-EN001", "Super Rare", 7)]}
    prices = {23652: [{"productId": 7, "subTypeName": "1st Edition"}]}
    out = go([group], products, prices, [LOB], [card])
    s = out["sets_by_id"]["speed-duel-battle-city-finals"]
    assert (s["source"], s["code"], s["type"], s["editions"]) == ("tcgplayer", "SBC2", "speed_duel", ["first"])
    assert s["releases"][0]["releaseDate"] == "2026-07-24" and s["tcgplayerGroupIds"] == [23652]
    assert "speed-duel-battle-city-finals:100:SBC2-EN001:super_rare" in prints_of(out, "100")
    again = imp.run([group], products, prices, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {})
    assert again["sets"] == out["sets"] and again["files"] == out["files"]
    assert prints_of(again | {"cards": {c["id"]: c for c in again["files"]["000"]["cards"]}}, "100")[
        "speed-duel-battle-city-finals:100:SBC2-EN001:super_rare"]["tcgplayer"]["match"] == "minted"


def test_tcgplayers_other_name_for_a_card_becomes_an_alias_unless_another_card_has_it():
    w = world([mkprint("lob", "100", "LOB-EN001", "rare"), mkprint("lob", "100", "LOB-EN002", "rare")])
    w["cards"].append(mkcard("200", "Luster", [mkprint("lob", "200", "LOB-EN003", "rare")]))
    products = {1: [single(1, "Old Alpha (Rare)", "LOB-EN001", "Rare", 7), single(1, "Luster", "LOB-EN002", "Rare", 8)]}
    out = go(products=products, **w)
    assert out["cards"]["100"]["aliases"] == ["Old Alpha"] and "aliases" not in out["cards"]["200"]


def test_a_beta_name_alias_mints_a_print_when_no_card_has_that_name():
    card = mkcard("100", "Red-Eyes Black Dragon", [mkprint("lob", "100", "LOB-070", "ultra_rare")])
    card |= {"betaName": "Red-Eyes B. Dragon", "aliases": ["Red-Eyes B. Dragon"]}
    group = mkgroup(1, "Legend of Blue Eyes", "LOB")
    out = go([group], {1: [single(1, "Red-Eyes B. Dragon", "LOB-999", "Rare", 7)]}, {}, [LOB], [card])
    assert "lob:100:LOB-999:rare" in prints_of(out, "100") and out["cards"]["100"]["aliases"] == ["Red-Eyes B. Dragon"]


def alias_world(**card_over):
    """Card 100 is "Synchro Blast Wave". TCGplayer sells its LOB print as "Synch Blast Wave" (product 9), and the same
    name under a number no print has (product 5, OTS Tournament Pack 22): 505920 and 724521 in the real data."""
    card = mkcard("100", "Synchro Blast Wave", [mkprint("lob", "100", "LOB-EN001", "common"), *card_over.pop("prints", [])])
    card.update(card_over)
    groups = [mkgroup(1, "Legend of Blue Eyes", "LOB"), mkgroup(2, "OTS Tournament Pack 22", "OP22")]
    sets = [LOB, mkset("ots22", "OTS Tournament Pack 22", "OP22", kind="promo")]
    products = {1: [single(1, "Synch Blast Wave", "LOB-EN001", "Common", 9)],
                2: [single(2, "Synch Blast Wave", "OP22-EN021", "Common", 5)]}
    return groups, products, sets, card


def test_a_name_tcgplayer_sells_a_card_under_in_this_run_mints_a_print():
    groups, products, sets, card = alias_world()
    out = go(groups, products, {}, sets, [card])
    prints = prints_of(out, "100")
    assert prints["ots22:100:OP22-EN021:common"]["identifiers"]["tcgplayerProductIds"] == [5]
    assert out["cards"]["100"]["aliases"] == ["Synch Blast Wave"] and out["review"]["unmatched"] == []
    again = imp.run(groups, products, {}, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {})
    assert again["sets"] == out["sets"] and again["files"] == out["files"]


def test_a_name_an_earlier_run_derived_never_mints_a_print_and_leaves_when_no_product_sells_the_card_under_it():
    # An earlier run tied product 7 by number and wrote its name as an alias; TCGplayer has since moved it to a number
    # no print has. Read back, the alias would mint a print for it from the importer's own output.
    held = mkprint("lob", "100", "LOB-EN001", "rare", identifiers={"tcgplayerProductIds": [7]},
                   tcgplayer={"name": "Old Alpha", "match": "number+rarity"})
    w = world([held])
    w["cards"][0]["aliases"] = ["Old Alpha"]
    products = {1: [single(1, "Old Alpha", "LOB-EN999", "Rare", 7)]}
    out = go(products=products, **w)
    clean = world([mkprint("lob", "100", "LOB-EN001", "rare")])
    assert out["files"] == go(products=products, **clean)["files"]
    assert set(prints_of(out, "100")) == {"lob:100:LOB-EN001:rare"} and "aliases" not in out["cards"]["100"]
    assert [r["productId"] for r in out["review"]["unmatched"]] == [7]


def test_a_name_a_group_missing_from_the_input_sells_the_card_under_stays_and_still_mints():
    # Group 1's products are missing this run, so product 9 stays on its print, and its name stays an alias: product 5
    # of group 2, which is complete, mints its print from that name as before.
    groups, products, sets, card = alias_world()
    full = go(groups, products, {}, sets, [card])
    again = imp.run(groups, {2: products[2]}, {}, copy.deepcopy(full["sets"]), copy.deepcopy(full["files"]), {})
    assert again["files"] == full["files"]


def test_a_product_never_joins_a_print_holding_a_product_this_run_cannot_decide():
    # Product 8 (group 2, whose set lacks the number) is refused at LOB-EN001, which holds product 7 at another rarity.
    # With group 1's products missing, product 7 stays, unseen: product 8 must still not join it.
    w = world([mkprint("lob", "100", "LOB-EN001", "rare")], extra_sets=[mkset("oth", "Other Pack", "OTH")])
    w["groups"].append(mkgroup(2, "Other Pack", "OTH"))
    products = {1: [single(1, "Alpha", "LOB-EN001", "Rare", 7)], 2: [single(2, "Alpha", "LOB-EN001", "Ultra Rare", 8)]}
    full = go(products=products, **w)
    assert [r["productId"] for r in full["review"]["conflicts"]] == [8]
    again = imp.run(w["groups"], {2: products[2]}, {}, copy.deepcopy(full["sets"]), copy.deepcopy(full["files"]), {})
    assert again["files"] == full["files"] and [r["productId"] for r in again["review"]["conflicts"]] == [8]


def test_a_product_still_joins_a_print_whose_unseen_product_is_the_same_card_and_rarity():
    # LOB-EN001 holds product 7 (group 1, 1st Edition) and product 8 (group 2, Unlimited), as the God cards of the
    # Yugi's Legendary Decks 2020 reprint do. Group 1's products go missing: product 8 still lands beside product 7.
    w = world([mkprint("lob", "100", "LOB-EN001", "rare")], extra_sets=[mkset("oth", "Other Pack", "OTH")])
    w["groups"].append(mkgroup(2, "Other Pack", "OTH"))
    products = {1: [single(1, "Alpha", "LOB-EN001", "Rare", 7)], 2: [single(2, "Alpha", "LOB-EN001", "Rare", 8)]}
    prices = {1: [price(7, "1st Edition")], 2: [price(8, "Unlimited")]}
    full = go(products=products, prices=prices, **w)
    assert prints_of(full, "100")["lob:100:LOB-EN001:rare"]["identifiers"] == {"tcgplayerProductIds": [7, 8]}
    again = imp.run(w["groups"], {2: products[2]}, {2: prices[2]}, copy.deepcopy(full["sets"]),
                    copy.deepcopy(full["files"]), {})
    assert again["files"] == full["files"]


def test_a_set_minted_for_a_group_keeps_its_editions_while_the_groups_prices_are_missing():
    card = mkcard("100", "Alpha", [mkprint("lob", "100", "LOB-001", "common")])
    groups = [mkgroup(9, "Yu-Gi-Oh! Promotional Cards", "PROMO")]
    products = {9: [single(9, "Alpha", "PRM1-EN001", "Common", 7)]}
    full = go(groups, products, {9: [price(7, "Unlimited")]}, [LOB], [card])
    minted = next(s for s in full["sets"] if s["source"] == "tcgplayer")
    assert minted["editions"] == ["unlimited"]
    for missing_products in (False, True):
        again = imp.run(groups, {} if missing_products else products, {}, copy.deepcopy(full["sets"]),
                        copy.deepcopy(full["files"]), {})
        assert again["sets"] == full["sets"] and again["files"] == full["files"]


def test_a_beta_name_spelled_as_tcgplayer_spells_it_stays_when_its_product_moves():
    # An earlier run tied product 7, "Red-Eyes B. Dragon", by number. YGOPRODeck's beta name is the same string, so
    # only betaName tells it from an alias that run wrote. TCGplayer has since moved the product to a number no print
    # has: the beta name stays, and still mints the product's print.
    held = mkprint("lob", "100", "LOB-070", "ultra_rare", identifiers={"tcgplayerProductIds": [7]},
                   tcgplayer={"name": "Red-Eyes B. Dragon", "match": "number+rarity"})
    card = mkcard("100", "Red-Eyes Black Dragon", [held])
    card |= {"betaName": "Red-Eyes B. Dragon", "aliases": ["Red-Eyes B. Dragon"]}
    out = go([mkgroup(1, "Legend of Blue Eyes", "LOB")], {1: [single(1, "Red-Eyes B. Dragon", "LOB-999", "Rare", 7)]},
             {}, [LOB], [card])
    assert out["cards"]["100"]["aliases"] == ["Red-Eyes B. Dragon"]
    assert prints_of(out, "100")["lob:100:LOB-999:rare"]["identifiers"] == {"tcgplayerProductIds": [7]}


def test_a_beta_name_tcgplayer_spells_in_another_case_stays_beside_tcgplayers():
    held = mkprint("lob", "100", "LOB-EN001", "rare", identifiers={"tcgplayerProductIds": [7]},
                   tcgplayer={"name": "Frog The Jam", "match": "number+rarity"})
    w = world([held], card_name="Frog Jam")
    w["cards"][0] |= {"betaName": "Frog the Jam", "aliases": ["Frog the Jam"]}  # YGOPRODeck's beta name
    out = go(products={1: [single(1, "Frog The Jam", "LOB-EN001", "Rare", 7)]}, **w)
    assert out["cards"]["100"]["aliases"] == ["Frog The Jam", "Frog the Jam"]


def test_a_card_aliased_by_an_earlier_run_ends_as_it_does_from_none():
    groups, products, sets, card = alias_world()
    clean = go(groups, products, {}, sets, [card])
    # As main left it: the alias written, both products on their prints.
    _, _, _, before = alias_world(aliases=["Synch Blast Wave"], prints=[
        mkprint("ots22", "100", "OP22-EN021", "common", source="tcgplayer", identifiers={"tcgplayerProductIds": [5]},
                tcgplayer={"name": "Synch Blast Wave", "match": "minted"})])
    before["prints"][0] |= {"identifiers": {"tcgplayerProductIds": [9]},
                            "tcgplayer": {"name": "Synch Blast Wave", "match": "number+rarity"}}
    assert go(groups, products, {}, sets, [before])["files"] == clean["files"]


def test_a_beta_name_alias_mints_the_same_print_on_every_run():
    card = mkcard("100", "Red-Eyes Black Dragon", [mkprint("lob", "100", "LOB-070", "ultra_rare")])
    card |= {"betaName": "Red-Eyes B. Dragon", "aliases": ["Red-Eyes B. Dragon"]}
    group = mkgroup(1, "Legend of Blue Eyes", "LOB")
    products = {1: [single(1, "Red-Eyes B. Dragon", "LOB-999", "Rare", 7)]}
    out = go([group], products, {}, [LOB], [card])
    again = imp.run([group], products, {}, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {})
    assert again["files"] == out["files"] and "lob:100:LOB-999:rare" in {p["id"] for p in again["files"]["000"]["cards"][0]["prints"]}


def test_the_product_mapping_names_the_card_a_product_sells_under_a_name_none_of_ours_has():
    # "Synch Realm" (505921) is Synchronized Realm under a name no card has and a number no print has.
    groups, _, sets, card = alias_world()
    realm = mkcard("200", "Synchronized Realm", [mkprint("lob", "200", "LOB-EN022", "common")])
    products = {2: [single(2, "Synch Realm", "OP22-EN022", "Common", 6)]}
    pins = {"6": {"card": "200", "why": "test"}}
    out = go(groups, products, {}, sets, [card, realm], product_mapping=pins)
    assert prints_of(out, "200")["ots22:200:OP22-EN022:common"]["identifiers"] == {"tcgplayerProductIds": [6]}
    assert out["cards"]["200"]["aliases"] == ["Synch Realm"] and out["review"]["unmatched"] == []
    again = imp.run(groups, products, {}, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {}, product_mapping=pins)
    assert again["files"] == out["files"]


def test_a_product_mapping_to_a_card_the_data_lacks_goes_to_review():
    groups, _, sets, card = alias_world()
    out = go(groups, {2: [single(2, "Synch Realm", "OP22-EN022", "Common", 6)]}, {}, sets, [card],
             product_mapping={"6": {"card": "999", "why": "test"}})
    assert [(r["productId"], r["reason"]) for r in out["review"]["unmatched"]] == [
        (6, "the product mapping names card 999, which the data lacks")]


def test_a_skill_card_product_reads_as_its_card_and_a_promo_group_with_no_prices_is_limited():
    card = mkcard("100", "Sky God Revelation (Skill Card)", [mkprint("lob", "100", "LOB-001", "common")])
    group = mkgroup(9, "Yu-Gi-Oh! Promotional Cards", "PROMO")
    out = go([group], {9: [single(9, "Sky God Revelation", "SBC2-ENS01", "Common", 7)]}, {}, [LOB], [card])
    s = next(s for s in out["sets"] if s["source"] == "tcgplayer")
    assert s["editions"] == ["limited"] and s["type"] == "promo"
    assert f"{s['id']}:100:SBC2-ENS01:common" in prints_of(out, "100")


def test_a_token_product_reads_as_its_token_card():
    w = world([mkprint("lob", "100", "LOB-EN001", "rare")])
    token = mkcard("200", "Sheep Token", [mkprint("lob", "200", "LOB-EN002", "common")])
    token["kind"] = "token"
    w["cards"] += [token, mkcard("300", "Grinder Golem", [mkprint("lob", "300", "LOB-EN003", "common")])]
    products = {1: [single(1, "Token: Sheep", "TKN1-EN001", "Common", 7),
                    single(1, "Token: Grinder Golem", "TKN3-EN001", "Common", 8)]}
    out = go(products=products, **w)
    assert "lob:200:TKN1-EN001:common" in prints_of(out, "200")
    assert "lob:300:TKN3-EN001:common" not in prints_of(out, "300")
    assert [r["productId"] for r in out["review"]["unmatched"]] == [8]


def test_a_minted_print_and_its_set_leave_when_the_product_does():
    card = mkcard("100", "Alpha", [mkprint("lob", "100", "LOB-EN001", "rare")])
    group = mkgroup(9, "Speed Duel: Finals", "SBC2")
    products = {9: [single(9, "Alpha", "SBC2-EN001", "Rare", 7)]}
    out = go([group], products, {}, [LOB], [card])
    assert "speed-duel-finals" in out["sets_by_id"]
    again = imp.run([group], {9: []}, {}, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {})
    assert {s["id"] for s in again["sets"]} == {"lob"}
    assert [p["id"] for p in again["files"]["000"]["cards"][0]["prints"]] == ["lob:100:LOB-EN001:rare"]


def test_a_number_with_an_unknown_rarity_or_na_or_two_cards_of_a_name_is_not_minted():
    w = world([mkprint("lob", "100", "LOB-EN001", "rare")])
    w["cards"].append(mkcard("200", "Twin", [mkprint("lob", "200", "LOB-EN002", "rare")]))
    w["cards"].append(mkcard("300", "Twin", [mkprint("lob", "300", "LOB-EN003", "rare")]))
    products = {1: [single(1, "Alpha", "LOB-EN900", "Mystery", 7), single(1, "Alpha", "N/A", "Rare", 8),
                    single(1, "Twin", "LOB-EN901", "Rare", 9)]}
    out = go(products=products, **w)
    reasons = {r["productId"]: r["reason"] for r in out["review"]["unmatched"]}
    assert "unknown" in reasons[7] and "N/A" in reasons[8] and "not one card" in reasons[9]
    assert not any(p.get("source") for c in out["cards"].values() for p in c["prints"])


def test_two_cards_sharing_a_number_and_rarity_are_told_apart_by_name():
    w = world([mkprint("lob", "100", "LOB-EN001", "rare")])
    w["cards"].append(mkcard("200", "Beta", [mkprint("lob", "200", "LOB-EN001", "rare")]))
    out = go(products={1: [single(1, "Beta (Rare)", "LOB-EN001", "Rare", 7), single(1, "Gamma", "LOB-EN001", "Rare", 8)]}, **w)
    assert "identifiers" in prints_of(out, "200")["lob:200:LOB-EN001:rare"]
    assert "identifiers" not in prints_of(out, "100")["lob:100:LOB-EN001:rare"]
    assert out["review"]["unmatched"][0]["reason"].startswith("ambiguous: 2 prints of LOB-EN001 at rare")


def test_colour_products_get_their_own_prints_and_anything_else_is_a_conflict():
    w = world([mkprint("lob", "100", "LOB-EN001", "common")])
    plain = single(1, "Alpha", "LOB-EN001", "Common", 6)
    red = single(1, "Alpha (Red)", "LOB-EN001", "Common", 7)
    blue = single(1, "Alpha (Blue)", "LOB-EN001", "Common", 8)
    other = single(1, "Beta", "LOB-EN001", "Common", 9)
    rare = single(1, "Alpha (Rare)", "LOB-EN001", "Rare", 10)
    out = go(products={1: [plain, red, blue, other, rare]}, **w)
    prints = prints_of(out, "100")
    assert prints["lob:100:LOB-EN001:common"]["identifiers"]["tcgplayerProductIds"] == [6]
    assert prints["lob:100:LOB-EN001:common:red"]["identifiers"]["tcgplayerProductIds"] == [7]
    assert prints["lob:100:LOB-EN001:common:blue"]["tcgplayer"]["name"] == "Alpha (Blue)"
    assert prints["lob:100:LOB-EN001:common:blue"]["variant"] == "blue"
    assert prints["lob:100:LOB-EN001:common:blue"]["source"] == "tcgplayer"
    conflicts = {c["productId"]: c for c in out["review"]["conflicts"]}
    assert set(conflicts) == {9} and conflicts[9]["heldBy"] == [6, 7, 8]
    assert conflicts[9]["print"] == "lob:100:LOB-EN001:common"
    assert prints["lob:100:LOB-EN001:rare"]["identifiers"]["tcgplayerProductIds"] == [10]
    assert prints["lob:100:LOB-EN001:rare"]["source"] == "tcgplayer"


def test_a_product_never_lands_on_a_print_with_no_english_printing():
    # The print import_languages made for a printing only another language has is not one TCGplayer sells, so a run
    # that meets it (--from import_tcgcsv) ties the product as a run that does not (the whole pipeline) does.
    portuguese = mkprint("lob", "100", "LOB-001", "rare", source="ygojson",
                         languages={"pt": {"number": "LOB-001", "source": "ygojson"}})
    w = world([mkprint("lob", "100", "LOB-EN001", "common")])
    without = go(products={1: [single(1, "Alpha", "LOB-001", "Common", 7)]}, **w)
    w["cards"][0]["prints"].append(portuguese)
    out = go(products={1: [single(1, "Alpha", "LOB-001", "Common", 7)]}, **w)
    prints = prints_of(out, "100")
    assert "identifiers" not in prints[portuguese["id"]]
    assert {k: v for k, v in prints.items() if k != portuguese["id"]} == prints_of(without, "100")
    assert prints["lob:100:LOB-001:common"]["identifiers"]["tcgplayerProductIds"] == [7]


def test_a_print_with_no_english_printing_gets_no_voted_editions():
    s = mkset("ygld", "Yugi's Legendary Decks", "YGLD", editions=("first", "limited"), tcgplayerGroupIds=[])
    priced = [mkprint("ygld", str(100 + i), f"YGLD-EN00{i}", "common") for i in range(3)]
    portuguese = {**mkprint("ygld", "200", "YGLD-PT001", "common"), "source": "ygojson",
                  "languages": {"pt": {"number": "YGLD-PT001", "source": "ygojson"}}}
    english = mkprint("ygld", "200", "YGLD-EN009", "common")
    cards = [mkcard(str(100 + i), f"Card {i}", [p]) for i, p in enumerate(priced)]
    cards.append(mkcard("200", "Other", [english, portuguese]))
    products = {1: [single(1, f"Card {i}", f"YGLD-EN00{i}", "Common", 10 + i) for i in range(3)]}
    prices = {1: [{"productId": 10 + i, "subTypeName": "1st Edition"} for i in range(3)]}
    out = go([mkgroup(1, "Yugi's Legendary Decks", "YGLD")], products, prices, [s], cards)
    prints = prints_of(out, "200")
    assert prints[english["id"]]["editions"] == ["first"]  # voted: what most of the set's priced prints have
    assert "editions" not in prints[portuguese["id"]]

def test_a_print_holding_another_rarity_at_its_own_rarity_goes_to_conflicts_and_does_not_recurse():
    # Both products come from a group whose set lacks the number, so they are tried in lob in product order: 6 takes
    # the ultra rare print by number alone, and 7 then finds it holding a secret rare.
    w = world([mkprint("lob", "100", "LOB-EN001", "ultra_rare")], extra_sets=[mkset("x", "X Pack", "XXX")])
    w["groups"].append(mkgroup(2, "X Pack", "XXX"))
    products = {2: [single(2, "Alpha (Secret Rare)", "LOB-EN001", "Secret Rare", 6),
                    single(2, "Alpha (Ultra Rare)", "LOB-EN001", "Ultra Rare", 7)]}
    out = go(products=products, **w)
    assert {c["productId"] for c in out["review"]["conflicts"]} == {7}
    assert prints_of(out, "100")["lob:100:LOB-EN001:ultra_rare"]["identifiers"]["tcgplayerProductIds"] == [6]


def test_a_rarity_only_the_field_states_is_a_conflict_and_not_a_new_print():
    w = world([mkprint("lob", "100", "LOB-EN001", "ultra_rare")])
    products = {1: [single(1, "Alpha (UR)", "LOB-EN001", "Ultra Rare", 6), single(1, "Alpha", "LOB-EN001", "Rare", 7)]}
    out = go(products=products, **w)
    assert "lob:100:LOB-EN001:rare" not in prints_of(out, "100")
    assert {c["productId"] for c in out["review"]["conflicts"]} == {7}


def test_tags_naming_two_versions_go_to_review_and_a_refused_colour_leaves_no_print():
    w = world([mkprint("lob", "100", "LOB-EN001", "common")])
    products = {1: [single(1, "Alpha (Blue) (Green)", "LOB-EN001", "Common", 7),
                    single(1, "Alpha (Judge Stamp) (Alternate Art)", "LOB-EN001", "Common", 8),
                    single(1, "Alpha", "LOB-EN001", "Common", 6),
                    single(1, "Beta (Red)", "LOB-EN001", "Common", 9)]}
    out = go(products=products, **w)
    assert {r["productId"] for r in out["review"]["unmatched"]} == {7, 8}
    assert {c["productId"] for c in out["review"]["conflicts"]} == {9}
    assert set(prints_of(out, "100")) == {"lob:100:LOB-EN001:common"}


def test_a_minted_print_left_with_no_product_is_dropped():
    w = world([mkprint("lob", "100", "LOB-EN001", "common")])
    w["cards"].append(mkcard("200", "Beta", [mkprint("lob", "200", "LOB-EN002", "common")]))
    # The base number has only colours, so a same-number stranger mints nothing and a colour-only mint keeps its variant.
    products = {1: [single(1, "Beta (Red)", "LOB-EN777", "Common", 7)]}
    out = go(products=products, **w)
    prints = prints_of(out, "200")
    assert "lob:200:LOB-EN777:common" not in prints and "lob:200:LOB-EN777:common:red" in prints


def test_another_cards_name_and_a_passcode_are_never_aliases():
    # A beta name that is another card's name, and TCGplayer names: a bare passcode and a real second name.
    alpha = mkcard("100", "Alpha", [mkprint("lob", "100", "LOB-EN001", "rare"), mkprint("lob", "100", "LOB-EN003", "rare")])
    alpha |= {"betaName": "Beta", "aliases": ["Beta"]}
    beta = mkcard("200", "Beta", [mkprint("lob", "200", "LOB-EN002", "rare")])
    products = {1: [single(1, "43147039", "LOB-EN001", "Rare", 7), single(1, "Old Alpha", "LOB-EN003", "Rare", 8)]}
    out = go([mkgroup(1, "Legend of Blue Eyes", "LOB")], products, {}, [LOB], [alpha, beta])
    assert out["cards"]["100"]["aliases"] == ["Old Alpha"]


def test_a_stranger_is_refused_when_every_product_of_a_print_is_a_colour():
    w = world([mkprint("lob", "100", "LOB-EN001", "common")])
    out = go(products={1: [single(1, "Alpha (Red)", "LOB-EN001", "Common", 7),
                           single(1, "Beta", "LOB-EN001", "Common", 9)]}, **w)
    assert "identifiers" not in prints_of(out, "100")["lob:100:LOB-EN001:common"]
    assert {c["productId"] for c in out["review"]["conflicts"]} == {9}


def test_a_rerun_moves_a_colour_off_the_base_print_and_changes_nothing_after():
    base = mkprint("lob", "100", "LOB-EN001", "common", identifiers={"tcgplayerProductIds": [6, 7]},
                   tcgplayer={"name": "Alpha (Red)", "match": "number+rarity"})
    w = world([base])
    products = {1: [single(1, "Alpha", "LOB-EN001", "Common", 6), single(1, "Alpha (Red)", "LOB-EN001", "Common", 7)]}
    out = go(products=products, **w)
    p = prints_of(out, "100")["lob:100:LOB-EN001:common"]
    assert p["identifiers"]["tcgplayerProductIds"] == [6] and p["tcgplayer"]["name"] == "Alpha"
    assert prints_of(out, "100")["lob:100:LOB-EN001:common:red"]["identifiers"]["tcgplayerProductIds"] == [7]
    again = imp.run(w["groups"], products, {}, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {})
    assert again["files"] == out["files"] and again["review"]["conflicts"] == []


@pytest.mark.parametrize("name, slug", [("Alpha (Blue)", "blue"), ("Alpha (B) (Ultra Rare)", "b"),
                                        ("Alpha (Version 2)", "version-2"), ("Alpha (Silver)", "silver"),
                                        ("Alpha", None), ("Alpha (Ultra Rare)", None), ("Alpha (Blue) (Red)", None),
                                        ("Alpha (Alternate Art)", "alternate-art"),
                                        ("Alpha (Alternate Art) (Secret Rare)", "alternate-art"),
                                        ("Alpha (Judge Stamp)", "judge-stamp"), ("Alpha (Stamp)", "stamp"),
                                        ("Alpha (Extended Art)", "extended-art"), ("Alpha (7th Art)", "7th-art"),
                                        ("Alpha (Emblazoned Secret Rare)", "emblazoned"),
                                        ("Alpha (Emblazoned Ultra Rare)", "emblazoned"),
                                        ("Alpha (ESR)", "emblazoned"), ("Alpha (EUR)", "emblazoned"),
                                        ("Alpha (Unlimited Misprint)", "unlimited-misprint"),
                                        ("Alpha (Unlimited Misprint) (LOB-EN001)", "unlimited-misprint"),
                                        ("Alpha (Blue - DL18)", "blue"),
                                        ("Alpha (Alternate Art) (Silver)", "alternate-art-silver"),
                                        ("Alpha (A) (Alternate Art) (PCR)", "a-alternate-art"),
                                        ("Alpha (Judge Stamp) (OTS Stamp)", None),
                                        ("Alpha (25th Anniversary Edition)", "25th-anniversary-edition"),
                                        ("Alpha (Maze of Muertos)", None), ("Alpha (LOB-EN001)", None),
                                        ("Stamping Destruction", None), ("Alpha (Duel Terminal)", None)])
def test_variant_of(name, slug):
    assert imp.variant_of(single(1, name, "LOB-EN001", "Ultra Rare")) == slug


def test_a_treatment_alone_under_its_number_is_the_print():
    w = world([mkprint("lob", "100", "LOB-EN001", "common")])
    out = go(products={1: [single(1, "Alpha (Alternate Art)", "LOB-EN001", "Common", 7)]}, **w)
    prints = prints_of(out, "100")
    assert set(prints) == {"lob:100:LOB-EN001:common"}
    assert prints["lob:100:LOB-EN001:common"]["identifiers"]["tcgplayerProductIds"] == [7]


def test_a_colour_with_a_treatment_is_one_version_and_does_not_make_the_treatment_shared():
    w = world([mkprint("lob", "100", "LOB-EN001", "common")])
    products = {1: [single(1, "Alpha (Alternate Art)", "LOB-EN001", "Common", 7),
                    single(1, "Alpha (Alternate Art) (Silver)", "LOB-EN001", "Common", 8)]}
    out = go(products=products, **w)
    prints = prints_of(out, "100")
    assert prints["lob:100:LOB-EN001:common"]["identifiers"]["tcgplayerProductIds"] == [7]
    assert prints["lob:100:LOB-EN001:common:alternate-art-silver"]["identifiers"]["tcgplayerProductIds"] == [8]
    assert out["review"]["unmatched"] == []


def test_a_rerun_moves_a_joined_version_off_the_print_an_earlier_run_gave_it():
    base = mkprint("lob", "100", "LOB-EN001", "common", identifiers={"tcgplayerProductIds": [6, 7]},
                   tcgplayer={"name": "Alpha", "match": "number+rarity"})
    w = world([base])
    products = {1: [single(1, "Alpha", "LOB-EN001", "Common", 6),
                    single(1, "Alpha (Alternate Art) (Blue)", "LOB-EN001", "Common", 7)]}
    prints = prints_of(go(products=products, **w), "100")
    assert prints["lob:100:LOB-EN001:common"]["identifiers"]["tcgplayerProductIds"] == [6]
    assert prints["lob:100:LOB-EN001:common:alternate-art-blue"]["identifiers"]["tcgplayerProductIds"] == [7]


def test_a_reissue_at_another_rarity_gets_its_own_print():
    w = world([mkprint("lob", "100", "LOB-EN001", "ultra_rare"), mkprint("lob", "100", "LOB-EN002", "qc_secret_rare")])
    held = single(1, "Alpha (Quarter Century Secret Rare)", "LOB-EN002", "Quarter Century Secret Rare", 6)
    reissue = single(1, "Alpha (25th Anniversary Edition)", "LOB-EN002", "Ultra Rare", 7)
    out = go(products={1: [held, reissue]}, **w)
    assert out["review"]["conflicts"] == []
    assert prints_of(out, "100")["lob:100:LOB-EN002:ultra_rare"]["identifiers"]["tcgplayerProductIds"] == [7]


def test_a_plain_product_in_another_set_does_not_make_a_treatment_shared():
    prints = [mkprint("lob", "100", "LOB-EN001", "ultra_rare"), mkprint("lob-25", "100", "LOB-EN001", "ultra_rare")]
    w = world(prints, extra_sets=[mkset("lob-25", "Legend of Blue Eyes 25th", "LOB25")])
    w["groups"].append(mkgroup(2, "Legend of Blue Eyes 25th", "LOB25"))
    products = {1: [single(1, "Alpha (25th Anniversary Edition)", "LOB-EN001", "Ultra Rare", 7)],
                2: [single(2, "Alpha", "LOB-EN001", "Ultra Rare", 8)]}
    out = go(products=products, **w)
    found = prints_of(out, "100")
    assert found["lob:100:LOB-EN001:ultra_rare"]["identifiers"]["tcgplayerProductIds"] == [7]
    assert found["lob-25:100:LOB-EN001:ultra_rare"]["identifiers"]["tcgplayerProductIds"] == [8]


def test_a_treatment_landing_in_a_set_from_another_group_is_a_variant_of_that_sets_plain_print():
    w = world([mkprint("lob", "100", "LOB-EN001", "ultra_rare")], extra_sets=[mkset("lob-25", "Legend of Blue Eyes 25th", "LOB25")])
    w["groups"].append(mkgroup(2, "Legend of Blue Eyes 25th", "LOB25"))
    products = {1: [single(1, "Alpha", "LOB-EN001", "Ultra Rare", 7)],
                2: [single(2, "Alpha (25th Anniversary Edition)", "LOB-EN001", "Ultra Rare", 8)]}
    prints = prints_of(go(products=products, **w), "100")
    assert prints["lob:100:LOB-EN001:ultra_rare"]["identifiers"]["tcgplayerProductIds"] == [7]
    assert prints["lob:100:LOB-EN001:ultra_rare:25th-anniversary-edition"]["identifiers"]["tcgplayerProductIds"] == [8]


def test_a_colour_alone_under_its_number_is_still_a_variant():
    w = world([mkprint("lob", "100", "LOB-EN001", "common")])
    out = go(products={1: [single(1, "Alpha (Red)", "LOB-EN001", "Common", 7)]}, **w)
    assert prints_of(out, "100")["lob:100:LOB-EN001:common:red"]["identifiers"]["tcgplayerProductIds"] == [7]


def test_an_art_letter_described_as_hero_art_is_one_version():
    assert imp.variant_of(single(1, "Polymerization (B) (HERO Art) (PCR)", "RA03-EN051", "Prismatic Collector's Rare")) == "b"
    assert not imp.unplaceable_tags(single(1, "Polymerization (B) (HERO Art)", "RA03-EN051", "Super Rare"))


def test_stamps_and_arts_get_their_own_prints_and_the_base_keeps_the_plain_product():
    w = world([mkprint("lob", "100", "LOB-EN001", "common")])
    products = {1: [single(1, "Alpha", "LOB-EN001", "Common", 6), single(1, "Alpha (Judge Stamp)", "LOB-EN001", "Common", 7),
                    single(1, "Alpha (OTS Stamp)", "LOB-EN001", "Common", 8),
                    single(1, "Alpha (Extended Art)", "LOB-EN001", "Common", 9)]}
    prints = prints_of(go(products=products, **w), "100")
    assert prints["lob:100:LOB-EN001:common"]["identifiers"]["tcgplayerProductIds"] == [6]
    assert prints["lob:100:LOB-EN001:common:judge-stamp"]["identifiers"]["tcgplayerProductIds"] == [7]
    assert prints["lob:100:LOB-EN001:common:ots-stamp"]["identifiers"]["tcgplayerProductIds"] == [8]
    assert prints["lob:100:LOB-EN001:common:extended-art"]["tcgplayer"]["name"] == "Alpha (Extended Art)"


def test_a_print_keeps_two_products_that_price_different_editions():
    w = world([mkprint("lob", "100", "LOB-EN001", "common")])
    products = {1: [single(1, "Alpha", "LOB-EN001", "Common", 6), single(1, "Alpha", "LOB-EN001", "Common", 7)]}
    prices = {1: [price(6, "Limited"), price(7, "Unlimited")]}
    out = go(products=products, prices=prices, **w)
    p = prints_of(out, "100")["lob:100:LOB-EN001:common"]
    assert p["identifiers"]["tcgplayerProductIds"] == [6, 7]
    assert p["tcgplayer"]["editionProducts"] == {"unlimited": 7, "limited": 6}  # in edition order
    assert out["review"]["conflicts"] == []
    again = imp.run(w["groups"], products, prices, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {})
    assert again["files"] == out["files"]


def test_a_print_with_one_product_names_no_edition_products_and_loses_an_old_map():
    old = {"identifiers": {"tcgplayerProductIds": [6, 7]},
           "tcgplayer": {"name": "Alpha", "match": "number+rarity", "editionProducts": {"unlimited": 7}}}
    w = world([mkprint("lob", "100", "LOB-EN001", "common", **old)])
    products = {1: [single(1, "Alpha", "LOB-EN001", "Common", 6)]}
    p = prints_of(go(products=products, prices={1: [price(6, "Unlimited")]}, **w), "100")["lob:100:LOB-EN001:common"]
    assert p["identifiers"]["tcgplayerProductIds"] == [6] and "editionProducts" not in p["tcgplayer"]


def test_a_print_keeps_its_edition_products_while_their_prices_are_missing():
    kept = {"identifiers": {"tcgplayerProductIds": [6, 7]},
            "tcgplayer": {"name": "Alpha", "match": "number+rarity", "editionProducts": {"unlimited": 7, "limited": 6}}}
    w = world([mkprint("lob", "100", "LOB-EN001", "common", editions=["unlimited", "limited"], **kept)])
    products = {1: [single(1, "Alpha", "LOB-EN001", "Common", 6), single(1, "Alpha", "LOB-EN001", "Common", 7)]}
    p = prints_of(go(products=products, prices={}, **w), "100")["lob:100:LOB-EN001:common"]
    assert p["tcgplayer"]["editionProducts"] == {"unlimited": 7, "limited": 6}


def test_a_print_keeps_one_product_per_edition_and_prefers_the_one_pricing_the_most():
    w = world([mkprint("lob", "100", "LOB-EN001", "common")])
    products = {1: [single(1, "Alpha", "LOB-EN001", "Common", 6), single(1, "Alpha", "LOB-EN001", "Common", 7)]}
    prices = {1: [price(6, "Unlimited"), price(7, "Unlimited"), price(7, "1st Edition")]}
    out = go(products=products, prices=prices, **w)
    assert prints_of(out, "100")["lob:100:LOB-EN001:common"]["identifiers"]["tcgplayerProductIds"] == [7]
    conflict = out["review"]["conflicts"][0]
    assert conflict["productId"] == 6 and conflict["heldBy"] == [7]
    assert conflict["reason"] == "the print holds a product priced in the same edition"


def test_a_product_refused_on_a_rerun_leaves_the_print_an_earlier_run_gave_it():
    base = mkprint("lob", "100", "LOB-EN001", "common", identifiers={"tcgplayerProductIds": [6, 7]},
                   tcgplayer={"name": "Alpha", "match": "number+rarity"})
    w = world([base])
    products = {1: [single(1, "Alpha", "LOB-EN001", "Common", 6),
                    single(1, "Alpha (Judge Stamp) (Alternate Art)", "LOB-EN001", "Common", 7)]}
    out = go(products=products, **w)
    assert prints_of(out, "100")["lob:100:LOB-EN001:common"]["identifiers"]["tcgplayerProductIds"] == [6]
    assert {r["productId"] for r in out["review"]["unmatched"]} == {7}


def test_a_product_an_earlier_run_left_on_a_print_does_not_keep_the_right_one_off_it():
    # An earlier rule put product 8 (Beta) on Alpha's print; now 8 ties to Beta's own print, after 7 has been tried.
    wrong = mkprint("lob", "100", "LOB-EN001", "rare", identifiers={"tcgplayerProductIds": [8]},
                    tcgplayer={"name": "Beta", "match": "number"})
    w = world([wrong])
    w["cards"].append(mkcard("200", "Beta", [mkprint("lob", "200", "LOB-EN002", "rare")]))
    products = {1: [single(1, "Alpha", "LOB-EN001", "Rare", 7), single(1, "Beta", "LOB-EN002", "Rare", 8)]}
    out = go(products=products, **w)
    assert prints_of(out, "100")["lob:100:LOB-EN001:rare"]["identifiers"]["tcgplayerProductIds"] == [7]
    assert prints_of(out, "100")["lob:100:LOB-EN001:rare"]["tcgplayer"] == {"name": "Alpha", "match": "number+rarity"}
    assert prints_of(out, "200")["lob:200:LOB-EN002:rare"]["identifiers"]["tcgplayerProductIds"] == [8]
    assert out["review"]["conflicts"] == []
    clean = world([mkprint("lob", "100", "LOB-EN001", "rare")])
    clean["cards"].append(mkcard("200", "Beta", [mkprint("lob", "200", "LOB-EN002", "rare")]))
    assert out["files"] == go(products=products, **clean)["files"]


def test_a_product_tcgcsv_no_longer_lists_leaves_its_print():
    held = {"identifiers": {"tcgplayerProductIds": [7, 99]}, "tcgplayer": {"name": "Alpha", "match": "number+rarity"}}
    gone = {"identifiers": {"tcgplayerProductIds": [98]}, "tcgplayer": {"name": "Alpha", "match": "number+rarity"}}
    w = world([mkprint("lob", "100", "LOB-EN001", "rare", **held), mkprint("lob", "100", "LOB-EN002", "rare", **gone)])
    prints = prints_of(go(products={1: [single(1, "Alpha", "LOB-EN001", "Rare", 7)]}, **w), "100")
    assert prints["lob:100:LOB-EN001:rare"]["identifiers"]["tcgplayerProductIds"] == [7]
    assert "identifiers" not in prints["lob:100:LOB-EN002:rare"] and "tcgplayer" not in prints["lob:100:LOB-EN002:rare"]


def test_a_group_missing_from_the_input_keeps_its_products_on_their_prints():
    # Group 2 is listed but its products are not in the input, so nothing says products 55 and 56 are gone.
    held = {"identifiers": {"tcgplayerProductIds": [55]}, "tcgplayer": {"name": "Alpha", "match": "number-other-set"}}
    minted = mkprint("sdf", "100", "SBC2-EN001", "rare", source="tcgplayer", identifiers={"tcgplayerProductIds": [56]},
                     tcgplayer={"name": "Alpha", "match": "minted"})
    sdf = mkset("sdf", "Speed Duel: Finals", "SBC2", source="tcgplayer", tcgplayerGroupIds=[2])
    w = world([mkprint("lob", "100", "LOB-EN002", "rare", **held), minted], extra_sets=[sdf])
    w["groups"].append(mkgroup(2, "Speed Duel: Finals", "SBC2"))
    out = go(products={1: [single(1, "Alpha", "LOB-EN001", "Rare", 7)]}, **w)
    prints = prints_of(out, "100")
    assert prints["lob:100:LOB-EN002:rare"]["identifiers"]["tcgplayerProductIds"] == [55]
    assert prints["sdf:100:SBC2-EN001:rare"]["identifiers"]["tcgplayerProductIds"] == [56] and "sdf" in out["sets_by_id"]


def test_settling_shared_editions_changes_nothing_on_the_next_run():
    w = world([mkprint("lob", "100", "LOB-EN001", "common")])
    products = {1: [single(1, "Alpha", "LOB-EN001", "Common", 6), single(1, "Alpha", "LOB-EN001", "Common", 7)]}
    prices = {1: [price(6, "Unlimited"), price(7, "Unlimited")]}
    out = go(products=products, prices=prices, **w)
    again = imp.run(w["groups"], products, prices, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {})
    assert again["files"] == out["files"] and again["review"]["conflicts"] == out["review"]["conflicts"]


def test_tcgplayers_own_rarity_spellings_are_understood():
    w = world([mkprint("lob", "100", "LOB-EN001", "collectors_rare"), mkprint("lob", "100", "LOB-EN001", "ultimate_rare")])
    products = {1: [single(1, "Alpha (PCR)", "LOB-EN001", "Prismatic Collector's Rare", 7),
                    single(1, "Alpha (PUR)", "LOB-EN001", "Prismatic Ultimate Rare", 8)]}
    out = go(products=products, **w)
    prints = prints_of(out, "100")
    assert prints["lob:100:LOB-EN001:collectors_rare"]["identifiers"]["tcgplayerProductIds"] == [7]
    assert prints["lob:100:LOB-EN001:ultimate_rare"]["tcgplayer"]["match"] == "number+rarity"
    assert rarities.canonical("Duel Terminal Technology Common") == "dt_normal_parallel"
    assert rarities.canonical("Secret Rare") == "secret_rare" and rarities.canonical("Mystery") == "unknown"


# --- editions ---------------------------------------------------------------------------------------------------

def test_a_sets_editions_are_unioned_with_the_priced_subtypes_in_order_and_never_shrink():
    lob = mkset("lob", "Legend of Blue Eyes", "LOB", editions=("limited", "unlimited"))
    cards = [mkcard("100", "Alpha", [mkprint("lob", "100", "LOB-EN001", "rare")])]
    out = go([mkgroup(1, "Legend of Blue Eyes", "LOB")], {1: [single(1, "Alpha", "LOB-EN001", "Rare", 7)]},
             {1: [price(7, "1st Edition"), price(7, "Normal")]}, [lob], cards)
    assert out["sets_by_id"]["lob"]["editions"] == ["first", "unlimited", "limited"]
    assert out["stats"]["setsEditionsChanged"] == 1


def test_a_print_priced_in_fewer_editions_than_its_set_gets_its_own():
    cards = [mkcard("100", "Alpha", [mkprint("lob", "100", "LOB-EN001", "rare"), mkprint("lob", "100", "LOB-EN002", "rare"),
                                     mkprint("lob", "100", "LOB-EN003", "rare")])]
    products = {1: [single(1, "Alpha 1", "LOB-EN001", "Rare", 7), single(1, "Alpha 2", "LOB-EN002", "Rare", 8)]}
    prices = {1: [price(7, "1st Edition"), price(7, "Unlimited"), price(8, "Unlimited")]}
    out = go([mkgroup(1, "Legend of Blue Eyes", "LOB")], products, prices, [LOB], cards)
    assert out["sets_by_id"]["lob"]["editions"] == ["first", "unlimited"]
    prints = prints_of(out, "100")
    assert "editions" not in prints["lob:100:LOB-EN001:rare"]  # same as the set
    assert prints["lob:100:LOB-EN002:rare"]["editions"] == ["unlimited"]
    assert "editions" not in prints["lob:100:LOB-EN003:rare"]  # no product, inherits


def test_a_print_loses_editions_it_no_longer_has_a_reason_for():
    own = ["unlimited"]
    cards = [mkcard("100", "Alpha", [mkprint("lob", "100", "LOB-EN001", "rare", editions=own),
                                     mkprint("lob", "100", "LOB-EN002", "rare", editions=own),
                                     mkprint("lob", "100", "LOB-EN003", "rare", editions=own)])]
    products = {1: [single(1, "Alpha 1", "LOB-EN001", "Rare", 7), single(1, "Alpha 2", "LOB-EN002", "Rare", 8)]}
    prices = {1: [price(7, "1st Edition"), price(7, "Unlimited"), price(8, "Unlimited")]}
    prints = prints_of(go([mkgroup(1, "Legend of Blue Eyes", "LOB")], products, prices, [LOB], cards), "100")
    assert "editions" not in prints["lob:100:LOB-EN001:rare"]  # priced in every edition of the set
    assert prints["lob:100:LOB-EN002:rare"]["editions"] == ["unlimited"]
    assert "editions" not in prints["lob:100:LOB-EN003:rare"]  # no product left


def limited_world(subtypes, set_editions=("first", "unlimited", "limited")):
    """Set 'lob' mixes Limited with other editions. Card 100's prints LOB-EN001.. hold one product each, priced in the
    given subtypes; LOB-EN099 holds none."""
    lob = mkset("lob", "Legend of Blue Eyes", "LOB", editions=set_editions)
    prints = [mkprint("lob", "100", f"LOB-EN{i:03}", "rare") for i in range(1, len(subtypes) + 1)]
    cards = [mkcard("100", "Alpha", [*prints, mkprint("lob", "100", "LOB-EN099", "rare")])]
    products = {1: [single(1, f"Alpha {i}", f"LOB-EN{i:03}", "Rare", 100 + i) for i in range(1, len(subtypes) + 1)]}
    prices = {1: [price(100 + i, sub) for i, subs in enumerate(subtypes, 1) for sub in subs]}
    return [mkgroup(1, "Legend of Blue Eyes", "LOB")], products, prices, [lob], cards


@pytest.mark.parametrize("subtypes, editions", [
    # Most priced prints are 1st Edition and Unlimited; Limited is the few special ones (Yugi's Legendary Decks).
    ([("1st Edition", "Unlimited")] * 3 + [("Limited",)], ["first", "unlimited"]),
    # Every priced print is Limited (a Duel Terminal set the placeholder calls Unlimited too).
    ([("Limited",)] * 2, ["limited"]),
])
def test_a_print_with_no_product_in_a_set_mixing_limited_takes_what_most_priced_prints_have(subtypes, editions):
    out = go(*limited_world(subtypes))
    assert prints_of(out, "100")["lob:100:LOB-EN099:rare"]["editions"] == editions
    again = imp.run(*limited_world(subtypes)[:3], copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {})
    assert again["files"] == out["files"]


@pytest.mark.parametrize("subtypes, set_editions", [
    ([("1st Edition",), ("Limited",)], ("first", "limited")),  # a tie: nothing says which
    ([("1st Edition", "Limited")] * 2, ("first", "limited")),  # most priced prints have the set's editions
    ([("1st Edition",)] * 2, ("first", "unlimited")),           # the set does not mix Limited with others
])
def test_a_print_with_no_product_keeps_its_sets_editions_otherwise(subtypes, set_editions):
    out = go(*limited_world(subtypes, set_editions))
    assert "editions" not in prints_of(out, "100")["lob:100:LOB-EN099:rare"]


def test_a_print_whose_products_have_no_price_has_no_say_in_the_editions():
    # LOB-EN002 and LOB-EN003 hold products with no price rows: only LOB-EN001, Limited, is priced.
    groups, products, prices, sets, cards = limited_world([("Limited",), (), ()])
    assert prints_of(go(groups, products, prices, sets, cards), "100")["lob:100:LOB-EN099:rare"]["editions"] == ["limited"]


def test_a_print_with_no_product_keeps_its_editions_while_its_sets_products_are_undecided():
    groups, products, prices, sets, cards = limited_world([("1st Edition", "Unlimited")] * 3 + [("Limited",)])
    out = go(groups, products, prices, sets, cards)
    del prices[1]  # the group's prices are missing from the input
    again = imp.run(groups, products, prices, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {})
    assert prints_of({"cards": {c["id"]: c for c in again["files"]["000"]["cards"]}}, "100")[
        "lob:100:LOB-EN099:rare"]["editions"] == ["first", "unlimited"]


def test_a_sealed_product_prices_do_not_touch_editions():
    cards = [mkcard("100", "Alpha", [mkprint("lob", "100", "LOB-EN001", "rare")])]
    products = {1: [sealed(1, "Box", 5), single(1, "Alpha", "LOB-EN001", "Rare", 7)]}
    out = go([mkgroup(1, "Legend of Blue Eyes", "LOB")], products, {1: [price(5, "1st Edition"), price(7, "Unlimited")]},
             [LOB], cards)
    assert out["sets_by_id"]["lob"]["editions"] == ["unlimited"]


# --- set editions no source states, set decisions, scans ----------------------------------------------------------

def unstated(set_id, name, code, **over):
    """A set no source states editions for: import_ygoprodeck writes none, and YGOJSON and Yugipedia gave none."""
    s = mkset(set_id, name, code, **over)
    del s["editions"]
    return s


def one_print_world(set_, subtypes, number="MAMO-EN001", **print_over):
    """Set `set_` matched to group 1, card 100 with one print of `number` holding product 7 priced in `subtypes`."""
    cards = [mkcard("100", "Alpha", [mkprint(set_["id"], "100", number, "rare", **print_over)])]
    return dict(groups=[mkgroup(1, set_["name"], set_["code"])], products={1: [single(1, "Alpha", number, "Rare", 7)]},
                prices={1: [price(7, sub) for sub in subtypes]}, sets=[set_], cards=cards)


def test_a_set_no_source_states_editions_for_takes_its_products_editions_and_no_guess_beside_them():
    out = go(**one_print_world(unstated("mamo", "Magnificent Monsters", "MAMO"), ["1st Edition"]))
    assert out["sets_by_id"]["mamo"]["editions"] == ["first"]
    assert "editions" not in prints_of(out, "100")["mamo:100:MAMO-EN001:rare"]


@pytest.mark.parametrize("name, editions", [("Glorious Victors", ["unlimited"]), ("Limited Edition 3", ["limited"])])
def test_a_set_no_source_states_editions_for_and_no_product_prices_takes_the_guess(name, editions):
    out = go(sets=[unstated("s", name, "SSS")], cards=[mkcard("100", "Alpha", [mkprint("s", "100", "SSS-EN001", "rare")])])
    assert out["sets_by_id"]["s"]["editions"] == editions == imp.set_editions(name)


def test_a_reprint_of_a_set_no_source_states_editions_for_takes_the_parents_after_the_run():
    groups, products, prices, sets, cards = reprint_editions_world([])
    sets = [unstated("ret", "Retro Pack", "RP01")]
    out = go(groups, products, prices, sets, cards)
    assert out["sets_by_id"]["ret"]["editions"] == ["first", "unlimited"]
    assert out["sets_by_id"]["ret-2020-reprint"]["editions"] == ["first", "unlimited"]


def test_a_print_kept_while_its_prices_are_missing_keeps_its_editions_and_its_set_holds_them():
    # import_ygoprodeck spelt out the editions the print had; this run lacks group 1's prices.
    kept = {"identifiers": {"tcgplayerProductIds": [7]}, "tcgplayer": {"name": "Alpha", "match": "number+rarity"}}
    w = one_print_world(unstated("mamo", "Magnificent Monsters", "MAMO", tcgplayerGroupIds=[1]), [],
                        editions=["first", "unlimited"], **kept)
    out = go(w["groups"], w["products"], {}, w["sets"], w["cards"])
    assert out["sets_by_id"]["mamo"]["editions"] == ["first", "unlimited"]  # not a guess
    assert "editions" not in prints_of(out, "100")["mamo:100:MAMO-EN001:rare"]  # the set's: spelt out no more


def bp03_world():
    """BP03, whose English release is 1st Edition only: every single is priced 1st Edition, BP03-EN234 Limited too."""
    bp03 = mkset("bp03", "Battle Pack 3: Monster League", "BP03", editions=("first",))
    cards = [mkcard("100", "Alpha", [mkprint("bp03", "100", "BP03-EN001", "common"),
                                     mkprint("bp03", "100", "BP03-EN234", "rare")])]
    products = {1: [single(1, "Alpha", "BP03-EN001", "Common", 7), single(1, "Alpha", "BP03-EN234", "Rare", 8)]}
    prices = {1: [price(7, "1st Edition"), price(8, "1st Edition"), price(8, "Limited")]}
    return dict(groups=[mkgroup(1, "Battle Pack 3: Monster League", "BP03")], products=products, prices=prices,
                sets=[bp03], cards=cards)


def test_a_set_decision_refuses_editions_tcgplayer_prices_that_the_set_never_had():
    without = go(**bp03_world())
    assert without["sets_by_id"]["bp03"]["editions"] == ["first", "limited"]  # TCGplayer's word alone
    out = go(**bp03_world(), set_overrides={"bp03": {"editions": ["first"], "why": "Yugipedia: 1st Edition only"}})
    assert out["sets_by_id"]["bp03"]["editions"] == ["first"]
    assert all("editions" not in p for p in prints_of(out, "100").values())


def test_a_set_decision_leaves_a_refused_edition_out_of_a_prints_edition_products():
    dt = mkset("dt03", "Duel Terminal 3", "DT03", kind="duel_terminal", editions=("limited",))
    cards = [mkcard("100", "Alpha", [mkprint("dt03", "100", "DT03-EN033", "rare")])]
    products = {1: [single(1, "Alpha", "DT03-EN033", "Rare", 7), single(1, "Alpha (Alt)", "DT03-EN033", "Rare", 8)]}
    prices = {1: [price(7, "1st Edition"), price(8, "Limited")]}
    out = go([mkgroup(1, "Duel Terminal 3", "DT03")], products, prices, [dt], cards,
             set_overrides={"dt03": {"editions": ["limited"], "why": "x"}})
    p = prints_of(out, "100")["dt03:100:DT03-EN033:rare"]
    assert out["sets_by_id"]["dt03"]["editions"] == ["limited"] and "editions" not in p
    assert p["tcgplayer"]["editionProducts"] == {"limited": 8}


def test_a_print_whose_products_have_no_price_takes_the_editions_of_its_scans():
    # The Sacred Cards promotional cards: one product per edition, and Graceful Dice's product has no price row.
    tsc = mkset("tsc", "The Sacred Cards promotional cards", "TSC", kind="promo",
                editions=("first", "unlimited", "limited"))
    numbers = {"TSC-001": "Limited", "TSC-E001": "1st Edition", "TSC-E003": "Unlimited", "TSC-E002": None}
    cards = [mkcard("100", "Alpha", [mkprint("tsc", "100", n, "rare", scans={"unlimited": "https://x"})
                                     for n in numbers])]
    products = {1: [single(1, "Alpha", n, "Rare", 10 + i) for i, n in enumerate(numbers)]}
    prices = {1: [price(10 + i, sub) for i, sub in enumerate(numbers.values()) if sub]}
    out = go([mkgroup(1, "The Sacred Cards promotional cards", "TSC")], products, prices, [tsc], cards)
    assert prints_of(out, "100")["tsc:100:TSC-E002:rare"]["editions"] == ["unlimited"]
    assert prints_of(out, "100")["tsc:100:TSC-E001:rare"]["editions"] == ["first"]  # its price beats its scan


@pytest.mark.parametrize("scans, editions", [
    ({"first": "x"}, ["first"]),
    ({"first": "x", "unlimited": "y"}, None),  # the set's
    ({"limited": "x"}, None),  # an edition the set lacks says nothing
])
def test_a_print_whose_products_have_no_price_takes_the_editions_of_its_scans_that_its_set_has(scans, editions):
    lob = mkset("lob", "Legend of Blue Eyes", "LOB", editions=("first", "unlimited"))
    out = go(**one_print_world(lob, [], number="LOB-EN001", scans=scans))
    assert prints_of(out, "100")["lob:100:LOB-EN001:rare"].get("editions") == editions


def test_a_print_with_no_product_keeps_its_sets_editions_whatever_its_scans():
    # A European LON-E print with no product and a 1st Edition scan only: a scan nobody uploaded proves nothing.
    lob = mkset("lob", "Legend of Blue Eyes", "LOB", editions=("first", "unlimited"))
    out = go(sets=[lob], cards=[mkcard("100", "Alpha", [mkprint("lob", "100", "LOB-E001", "rare", scans={"first": "x"})])])
    assert "editions" not in prints_of(out, "100")["lob:100:LOB-E001:rare"]


def test_a_set_edition_no_product_of_the_set_is_priced_in_goes_to_review():
    wcpp = mkset("wcpp", "World Championship 2010 Card Pack", "WCPP", kind="promo", editions=("unlimited",))
    out = go(**one_print_world(wcpp, ["Limited"], number="WCPP-EN001"))
    assert out["sets_by_id"]["wcpp"]["editions"] == ["unlimited", "limited"]
    assert out["review"]["unpricedEditions"] == [{"set": "wcpp", "edition": "unlimited", "pricedIn": ["limited"]}]
    # A set decision settles it, and a set with no priced product, or one whose prices are missing, says nothing.
    decided = go(**one_print_world(wcpp, ["Limited"], number="WCPP-EN001"),
                 set_overrides={"wcpp": {"editions": ["limited"], "why": "x"}})
    assert decided["review"]["unpricedEditions"] == []
    unpriced = one_print_world(wcpp, [], number="WCPP-EN001")
    assert go(**unpriced)["review"]["unpricedEditions"] == []
    assert go(unpriced["groups"], unpriced["products"], {}, unpriced["sets"], unpriced["cards"])[
        "review"]["unpricedEditions"] == []


# --- the whole run ----------------------------------------------------------------------------------------------

def full_world():
    sets = [mkset("lob", "Legend of Blue Eyes", "LOB", era="dm"), mkset("tins", "Collectible Tins 2012 Wave 1", "CT09"),
            mkset("ret", "Retro Pack", "RP01", era="dm")]
    cards = [mkcard("100", "Alpha", [mkprint("lob", "100", "LOB-EN001", "unknown", rawRarity="New"),
                                      mkprint("lob", "100", "LOB-EN002", "rare")], tcgDate="2002-03-08"),
             mkcard("200", "Beta", [mkprint("tins", "200", "CT09-EN001", "rare"), mkprint("ret", "200", "RP01-EN001", "rare")],
                    tcgDate="2002-03-08")]
    groups = [mkgroup(1, "Legend of Blue Eyes", "LOB"), mkgroup(2, "2012 Collectors Tin"),
              mkgroup(3, "Retro Pack", "RP01"), mkgroup(4, "Retro Pack (2020 Date Reprint)", "RP01")]
    products = {1: [single(1, "Alpha", "LOB-EN001", "Secret Rare", 11), single(1, "Alpha", "LOB-EN002", "Rare", 12)],
                2: [single(2, "Beta", "CT09-EN001", "Rare", 21)], 3: [single(3, "Beta", "RP01-EN001", "Rare", 31)],
                4: [single(4, "Beta", "RP01-EN001", "Rare", 41), single(4, "Nobody", "NOPE-001", "Rare", 42)]}
    prices = {1: [price(11, "1st Edition"), price(12, "Unlimited")], 4: [price(41, "Unlimited")]}
    return groups, products, prices, sets, cards


def test_a_run_is_valid_and_idempotent():
    groups, products, prices, sets, cards = full_world()
    out = go(groups, products, prices, sets, cards)
    errors = ygjson.validate(out["sets"], ERAS, out["files"], {"archetypes": []})
    assert errors == []
    again = imp.run(groups, products, prices, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {})
    assert again["sets"] == out["sets"] and again["files"] == out["files"]
    # The re-keyed print keeps its label on the second run (it now matches exactly).
    p = prints_of(out, "100")["lob:100:LOB-EN001:secret_rare"]
    assert p["tcgplayer"]["match"] == "number+rarity-from-tcgplayer"
    assert out["stats"]["matches"] == {"number+rarity": 3, "number+rarity-from-tcgplayer": 1, "number-other-set": 1}


def test_the_reprint_set_and_aliases_in_a_run():
    groups, products, prices, sets, cards = full_world()
    out = go(groups, products, prices, sets, cards)
    assert out["sets_by_id"]["ret-2020-reprint"]["parent"] == "ret"
    beta = prints_of(out, "200")
    assert beta["tins:200:CT09-EN001:rare"]["tcgplayer"]["match"] == "number-other-set"
    assert beta["ret-2020-reprint:200:RP01-EN001:rare"]["identifiers"] == {"tcgplayerProductIds": [41]}
    assert beta["ret:200:RP01-EN001:rare"]["identifiers"] == {"tcgplayerProductIds": [31]}
    assert [r["productId"] for r in out["review"]["unmatched"]] == [42]
    assert out["stats"]["groupsUnmatched"] == 1 and out["review"]["groups"][0]["groupId"] == 2


def test_a_rerun_changes_nothing_after_an_alias_mint_and_a_product_that_moved():
    groups, products, sets, card = alias_world()
    # An earlier run left product 10 (Beta) on the print product 9 belongs to; 10 now ties to Beta's own print.
    card["prints"][0] |= {"identifiers": {"tcgplayerProductIds": [10]}, "tcgplayer": {"name": "Beta", "match": "number"}}
    beta = mkcard("200", "Beta", [mkprint("lob", "200", "LOB-EN002", "common")])
    products[1].append(single(1, "Beta", "LOB-EN002", "Common", 10))
    out = go(groups, products, {}, sets, [card, beta])
    assert prints_of(out, "100")["ots22:100:OP22-EN021:common"]["identifiers"]["tcgplayerProductIds"] == [5]
    assert prints_of(out, "100")["lob:100:LOB-EN001:common"]["identifiers"]["tcgplayerProductIds"] == [9]
    assert prints_of(out, "200")["lob:200:LOB-EN002:common"]["identifiers"]["tcgplayerProductIds"] == [10]
    again = imp.run(groups, products, {}, copy.deepcopy(out["sets"]), copy.deepcopy(out["files"]), {})
    assert again["sets"] == out["sets"] and again["files"] == out["files"] and again["review"] == out["review"]


def test_load_mapping_is_empty_without_a_file(tmp_path):
    assert imp.load_mapping(tmp_path / "nope.json") == {}


def test_minted_tcgplayer_set_avoids_a_retired_slug():
    card = mkcard("100", "Alpha", [mkprint("lob", "100", "LOB-EN001", "rare")])
    group = mkgroup(9, "Speed Duel: Finals", "SBC2")
    products = {9: [single(9, "Alpha", "SBC2-EN001", "Rare", 7)]}
    files = {"000": {"cards": [copy.deepcopy(card)]}}
    ledger = {"sets": {"speed-duel-finals": {"id": "speed-duel-finals", "names": ["Something Else"], "status": "retired",
                                             "successors": []}}}
    out = imp.run([group], products, {}, [copy.deepcopy(LOB)], files, {}, held=ids.held_names(ledger, "sets"),
                  reserved=ids.reserved(ledger, "sets"))
    assert {s["id"] for s in out["sets"]} == {"lob", "speed-duel-finals-2"}


def test_minted_tcgplayer_set_takes_the_slug_the_ledger_holds_for_its_name():
    card = mkcard("100", "Alpha", [mkprint("lob", "100", "LOB-EN001", "rare")])
    group = mkgroup(9, "Speed Duel: Finals", "SBC2")
    products = {9: [single(9, "Alpha", "SBC2-EN001", "Rare", 7)]}
    files = {"000": {"cards": [copy.deepcopy(card)]}}
    out = imp.run([group], products, {}, [copy.deepcopy(LOB)], files, {}, held={"Speed Duel: Finals": "sdf"},
                  reserved={"sdf"})
    assert {s["id"] for s in out["sets"]} == {"lob", "sdf"}


def test_a_reprint_set_takes_its_held_slug_else_avoids_the_reserved_ones():
    parent = mkset("ret", "Retro Pack", "RP01", **{"tcgplayerGroupIds": [1]})
    cards = [mkcard("100", "Alpha", [mkprint("ret", "100", "RP01-EN001", "ultra_rare")])]
    groups = [mkgroup(1, "Retro Pack", "RP01"), mkgroup(2, "Retro Pack (2020 Date Reprint)", "RP01")]
    products = {1: [], 2: [single(2, "Alpha", "RP01-EN001", "Ultra Rare")]}

    def minted(**ledger_maps):
        out = imp.run(groups, products, {}, [copy.deepcopy(parent)], {"000": {"cards": copy.deepcopy(cards)}}, {},
                      **ledger_maps)
        return {s["id"] for s in out["sets"]} - {"ret"}

    assert minted() == {"ret-2020-reprint"}
    assert minted(reserved={"ret-2020-reprint"}) == {"ret-2020-reprint-2"}
    assert minted(held={"Retro Pack (2020 Date Reprint)": "rp-reprint"}, reserved={"rp-reprint"}) == {"rp-reprint"}


def test_reprint_set_inherits_parent_english_key_art():
    parent = mkset("ret", "Retro Pack", "RP01", **{"tcgplayerGroupIds": [1]})
    parent["releases"][0]["keyArt"] = {"url": "https://images.ygoprodeck.com/images/sets/RP01.jpg",
                                       "source": "https://ygoprodeck.com/sets/RP01"}
    cards = [mkcard("100", "Alpha", [mkprint("ret", "100", "RP01-EN001", "ultra_rare")])]
    groups = [mkgroup(1, "Retro Pack", "RP01"), mkgroup(2, "Retro Pack (2020 Date Reprint)", "RP01")]
    products = {1: [], 2: [single(2, "Alpha", "RP01-EN001", "Ultra Rare")]}
    out = go(groups, products, {}, [parent], cards)
    assert out["sets_by_id"]["ret-2020-reprint"]["releases"][0]["keyArt"] == parent["releases"][0]["keyArt"]


def test_sibling_rarity_mints_when_parenthetical_tag_confirms_rarity_and_rejects_typos():
    w = world([
        mkprint("lob", "100", "LOB-EN001", "ultra_rare"),
        mkprint("lob", "100", "LOB-EN001", "pharaohs_rare"),
    ])
    products = {1: [
        single(1, "Alpha", "LOB-EN001", "Ultra Rare", 10),
        single(1, "Alpha (Ultra Pharaoh's Rare)", "LOB-EN001", "Ultra Pharaoh's Rare", 11),
        single(1, "Alpha (Secret Pharaoh's Rare)", "LOB-EN001", "Secret Pharaoh's Rare", 12),
        # TCGplayer typo: Rarity field says Starfoil Rare, but name says (Starlight Rare) -> must NOT mint.
        single(1, "Alpha (Starlight Rare)", "LOB-EN001", "Starfoil Rare", 13),
    ]}
    out = go(products=products, **w)
    prints = prints_of(out, "100")
    assert prints["lob:100:LOB-EN001:secret_pharaohs_rare"]["identifiers"] == {"tcgplayerProductIds": [12]}
    assert prints["lob:100:LOB-EN001:secret_pharaohs_rare"]["source"] == "tcgplayer"
    assert "lob:100:LOB-EN001:starfoil_rare" not in prints
    assert [r["productId"] for r in out["review"]["unmatched"]] == [13]

