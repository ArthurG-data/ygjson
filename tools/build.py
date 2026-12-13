"""Write the release files to dist/: AllSets.json, AllCards.json, AllPrintings.json, AllArchetypes.json,
AllProducts.json, Legality.json, Ids.json and Uuids.json, the release schemas of the four record files
(AllSets.schema.json, AllCards.schema.json, AllPrintings.schema.json, AllProducts.schema.json), and copies of the two
schemas they extend (dataset_release.schema.json, dataset_uuids.schema.json). Refuses to build invalid data, data the
id ledger under ids/ does not match, a record file its release schema refuses (release_schema.py), or a Uuids.json
that does not describe the records (uuids_file.py).

    uv run python tools/build.py --version 0.2.0 [--date 2026-11-28]

Every file but Uuids.json is {"meta": {"version", "date", "contractVersion", "sources", "idsVersion",
"reviewCounts"}, "data": ...}. Ids.json holds the id ledger as loaded; the other files name prints by their permanent
ids. Uuids.json is the UUID registry in the shape the four datasets share, with {"version", "date", "uuidsVersion"}
as its meta. `sources` says which snapshot of each source the data was imported from, copied from the committed
sources.json (see sources.py), so the build needs nothing from .cache and runs in CI from the committed data alone.
`reviewCounts` is {"<review file>.<list>": items} for what the review files still hold to settle
(decisions.review_counts), the number to bring down. `contractVersion` is the version of the dataset contract the
release meets.

meta.date is the date of the data, not of the build: by default the UTC day of the last commit that changed sets/,
data/, ids/ or legality/, so building one commit twice, on any day, writes the same bytes. That needs the whole git
history. --date sets it instead.
"""
from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
from pathlib import Path

import decisions
import ids
import release_schema
import sources
import uuids_file
import ygjson

DIST = ygjson.ROOT / "dist"
IDS_VERSION = 2
DATA_PATHS = ("sets", "data", "ids", "legality")


class Invalid(Exception):
    """The date of the data cannot be found; the message says why."""


def build(version: str, date: str) -> dict[str, dict]:
    """{file name without .json: document} for the release files: the seven data files, Uuids.json and the four
    release schemas. Exits with the problems when the data is invalid, the ledger does not match it, or a release
    file fails its check, so that a build writes every file or none."""
    sets, eras, files = ygjson.load_sets(), ygjson.load_eras(), ygjson.load_cards()
    archetypes, sealed, legality = ygjson.load_archetypes(), ygjson.load_sealed(), ygjson.load_legality()
    errors = ygjson.validate(sets, eras, files, archetypes, sealed, legality)
    ledger = ids.load_ledger()
    if not errors:
        errors = ids.check(ledger, sets, files, archetypes, sealed, ids.load_hand()) or uuids_file.unresolved(ledger)
    manifest = sources.load()
    errors += sources.problems(manifest, cache=None)
    if errors:
        sys.exit("refusing to build:\n" + "\n".join(errors))
    flat = ygjson.flatten(sets, files, archetypes, sealed, ledger, legality=legality, as_of=date)
    meta = {"version": version, "date": date, "contractVersion": release_schema.CONTRACT_VERSION,
            "sources": manifest, "idsVersion": IDS_VERSION,
            "reviewCounts": decisions.review_counts(decisions.load_reviews())}
    data = {"AllSets": flat["sets"], "AllCards": flat["cards"], "AllPrintings": flat["printings"],
            "AllArchetypes": flat["archetypes"], "AllProducts": flat["products"], "Legality": legality,
            "Ids": {**ledger, "printings": {i: {**e, "uuid": ygjson.printing_uuid(i)}
                                            for i, e in ledger["printings"].items()}}}
    docs = {name: {"meta": meta, "data": body} for name, body in data.items()}
    registry = uuids_file.document(ledger, flat, {"version": version, "date": date})
    errors = release_schema.errors(docs) + uuids_file.errors(registry, flat)
    if errors:
        sys.exit("refusing to build:\n" + "\n".join(errors))
    return docs | {"Uuids": registry} | release_schema.schemas()


def files(docs: dict[str, dict]) -> dict[str, bytes]:
    """{file name: bytes} for the documents of build() and the copies of the shared schemas, byte for byte as
    schema/release/ holds them. A schema is indented for people to read; the data files are not."""
    out = {f"{name}.json": (json.dumps(doc, ensure_ascii=False, indent=2) + "\n" if name.endswith(".schema")
                            else json.dumps(doc, ensure_ascii=False, sort_keys=True)).encode("utf-8")
           for name, doc in docs.items()}
    return out | {name: (release_schema.SHARED / name).read_bytes() for name in release_schema.SHARED_FILES}


def data_date(root: Path = ygjson.ROOT) -> str:
    """meta.date: the UTC day of the last commit that changed sets/, data/, ids/ or legality/. Refuses a shallow
    clone, where the oldest commit fetched looks as if it added every file."""
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
    if git("rev-parse", "--is-shallow-repository") == "true":
        raise Invalid("meta.date needs the whole git history, and this clone is shallow (git fetch --unshallow), "
                      "or pass --date")
    stamp = git("log", "-1", "--format=%ct", "--", *DATA_PATHS)
    if not stamp:
        raise Invalid("meta.date: no commit changed " + ", ".join(f"{p}/" for p in DATA_PATHS))
    return datetime.datetime.fromtimestamp(int(stamp), datetime.UTC).date().isoformat()


def date_arg(given: datetime.date | None) -> str:
    """--date when given, else data_date(); exits when neither gives a date."""
    try:
        return given.isoformat() if given else data_date()
    except (Invalid, subprocess.CalledProcessError, OSError) as e:
        sys.exit(f"refusing to build:\n{e}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="0.0.0-dev")
    ap.add_argument("--date", type=datetime.date.fromisoformat,
                    help="meta.date; default: the UTC day sets/, data/, ids/ or legality/ last changed")
    args = ap.parse_args()
    docs = build(args.version, date_arg(args.date))
    DIST.mkdir(exist_ok=True)
    written = files(docs)
    for name, body in written.items():
        (DIST / name).write_bytes(body)
    count = {name: len(doc["data"]) for name, doc in docs.items() if "data" in doc}
    kinds = docs["Uuids"]["data"]
    print(f"dist/ written, dated {docs['AllSets']['meta']['date']}: {count['AllSets']} sets, "
          f"{count['AllCards']} cards, {count['AllPrintings']} printings, {count['AllArchetypes']} archetypes, "
          f"{count['AllProducts']} sealed products, {len(docs['Legality']['data']['events'])} legality events")
    print("Uuids.json: " + ", ".join(f"{len(entries)} {kind}" for kind, entries in kinds.items()))
    counts = docs["AllSets"]["meta"]["reviewCounts"]
    print(f"review: {sum(counts.values()):,} items to settle (" + ", ".join(f"{k} {n}" for k, n in counts.items() if n)
          + ")")
    for name in written:
        print(f"  {name} {(DIST / name).stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
