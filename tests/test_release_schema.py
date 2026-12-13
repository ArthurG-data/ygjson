import copy
import json

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from test_ygjson import ALL_FORMATS, ARCHETYPES, CARDS, LEGALITY, PRINT_A, SEALED, SETS

import ids
import release_schema
import ygjson

META = {"version": "1.2.3", "date": "2026-11-28", "contractVersion": 2}
FULL_LEGALITY = {"formats": ALL_FORMATS, "events": LEGALITY["events"]}


def ledger():
    return ids.run({k: {} for k in ids.KINDS}, SETS, CARDS, ARCHETYPES, SEALED, ({}, {}), {})[0]


def docs(sealed=SEALED):
    led = ledger() if sealed is SEALED else ids.run({k: {} for k in ids.KINDS}, SETS, CARDS, ARCHETYPES, sealed,
                                                    ({}, {}), {})[0]
    flat = ygjson.flatten(SETS, CARDS, ARCHETYPES, sealed, led, legality=FULL_LEGALITY, as_of=META["date"])
    return {name: {"meta": META, "data": flat[key]} for name, key in release_schema.RECORD_FILES.items()}


def test_the_shared_schemas_are_copies_of_automanas():
    for name in release_schema.SHARED_FILES:
        schema = json.loads((release_schema.SHARED / name).read_text(encoding="utf-8"))
        assert "$id" not in schema  # a reader finds them by file name, as registry() does
    assert set(release_schema.schemas()) == {"AllSets.schema", "AllCards.schema", "AllPrintings.schema",
                                             "AllProducts.schema"}


def test_each_release_schema_extends_the_shared_file_and_record():
    shared = {"AllSets": "setRecord", "AllCards": "cardRecord", "AllPrintings": "printingRecord",
              "AllProducts": "productRecord"}
    for name, record in shared.items():
        schema = release_schema.schemas()[f"{name}.schema"]
        assert schema["$ref"] == "dataset_release.schema.json#/$defs/file"
        assert schema["$defs"]["record"]["$ref"] == f"dataset_release.schema.json#/$defs/{record}"
        assert schema["$defs"]["record"]["unevaluatedProperties"] is False


def test_the_release_files_built_from_the_fixtures_pass():
    assert release_schema.errors(docs()) == []


def test_each_file_also_passes_the_shared_schema_alone():
    shared = json.loads((release_schema.SHARED / "dataset_release.schema.json").read_text(encoding="utf-8"))
    for name, doc in docs().items():
        file_def = {"$ref": f"dataset_release.schema.json#/$defs/{release_schema.SHARED_FILE_DEFS[name]}"}
        validator = Draft202012Validator(file_def, registry=release_schema.registry(), format_checker=FormatChecker())
        assert list(validator.iter_errors(doc)) == [], name
    assert shared["$defs"]["file"]["additionalProperties"] is False


def test_a_record_whose_id_is_not_its_key_is_refused():
    found = docs()
    key = next(iter(found["AllCards"]["data"]))
    found["AllCards"]["data"][key] = {**found["AllCards"]["data"][key], "id": "1"}
    assert release_schema.key_errors(found) == [f"AllCards.json: {key}: id is 1, not its key"]
    assert f"AllCards.json: {key}: id is 1, not its key" in release_schema.errors(found)


def test_a_field_the_schema_does_not_declare_is_refused():
    found = docs()
    key = next(iter(found["AllPrintings"]["data"]))
    found["AllPrintings"]["data"][key]["shiny"] = True
    assert any("AllPrintings.json" in e and "shiny" in e for e in release_schema.errors(found))


@pytest.mark.parametrize("name,field", [("AllPrintings", "oracleId"), ("AllPrintings", "uuid"),
                                        ("AllCards", "oracleId"), ("AllCards", "legalities"),
                                        ("AllSets", "uuid"), ("AllProducts", "uuid")])
def test_a_record_without_its_contract_field_is_refused(name, field):
    found = docs()
    key = next(iter(found[name]["data"]))
    del found[name]["data"][key][field]
    assert any(e.startswith(f"{name}.json") and field in e for e in release_schema.errors(found))


def test_a_sealed_product_names_the_prints_it_holds_by_uuid():
    sealed = copy.deepcopy(SEALED)
    sealed[next(iter(sealed))]["products"][0]["contents"]["cards"] = [{"print": PRINT_A, "count": 1}]
    found = docs(sealed)
    item = found["AllProducts"]["data"]["lob-booster-pack"]["contents"]["cards"][0]
    assert item["print"] != PRINT_A
    assert release_schema.errors(found) == []


def test_errors_are_capped_per_file(monkeypatch):
    monkeypatch.setattr(release_schema, "MAX_ERRORS", 1)
    found = docs()
    for record in found["AllPrintings"]["data"].values():
        record["shiny"] = True
    out = [e for e in release_schema.errors(found) if e.startswith("AllPrintings.json")]
    assert len(out) == 2 and out[-1] == "AllPrintings.json: and 2 more"


def test_non_english_printing_with_ygojson_id_passes_release_schema():
    cards = copy.deepcopy(CARDS)
    cards["046"]["cards"][0]["prints"][0]["languages"] = {
        "fr": {"number": "LOB-FR005", "editions": ["unlimited"], "ygojsonId": "ygo-fr-1", "source": "ygojson"},
    }
    led = ids.run({k: {} for k in ids.KINDS}, SETS, cards, ARCHETYPES, SEALED, ({}, {}), {})[0]
    flat = ygjson.flatten(SETS, cards, ARCHETYPES, SEALED, led, legality=FULL_LEGALITY, as_of=META["date"])
    built = {name: {"meta": META, "data": flat[key]} for name, key in release_schema.RECORD_FILES.items()}
    fr_printings = [r for r in built["AllPrintings"]["data"].values() if r["language"] == "fr"]
    assert len(fr_printings) == 1 and fr_printings[0]["identifiers"] == {"ygojsonId": "ygo-fr-1"}
    assert release_schema.errors(built) == []
