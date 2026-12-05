# Handoff to AutoMana: printings in editions that were never printed (ygjson issue 51)

For the session working in the AutoMana repository. ygjson stops listing English printings in editions their print
was never sold in. It also drops 48 prints that YGOPRODeck lists at a note such as "New" in place of a rarity, beside
the card's real prints at the same number (issue 51, point 4). Together these remove 552 printings that AutoMana loaded
from v0.3.0. The release's shape does not change, and AutoMana's retire already handles the removals. One thing has
to change first: the load refuses a release that removes more than 500 printings, so without the change it would fail
every day once v0.5.0 is released.

Every AutoMana path and line below is on `origin/dev` at commit `5fc517e29`. Read it with `git show origin/dev:<path>`;
a line number may have moved.

## Which release carries it

The next `v*` tag on `main`, v0.5.0 (the version in `pyproject.toml`). The latest release is still v0.3.0. The weekly
`refresh` workflow is disabled, so merging the pull request releases nothing. A release happens only when a person
pushes a `v*` tag, after which CI's `release` job builds and attaches the files. The tag also publishes what the earlier
handoffs cover (`2026-11-28-*.md`, `2026-12-03-automana-contract-v2.md`).

## What changes in the release

The shape does not change. Every file keeps its fields. What changes is which records exist:

- **English printings.** Compared with v0.3.0, `AllPrintings.json` leaves out 552 English printings (473 Unlimited,
  60 1st Edition, 19 Limited) and adds 104 (94 1st Edition, 10 Limited). They span 41 sets. The largest counts are
  2014 Mega-Tin Mega Pack (185), Glorious Victors (80), Thank You Pack (55), Starstrike Blast (47), Magnificent
  Monsters (45) and Magnificent Maestros (39). They fall into two groups:
  - **468 printings in an edition their print was never printed in.** The print stays in the release. Each of these
    printings got its edition in one of three ways:
    - it inherited a placeholder edition list;
    - a TCGplayer SKU listed it in an edition that was never printed;
    - its product had no price, and it took its set's whole edition list.
  - **84 printings of 48 prints at rarity `unknown`.** These prints leave the release entirely. YGOPRODeck lists each
    card once more at a note rather than a rarity: "New" for the 18 new cards of Magnificent Monsters (MAMO-EN001 to
    EN018) and the 18 of Magnificent Maestros (MAMS-EN001 to EN018), each beside its Ultra, Starlight and Grand Master
    Rare; "Reprint" for WCPP-EN009 to EN018 beside their Rare; "New artwork" for 25LP-EN000; and "2" for L5DD-ENY20.
    None of the 84 has a TCGplayer product or price in v0.3.0.
- **`Ids.json` and `Uuids.json`.** Each of the 552 is retired with live successors:
  - 476 lead to one live printing. 466 of them lead to the printing of the same print in the edition it does exist
    in. The other 10 are the WCPP Limited printings, which lead to the Rare at their number.
  - 72 lead to four, the Ultra, Ultra (Extended Art), Starlight and Grand Master Rare printings of MAMO and MAMS at
    their number. 36 of these reach them through the print's 1st Edition printing, which is now retired as well.
  - 4 lead to two: `YS13-ENV06` and `YS13-ENV13` Limited (their 1st Edition and Unlimited printings), 25LP-EN000 (Ultra
    and Secret Rare) and L5DD-ENY20 (Common and its Alternate Art).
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
over the limit, it raises `ReleaseShrankError` (`ingest_repository.py:947`). That count is the 552 above. It also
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
  language, and is queued for a tier rebuild. 466 of the 552 have exactly one such printing.
- The two `YS13` Limited printings have two. If either holds a price, it is kept and counted in `absent_printings`.
  TCGplayer shows no sale of either.
- The 84 printings of the 48 `unknown` prints have none, because the release no longer lists their print. If one holds
  a price from another source, it is kept and counted in `absent_printings`. Each print goes once it has no printing
  left (the `print_retired` step).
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

- `printing_retired` plus the new `absent_printings` is about 552 more than the last run's `absent_printings`;
- `price_merge_pairs` is at most 466, and `price_merge_failed` is 0;
- `print_retired` includes the 48 `unknown` prints, less any whose printing a user row still holds;
- `tcgplayer_id_dropped` is 0.

The next nightly run should end `partial` with `No-op: release 0.5.0 already loaded`.
