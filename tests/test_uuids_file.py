import copy

import pytest
from test_ygjson import ARCHETYPES, CARDS, PRINT_A, SEALED, SETS

import ids
import uuids_file
import ygjson

META = {"version": "1.2.3", "date": "2026-11-28"}
RETIRED_CARD_UUID = "00000000-0000-5000-8000-000000000001"
RETIRED_SET_UUID = "00000000-0000-5000-8000-000000000002"
OLD_PRINT = "00000000-0000-5000-8000-000000000003"


def ledger():
    """The fixtures' ledger, with one retired entry of each kind that can retire, each succeeded by a live one."""
    led = copy.deepcopy(ids.run({k: {} for k in ids.KINDS}, SETS, CARDS, ARCHETYPES, SEALED, ({}, {}), {})[0])
    card = next(iter(led["cards"]))
    led["cards"]["100"] = {"id": "100", "name": "Old", "status": "retired", "successors": [card],
                           "uuid": RETIRED_CARD_UUID}
    first_set = next(iter(led["sets"]))
    led["sets"]["old-set"] = {"id": "old-set", "names": ["Old Set"], "status": "retired",
                              "successors": [first_set], "uuid": RETIRED_SET_UUID}
    live_print = next(e for e in led["prints"].values() if e["key"] == PRINT_A)
    led["prints"][OLD_PRINT] = {"id": OLD_PRINT, "key": "old-set:46986414:OLD-001:common", "formerKeys": [],
                                "products": [], "status": "retired", "successors": [live_print["id"]]}
    live_print["formerKeys"] = ["old-set:46986414:LOB-EN005:ultra_rare", PRINT_A]  # the second is its own key
    led["printings"][f"{OLD_PRINT}:en:first"] = {
        "id": f"{OLD_PRINT}:en:first", "key": "old-set:46986414:OLD-001:common:en:first", "formerIds": [],
        "status": "retired", "successors": [f"{live_print['id']}:en:first"]}
    printing = led["printings"][f"{live_print['id']}:en:first"]
    printing["formerIds"] = ["old-set:46986414:LOB-EN005:ultra_rare:en:first"]
    return led


def flat(led):
    return ygjson.flatten(SETS, CARDS, ARCHETYPES, SEALED, led)


def doc(led=None):
    led = led or ledger()
    return uuids_file.document(led, flat(led), META)


def test_the_document_has_the_contracts_kinds_and_ygjsons_own():
    found = doc()
    assert found["meta"] == {**META, "uuidsVersion": 1}
    assert set(found["data"]) == {
        "printings", "oracles", "sets", "products", "cards", "prints", "archetypes", "illustrations",
    }


def test_a_live_printing_has_its_key_in_all_printings_and_its_oracle():
    led = ledger()
    found = doc(led)["data"]["printings"]
    printings = flat(led)["printings"]
    for key, record in printings.items():
        assert found[record["uuid"]] == {"id": key, "oracleId": record["oracleId"]}


def test_sets_cards_products_and_archetypes_are_keyed_by_their_uuid_and_named_by_their_key():
    led = ledger()
    records = flat(led)
    found = doc(led)["data"]
    for kind, key in (("sets", "sets"), ("cards", "cards"), ("products", "products"), ("archetypes", "archetypes")):
        for rid, record in records[key].items():
            assert found[kind][record["uuid"]] == {"id": rid}


def test_an_oracle_is_named_by_the_card_its_uuid_was_minted_from():
    led = ledger()
    found = doc(led)["data"]["oracles"]
    assert found == {oid: {"id": o["cards"][0]} for oid, o in led["oracles"].items()}
    card = next(iter(flat(led)["cards"].values()))
    assert found[card["oracleId"]] == {"id": card["id"]}


def test_a_print_is_named_by_its_key_and_its_former_keys_are_its_aliases():
    led = ledger()
    live = next(e for e in led["prints"].values() if e["key"] == PRINT_A)
    found = doc(led)["data"]["prints"]
    assert found[live["id"]] == {"id": PRINT_A, "aliases": ["old-set:46986414:LOB-EN005:ultra_rare"]}


def test_printing_former_ids_are_not_aliases_because_they_are_readable_keys_not_ids():
    found = doc()["data"]["printings"]
    assert not any("aliases" in e for e in found.values())


def test_a_retired_entry_keeps_its_id_and_names_its_successors_by_uuid():
    led = ledger()
    found = doc(led)["data"]
    card = next(e for e in led["cards"].values() if e["status"] == "live")
    assert found["cards"][RETIRED_CARD_UUID] == {"status": "retired", "successors": [card["uuid"]], "id": "100"}
    first_set = led["sets"][SETS[0]["id"]]
    assert found["sets"][RETIRED_SET_UUID] == {"status": "retired", "successors": [first_set["uuid"]], "id": "old-set"}
    live_print = next(e for e in led["prints"].values() if e["key"] == PRINT_A)
    assert found["prints"][OLD_PRINT] == {"status": "retired", "successors": [live_print["id"]],
                                          "id": "old-set:46986414:OLD-001:common"}
    old = ygjson.printing_uuid(f"{OLD_PRINT}:en:first")
    assert found["printings"][old] == {"status": "retired", "id": f"{OLD_PRINT}:en:first",
                                       "successors": [ygjson.printing_uuid(f"{live_print['id']}:en:first")]}


def test_a_successor_the_ledger_does_not_hold_is_reported():
    led = ledger()
    led["cards"]["100"]["successors"] = ["999"]
    assert uuids_file.unresolved(led) == ["cards 100: its successor 999 is not in the ledger"]
    assert uuids_file.unresolved(ledger()) == []


def test_the_document_passes_its_build_check():
    led = ledger()
    assert uuids_file.errors(uuids_file.document(led, flat(led), META), flat(led)) == []


def test_the_build_check_refuses_a_document_that_breaks_the_shared_schema():
    found = doc()
    found["meta"]["uuidsVersion"] = 2
    assert any("uuidsVersion" in e for e in uuids_file.errors(found, flat(ledger())))


def test_the_build_check_holds_ygjsons_own_kinds_to_the_shared_kind():
    found = doc()
    entry = next(iter(found["data"]["prints"].values()))
    entry["status"] = "live"
    assert any(e.startswith("Uuids.json: $.data.prints") for e in uuids_file.errors(found, flat(ledger())))


def mutate(fn):
    led = ledger()
    records = flat(led)
    found = uuids_file.document(led, records, META)
    fn(found["data"], records)
    return uuids_file.errors(found, records)


def first(records, key):
    return next(iter(records[key].values()))


@pytest.mark.parametrize("change,message", [
    (lambda d, r: d["printings"].pop(first(r, "printings")["uuid"]), "is not in Uuids.json under printings"),
    (lambda d, r: d["sets"][first(r, "sets")["uuid"]].update(id="other"), "the id other"),
    (lambda d, r: d["printings"][first(r, "printings")["uuid"]].update(oracleId=RETIRED_CARD_UUID),
     f"the oracleId {RETIRED_CARD_UUID}"),
    (lambda d, r: d["cards"].__setitem__(first(r, "cards")["uuid"], {"status": "retired", "successors": []}),
     "is retired in Uuids.json"),
    (lambda d, r: d["sets"].__setitem__("00000000-0000-5000-8000-0000000000ff", {"id": "ghost"}),
     "is live but no record has it"),
    (lambda d, r: d["archetypes"].__setitem__(RETIRED_CARD_UUID, {"status": "retired", "successors": []}),
     f"uuid {RETIRED_CARD_UUID} is in archetypes and cards"),
    (lambda d, r: d["cards"][RETIRED_CARD_UUID].update(successors=[first(r, "sets")["uuid"]]),
     "which is not a uuid of cards"),
    (lambda d, r: d["prints"][r["printings"][next(iter(r["printings"]))]["print"]].update(id="other:1::common"),
     "the id other:1::common"),
    (lambda d, r: d["oracles"][first(r, "cards")["oracleId"]].update(id="other"), "other, which is no card's id"),
])
def test_the_build_check_finds(change, message):
    found = mutate(change)
    assert any(message in e for e in found), found


def test_a_retired_print_whose_key_its_successor_holds_now_keeps_no_id():
    # the ledger allows it (ids._both_ways): the live print that took the key is among its successors
    led = ledger()
    live = next(e for e in led["prints"].values() if e["key"] == PRINT_A)
    led["prints"][OLD_PRINT]["key"] = PRINT_A
    found = doc(led)
    assert found["data"]["prints"][OLD_PRINT] == {"status": "retired", "successors": [live["id"]]}
    assert found["data"]["prints"][live["id"]]["id"] == PRINT_A
    assert uuids_file.errors(found, flat(led)) == []


def test_two_retired_prints_that_had_one_key_name_it_once_on_the_smaller_uuid():
    led = ledger()
    later = "00000000-0000-5000-8000-000000000009"
    led["prints"][later] = {**copy.deepcopy(led["prints"][OLD_PRINT]), "id": later}
    found = doc(led)
    assert found["data"]["prints"][OLD_PRINT]["id"] == led["prints"][OLD_PRINT]["key"]
    assert "id" not in found["data"]["prints"][later]
    assert uuids_file.errors(found, flat(led)) == []


def test_an_alias_a_live_print_holds_as_its_key_stays_off_the_other_print():
    led = ledger()
    live = next(e for e in led["prints"].values() if e["key"] == PRINT_A)
    other = next(e for e in led["prints"].values() if e["status"] == "live" and e["id"] != live["id"])
    live["formerKeys"].append(other["key"])
    found = doc(led)
    assert other["key"] not in found["data"]["prints"][live["id"]].get("aliases", [])
    assert uuids_file.errors(found, flat(led)) == []


def test_a_retired_oracle_whose_card_moved_to_its_successor_leaves_it_the_name():
    led = ledger()
    card = next(iter(flat(led)["cards"].values()))
    old = "00000000-0000-5000-8000-00000000000a"
    led["oracles"][old] = {"id": old, "cards": [card["id"]], "status": "retired", "successors": [card["oracleId"]]}
    found = doc(led)
    assert found["data"]["oracles"][old] == {"status": "retired", "successors": [card["oracleId"]]}
    assert uuids_file.errors(found, flat(led)) == []
