import copy
import json
import os
import re
import subprocess

import pytest
from test_ygjson import ALL_FORMATS, ARCHETYPES, CARDS, ERAS, LEGALITY, SEALED, SETS

import build
import decisions
import ids
import release_schema
import sources
import ygjson

FULL_LEGALITY = {"formats": ALL_FORMATS, "events": LEGALITY["events"]}
REVIEWS = {"tcgplayer-2": {"unmatched": [{"productId": 1}, {"productId": 2}], "groups": [],
                           "ignored": {"unmatched": [{"productId": 3}]}},
           "rarities": {"duplicateRows": 51, "unknown": [{"rarity": "New"}]}}
MANIFEST = {"ygoprodeck": {"databaseVersion": "147.67", "lastUpdate": "2026-11-04 16:00:24"},
            "ygojson": {"commit": "5d97ede58b68994c3e99a43d419ed5d2c44c7284", "increment": 1559},
            "tcgcsv": {"modifiedOn": "2026-11-05"}, "yugipedia": {"pages": 1216, "fetchedThrough": "2026-11-05"}}


@pytest.fixture
def data(monkeypatch):
    monkeypatch.setattr(ygjson, "load_sets", lambda: SETS)
    monkeypatch.setattr(ygjson, "load_eras", lambda: ERAS)
    monkeypatch.setattr(ygjson, "load_cards", lambda: CARDS)
    monkeypatch.setattr(ygjson, "load_archetypes", lambda: ARCHETYPES)
    monkeypatch.setattr(ygjson, "load_sealed", lambda: SEALED)
    monkeypatch.setattr(ygjson, "load_legality", lambda: FULL_LEGALITY)
    monkeypatch.setattr(sources, "load", lambda: copy.deepcopy(MANIFEST))
    monkeypatch.setattr(decisions, "load_reviews", lambda: copy.deepcopy(REVIEWS))
    ledger = ids.run({k: {} for k in ids.KINDS}, SETS, CARDS, ARCHETYPES, SEALED, ({}, {}), {})[0]
    monkeypatch.setattr(ids, "load_ledger", lambda: ledger)
    monkeypatch.setattr(ids, "load_hand", lambda: ({}, {}))
    return ledger


DATA_FILES = {"AllSets", "AllCards", "AllPrintings", "AllArchetypes", "AllProducts", "Legality", "Ids"}
SCHEMAS = {"AllSets.schema", "AllCards.schema", "AllPrintings.schema", "AllProducts.schema"}


def test_meta_sources_is_the_committed_manifest(data):
    docs = build.build("0.0.0-dev", "2026-10-28")
    assert set(docs) == DATA_FILES | SCHEMAS | {"Uuids"}
    counts = {"rarities.unknown": 1, "tcgplayer-2.groups": 0, "tcgplayer-2.unmatched": 2}  # ignored items left out
    assert all(docs[name]["meta"] == {"version": "0.0.0-dev", "date": "2026-10-28", "contractVersion": 2,
                                      "sources": MANIFEST, "idsVersion": 2, "reviewCounts": counts}
               for name in DATA_FILES)
    assert docs["Uuids"]["meta"] == {"version": "0.0.0-dev", "date": "2026-10-28", "uuidsVersion": 1}


@pytest.mark.parametrize("manifest", [{}, {**MANIFEST, "ygojson": {"commit": "main", "increment": 1559}}])
def test_a_missing_or_malformed_manifest_is_refused(data, monkeypatch, manifest):
    monkeypatch.setattr(sources, "load", lambda: manifest)
    with pytest.raises(SystemExit) as e:
        build.build("0.1.0", "2026-10-28")
    assert "sources.json" in str(e.value)


def test_every_file_shares_one_meta_and_the_documented_keys(data):
    docs = build.build("0.1.0", "2026-10-28")
    assert len({json.dumps(docs[name]["meta"], sort_keys=True) for name in DATA_FILES}) == 1
    assert list(docs["AllSets"]["data"]) == ["legend-of-blue-eyes-white-dragon"]
    assert list(docs["AllCards"]["data"]) == ["46986414"]
    assert len(docs["AllPrintings"]["data"]) == 3  # 2 editions of the first print, 1 of the second
    assert list(docs["AllArchetypes"]["data"]) == ["dark-magician"]
    assert list(docs["AllProducts"]["data"]) == ["lob-booster-pack"]
    assert set(docs["Legality"]["data"]) == {"formats", "events"}


def test_invalid_data_is_refused(data, monkeypatch):
    bad = {"046": {"cards": [{**CARDS["046"]["cards"][0], "archetypes": ["no-such-archetype"]}]}}
    monkeypatch.setattr(ygjson, "load_cards", lambda: bad)
    with pytest.raises(SystemExit) as e:
        build.build("0.1.0", "2026-10-28")
    assert "refusing to build" in str(e.value) and "no-such-archetype" in str(e.value)


def test_data_the_ledger_does_not_match_is_refused(data, monkeypatch):
    ledger = {**data, "cards": {"other": {**data["cards"]["46986414"], "id": "other"}}}
    monkeypatch.setattr(ids, "load_ledger", lambda: ledger)
    with pytest.raises(SystemExit) as e:
        build.build("0.1.0", "2026-10-28")
    assert "refusing to build" in str(e.value) and "card '46986414': no live ledger entry" in str(e.value)


PRINTING_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:en:(first|unlimited|limited)$")


def test_release_printings_are_keyed_by_uuid(data):
    docs = build.build("0.1.0", "2026-10-28")
    printings = docs["AllPrintings"]["data"]
    assert len(printings) == 3 and all(PRINTING_ID.match(k) and k == r["id"] for k, r in printings.items())
    by_uuid = {e["id"]: e["key"] for e in data["prints"].values()}
    for r in printings.values():
        assert r["printKey"] == by_uuid[r["print"]]
        assert r["key"] == f"{r['printKey']}:en:{r['edition']}"  # the old readable id
        assert r["id"] == f"{r['print']}:en:{r['edition']}"
    assert set(docs["AllCards"]["data"]["46986414"]["prints"]) == set(by_uuid)


def test_ids_json_ships_the_whole_ledger(data):
    docs = build.build("0.1.0", "2026-10-28")
    shipped = docs["Ids"]["data"]
    assert set(shipped) == set(ids.KINDS)
    assert {k: v for k, v in shipped.items() if k != "printings"} == {k: v for k, v in data.items() if k != "printings"}
    assert {i: {k: v for k, v in e.items() if k != "uuid"} for i, e in shipped["printings"].items()} == data["printings"]


def test_ids_printing_uuids_match_all_printings(data):
    docs = build.build("0.1.0", "2026-10-28")
    live = docs["AllPrintings"]["data"]
    assert live
    assert all(docs["Ids"]["data"]["printings"][i]["uuid"] == p["uuid"] for i, p in live.items())


def test_build_meta_ids_version_is_2(data):
    docs = build.build("0.1.0", "2026-10-28")
    assert all(docs[name]["meta"]["idsVersion"] == 2 for name in DATA_FILES)


def test_sealed_contents_point_at_print_uuids(data, monkeypatch):
    key = next(iter(data["prints"].values()))["key"]
    sealed = copy.deepcopy(SEALED)
    sealed[next(iter(sealed))]["products"][0]["contents"]["cards"] = [{"print": key, "count": 1}]
    monkeypatch.setattr(ygjson, "load_sealed", lambda: sealed)
    ledger = ids.run({k: {} for k in ids.KINDS}, SETS, CARDS, ARCHETYPES, sealed, ({}, {}), {})[0]
    monkeypatch.setattr(ids, "load_ledger", lambda: ledger)
    item = build.build("0.1.0", "2026-10-28")["AllProducts"]["data"]["lob-booster-pack"]["contents"]["cards"][0]
    assert item["print"] == next(e["id"] for e in ledger["prints"].values() if e["key"] == key)


def test_uuids_json_describes_the_records(data):
    docs = build.build("0.1.0", "2026-10-28")
    kinds = docs["Uuids"]["data"]
    printing = next(iter(docs["AllPrintings"]["data"].values()))
    assert kinds["printings"][printing["uuid"]] == {"id": printing["id"], "oracleId": printing["oracleId"]}
    assert set(kinds) == {
        "printings", "oracles", "sets", "products", "cards", "prints", "archetypes", "illustrations",
    }


def test_a_record_its_release_schema_refuses_stops_the_build(data, monkeypatch):
    monkeypatch.setattr(release_schema, "errors", lambda docs: ["AllCards.json: $.data.1: wrong"])
    with pytest.raises(SystemExit) as e:
        build.build("0.1.0", "2026-10-28")
    assert "refusing to build" in str(e.value) and "AllCards.json: $.data.1: wrong" in str(e.value)


def test_a_successor_the_ledger_cannot_resolve_stops_the_build(data, monkeypatch):
    ledger = copy.deepcopy(data)
    ledger["cards"]["1"] = {"id": "1", "name": "Old", "status": "retired", "successors": ["2"],
                            "uuid": "00000000-0000-5000-8000-000000000001"}
    monkeypatch.setattr(ids, "load_ledger", lambda: ledger)
    monkeypatch.setattr(ids, "check", lambda *a: [])
    with pytest.raises(SystemExit) as e:
        build.build("0.1.0", "2026-10-28")
    assert "cards 1: its successor 2 is not in the ledger" in str(e.value)


def git_commit(repo, path, when):
    """Commit a change to path, with committer date when and an author date that is never the answer."""
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(when, encoding="utf-8")
    env = {**os.environ, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": "2020-01-01T12:00:00+00:00"}
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", when],
                   env=env, check=True)


def git_repo(path):
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path


def test_meta_date_is_the_utc_day_of_the_last_commit_that_changed_the_data(tmp_path):
    repo = git_repo(tmp_path)
    git_commit(repo, "data/cards/046.json", "2026-03-01T22:30:00-05:00")  # 03:30 on 2 March in UTC
    git_commit(repo, "tools/build.py", "2026-03-05T12:00:00+00:00")  # code only: the date stays
    assert build.data_date(repo) == "2026-03-02"
    for day, path in (("06", "sets/sets.json"), ("07", "ids/cards.json"), ("08", "legality/bans.json")):
        git_commit(repo, path, f"2026-03-{day}T12:00:00+00:00")
        assert build.data_date(repo) == f"2026-03-{day}"


def test_meta_date_refuses_a_history_without_a_data_commit(tmp_path):
    repo = git_repo(tmp_path)
    git_commit(repo, "tools/build.py", "2026-03-05T12:00:00+00:00")
    with pytest.raises(build.Invalid, match="no commit changed sets/, data/, ids/, legality/"):
        build.data_date(repo)


def test_meta_date_refuses_a_shallow_clone(tmp_path):
    origin = git_repo(tmp_path / "origin")
    git_commit(origin, "data/cards/046.json", "2026-03-01T12:00:00+00:00")
    git_commit(origin, "tools/build.py", "2026-03-05T12:00:00+00:00")
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth=1", f"file://{origin}", str(clone)], check=True)
    with pytest.raises(build.Invalid, match="shallow"):
        build.data_date(clone)


def test_main_writes_every_file_with_the_date_flag_and_the_shared_schemas_as_they_are(data, tmp_path, monkeypatch):
    monkeypatch.setattr(build, "DIST", tmp_path)
    monkeypatch.setattr("sys.argv", ["build.py", "--version", "0.0.0-test", "--date", "2026-11-27"])
    build.main()
    names = {p.name for p in tmp_path.iterdir()}
    assert names == ({f"{n}.json" for n in DATA_FILES | SCHEMAS | {"Uuids"}}
                     | {"dataset_release.schema.json", "dataset_uuids.schema.json"})
    assert json.loads((tmp_path / "AllSets.json").read_text(encoding="utf-8"))["meta"]["date"] == "2026-11-27"
    for name in release_schema.SHARED_FILES:
        assert (tmp_path / name).read_bytes() == (release_schema.SHARED / name).read_bytes()
    schema = json.loads((tmp_path / "AllPrintings.schema.json").read_text(encoding="utf-8"))
    assert schema == release_schema.schemas()["AllPrintings.schema"]
