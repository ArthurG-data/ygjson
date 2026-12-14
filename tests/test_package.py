import gzip
import hashlib
import json
import sqlite3

from test_ygjson import ARCHETYPES, CARDS, LEGALITY, PRINT_A, SEALED, SETS

import ids
import package
import ygjson


def docs():
    ledger = ids.run({k: {} for k in ids.KINDS}, SETS, CARDS, ARCHETYPES, SEALED, ({}, {}), {})[0]
    flat = ygjson.flatten(SETS, CARDS, ARCHETYPES, SEALED, ledger, legality=LEGALITY, as_of="2026-11-27")
    meta = {"version": "1.2.3", "date": "2026-11-27"}
    data = {"AllSets": flat["sets"], "AllCards": flat["cards"], "AllPrintings": flat["printings"],
            "AllArchetypes": flat["archetypes"], "AllProducts": flat["products"], "Legality": LEGALITY, "Ids": ledger}
    return {name: {"meta": meta, "data": body} for name, body in data.items()}


def write(dist):
    for name, doc in docs().items():
        (dist / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")


def test_the_database_holds_each_record_as_columns_and_the_rest_as_json(tmp_path):
    path = tmp_path / "x.sqlite"
    package.load(docs(), path)
    db = sqlite3.connect(path)
    q = lambda sql, *a: db.execute(sql, a).fetchall()  # noqa: E731
    assert q("SELECT value FROM meta WHERE key = 'version'") == [('"1.2.3"',)]
    assert q("SELECT name, monster_type, atk, is_tournament_legal, is_match_winner, is_physical, json_extract(data, '$.typeline') FROM cards") == [
        ("Dark Magician", "Spellcaster", 2500, 1, 0, 1, '["Spellcaster","Normal"]')]
    assert "legalities" not in q("SELECT data FROM cards")[0][0]
    assert q("SELECT card, format, status FROM card_legalities") == [("46986414", "tcg", "limited")]
    assert q("SELECT language, name FROM card_names") == [("en", "Dark Magician")]
    assert q("SELECT card, language, effect, flavor_text, pendulum_effect FROM card_texts") == [
        ("46986414", "en", None, "The ultimate wizard.", None)]
    first = q("""SELECT number, edition, tcgplayer_product_id, tcgplayer_subtype, json_extract(data, '$.identifiers')
                 FROM printings WHERE key = ?""", f"{PRINT_A}:en:first")
    assert first == [("LOB-EN005", "first", 10, "1st Edition", '{"tcgplayerProductIds":[10]}')]
    assert "tcgplayerPrice" not in q("SELECT data FROM printings WHERE key = ?", f"{PRINT_A}:en:first")[0][0]
    assert q("SELECT archetype, card FROM archetype_members") == [("dark-magician", "46986414")]
    assert q("SELECT id, category FROM products") == [("lob-booster-pack", "booster_pack")]
    assert q("SELECT card, format, status, effective FROM legality_events") == [("46986414", "tcg", "limited", "2005-03-01")]
    assert q("SELECT kind, status FROM ids WHERE key = ?", PRINT_A) == [("prints", "live")]
    assert q("SELECT count(*) FROM former_keys") == [(0,)]


def test_package_writes_uuid_and_oracle_columns(tmp_path):
    d = docs()
    package.load(d, tmp_path / "x.sqlite")
    db = sqlite3.connect(tmp_path / "x.sqlite")
    card = d["AllCards"]["data"]["46986414"]
    assert db.execute("SELECT uuid, oracle_id FROM cards").fetchall() == [(card["uuid"], card["oracleId"])]
    assert db.execute("SELECT id, card FROM oracles").fetchall() == [(card["oracleId"], "46986414")]
    assert db.execute("SELECT count(*) FROM printings WHERE uuid IS NOT NULL AND oracle_id = ?",
                      (card["oracleId"],)).fetchall() == [(len(d["AllPrintings"]["data"]),)]
    for table in ("sets", "archetypes", "products"):
        assert db.execute(f"SELECT count(*) FROM {table} WHERE uuid IS NULL").fetchall() == [(0,)]
    assert "uuid" not in db.execute("SELECT data FROM cards").fetchone()[0]


def test_package_writes_illustration_scan_and_cardmarket_columns(tmp_path):
    import copy
    cards = copy.deepcopy(CARDS)
    card = cards["046"]["cards"][0]
    card["identifiers"]["cardmarketMetacardId"] = 777
    card["images"] = [{
        "id": 46986414, "card": "https://example.com/46986414.jpg",
        "small": "https://example.com/46986414_s.jpg", "art": "https://example.com/46986414_c.jpg",
        "konamiIllustrationId": 1,
    }]
    card["prints"][0]["artworkId"] = 46986414
    card["prints"][0]["konamiIllustrationId"] = 1
    card["prints"][0]["scans"] = {"first": "https://example.com/lob-en005.png"}
    card["prints"][0]["identifiers"]["cardmarketProductId"] = 888
    sealed = copy.deepcopy(SEALED)
    sealed["legend-of-blue-eyes-white-dragon"]["products"][0]["identifiers"]["cardmarketProductId"] = 999

    ledger = ids.run({k: {} for k in ids.KINDS}, SETS, cards, ARCHETYPES, sealed, ({}, {}), {})[0]
    flat = ygjson.flatten(SETS, cards, ARCHETYPES, sealed, ledger, legality=LEGALITY, as_of="2026-11-27")
    meta = {"version": "1.2.3", "date": "2026-11-27"}
    d = {name: {"meta": meta, "data": body} for name, body in {
        "AllSets": flat["sets"], "AllCards": flat["cards"], "AllPrintings": flat["printings"],
        "AllArchetypes": flat["archetypes"], "AllProducts": flat["products"], "Legality": LEGALITY, "Ids": ledger,
    }.items()}

    import release_schema
    assert [e for e in release_schema.errors(d) if e.startswith("AllPrintings.json:")] == []

    ill_uuid = flat["cards"]["46986414"]["images"][0]["illustrationId"]
    first_printing = next(p for p in flat["printings"].values() if p["key"] == f"{PRINT_A}:en:first")
    assert ill_uuid == first_printing["illustrationId"]
    assert first_printing["konamiIllustrationId"] == 1

    package.load(d, tmp_path / "x.sqlite")
    db = sqlite3.connect(tmp_path / "x.sqlite")
    assert db.execute(
        "SELECT illustration_id, artwork_id, konami_illustration_id, scan, cardmarket_product_id "
        "FROM printings WHERE key = ?",
        (f"{PRINT_A}:en:first",),
    ).fetchall() == [(ill_uuid, 46986414, 1, "https://example.com/lob-en005.png", 888)]
    assert db.execute("SELECT cardmarket_product_id FROM products WHERE id = 'lob-booster-pack'").fetchall() == [(999,)]
    assert db.execute("SELECT kind, key FROM ids WHERE id = ?", (ill_uuid,)).fetchall() == [
        ("illustrations", "46986414:46986414")
    ]
    assert db.execute(
        "SELECT json_extract(data, '$.identifiers.cardmarketMetacardId') FROM cards WHERE id = '46986414'"
    ).fetchall() == [(777,)]


def test_a_former_key_resolves_to_its_id(tmp_path):
    d = docs()
    entry = next(iter(d["Ids"]["data"]["prints"].values()))
    entry["formerKeys"] = ["old:key"]
    package.load(d, tmp_path / "x.sqlite")
    assert sqlite3.connect(tmp_path / "x.sqlite").execute(
        "SELECT kind, id FROM former_keys WHERE key = 'old:key'").fetchall() == [("prints", entry["id"])]


def test_gzip_is_the_same_bytes_every_time_and_unpacks_to_the_source(tmp_path):
    src = tmp_path / "a.json"
    src.write_text('{"a": 1}', encoding="utf-8")
    package.gzip_file(src, tmp_path / "1.gz")
    package.gzip_file(src, tmp_path / "2.gz")
    assert (tmp_path / "1.gz").read_bytes() == (tmp_path / "2.gz").read_bytes()
    assert gzip.decompress((tmp_path / "1.gz").read_bytes()) == src.read_bytes()


def test_package_writes_the_gzips_the_database_and_checksums_of_every_asset(tmp_path):
    write(tmp_path)
    assets = package.package(tmp_path)
    names = [p.name for p in assets]
    assert "AllPrintings.json" in names and "AllPrintings.json.gz" in names and "ygjson.sqlite.gz" in names
    assert "ygjson.sqlite" not in names and names[-1] == "SHA256SUMS"
    sums = dict(reversed(line.split("  ")) for line in (tmp_path / "SHA256SUMS").read_text().splitlines())
    assert sorted(sums) == sorted(names[:-1])
    assert all(hashlib.sha256((tmp_path / n).read_bytes()).hexdigest() == h for n, h in sums.items())


def test_package_writes_schema_hygiene_columns_and_indexes(tmp_path):
    import copy
    cards = copy.deepcopy(CARDS)
    cards["046"]["cards"].extend([
        {
            "id": "295517", "passcode": 295517, "name": "A Legendary Ocean", "names": {"en": "A Legendary Ocean"},
            "kind": "spell", "frame": "spell", "spellTrapSubtype": "Field", "hasEffect": True, "isTuner": False,
            "treatedAsName": "Umi", "isTournamentLegal": True, "isMatchWinner": False, "isPhysical": True,
            "games": ["paper"], "identifiers": {"ygoprodeckId": 295517},
            "text": {"en": {"effect": '(This card\'s name is always treated as "Umi".)'}},
            "prints": [],
        },
        {
            "id": "300101001", "name": "Test Skill", "names": {"en": "Test Skill"},
            "kind": "skill", "frame": "skill", "skillCharacter": "Syrus Truesdale",
            "hasEffect": True, "isTuner": False, "isTournamentLegal": False, "isMatchWinner": False,
            "isPhysical": True, "games": ["paper"], "identifiers": {"ygoprodeckId": 300101001},
            "text": {"en": {"effect": "Flip this card over."}}, "prints": [],
        },
        {
            "id": "10000020", "passcode": 10000020, "name": "Slifer the Sky Dragon",
            "names": {"en": "Slifer the Sky Dragon"}, "kind": "monster", "frame": "effect",
            "attribute": "divine", "monsterType": "Divine-Beast", "level": 10,
            "atkUnknown": True, "defUnknown": True, "hasEffect": True, "isTuner": False,
            "typeline": ["Divine-Beast", "Effect"], "subtypes": ["Effect"],
            "isTournamentLegal": True, "isMatchWinner": False, "isPhysical": True, "games": ["paper"],
            "identifiers": {"ygoprodeckId": 10000020}, "prints": [],
        },
    ])
    ledger = ids.run({k: {} for k in ids.KINDS}, SETS, cards, ARCHETYPES, SEALED, ({}, {}), {})[0]
    flat = ygjson.flatten(SETS, cards, ARCHETYPES, SEALED, ledger, legality=LEGALITY, as_of="2026-11-27")
    meta = {"version": "1.2.3", "date": "2026-11-27"}
    d = {name: {"meta": meta, "data": body} for name, body in {
        "AllSets": flat["sets"], "AllCards": flat["cards"], "AllPrintings": flat["printings"],
        "AllArchetypes": flat["archetypes"], "AllProducts": flat["products"], "Legality": LEGALITY, "Ids": ledger,
    }.items()}
    path = tmp_path / "hygiene.sqlite"
    package.load(d, path)
    db = sqlite3.connect(path)

    assert db.execute(
        "SELECT spell_trap_subtype, treated_as_name FROM cards WHERE id = '295517'"
    ).fetchall() == [("Field", "Umi")]
    assert db.execute(
        "SELECT skill_character FROM cards WHERE id = '300101001'"
    ).fetchall() == [("Syrus Truesdale",)]
    assert db.execute(
        "SELECT atk, def, atk_unknown, def_unknown FROM cards WHERE id = '10000020'"
    ).fetchall() == [(None, None, 1, 1)]
    indexes = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert {
        "cards_kind_frame", "cards_treated_as_name", "card_legalities_format_status",
        "printings_language", "printings_market", "printings_region",
    } <= indexes

