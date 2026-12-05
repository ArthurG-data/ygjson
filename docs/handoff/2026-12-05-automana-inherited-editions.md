# Handoff to AutoMana: printings in editions that were never printed (ygjson issue 51)

For the session working in the AutoMana repository. ygjson stops listing English printings in editions their print
was never sold in, which removes 504 printings that AutoMana loaded from v0.3.0. The release's shape does not change,
and AutoMana's retire already handles the removals. One thing has to change first: the load refuses a release that
removes more than 500 printings, so without the change it would fail every day once v0.5.0 is released.

Every AutoMana path and line below is on `origin/dev` at commit `5fc517e29`. Read it with `git show origin/dev:<path>`;
a line number may have moved.

## Which release carries it

The next `v*` tag on `main`, v0.5.0 (the version in `pyproject.toml`). The latest release is still v0.3.0. The weekly
`refresh` workflow is disabled, so merging the pull request releases nothing. A release happens only when a person
pushes a `v*` tag, after which CI's `release` job builds and attaches the files. The tag also publishes what the earlier
handoffs cover (`2026-11-28-*.md`, `2026-12-03-automana-contract-v2.md`).

## What changes in the release

The shape does not change. Every file keeps its fields. What changes is which records exist:

- **English printings.** Compared with v0.3.0, `AllPrintings.json` leaves out 504 English printings (473 Unlimited,
  23 1st Edition, 8 Limited) and adds 104 (94 1st Edition, 10 Limited). They span 38 sets. The largest counts are
  2014 Mega-Tin Mega Pack (185), Glorious Victors (80), Thank You Pack (55), Starstrike Blast (47) and Maximum
  Gold: El Dorado (27). Each removed printing was in an edition its set was never printed in. It got there in one of
  three ways:
  - it inherited a placeholder edition list;
  - a TCGplayer SKU listed it in an edition that was never printed;
  - its product had no price, and it took its set's whole edition list.
- **`Ids.json` and `Uuids.json`.** Each of the 504 is retired with live successors: the printings of the same print
  in the editions it does exist in. 502 have one successor. The other two, `YS13-ENV06` and `YS13-ENV13` Limited, have
  two (1st Edition and Unlimited).
- **Other languages.** About 2,397 printings in each of `de`, `es`, `fr`, `it` and `pt` are retired with successors,
  for the same reason. AutoMana skips non-English printings (`is_english` in `ygjson_build.py`), so it never sees them.
- **Set editions.** 74 sets now list different `editions` than they do on `main`. For example, Starstrike Blast,
  Battle Pack 3 and War of the Giants: Round 2 list 1st Edition only, and Duel Terminal 3 and 5a list Limited only.
  AutoMana reads a set's editions only in `set_editions` (`ygjson_build.py:176`). There they are the fallback for a
  sealed card entry whose print has no English printing; otherwise the print's own editions are used first.
- **TCGplayer product ids.** None is dropped. All 46,509 English product ids in v0.3.0 are still named, each one on
  the printing of its print that remains. So the dropped-link count is 0.

## The change AutoMana needs

`MAX_REMOVED = 500` in `src/automana/core/repositories/yugioh_catalog/ingest_repository.py:364`.

Before any write, `ingest_printings` counts the stored printings the release leaves out (`tmp_absent`). If the count is
over the limit, it raises `ReleaseShrankError` (`ingest_repository.py:947`). That count is the 504 above. It also
includes every printing an earlier load kept because a user row or price history held it, since those are absent from
every release. That number is the `absent_printings` metric of the last full ygjson run. So the first load of v0.5.0
fails before writing, and keeps failing every day.

Raise the limit enough to cover both counts. 1,000 leaves room for data that changes before the tag. The two tests
that use it are:

- `tests/unit/core/repositories/yugioh_catalog/test_ingest_repository.py:68`
- `tests/integration/services/yugioh_catalog/test_ygjson_retire.py:279`

Both read the constant, so they need no change. The comment above `MAX_UNRESOLVED_PRINTINGS` calls it "`MAX_REMOVED`'s
limit on that load". Leave that constant alone: the id migration it guards has run (AutoMana issue 3676 is closed).

The limit is also the limit on dropped product links, since both counts are compared with it. This release drops none.

## What the load then does

Nothing new. § Retired printings in `docs/pipelines/YGJSON_PIPELINE.md` covers it:

- A priced removed printing hands its price history to the one printing the release lists for the same print and
  language, and is queued for a tier rebuild. 502 of the 504 have exactly one such printing.
- The two `YS13` Limited printings have two. If either holds a price, it is kept and counted in `absent_printings`.
  TCGplayer shows no sale of either.
- A removed printing that a user row holds is kept, as today.
- Every other one is retired, with its product, external ids and price rows.

The added printings load like any new printing. Most of them replace a removed printing of the same print in its
real edition: 80 Glorious Victors and 13 Immortal Phoenix printings move from Unlimited to 1st Edition. The rest are
Limited printings of nine The Lost Art Promotion sets and Duel Disk: Yusei Version, plus one Maze of Machines
1st Edition printing.

## Order

1. Merge and deploy the `MAX_REMOVED` change to prod.
2. Only then does the owner push the ygjson `v0.5.0` tag. The tag is the gate, because nothing else releases ygjson
   while `refresh` is disabled.

If v0.5.0 is tagged first, nothing is written: the step fails before any write, and the catalogue stays on v0.3.0
until the limit is raised.

## Verify after deploy

On the first run that loads v0.5.0 (`ygjson.release_version` = `0.5.0`):

- `printing_retired` plus the new `absent_printings` is about 504 more than the last run's `absent_printings`;
- `price_merge_pairs` is at most 502, and `price_merge_failed` is 0;
- `tcgplayer_id_dropped` is 0.

The next nightly run should end `partial` with `No-op: release 0.5.0 already loaded`.
