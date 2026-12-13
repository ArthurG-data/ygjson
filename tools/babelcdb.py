"""ProjectIgnis/BabelCDB SQLite databases (`cards.cdb`, `cards-skills.cdb`), pinned to one GitHub commit.

`download(commit, cache)` fetches the requested `.cdb` files from `ProjectIgnis/BabelCDB` at a full 40-character
commit SHA, verifying each file's git blob hash against the commit tree before swapping it atomically into
`.cache/babelcdb` beside `commit.json` (the same mechanism as `ygojson_aggregate.py`).

`read_cdb(path)` reads `datas` joined with `texts` into typed `CdbCard` rows exposing:
  - `passcode`: 8-digit card passcode (`datas.id`)
  - `ot`: scope bitmask (`OT_OCG=0x1`, `OT_TCG=0x2`, `OT_SKILL=0x40`, `OT_RUSH=0x200`; `0` = illegal/unreleased)
  - `alias`: base card passcode for alternate arts and "always treated as" rules (`A Legendary Ocean` -> `Umi`)
  - `setcodes()`: unpacked 16-bit official archetype IDs from the 64-bit `setcode` integer
"""
from __future__ import annotations

import json
import re
import sqlite3
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import fetch
import ygjson
import ygojson_aggregate

REPO = "ProjectIgnis/BabelCDB"
BRANCH = "master"
API = f"https://api.github.com/repos/{REPO}"
RAW = f"https://raw.githubusercontent.com/{REPO}"
CACHE = ygjson.ROOT / ".cache" / "babelcdb"
FILES: tuple[str, ...] = ("cards.cdb", "cards-skills.cdb")
COMMIT_FILE = "commit.json"
SHA = re.compile(r"^[0-9a-f]{40}$")

# YGOPro / EDOPro `ot` bitmask flags.
OT_OCG = 0x1
OT_TCG = 0x2
OT_CUSTOM = 0x4
OT_PRERELEASE = 0x100
OT_SKILL = 0x40
OT_RUSH = 0x200
OT_SPEED = 0x1000

# `type` bitmask flag for Speed Duel Skill cards.
TYPE_SKILL = 0x8000000


@dataclass(frozen=True)
class CdbCard:
    """One row from BabelCDB's `datas` joined with `texts`."""

    passcode: int
    ot: int
    alias: int
    setcode: int
    card_type: int
    atk: int
    def_: int
    level: int
    race: int
    attribute: int
    name: str
    desc: str

    @property
    def is_ocg(self) -> bool:
        return bool(self.ot & OT_OCG)

    @property
    def is_tcg(self) -> bool:
        return bool(self.ot & OT_TCG)

    @property
    def is_illegal(self) -> bool:
        return self.ot == 0

    @property
    def is_skill(self) -> bool:
        return bool(self.ot & OT_SKILL) or bool(self.card_type & TYPE_SKILL)

    @property
    def is_rush(self) -> bool:
        return bool(self.ot & OT_RUSH)

    def setcodes(self) -> tuple[int, ...]:
        """Unpack up to four non-zero 16-bit archetype IDs from the 64-bit `setcode` field."""
        out: list[int] = []
        val = self.setcode
        while val > 0:
            code = val & 0xFFFF
            if code and code not in out:
                out.append(code)
            val >>= 16
        return tuple(out)


def head() -> str:
    """The commit `BRANCH` points at today."""
    _, data = fetch.get_json(f"{API}/branches/{urllib.parse.quote(BRANCH, safe='')}")
    return str(data["commit"]["sha"])


def cached_commit(cache: Path = CACHE) -> str | None:
    """The commit `cache` was downloaded at, or None when absent."""
    marker = fetch.read_json(cache / COMMIT_FILE)
    commit = marker.get("commit") if isinstance(marker, dict) else None
    return str(commit) if isinstance(commit, str) else None


def download(commit: str, cache: Path = CACHE, files: Sequence[str] = FILES) -> list[str]:
    """Download `files` at `commit` into `cache`, verifying git blob hashes and swapping atomically."""
    if not SHA.match(commit):
        raise ValueError(f"{commit!r} is not a full commit sha")
    _, tree = fetch.get_json(f"{API}/git/trees/{commit}")
    blobs = {e["path"]: e["sha"] for e in tree["tree"] if e["type"] == "blob"}
    missing = [name for name in files if name not in blobs]
    if missing:
        raise ValueError(f"BabelCDB commit {commit} is missing {', '.join(missing)}")
    wanted = sorted(files)
    with fetch.cache_dir(cache, refresh=True) as staging:
        for name in wanted:
            sha = blobs[name]

            def same_blob(body: bytes, _headers: Mapping[str, str], sha: str = sha) -> None:
                got = ygojson_aggregate.blob_sha(body)
                if got != sha:
                    raise fetch.Retry(f"the file's blob hash is {got}, the tree says {sha}")

            body = fetch.get_bytes(f"{RAW}/{commit}/{urllib.parse.quote(name)}", timeout=300, check=same_blob)
            fetch.write_atomic(staging / name, body)
        fetch.write_atomic(staging / COMMIT_FILE, json.dumps({"commit": commit}) + "\n")
    return wanted


def read_cdb(path: Path) -> dict[int, CdbCard]:
    """Read `datas` JOIN `texts` from a `.cdb` SQLite database into `{passcode: CdbCard}`."""
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT d.id, d.ot, d.alias, d.setcode, d.type, d.atk, d.def, d.level, d.race, d.attribute, "
            "t.name, t.desc FROM datas d JOIN texts t ON d.id = t.id ORDER BY d.id"
        ).fetchall()
    finally:
        con.close()
    return {
        int(r[0]): CdbCard(
            passcode=int(r[0]),
            ot=int(r[1]),
            alias=int(r[2]),
            setcode=int(r[3]),
            card_type=int(r[4]),
            atk=int(r[5]),
            def_=int(r[6]),
            level=int(r[7]),
            race=int(r[8]),
            attribute=int(r[9]),
            name=str(r[10] or ""),
            desc=str(r[11] or ""),
        )
        for r in rows
    }


def load_cards(cache: Path = CACHE) -> dict[int, CdbCard]:
    return read_cdb(cache / "cards.cdb")


def load_skills(cache: Path = CACHE) -> dict[int, CdbCard]:
    return read_cdb(cache / "cards-skills.cdb")
