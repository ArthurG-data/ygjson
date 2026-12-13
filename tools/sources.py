"""sources.json: the snapshot of each source the committed data was imported from.

    ygoprodeck  {"databaseVersion", "lastUpdate"}  checkDBVer.php, as import_ygoprodeck read it
    ygojson     {"commit", "increment"}            the v1/aggregate commit import_ygojson read, and its increment
    tcgcsv      {"modifiedOn"}                     the latest modifiedOn among the groups import_tcgcsv read
    yugipedia   {"pages", "fetchedThrough"}        the pages cached, and the day (UTC) the newest of them was fetched

Each importer records its own source once it has read it (`record`); import_languages (the set card lists) and
legality.py (the Forbidden & Limited pages) record yugipedia too, since they read their pages into the same cache.
`problems` checks the manifest against its schema and, for each source whose cache exists, against what the cache
holds (`from_cache`). build.py copies the manifest into meta.sources. Only YGOJSON can be downloaded again as it was
(at its commit); the others serve only today's data, so for them the manifest says which cache a release came from,
and validate.py tells whether a cache is that one.
"""
from __future__ import annotations

import datetime
import re
from collections.abc import Mapping
from pathlib import Path

import babelcdb
import fetch
import konami_db
import ygjson
import ygojson_aggregate

PATH = ygjson.ROOT / "sources.json"
CACHE = ygjson.ROOT / ".cache"
IMPORTER = {"ygoprodeck": "import_ygoprodeck.py", "ygojson": "import_ygojson.py", "tcgcsv": "import_tcgcsv.py",
            "yugipedia": "import_yugipedia.py", "konami": "import_konami.py", "babelcdb": "import_konami.py",
            "cardmarket": "import_cardmarket.py"}
CACHE_DIR = {"konami": "konami_db"}

_KONAMI_PAGE_RE = re.compile(
    rf"^(?:packs_(?:en|ja|ko|ae|cn)|search_({'|'.join(konami_db.LOCALES)})_rp{konami_db.SEARCH_RP}_p\d+|card_(?:en|ja)_\d+)\.html$"
)
_KONAMI_SEARCH_RE = re.compile(rf"^search_({'|'.join(konami_db.LOCALES)})_rp{konami_db.SEARCH_RP}_p\d+\.html$")
_KONAMI_CID_RE = re.compile(rb'class="link_value"\s+value="[^"]*cid=(\d+)')


def ygoprodeck(dbver: Mapping) -> dict:
    return {"databaseVersion": dbver["database_version"], "lastUpdate": dbver["last_update"]}


def ygojson(commit: str, meta: Mapping) -> dict:
    return {"commit": commit, "increment": meta["increment"]}


def tcgcsv(groups: list[dict]) -> dict:
    return {"modifiedOn": max(g["modifiedOn"] for g in groups)[:10]}


def yugipedia(cache: Path) -> dict | None:
    """The pages in a Yugipedia cache directory and the UTC day the newest was written, or None when it holds none."""
    times = [p.stat().st_mtime for p in cache.glob("*.json")
             if p.name.startswith(("page_", "title_", "allpages_", "gallery_"))]
    if not times:
        return None
    newest = datetime.datetime.fromtimestamp(max(times), datetime.UTC).date().isoformat()
    return {"pages": len(times), "fetchedThrough": newest}


def konami(cache: Path) -> dict | None:
    """The locales, per-locale card counts, and HTML pages read by import_konami in a Konami Card DB cache directory."""
    if not cache.exists():
        return None
    pages = [p for p in cache.glob("*.html") if _KONAMI_PAGE_RE.match(p.name)]
    if not pages:
        return None
    locales = sorted({
        parts[1]
        for p in pages
        if len(parts := p.stem.split("_")) >= 2 and parts[1] in konami_db.LOCALES
    })
    cids_by_loc: dict[str, set[bytes]] = {}
    for p in pages:
        if m := _KONAMI_SEARCH_RE.match(p.name):
            cids_by_loc.setdefault(m.group(1), set()).update(_KONAMI_CID_RE.findall(p.read_bytes()))
    cards = {loc: len(cids) for loc, cids in sorted(cids_by_loc.items())}
    newest = datetime.datetime.fromtimestamp(max(p.stat().st_mtime for p in pages), datetime.UTC).date().isoformat()
    return {"locales": locales, "cards": cards, "pages": len(pages), "fetchedThrough": newest}


def babelcdb_snapshot(cache: Path) -> dict | None:
    """The pinned commit and row counts of a BabelCDB cache directory, or None when absent or uncommitted."""
    cdb_path = cache / "cards.cdb"
    skills_path = cache / "cards-skills.cdb"
    commit = babelcdb.cached_commit(cache)
    if not commit or not cdb_path.exists() or not skills_path.exists():
        return None
    return {
        "commit": commit,
        "cards": len(babelcdb.read_cdb(cdb_path)),
        "skills": len(babelcdb.read_cdb(skills_path)),
    }


def cardmarket(cache: Path) -> dict | None:
    """The createdAt day and row counts of a Cardmarket S3 catalog cache directory, or None when absent."""
    singles = fetch.read_json(cache / "products_singles_3.json")
    nonsingles = fetch.read_json(cache / "products_nonsingles_3.json")
    if not isinstance(singles, dict) or not isinstance(nonsingles, dict):
        return None
    s_products = singles.get("products")
    n_products = nonsingles.get("products")
    dates = [d for d in (singles.get("createdAt"), nonsingles.get("createdAt")) if isinstance(d, str) and len(d) >= 10]
    if not isinstance(s_products, list) or not isinstance(n_products, list) or not dates:
        return None
    return {"createdAt": max(dates)[:10], "singles": len(s_products), "nonsingles": len(n_products)}


def load(path: Path = PATH) -> dict:
    return fetch.read_json(path) or {}


def record(name: str, snapshot: dict, path: Path = PATH) -> None:
    """Set one source's snapshot in the manifest, keeping the others."""
    ygjson.save_json(path, {**load(path), name: snapshot})


def from_cache(cache: Path = CACHE) -> dict:
    """{source: snapshot} for each source whose cache is there. A YGOJSON cache not downloaded at a commit has
    commit None."""
    out: dict = {}
    if isinstance(dbver := fetch.read_json(cache / "ygoprodeck" / "dbver.json"), list) and dbver:
        out["ygoprodeck"] = ygoprodeck(dbver[0])
    if isinstance(meta := fetch.read_json(cache / "ygojson" / "meta.json"), dict):
        out["ygojson"] = {"commit": ygojson_aggregate.cached_commit(cache / "ygojson"), "increment": meta["increment"]}
    if isinstance(groups := fetch.read_json(cache / "tcgcsv" / "2_groups.json"), dict) and groups.get("results"):
        out["tcgcsv"] = tcgcsv(groups["results"])
    if (pages := yugipedia(cache / "yugipedia")) is not None:
        out["yugipedia"] = pages
    if (kdb := konami(cache / "konami_db")) is not None:
        out["konami"] = kdb
    if (cdb := babelcdb_snapshot(cache / "babelcdb")) is not None:
        out["babelcdb"] = cdb
    if (cm := cardmarket(cache / "cardmarket")) is not None:
        out["cardmarket"] = cm
    return out


def problems(manifest: dict, cache: Path | None = CACHE) -> list[str]:
    """One message per problem: the manifest's shape, then each source whose cache (when `cache` is given) holds
    another snapshot than the manifest names."""
    errors = ygjson._schema_errors("sources.schema.json", "sources.json", manifest)
    if errors or cache is None:
        return errors
    for name, held in from_cache(cache).items():
        if name not in manifest or held != manifest[name]:
            cache_dir = CACHE_DIR.get(name, name)
            errors.append(f"sources.json: {name} is {manifest.get(name)}, but .cache/{cache_dir} holds {held}: "
                          f"rerun {IMPORTER[name]}")
    return errors
