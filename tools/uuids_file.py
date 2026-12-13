"""Uuids.json, the UUID registry in the shape the four datasets share (contract version 1, docs/architecture/
DATASET_UUID_CONTRACT.md in AutoMana), built from the id ledger under ids/ and the flattened records.

    {"meta": {"version", "date", "uuidsVersion": 1}, "data": {kind: {uuid: entry}}}

The contract's kinds are printings, oracles, sets and products (the ledger's `sealed`). ygjson adds cards, prints and
archetypes, which a reader that does not know them ignores. Every UUID is the ledger's: a set's, card's, archetype's
or sealed product's `uuid`, a print's or oracle's id, and a printing's ygjson.printing_uuid of its ledger id, as
AllPrintings.json and Ids.json have it. No UUID is in two kinds.

A live entry is {"id": ...}: a record's key in its release file (a printing's `<print uuid>:<language>:<edition>`, a
set's or archetype's slug, a card's id), a print's readable key (`printKey` in AllPrintings.json), and an oracle's
first card, the card its UUID was minted from, which never changes. A live printing also has its `oracleId`. A retired
entry is {"status": "retired", "successors": [UUIDs of its kind], "id": ...}, its ledger successors turned into UUIDs.

`aliases` are a print's formerKeys, its readable keys before the current one. A printing's formerIds are readable
keys, not ids of the form `id` has, so they are left out; Ids.json keeps them.

An id names one entry of a kind. The ledger lets a retired print keep a key its successor holds now, and several
retired prints share a key, so a live entry keeps its id, and then a live entry's aliases, a retired entry's id and a
retired entry's aliases, in that order and each by UUID, keep only what no entry before them has (_name_once).

errors() is the build check: the document against dataset_uuids.schema.json and ygjson's own kinds against its
kind, every live record in it once, live, under its kind, with its id (and a printing its oracleId), no UUID in two
kinds, every successor a UUID of its kind, and no id on two entries of a kind.
"""
from __future__ import annotations

import collections
import functools
import json

from jsonschema import Draft202012Validator, FormatChecker

import release_schema
import ygjson

UUIDS_VERSION = 1
KINDS = ("printings", "oracles", "sets", "products", "cards", "prints", "archetypes", "illustrations")
OWN_KINDS = ("cards", "prints", "archetypes", "illustrations")
# {kind: its ledger kind}
LEDGER_KINDS = {"printings": "printings", "oracles": "oracles", "sets": "sets", "products": "sealed",
                "cards": "cards", "prints": "prints", "archetypes": "archetypes", "illustrations": "illustrations"}
# {kind: its key in ygjson.flatten}, for the kinds whose records a release file holds
RECORDS = {"printings": "printings", "sets": "sets", "products": "products", "cards": "cards",
           "archetypes": "archetypes"}
MAX_ERRORS = release_schema.MAX_ERRORS


def _uuids(kind: str, entries: dict[str, dict]) -> dict[str, str]:
    """{ledger id: UUID} for a kind's ledger entries."""
    if kind == "printings":
        return {i: ygjson.printing_uuid(i) for i in entries}
    if kind in ("prints", "oracles", "illustrations"):
        return {i: i for i in entries}
    return {i: e["uuid"] for i, e in entries.items()}


def _id(kind: str, ledger_id: str, entry: dict) -> str:
    if kind in ("prints", "illustrations"):
        return entry["key"]
    if kind == "oracles":
        return entry["cards"][0]
    return ledger_id


def unresolved(ledger: dict[str, dict[str, dict]]) -> list[str]:
    """A message for each successor in the ledger that is not an id of its kind: it has no UUID to give."""
    return [f"{kind} {i}: its successor {s} is not in the ledger"
            for kind in LEDGER_KINDS.values() for i, e in sorted(ledger.get(kind, {}).items())
            for s in e["successors"] if s not in ledger[kind]]


def document(ledger: dict[str, dict[str, dict]], flat: dict[str, dict], meta: dict) -> dict:
    """Uuids.json for the ledger and its records (ygjson.flatten with the ledger). ``meta`` is the release's version
    and date. Every successor must resolve (unresolved() is empty)."""
    data: dict[str, dict[str, dict]] = {}
    for kind, ledger_kind in LEDGER_KINDS.items():
        entries = ledger.get(ledger_kind, {})
        uuids = _uuids(kind, entries)
        out: dict[str, dict] = {}
        for i, e in sorted(entries.items()):
            name = _id(kind, i, e)
            aliases = [k for k in dict.fromkeys(e.get("formerKeys", [])) if k != name]
            entry: dict[str, object]
            if e["status"] == "live":
                entry = {"id": name}
                if kind == "printings":
                    entry["oracleId"] = flat["printings"][i]["oracleId"]
            else:
                entry = {"status": "retired", "successors": list(dict.fromkeys(uuids[s] for s in e["successors"])),
                         "id": name}
            if aliases:
                entry["aliases"] = aliases
            out[uuids[i]] = entry
        _name_once(out)
        data[kind] = dict(sorted(out.items()))
    return {"meta": {**meta, "uuidsVersion": UUIDS_VERSION}, "data": data}


def _name_once(entries: dict[str, dict]) -> None:
    """Leave each id of a kind on one entry of ``entries`` ({UUID: entry}): see the module docstring."""
    ordered = sorted(entries.items())
    live = [e for _, e in ordered if e.get("status") != "retired"]
    retired = [e for _, e in ordered if e.get("status") == "retired"]
    taken = {e["id"] for e in live}

    def keep(name: str) -> bool:
        if name in taken:
            return False
        taken.add(name)
        return True

    def aliases(entry: dict) -> None:
        kept = [a for a in entry.pop("aliases", []) if keep(a)]
        if kept:
            entry["aliases"] = kept

    for e in live:
        aliases(e)
    for e in retired:
        if "id" in e and not keep(e["id"]):
            del e["id"]
    for e in retired:
        aliases(e)


def live(flat: dict[str, dict]) -> dict[str, dict[str, dict]]:
    """{kind: {UUID: {"id": ..., ("oracleId": ...)}}}: what the records of ``flat`` say each live entry holds. A print
    is named by the printKey of its printings, and a print no printing has (a card lists every print) by nothing.
    An oracle's id is checked apart (errors), since an oracle has no record."""
    out: dict[str, dict[str, dict]] = {}
    for kind, key in RECORDS.items():
        out[kind] = {r["uuid"]: {"id": rid, **({"oracleId": r["oracleId"]} if kind == "printings" else {})}
                     for rid, r in flat[key].items()}
    out["prints"] = {u: {} for c in flat["cards"].values() for u in c["prints"]}
    out["prints"].update({r["print"]: {"id": r["printKey"]} for r in flat["printings"].values()})
    out["oracles"] = {r["oracleId"]: {} for key in ("cards", "printings") for r in flat[key].values()}
    illustrations: dict[str, dict] = {}
    for cid, c in flat["cards"].items():
        for img in c.get("images", []):
            if (u := img.get("illustrationId")):
                illustrations[u] = {"id": ygjson.illustration_key(cid, img["id"])}
    for r in flat["printings"].values():
        if (u := r.get("illustrationId")) and u not in illustrations:
            illustrations[u] = {}
    out["illustrations"] = illustrations
    return out


@functools.cache
def _validators() -> tuple[Draft202012Validator, Draft202012Validator]:
    """The shared schema of the whole file, and its definition of a kind, for ygjson's own kinds it leaves open."""
    schema = json.loads((release_schema.SHARED / "dataset_uuids.schema.json").read_text(encoding="utf-8"))
    kind = {"$ref": "dataset_uuids.schema.json#/$defs/kind"}
    return (Draft202012Validator(schema, registry=release_schema.registry(), format_checker=FormatChecker()),
            Draft202012Validator(kind, registry=release_schema.registry(), format_checker=FormatChecker()))


def _capped(found: list[str]) -> list[str]:
    return found[:MAX_ERRORS] + ([f"Uuids.json: and {len(found) - MAX_ERRORS} more"] if len(found) > MAX_ERRORS else [])


def errors(doc: dict, flat: dict[str, dict]) -> list[str]:
    """What is wrong with ``doc``, the Uuids.json of the records ``flat``, at most MAX_ERRORS of each sort: see the
    module docstring."""
    schema, kind_schema = _validators()
    found = [f"Uuids.json: {e.json_path}: {e.message}" for e in schema.iter_errors(doc)]
    data = doc.get("data", {})
    for kind in OWN_KINDS:
        found += [f"Uuids.json: $.data.{kind}{e.json_path[1:]}: {e.message}"
                  for e in kind_schema.iter_errors(data.get(kind, {}))]
    if found or set(data) != set(KINDS):
        return _capped(found or [f"Uuids.json: its kinds are {sorted(data)}, not {sorted(KINDS)}"])
    expected = live(flat)
    out: list[str] = []
    for kind in KINDS:
        entries, mine = data[kind], []
        for u, want in sorted(expected[kind].items()):
            entry = entries.get(u)
            if entry is None:
                mine.append(f"{kind} {want.get('id', u)}: its uuid {u} is not in Uuids.json under {kind}")
            elif entry.get("status") == "retired":
                mine.append(f"{kind} {want.get('id', u)}: its uuid {u} is retired in Uuids.json")
            else:
                if "id" in want and entry["id"] != want["id"]:
                    mine.append(f"{kind} {want['id']}: Uuids.json gives its uuid {u} the id {entry['id']}")
                if "oracleId" in want and entry["oracleId"] != want["oracleId"]:
                    mine.append(f"{kind} {want['id']}: Uuids.json gives its uuid {u} the oracleId {entry['oracleId']},"
                                f" not {want['oracleId']}")
        mine += [f"Uuids.json {kind}: {e['id']} ({u}) is live but no record has it"
                 for u, e in sorted(entries.items()) if e.get("status") != "retired" and u not in expected[kind]]
        out += _capped(mine)
    cards = {e["id"] for e in data["cards"].values() if "id" in e}  # a retired entry may have lost its id
    oracle_of = {cid: c["oracleId"] for cid, c in flat["cards"].items()}
    # a retired oracle's card may be on its successor now, so only a live oracle's name is held to its card
    named = sorted((u, e) for u, e in data["oracles"].items() if e.get("status") != "retired")
    out += _capped([f"Uuids.json oracles: {u} is named {e['id']}, which is no card's id"
                    for u, e in named if e["id"] not in cards]
                   + [f"Uuids.json oracles: {u} is named {e['id']}, a card on the oracle {oracle_of[e['id']]}"
                      for u, e in named if oracle_of.get(e["id"], u) != u])
    where: dict[str, list[str]] = collections.defaultdict(list)
    for kind, entries in data.items():
        for u in entries:
            where[u].append(kind)
    out += _capped([f"Uuids.json: uuid {u} is in {' and '.join(sorted(k))}"
                    for u, k in sorted(where.items()) if len(k) > 1])
    for kind in KINDS:
        entries = data[kind]
        out += _capped([f"Uuids.json {kind}: {u} has the successor {s}, which is not a uuid of {kind}"
                        for u, e in sorted(entries.items()) for s in e.get("successors", []) if s not in entries])
        count = collections.Counter(x for e in entries.values() for x in [e.get("id"), *e.get("aliases", [])] if x)
        out += _capped([f"Uuids.json {kind}: the id {x} is on {n} entries" for x, n in sorted(count.items()) if n > 1])
    return out
