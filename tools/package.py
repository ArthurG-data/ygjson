"""Package the release files: a .json.gz beside each dist/*.json, the SQLite database, and SHA256SUMS.

    uv run python tools/package.py

Run after build.py (and changelog.py). Everything is made from the JSON files in dist/, so each format holds what
the JSON holds:

  <name>.json.gz   each dist/<name>.json gzipped, with no name or time in the header, so a rebuild of the same JSON
                   gives the same bytes.
  ygjson.sqlite    one table per kind of record (see SCHEMA): the fields most queries filter on are columns (COLUMNS),
                   and `data` holds the record's other fields as JSON, for SQLite's json_extract. A card's names are
                   the card_names and card_texts tables, an oracle's cards the oracles table, an archetype's
                   members archetype_members, and a printing's tcgplayerPrice
                   the tcgplayer_product_id and tcgplayer_subtype columns. Shipped gzipped as ygjson.sqlite.gz.
  SHA256SUMS       the SHA-256 of every file the release attaches, in the format `sha256sum -c SHA256SUMS` checks.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import sqlite3
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path

import ygjson

DIST = ygjson.ROOT / "dist"
DATABASE = "ygjson.sqlite"
SUMS = "SHA256SUMS"

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);  -- the build's meta, each value as JSON
CREATE TABLE sets (id TEXT PRIMARY KEY, uuid TEXT, code TEXT, name TEXT NOT NULL, market TEXT, type TEXT, series TEXT,
                   parent TEXT, counterpart TEXT, era TEXT, release_date TEXT, data TEXT NOT NULL);
CREATE TABLE cards (id TEXT PRIMARY KEY, uuid TEXT, oracle_id TEXT,
                    passcode INTEGER, name TEXT NOT NULL, kind TEXT, frame TEXT, attribute TEXT,
                    monster_type TEXT, spell_trap_subtype TEXT, skill_character TEXT,
                    level INTEGER, rank INTEGER, link_rating INTEGER,
                    atk INTEGER, atk_unknown INTEGER, def INTEGER, def_unknown INTEGER,
                    treated_as_name TEXT,
                    is_tournament_legal INTEGER, is_match_winner INTEGER, is_physical INTEGER,
                    data TEXT NOT NULL);
-- An oracle groups a card and its reprints: one row per card it holds.
CREATE TABLE oracles (id TEXT NOT NULL, card TEXT NOT NULL REFERENCES cards(id), PRIMARY KEY (id, card)) WITHOUT ROWID;
CREATE TABLE card_names (card TEXT NOT NULL REFERENCES cards(id), language TEXT NOT NULL, name TEXT NOT NULL,
                         PRIMARY KEY (card, language)) WITHOUT ROWID;
CREATE TABLE card_texts (card TEXT NOT NULL REFERENCES cards(id), language TEXT NOT NULL, effect TEXT,
                         flavor_text TEXT, pendulum_effect TEXT, PRIMARY KEY (card, language)) WITHOUT ROWID;
CREATE TABLE card_legalities (card TEXT NOT NULL REFERENCES cards(id), format TEXT NOT NULL REFERENCES formats(id),
                              status TEXT NOT NULL, PRIMARY KEY (card, format)) WITHOUT ROWID;
CREATE TABLE printings (id TEXT PRIMARY KEY, uuid TEXT, oracle_id TEXT,
                        key TEXT NOT NULL, print TEXT NOT NULL, print_key TEXT,
                        card TEXT NOT NULL REFERENCES cards(id), "set" TEXT NOT NULL REFERENCES sets(id),
                        market TEXT, number TEXT, region TEXT, rarity TEXT NOT NULL, rarity_tier INTEGER, variant TEXT,
                        language TEXT NOT NULL, edition TEXT NOT NULL, finish TEXT,
                        illustration_id TEXT, artwork_id INTEGER, konami_illustration_id INTEGER, scan TEXT,
                        tcgplayer_product_id INTEGER, tcgplayer_subtype TEXT,
                        cardmarket_product_id INTEGER, data TEXT NOT NULL);
CREATE TABLE archetypes (slug TEXT PRIMARY KEY, uuid TEXT, name TEXT NOT NULL, is_archetype INTEGER, source TEXT,
                         data TEXT NOT NULL);
CREATE TABLE archetype_members (archetype TEXT NOT NULL REFERENCES archetypes(slug),
                                card TEXT NOT NULL REFERENCES cards(id), PRIMARY KEY (archetype, card)) WITHOUT ROWID;
CREATE TABLE products (id TEXT PRIMARY KEY, uuid TEXT, "set" TEXT REFERENCES sets(id), category TEXT,
                       name TEXT NOT NULL,
                       contents_status TEXT, release_date TEXT, cardmarket_product_id INTEGER, data TEXT NOT NULL);
CREATE TABLE formats (id TEXT PRIMARY KEY, name TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE legality_events (card TEXT NOT NULL REFERENCES cards(id), format TEXT NOT NULL REFERENCES formats(id),
                              status TEXT NOT NULL, effective TEXT, in_force_by TEXT, source TEXT,
                              data TEXT NOT NULL);
CREATE TABLE ids (kind TEXT NOT NULL, id TEXT NOT NULL, key TEXT, status TEXT NOT NULL, data TEXT NOT NULL,
                  PRIMARY KEY (kind, id)) WITHOUT ROWID;
-- The keys a print, printing, or illustration id had before its current one (formerKeys, formerIds).
CREATE TABLE former_keys (kind TEXT NOT NULL, key TEXT NOT NULL, id TEXT NOT NULL);
CREATE INDEX sets_market ON sets(market);
CREATE INDEX cards_kind_frame ON cards(kind, frame);
CREATE INDEX cards_treated_as_name ON cards(treated_as_name);
CREATE INDEX printings_card ON printings(card);
CREATE INDEX printings_set ON printings("set");
CREATE INDEX printings_market ON printings(market);
CREATE INDEX printings_language ON printings(language);
CREATE INDEX printings_region ON printings(region);
CREATE INDEX printings_print ON printings(print);
CREATE INDEX printings_number ON printings(number);
CREATE INDEX printings_illustration ON printings(illustration_id);
CREATE INDEX printings_tcgplayer ON printings(tcgplayer_product_id);
CREATE INDEX printings_cardmarket ON printings(cardmarket_product_id);
CREATE INDEX card_names_name ON card_names(name);
CREATE INDEX card_legalities_format_status ON card_legalities(format, status);
CREATE INDEX archetype_members_card ON archetype_members(card);
CREATE INDEX products_set ON products("set");
CREATE INDEX products_cardmarket ON products(cardmarket_product_id);
CREATE INDEX legality_events_card ON legality_events(card);
CREATE INDEX ids_key ON ids(key);
CREATE INDEX former_keys_key ON former_keys(key);
"""


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


# {table: [(column, the record's field)]}: the columns filled from a record's fields of the same meaning, in the
# table's column order. `data` holds every other field of the record.
COLUMNS: dict[str, list[tuple[str, str]]] = {
    "sets": [("id", "id"), ("uuid", "uuid"), ("code", "code"), ("name", "name"), ("market", "market"),
             ("type", "type"), ("series", "series"), ("parent", "parent"), ("counterpart", "counterpart"),
             ("era", "era")],
    "cards": [("id", "id"), ("uuid", "uuid"), ("oracle_id", "oracleId"),
              ("passcode", "passcode"), ("name", "name"), ("kind", "kind"), ("frame", "frame"),
              ("attribute", "attribute"), ("monster_type", "monsterType"),
              ("spell_trap_subtype", "spellTrapSubtype"), ("skill_character", "skillCharacter"),
              ("level", "level"), ("rank", "rank"), ("link_rating", "linkRating"),
              ("atk", "atk"), ("atk_unknown", "atkUnknown"), ("def", "def"), ("def_unknown", "defUnknown"),
              ("treated_as_name", "treatedAsName"),
              ("is_tournament_legal", "isTournamentLegal"), ("is_match_winner", "isMatchWinner"),
              ("is_physical", "isPhysical")],
    "printings": [("id", "id"), ("uuid", "uuid"), ("oracle_id", "oracleId"),
                  ("key", "key"), ("print", "print"), ("print_key", "printKey"), ("card", "card"),
                  ("set", "set"), ("market", "market"), ("number", "number"), ("region", "region"),
                  ("rarity", "rarity"), ("rarity_tier", "rarityTier"), ("variant", "variant"),
                  ("language", "language"), ("edition", "edition"), ("finish", "finish"),
                  ("illustration_id", "illustrationId"), ("artwork_id", "artworkId"),
                  ("konami_illustration_id", "konamiIllustrationId"), ("scan", "scan")],
    "archetypes": [("slug", "slug"), ("uuid", "uuid"), ("name", "name"), ("is_archetype", "isArchetype"),
                   ("source", "source")],
    "products": [("id", "id"), ("uuid", "uuid"), ("set", "set"), ("category", "category"), ("name", "name"),
                 ("contents_status", "contentsStatus"), ("release_date", "releaseDate")],
    "formats": [("id", "id"), ("name", "name")],
    "legality_events": [("card", "card"), ("format", "format"), ("status", "status"), ("effective", "effective"),
                        ("in_force_by", "inForceBy"), ("source", "source")],
}


def _row(table: str, record: dict, extra: Mapping[str, object] = {}, drop: Collection[str] = ()) -> tuple:
    """The row of `record` in `table`: its COLUMNS, then `extra` columns, then the rest of the record as JSON."""
    fields = [f for _, f in COLUMNS[table]]
    rest = {k: v for k, v in record.items() if k not in fields and k not in drop}
    return (*(record.get(f) for f in fields), *extra.values(), _json(rest))


def _rows(db: sqlite3.Connection, table: str, rows: Iterable[tuple]) -> None:
    rows = list(rows)
    if rows:
        db.executemany(f'INSERT INTO {table} VALUES ({", ".join("?" * len(rows[0]))})', rows)


def load(docs: dict[str, dict], path: Path) -> None:
    """Write the SQLite database of the release documents `docs` ({file name: {"meta", "data"}}) to `path`."""
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    try:
        db.executescript(SCHEMA)
        _rows(db, "meta", ((k, _json(v)) for k, v in sorted(docs["AllSets"]["meta"].items())))
        _rows(db, "sets", (_row("sets", s, {"release_date": (s.get("releases") or [{}])[0].get("releaseDate")})
                           for s in docs["AllSets"]["data"].values()))
        cards = docs["AllCards"]["data"].values()
        _rows(db, "cards", (_row("cards", c, drop=["names", "text", "legalities"]) for c in cards))
        _rows(db, "oracles", sorted({(c["oracleId"], c["id"]) for c in cards if "oracleId" in c}))
        _rows(db, "card_names", ((c["id"], lang, name) for c in cards for lang, name in sorted(c["names"].items())))
        def printing_extra(p: dict) -> dict:
            found = p.get("tcgplayerPrice", {})
            return {
                "tcgplayer_product_id": found.get("productId"),
                "tcgplayer_subtype": found.get("subTypeName"),
                "cardmarket_product_id": (p.get("identifiers") or {}).get("cardmarketProductId"),
            }

        _rows(db, "card_texts", ((c["id"], lang, t.get("effect"), t.get("flavorText"), t.get("pendulumEffect"))
                                 for c in cards for lang, t in sorted(c.get("text", {}).items())))
        _rows(db, "printings", (_row("printings", p, printing_extra(p), drop=["tcgplayerPrice"])
                                for p in docs["AllPrintings"]["data"].values()))
        archetypes = docs["AllArchetypes"]["data"].values()
        _rows(db, "archetypes", (_row("archetypes", a, drop=["members"]) for a in archetypes))
        _rows(db, "archetype_members", ((a["slug"], c) for a in archetypes for c in a.get("members", [])))
        _rows(db, "products", (_row("products", p, {
            "cardmarket_product_id": (p.get("identifiers") or {}).get("cardmarketProductId"),
        }) for p in docs["AllProducts"]["data"].values()))
        legality = docs["Legality"]["data"]
        _rows(db, "formats", (_row("formats", f) for f in legality["formats"]))
        _rows(db, "card_legalities", ((c["id"], fmt, status) for c in cards
                                      for fmt, status in sorted(c.get("legalities", {}).items())))
        _rows(db, "legality_events", (_row("legality_events", e) for e in legality["events"]))
        ledger = docs["Ids"]["data"]
        _rows(db, "ids", ((kind, i, e.get("key"), e["status"],
                           _json({k: v for k, v in e.items() if k not in ("id", "key", "status")}))
                          for kind, entries in sorted(ledger.items()) for i, e in sorted(entries.items())))
        former = {"prints": "formerKeys", "printings": "formerIds", "illustrations": "formerKeys"}
        _rows(db, "former_keys", ((kind, key, i) for kind, field in former.items()
                                  for i, e in sorted(ledger.get(kind, {}).items()) for key in e.get(field, [])))
        db.commit()
        db.execute("VACUUM")
    finally:
        db.close()


def gzip_file(src: Path, dest: Path) -> None:
    """`src` gzipped to `dest`, with no file name or time in the header: the same input gives the same bytes."""
    with src.open("rb") as raw, dest.open("wb") as out, \
            gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0, compresslevel=9) as packed:
        shutil.copyfileobj(raw, packed)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def package(dist: Path = DIST) -> list[Path]:
    """Write the .json.gz files, the gzipped database and SHA256SUMS into `dist`; returns the files to attach."""
    sources = sorted(dist.glob("*.json"))
    docs = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sources}
    assets = list(sources)
    for src in sources:
        gzip_file(src, dist / f"{src.name}.gz")
        assets.append(dist / f"{src.name}.gz")
    database = dist / DATABASE
    load(docs, database)
    gzip_file(database, dist / f"{DATABASE}.gz")
    assets.append(dist / f"{DATABASE}.gz")
    lines = [f"{sha256(p)}  {p.name}\n" for p in sorted(assets, key=lambda p: p.name)]
    (dist / SUMS).write_text("".join(lines), encoding="utf-8")
    return sorted(assets, key=lambda p: p.name) + [dist / SUMS]


def main() -> None:
    for path in package():
        print(f"  {path.name} {path.stat().st_size:,} bytes")
    print(f"  ({DATABASE} unpacked: {(DIST / DATABASE).stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
