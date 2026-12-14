import datetime
import json
import os

import pytest

import fetch
import sources

COMMIT = "5d97ede58b68994c3e99a43d419ed5d2c44c7284"
MANIFEST = {"ygoprodeck": {"databaseVersion": "147.67", "lastUpdate": "2026-11-04 16:00:24"},
            "tcgcsv": {"modifiedOn": "2026-10-27"}, "yugipedia": {"pages": 4, "fetchedThrough": "2026-11-05"}}
NOV_5 = datetime.datetime(2026, 11, 5, 12, tzinfo=datetime.UTC).timestamp()


def write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body if isinstance(body, str) else json.dumps(body))
    return path


@pytest.fixture
def cache(tmp_path):
    """A cache holding exactly MANIFEST's snapshots."""
    write(tmp_path / "ygoprodeck" / "dbver.json", [{"database_version": "147.67", "last_update": "2026-11-04 16:00:24"}])
    write(tmp_path / "tcgcsv" / "2_groups.json", {"results": [{"modifiedOn": "2026-08-25T20:31:08.153"},
                                                              {"modifiedOn": "2026-10-27T18:09:35.5"}]})
    for name, when in (
        ("page_1.json", NOV_5 - 86400 * 30),
        ("title_a-0123456789.json", NOV_5),
        ("category_tcg-and-ocg-archetypes.json", NOV_5 - 86400),
        ("ask_archseries_cards.json", NOV_5 - 86400),
    ):
        os.utime(write(tmp_path / "yugipedia" / name, {"pageid": 1}), (when, when))
    write(tmp_path / "yugipedia" / ".page_2.json.99.tmp", "{")  # a write in progress is no page
    return tmp_path


def test_from_cache_reads_each_source(cache):
    assert sources.from_cache(cache) == MANIFEST
    assert sources.problems(MANIFEST, cache) == []


def test_only_the_caches_that_exist_are_compared(tmp_path):
    assert sources.from_cache(tmp_path) == {}
    assert sources.problems(MANIFEST, tmp_path) == []


def test_a_cache_holding_another_snapshot_names_the_importer_to_rerun(cache):
    write(cache / "ygoprodeck" / "dbver.json", [{"database_version": "148.12", "last_update": "2026-11-26 12:02:57"}])
    (problem,) = sources.problems(MANIFEST, cache)
    assert problem.startswith("sources.json: ygoprodeck is {'databaseVersion': '147.67'")
    assert problem.endswith("rerun import_ygoprodeck.py")


@pytest.mark.parametrize("manifest, error", [
    ({}, "'ygoprodeck' is a required property"),
    ({**MANIFEST, "tcgcsv": {"modifiedOn": "2026-10-27T18:09:35"}}, "is not a 'date'"),
    ({**MANIFEST, "unknown_source": {}}, "Additional properties"),
    ({**MANIFEST, "ygojson": {"commit": COMMIT, "increment": 1559}}, "Additional properties"),
])
def test_the_manifest_is_checked_against_its_schema_without_the_cache(manifest, error):
    problems = sources.problems(manifest, cache=None)
    assert problems and all(p.startswith("sources.json: ") for p in problems)
    assert error in problems[0]


def test_record_sets_one_source_and_keeps_the_others(tmp_path):
    path = tmp_path / "sources.json"
    sources.record("tcgcsv", {"modifiedOn": "2026-10-27"}, path)
    sources.record("yugipedia", {"pages": 1, "fetchedThrough": "2026-11-05"}, path)
    sources.record("tcgcsv", {"modifiedOn": "2026-11-05"}, path)
    assert sources.load(path) == {"tcgcsv": {"modifiedOn": "2026-11-05"},
                                  "yugipedia": {"pages": 1, "fetchedThrough": "2026-11-05"}}


def test_rewriting_a_page_with_the_same_bytes_keeps_its_fetch_date(cache):
    page = cache / "yugipedia" / "title_a-0123456789.json"
    fetch.write_atomic(page, page.read_text())
    assert sources.yugipedia(cache / "yugipedia")["fetchedThrough"] == "2026-11-05"


def test_blob_sha_is_git_s():
    assert fetch.blob_sha(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"


def test_konami_snapshot_counts_only_stage_pages_and_reports_konami_db_dir(tmp_path):
    kdb = tmp_path / "konami_db"
    write(kdb / "packs_en.html", "<html></html>")
    write(
        kdb / f"search_en_rp{sources.konami_db.SEARCH_RP}_p001.html",
        '<html><input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=4007">'
        '<input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=4041"></html>',
    )
    write(kdb / "card_ja_4041.html", "<html></html>")
    write(kdb / "packs_ja.html", "<html></html>")
    # Stray/non-stage files must be ignored so probes never break validate.py.
    write(kdb / "packs_de.html", "<html></html>")
    write(kdb / "pack_ja_1101000.html", "<html></html>")
    write(kdb / "fl_en.html", "<html></html>")
    write(kdb / "search_en_p001.html", "<html></html>")

    snap = sources.konami(kdb)
    assert snap is not None
    assert snap["pages"] == 4
    assert snap["locales"] == ["en", "ja"]
    assert snap["cards"] == {"en": 2}

    errs = sources.problems({**MANIFEST, "konami": {**snap, "pages": 99}}, cache=tmp_path)
    assert len(errs) == 1 and ".cache/konami_db" in errs[0]


def test_babelcdb_snapshot_requires_commit_and_counts_rows(tmp_path):
    import sqlite3

    cdb = tmp_path / "babelcdb"
    cdb.mkdir()
    for fname in ("cards.cdb", "cards-skills.cdb"):
        conn = sqlite3.connect(cdb / fname)
        conn.execute("CREATE TABLE datas (id INTEGER, ot INTEGER, alias INTEGER, setcode INTEGER, type INTEGER, "
                     "atk INTEGER, def INTEGER, level INTEGER, race INTEGER, attribute INTEGER, category INTEGER)")
        conn.execute("CREATE TABLE texts (id INTEGER, name TEXT, desc TEXT)")
        conn.execute("INSERT INTO datas VALUES (1, 1, 0, 0, 17, 1000, 1000, 4, 1, 1, 0)")
        conn.execute("INSERT INTO texts VALUES (1, 'Card', 'Desc')")
        conn.commit()
        conn.close()

    # Without commit.json, snapshot is None (never emits commit: None).
    assert sources.babelcdb_snapshot(cdb) is None

    write(cdb / "commit.json", json.dumps({"commit": COMMIT}))
    assert sources.babelcdb_snapshot(cdb) == {"commit": COMMIT, "cards": 1, "skills": 1}

