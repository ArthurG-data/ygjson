"""The JSON schemas of the four record files a release ships, dist/AllSets.json, AllCards.json, AllPrintings.json and
AllProducts.json, built from the schemas of the files they are flattened from (schema/).

Each file is {"meta": {...}, "data": {id: record}}, and each record extends a record of dataset_release.schema.json,
the schema AutoMana shares with the other datasets (contract version 2, docs/architecture/DATASET_UUID_CONTRACT.md in
AutoMana). schema/release/ holds unchanged copies of it and of dataset_uuids.schema.json, and a release ships both.
Neither has an $id: a reader resolves the $ref of a release schema by registering the two copies under their file
names, as registry() does.

The records are those of sets/, data/cards and data/sealed flattened with the ledger (ygjson.flatten): a set and a
sealed product gain their uuid, a card its uuid and oracleId and its prints as print UUIDs, a sealed product's cards
point at print UUIDs, and a printing is a print in one language and edition. Building the schemas from schema/ keeps
the two from drifting apart, and every field is declared, so a field flatten adds without a schema stops the build.
build.py checks each file against its schema before it writes, and writes the schemas beside the files.

AllArchetypes.json, Legality.json and Ids.json are ygjson's own and have no release schema.
"""
from __future__ import annotations

import copy
import functools
import json

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

import ygjson

SHARED = ygjson.SCHEMAS / "release"
SHARED_FILES = ("dataset_release.schema.json", "dataset_uuids.schema.json")
CONTRACT_VERSION = 2
# {record file: its key in ygjson.flatten}
RECORD_FILES = {"AllSets": "sets", "AllCards": "cards", "AllPrintings": "printings", "AllProducts": "products"}
# {record file: the definition of dataset_release.schema.json that checks it against the shared rules alone}
SHARED_FILE_DEFS = {"AllSets": "setsFile", "AllCards": "cardsFile", "AllPrintings": "printingsFile",
                    "AllProducts": "productsFile"}
UUID = {"$ref": "dataset_release.schema.json#/$defs/uuid"}
EDITION = {"enum": list(ygjson.EDITIONS)}
# Schema errors listed per file. A field gone wrong on every printing would otherwise list 300,000 lines.
MAX_ERRORS = 20


def _source(name: str) -> dict:
    return json.loads((ygjson.SCHEMAS / name).read_text(encoding="utf-8"))


def _record(shared: str, source: dict, required: list[str], **properties: dict) -> dict:
    """source, a record of a schema in schema/, with properties added or replaced, extending the shared record. It is
    closed with unevaluatedProperties rather than additionalProperties, which would refuse the fields the $ref
    brings."""
    record = copy.deepcopy(source)
    record.pop("additionalProperties", None)
    record["properties"].update(properties)
    record["required"] = list(dict.fromkeys([*record.get("required", []), *required]))
    return {"$ref": f"dataset_release.schema.json#/$defs/{shared}", **record, "unevaluatedProperties": False}


def _file(title: str, description: str, record: dict, defs: dict | None = None) -> dict:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": title,
        "description": description,
        "$ref": "dataset_release.schema.json#/$defs/file",
        "properties": {"data": {"additionalProperties": {"$ref": "#/$defs/record"}}},
        "$defs": {**(defs or {}), "record": record},
    }


def _printing(card_id: dict, print_def: dict) -> dict:
    """A printing as flatten writes it: the print's facts in one language and edition."""
    p = print_def["properties"]
    tcgplayer = copy.deepcopy(p["tcgplayer"])
    del tcgplayer["properties"]["editionProducts"]  # flatten drops it: tcgplayerPrice names the edition's product
    language = {"enum": list(ygjson.ALL_LANGUAGES)}
    languages = "|".join(language["enum"])
    editions = "|".join(ygjson.EDITIONS)
    identifiers = copy.deepcopy(p["identifiers"])
    identifiers["properties"]["ygojsonId"] = {
        "type": "string",
        "minLength": 1,
        "description": "YGOJSON's printing id, on printings from YGOJSON.",
    }
    record = {
        "type": "object",
        "required": ["id", "key", "print", "printKey", "card", "set", "market", "rarity", "language", "edition",
                     "finish", "identifiers"],
        "properties": {
            "id": {"type": "string",
                   "pattern": f"^[0-9a-f]{{8}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{12}}:({languages}):"
                              f"({editions})$",
                   "description": "<print uuid>:<language>:<edition>, the printing's key."},
            "key": {"type": "string", "minLength": 1,
                    "description": "The readable id it had before 0.3.0: <print key>:<language>:<edition>."},
            "print": {**UUID, "description": "The print's UUID."},
            "printKey": {**p["id"], "description": "The print's readable id."},
            "card": card_id,
            "set": p["set"],
            "market": {"enum": ["tcg", "ocg"], "description": "Whether the printing belongs to a TCG or OCG set."},
            "number": p["number"], "region": p["region"], "variant": p["variant"],
            "source": p["source"], "rarity": p["rarity"],
            "rarityTier": {"type": "integer", "description": "The rarity's rank, when it has one."},
            "language": language, "edition": EDITION,
            "finish": {"enum": ["foil", "nonfoil", None]},
            "illustrationId": {**UUID, "description": "The illustration UUID grouping reprints sharing this artwork."},
            "artworkId": p["artworkId"],
            "konamiIllustrationId": p["konamiIllustrationId"],
            "identifiers": identifiers, "tcgplayer": tcgplayer,
            "tcgplayerPrice": {"type": "object", "additionalProperties": False,
                               "required": ["productId", "subTypeName"],
                               "properties": {"productId": {"type": "integer"},
                                              "subTypeName": {"enum": list(ygjson.PRICE_SUBTYPES.values())}},
                               "description": "Where TCGplayer prices this edition: the product and price subtype."},
            "scan": {"type": "string", "format": "uri"},
        },
    }
    return _record("printingRecord", record, ["uuid", "oracleId"], oracleId=UUID, uuid=UUID)


def schemas() -> dict[str, dict]:
    """{schema name: schema} for the four record files: AllSets.schema for AllSets.json, and so on. A name is the
    file's without .json, as build.py names its documents."""
    sets = _source("sets.schema.json")["items"]
    cards = _source("cards.schema.json")
    card, defs = copy.deepcopy(cards["properties"]["cards"]["items"]), cards["$defs"]
    img_item = card["properties"]["images"]["items"]
    img_item["properties"]["illustrationId"] = {
        **UUID,
        "description": "The deterministic illustration UUID for this artwork.",
    }
    img_item["required"] = list(dict.fromkeys([*img_item.get("required", []), "illustrationId"]))
    product = copy.deepcopy(_source("sealed.schema.json")["properties"]["products"]["items"])
    product["properties"]["contents"]["properties"]["cards"]["items"]["properties"]["print"] = {
        **UUID, "description": "The UUID of a print the product holds."}
    format_ids = _source("formats.schema.json")["properties"]["formats"]["items"]["properties"]["id"]["enum"]
    eval_status = {"enum": ["legal", "limited", "semi_limited", "banned", "not_legal"]}
    legalities_prop = {
        "type": "object",
        "additionalProperties": False,
        "required": format_ids,
        "properties": {fid: eval_status for fid in format_ids},
        "description": "Evaluated legality status in every format as of meta.date.",
    }
    card_record = _record("cardRecord", card, ["uuid", "oracleId", "legalities"], uuid=UUID, oracleId=UUID,
                          legalities=legalities_prop,
                          prints={"type": "array", "items": UUID, "description": "The card's prints, by UUID."})
    return {
        "AllSets.schema": _file("ygjson AllSets.json", "Every set, keyed by its slug.",
                                _record("setRecord", sets, ["uuid"], uuid=UUID)),
        "AllCards.schema": _file("ygjson AllCards.json", "Every card, keyed by YGOPRODeck's card id.", card_record,
                                 {k: v for k, v in defs.items() if k != "print"}),
        "AllPrintings.schema": _file(
            "ygjson AllPrintings.json", "Every printing, a print in one language and edition, keyed by "
            "<print uuid>:<language>:<edition>.", _printing(card["properties"]["id"], defs["print"])),
        "AllProducts.schema": _file("ygjson AllProducts.json", "Every sealed product, keyed by its slug.",
                                    _record("productRecord", product, ["uuid"], uuid=UUID)),
    }


@functools.cache
def registry() -> Registry:
    """The two shared schemas under their file names, which the release schemas' $ref name."""
    return Registry().with_resources(
        (name, Resource.from_contents(json.loads((SHARED / name).read_text(encoding="utf-8"))))
        for name in SHARED_FILES)


@functools.cache
def _validators() -> dict[str, Draft202012Validator]:
    return {name: Draft202012Validator(schemas()[f"{name}.schema"], registry=registry(),
                                       format_checker=FormatChecker())
            for name in RECORD_FILES}


def key_errors(docs: dict[str, dict]) -> list[str]:
    """A message for each record of the four record files in docs ({name: {"meta", "data"}}) whose id is not its
    key. JSON Schema cannot compare an id with its key."""
    return [f"{name}.json: {key}: " + (f"id is {record['id']}, not its key" if "id" in record else "has no id")
            for name in RECORD_FILES for key, record in docs[name]["data"].items() if record.get("id") != key]


def errors(docs: dict[str, dict]) -> list[str]:
    """key_errors, then a message for each place a record file breaks its release schema, at most MAX_ERRORS a
    file."""
    out = key_errors(docs)
    for name, validator in _validators().items():
        found = [f"{name}.json: {e.json_path}: {e.message}" for e in validator.iter_errors(docs[name])]
        out += found[:MAX_ERRORS]
        if len(found) > MAX_ERRORS:
            out.append(f"{name}.json: and {len(found) - MAX_ERRORS} more")
    return out
