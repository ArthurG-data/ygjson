import sqlite3

import pytest

import babelcdb
import fetch
import ygojson_aggregate

COMMIT = "59c0a67a6b774af3bd43e506d31ab6946c01124e"


def _make_cdb(path, rows):
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE datas (id INTEGER PRIMARY KEY, ot INTEGER, alias INTEGER, setcode INTEGER, "
        "type INTEGER, atk INTEGER, def INTEGER, level INTEGER, race INTEGER, attribute INTEGER, category INTEGER)"
    )
    con.execute("CREATE TABLE texts (id INTEGER PRIMARY KEY, name TEXT, desc TEXT)")
    for row in rows:
        con.execute("INSERT INTO datas VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)", row[:10])
        con.execute("INSERT INTO texts VALUES (?, ?, ?)", (row[0], row[10], row[11]))
    con.commit()
    con.close()
    return path.read_bytes()


def test_read_cdb_decodes_ot_alias_and_packed_setcodes(tmp_path):
    # Pack two 16-bit setcodes: 0x00dd (Blue-Eyes) and 0x0123
    packed = (0x0123 << 16) | 0x00DD
    cdb = tmp_path / "cards.cdb"
    _make_cdb(cdb, [
        (89631139, 3, 0, packed, 17, 3000, 2500, 8, 8192, 16, "Blue-Eyes White Dragon", "Legendary dragon."),
        (295517, 3, 22702055, 0, 524290, 0, 0, 0, 0, 0, "A Legendary Ocean", "Always treated as Umi."),
        (10000010, 1, 0, 0, 33, -2, -2, 10, 8388608, 64, "OCG Only Card", "OCG."),
        (10000099, 0, 0, 0, 33, 0, 0, 1, 1, 1, "Illegal Card", "Cannot be used in a Duel."),
        (300101001, 64, 0, 0, 0x8000000, 0, 0, 0, 0, 0, "Ectoplasmic Fortification!", "Skill."),
    ])
    cards = babelcdb.read_cdb(cdb)
    assert len(cards) == 5

    bewd = cards[89631139]
    assert bewd.is_tcg and bewd.is_ocg and not bewd.is_illegal and not bewd.is_skill
    assert bewd.setcodes() == (0x00DD, 0x0123)

    alo = cards[295517]
    assert alo.alias == 22702055

    ocg = cards[10000010]
    assert ocg.is_ocg and not ocg.is_tcg

    illegal = cards[10000099]
    assert illegal.is_illegal and not illegal.is_tcg and not illegal.is_ocg

    skill = cards[300101001]
    assert skill.is_skill


def test_download_pins_commit_and_verifies_blob_sha(tmp_path, monkeypatch):
    cdb_bytes = _make_cdb(tmp_path / "src.cdb", [
        (46986414, 3, 0, 0, 17, 2500, 2100, 7, 2, 32, "Dark Magician", "The ultimate wizard."),
    ])
    skills_bytes = _make_cdb(tmp_path / "src-skills.cdb", [
        (300101001, 64, 0, 0, 0x8000000, 0, 0, 0, 0, 0, "Royal Flush", "Skill."),
    ])
    files = {"cards.cdb": cdb_bytes, "cards-skills.cdb": skills_bytes}
    served = dict(files)

    def fake_get_json(url, **kw):
        if url.endswith("/branches/master"):
            return "", {"commit": {"sha": COMMIT}}
        assert url == f"{babelcdb.API}/git/trees/{COMMIT}"
        tree = [{"path": name, "type": "blob", "sha": ygojson_aggregate.blob_sha(data)} for name, data in files.items()]
        return "", {"tree": tree}

    def fake_get_bytes(url, check=None, **kw):
        body = served[url.rsplit("/", 1)[1]]
        if check is not None:
            check(body, {})
        return body

    monkeypatch.setattr(fetch, "get_json", fake_get_json)
    monkeypatch.setattr(fetch, "get_bytes", fake_get_bytes)

    assert babelcdb.head() == COMMIT
    cache = tmp_path / "babelcdb"
    assert babelcdb.download(COMMIT, cache) == ["cards-skills.cdb", "cards.cdb"]
    assert babelcdb.cached_commit(cache) == COMMIT
    assert 46986414 in babelcdb.load_cards(cache)
    assert 300101001 in babelcdb.load_skills(cache)

    # Corrupted blob fails verification and preserves existing cache.
    served["cards.cdb"] = b"corrupted"
    with pytest.raises(fetch.Retry, match="blob hash"):
        babelcdb.download(COMMIT, cache)
    assert 46986414 in babelcdb.load_cards(cache)


def test_download_rejects_short_sha(tmp_path):
    with pytest.raises(ValueError, match="not a full commit sha"):
        babelcdb.download("master", tmp_path)
