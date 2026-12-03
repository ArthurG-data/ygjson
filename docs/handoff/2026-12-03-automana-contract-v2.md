# Handoff to AutoMana: ygjson's Uuids.json and release files (contract version 2)

For the session working in the AutoMana repository. It covers ygjson issues 45 (`Uuids.json`, contract version 1)
and 46 (release files, wrapper and record ids, contract version 2). AutoMana has nothing to change for it: every
change is a new file or a new `meta` field, and the files AutoMana reads keep their data byte for byte.

Every AutoMana path and line below is on `origin/dev` at commit `73c9ca279`. Read it with `git show origin/dev:<path>`;
a line number may have moved.

## Which release carries it

The next `v*` tag on `main`, v0.5.0 (the version in `pyproject.toml`). The latest release is still v0.3.0, so that
tag also publishes 0.4.0's UUIDs and oracles and 0.5.0's languages, which the earlier handoffs cover
(`2026-11-28-automana-read-0.3.0.md`, `2026-11-28-automana-skip-non-english-printings.md`,
`2026-11-28-automana-ygjson-languages.md`).

Merging the pull request releases nothing. The weekly `refresh` workflow, which would merge and tag by itself, is
disabled, so a release needs a person to push a `v*` tag (CI's `release` job then builds and attaches the files), or
to run the `release` workflow by hand for a tag already pushed. The owner will tag v0.5.0 once AutoMana's Yu-Gi-Oh!
id migration has run on prod (AutoMana issues 3676 and 3752): the release then changes one thing at a time.

## What changes in the release

New files:

- `Uuids.json`, the registry in the shape the four datasets share: `{"meta": {"version", "date", "uuidsVersion": 1},
  "data": {kind: {uuid: entry}}}`. The contract's kinds are `printings`, `oracles`, `sets` and `products` (the
  ledger's `sealed`), and ygjson adds `cards`, `prints` and `archetypes`. A live entry has `id`, the record's key (a
  printing's `<print uuid>:<language>:<edition>`, a print's readable key, an oracle's first card), and a printing also
  its `oracleId`. A retired entry is `{"status": "retired", "successors": [...], "id": ...}`, its ledger successors
  turned into UUIDs. A print's `formerKeys` are its `aliases`. No UUID is in two kinds, and an id or alias names one
  entry of its kind: a retired entry leaves out an id a live entry, or a retired entry with a smaller UUID, has. On the data of `main` today:

  | Kind | Live | Retired | Retired with successors |
  |---|---|---|---|
  | printings | 317,311 | 26,428 | 26,428 |
  | oracles | 14,708 | 0 | 0 |
  | sets | 1,066 | 1 | 1 |
  | products | 1,160 | 0 | 0 |
  | cards | 14,708 | 97 | 96 |
  | prints | 48,800 | 11 | 11 |
  | archetypes | 913 | 1 | 1 |

- `AllSets.schema.json`, `AllCards.schema.json`, `AllPrintings.schema.json` and `AllProducts.schema.json`, each
  extending a record of the shared schema and closed with `unevaluatedProperties: false`, and
  `dataset_release.schema.json` and `dataset_uuids.schema.json`, AutoMana's `docs/architecture/` files byte for byte.
  Each has a `.gz` copy and a line in `SHA256SUMS`, as every JSON file already has.

New in `meta`, in every file but `Uuids.json` and `Changes.json`:

- `meta.contractVersion` is `2`.
- `meta.date` is the UTC day of the last commit that changed `sets/`, `data/`, `ids/` or `legality/`, no longer the
  day of the build. For the data on `main` today it is 2026-11-28. `Changes.json` takes the same date.

Unchanged: every record. `AllSets.json`, `AllCards.json`, `AllPrintings.json`, `AllArchetypes.json`,
`AllProducts.json`, `Legality.json` and `Ids.json` built from `main` and from this branch have the same `data`, and
the same bytes once `meta` is set aside. Every record of the four record files already had `id` equal to its key, a
set, printing and product a `uuid`, and a card and printing an `oracleId`; `tools/validate.py` now checks the `id`.

## What AutoMana reads

- `src/automana/core/services/yugioh_catalog/ygjson_release.py:21` lists the six stems the loader downloads.
  `Uuids.json`, the schemas and `SHA256SUMS` are files it never asks for.
- `src/automana/core/services/app_integration/shared/release_files.py:87` checks only that `meta.version` is a
  non-empty string, so `contractVersion` and the new date pass.
- `_checked_ids` (`src/automana/core/services/yugioh_catalog/ygjson_service.py:219`) checks the `Ids` file's
  `meta.version` and its `printings` and `prints` kinds. Both are as they were.
- `src/automana/core/services/yugioh_catalog/ygjson_build.py:171` writes `ygjson_set_uuid` from each set's `uuid`, and
  the printing, oracle and product UUIDs come from the records, as they would from a v0.5.0 built on `main` before
  this change.

## Order

None for this change. Reading `Uuids.json` (lookups by printing, oracle, set and product UUID, and retired UUIDs with
their successors) is AutoMana issue 3692, which waits for this release only to have a file to read.
