"""Cardmarket's public Yu-Gi-Oh! (`idGame=3`) S3 product catalogs, cached under `.cache/cardmarket`.

Cardmarket publishes daily unauthenticated JSON dumps of its product catalogs:
  - `products_singles_3.json`     every Yu-Gi-Oh! single (`idProduct`, `name`, `idExpansion`, `idMetacard`, ...)
  - `products_nonsingles_3.json`  every Yu-Gi-Oh! sealed/non-single product (`idProduct`, `name`, `idCategory`, ...)

Downloads go through `fetch.get_bytes` (honouring `YGJSON_OFFLINE`) and land atomically under `.cache/cardmarket`.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import fetch
import ygjson

GAME_ID = 3
BASE_URL = "https://downloads.s3.cardmarket.com/productCatalog/productList"
SINGLES_FILE = f"products_singles_{GAME_ID}.json"
NONSINGLES_FILE = f"products_nonsingles_{GAME_ID}.json"
SINGLES_URL = f"{BASE_URL}/{SINGLES_FILE}"
NONSINGLES_URL = f"{BASE_URL}/{NONSINGLES_FILE}"
CACHE = ygjson.ROOT / ".cache" / "cardmarket"


def _check_catalog(body: bytes, _headers: Mapping[str, str]) -> None:
    """Refuse truncated or malformed JSON before writing to cache."""
    try:
        doc = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise fetch.Retry(f"invalid JSON: {exc}") from exc
    if (not isinstance(doc, dict) or not isinstance(doc.get("products"), list)
            or not isinstance(doc.get("createdAt"), str)):
        raise fetch.Refuse("Cardmarket catalog JSON missing 'createdAt' or 'products' list")


def _load_or_fetch(url: str, path: Path, *, refresh: bool = False) -> dict:
    if not refresh and path.exists():
        doc = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(doc, dict) and isinstance(doc.get("products"), list):
            return doc
    body = fetch.get_bytes(url, timeout=120, check=_check_catalog)
    fetch.write_atomic(path, body)
    return json.loads(body.decode("utf-8"))


def load_singles(cache: Path = CACHE, *, refresh: bool = False) -> dict:
    """Return the parsed `products_singles_3.json` document."""
    return _load_or_fetch(SINGLES_URL, cache / SINGLES_FILE, refresh=refresh)


def load_nonsingles(cache: Path = CACHE, *, refresh: bool = False) -> dict:
    """Return the parsed `products_nonsingles_3.json` document."""
    return _load_or_fetch(NONSINGLES_URL, cache / NONSINGLES_FILE, refresh=refresh)
