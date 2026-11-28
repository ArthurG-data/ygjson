# Handoff to AutoMana: read ygjson 0.3.0 and later (urgent)

For the session working in the AutoMana repository. Read it all before you start. It is the most urgent of three
handoffs from ygjson, and it is independent of the other two:

1. this one, `2026-11-28-automana-read-0.3.0.md`;
2. `2026-11-28-automana-skip-non-english-printings.md` (AutoMana issue 3670, still open);
3. `2026-11-28-automana-ygjson-languages.md`, which builds on both.

Every AutoMana path and line below is on `origin/main` at commit `55e9f1ffe`. Read it with
`git show origin/main:<path>`; a line number may have moved.

## Why this is urgent

AutoMana reads `releases/latest`. ygjson **0.3.0 is already `releases/latest`** (tagged 2026-11-28), and AutoMana's
newest data is 0.2.0 (`docs/pipelines/YGJSON_PIPELINE.md:10`, "Release 0.2.0 holds ... 63,155 printings";
`ingest_repository.py:298` cites a 0.2.0 load; the test fixtures under `tests/fixtures/ygjson/dist/` are
`0.1.0-test`). 0.3.0 changed the printing ids, so the next daily run will fail, whatever the languages work does:

- In 0.2.0 a printing was keyed by its readable id (`legend-of-blue-eyes-white-dragon:89631139:LOB-001:ultra_rare:en:first`).
  From 0.3.0 it is keyed by `<print uuid>:<language>:<edition>` (`0000cab0-1cf8-57e2-b855-9cdaa0c286ec:en:first`), and
  the readable id moved to its `key`. A print's `id` is its UUID, and `print` on a printing is that UUID.
- AutoMana's stored `printing_id` is `uuid5(NS, "printing:<readable key>")`. The importer hashes whatever it finds as a
  key (`ygjson_build.py:310`), so on a 0.3.0 file every printing gets a new id, and every stored one (about 63,000)
  is "absent" (`_STAGE_ABSENT`, `ingest_repository.py:268-270`).
- `upsert_printings` then raises `ReleaseShrankError` (`MAX_REMOVED = 500`, line 343; the check is
  `_require_plausible_retirement`, called at line 585), before anything is written. The daily run fails until the
  release is not `latest` or the code is fixed. It also fails, for a second reason, in `ingest_contents` (below).
- ygjson 0.5.0 (pull request 42 in the ygjson repository) adds French, German, Italian, Spanish and Portuguese
  printings and ships the same id layout. It is held until this handoff and 3670 are deployed.

**The order, in both this and the languages handoff:** this handoff and 3670 must both be deployed before ygjson's
pull request 42 merges. The languages handoff comes after.

## Step 0: the probe

Before anything else, find out what the database holds:

```sql
SELECT value FROM card_catalog.card_external_identifier WHERE card_identifier_ref_id = 97 LIMIT 5;
```

(ref 97 is `YGJSON_PRINTING_ID_REF`, `ygjson_build.py:35`). A value that starts with a set slug
(`legend-of-blue-eyes-white-dragon:...`) is a 0.2.0 id: do all of this handoff. A value that starts with a UUID
(`0000cab0-...:en:first`) means a 0.3.0 or later load already ran: the migration below is not needed, and only the
sealed contents fix, the fixtures and the print-id decision apply. Pin the release while you work: set the loader's
release tag (the `YGJSON_RELEASE_BASE_URL` setting, `ygjson_api_repository.py:21`) to a tag that is not `latest`, or
pause the pipeline, until the migration is deployed.

## What `Ids.json` is, for this handoff

`releases/latest/download/Ids.json`, `{"meta", "data"}`. `data` has one object per kind, keyed by id:

| kind | entries (0.5.0) | fields |
|---|---|---|
| `printings` | 343,739 | `id`, `key`, `formerIds`, `status`, `successors`, `uuid` |
| `prints` | 48,811 | `id`, `key`, `formerKeys`, `products`, `status`, `successors` (a print's `id` is its UUID) |
| `cards` | 14,805 | `id`, `konamiId`, `name`, `status`, `successors`, `uuid` |
| `sets` | 1,067 | `id`, `code`, `names`, `releaseDate`, `identity`, `status`, `successors`, `uuid` |
| `archetypes` | 914 | `id`, `names`, `identity`, `status`, `successors`, `uuid` |
| `sealed` | 1,160 | `id`, `tcgplayerProductId`, `status`, `successors`, `uuid` |
| `oracles` | 14,708 | `id`, `cards`, `status`, `successors` |

Only prints and printings have a readable `key` and `formerKeys`/`formerIds`. The other kinds are keyed by the id
AutoMana already uses (a set's slug, a card's id) and carry their `uuid`. `status` is `live` or `retired`; a retired
entry's `successors` lists what replaced it, and is empty when nothing did.

**Size.** 0.5.0's file is about 110 MB uncompressed (17 MB as `Ids.json.gz`), because it lists every printing in six
languages. 0.3.0's, with English printings only, is much smaller. Do not download it on every daily run. Download it
only when the migration is pending (see "When to run it") and keep it in the `ygjson` storage as the other files are.
`ygjson_release.py:12-31` lists the six stems the loader downloads; the migration step fetches `Ids` on its own, not as
a seventh stem of every run.

## Part 1: migrate the stored 0.2.0 ids

### What to change

The id formulas in `ygjson_build.py` (lines 74-98) are already right for 0.3.0 and later: `printing_id(key)` of a 0.3.0
key equals the printing's `uuid` in `Ids.json` and `AllPrintings.json` (checked on 0.5.0's files for all 63,307
English printings; the same holds for sets, cards and archetypes, which hash their unchanged slug or card id). What is
wrong is the data: the stored ids are the 0.2.0 ones. Write a one-off migration step that rewrites them, run before the
first load of a 0.3.0 or later release.

1. **Resolve each stored printing.** Read every `(printing_id, ref 97 value v)` of `yugioh_catalog.printing`. Look `v` up in
   `Ids.json` `data.printings`: the entry whose `id` is `v`, else whose `key` is `v`, else those whose `formerIds` hold
   `v`. Of several, take the `live` one. A `retired` entry: follow `successors`, through retired ones too, to the live
   entries. Exactly one live entry is what the printing became; its `uuid` is the new `printing_id`, and its `id`
   (`<print uuid>:<language>:<edition>`) gives the new print id (the segment before the first colon, which is a UUID
   because it comes from the resolved id, never from `v`). Several, or none, means the data cannot tell: keep the stored
   printing, count it and log it. That is what the existing code does for a printing a user row holds.
2. **Resolve each stored print.** Each stored print takes the new print id of its printings (step 1). A print with no
   resolvable printing: look its readable key up in `data.prints` by `key`, else `formerKeys`, with the same live and
   successor rules, and take that entry's `id` (it is the UUID).
3. **Store ygjson's UUID for prints from now on.** Today `print_id` is `uuid5(NS, "print:<print id>")`
   (`ygjson_build.py:86-89`, 304). Change it to the print's own id (`printing["print"]`, a UUID), so the migration
   rewrites the print ids once to their final value, not to a hash that the languages work would rewrite again. A
   print's UUID is ygjson's permanent id for it. Printings keep `uuid5(NS, "printing:<id>")`, which is already the
   printing's `uuid`. Check on every load that `printing["uuid"]` equals it, and fail with both values when it does not.
4. **Rewrite in place, not by copy.** Two obstacles rule out "insert the new row, move the children, delete the old
   one":
   - `yugioh_catalog.print` has `print_natural_key UNIQUE NULLS NOT DISTINCT (set_id, card_id, set_number, rarity_id,
     variant)` (`V20261106163353__yugioh_print_variant_card_aliases.sql:11-12`), so a second row with the same
     number and rarity is refused;
   - `yugioh_catalog.printing` has `UNIQUE (print_id, language_id, edition_promo_id)`
     (`V20261028003059__yugioh_catalog.sql:282`), so the new printing cannot sit beside the old one under the same
     print.
   The foreign key `printing.print_id -> print(print_id)` (line 275) has no `ON UPDATE CASCADE`. So, in one
   transaction: drop that foreign key, `UPDATE yugioh_catalog.print SET print_id = <new>`, `UPDATE
   yugioh_catalog.printing SET print_id = <new>`, add the key back and validate it. `tr_print_card_immutable` fires on
   `card_id` only (`V20261028003059...sql:228-235`), so it is not in the way. Use a mapping temp table `(old, new)`.
5. **Rewrite the printing id in place too, and say what moves.** `printing_id` is the spine id
   (`card_catalog.printing_ref`) and everything keys on it. Neither the loader's price merge nor its retire steps move
   user data: `_STAGE_PRICE_MERGE` takes only printings that are `_UNHELD` and `_PRICED`
   (`ingest_repository.py:286-291, 302-310`), and `_merge_absent_prices` (line 648) moves prices only; a printing a
   collection, alert or listing holds is kept as it is, not moved. So moving user rows is **new work**, and the
   in-place rewrite is the way to do it once: for every foreign key onto `card_catalog.printing_ref(printing_id)`
   and onto `yugioh_catalog.printing(printing_id)`, find it with `pg_constraint` (as
   `tests/integration/services/yugioh_catalog/test_ygjson_retire.py` does, and `RETIRE_KEEPERS`,
   `ingest_repository.py:276-281`, lists four by hand), drop it, update the column, re-add it. Also update the
   tables with no foreign key onto a printing: the price tiers (`print_price_daily`, `print_price_weekly`,
   `print_price_latest`: "the tiers have no key onto the printing", line 331-332; the daily and weekly ones are
   compressed hypertables, so lift the decompression cap as `_delete_retired_tiers` does, lines 596-609) and
   `card_external_identifier.card_version_id`. Do the whole rewrite in a maintenance window, in batches by set, and
   rehearse it on a copy of production data first. Do not trust this list to be complete: the query over
   `pg_constraint` is the list.
6. **The ref 97 values** are rewritten to the new printing id (`<print uuid>:en:<edition>`) in the same step, so
   `_IDENTIFIER_DISAGREEMENTS` (lines 469-480) agrees on the first load.
7. **Report.** Return and log the counts: printings and prints rewritten, left alone (several or no successor), and
   user rows touched per table.

### When to run it and the shrink guard

Run it as a separate pipeline step, or a command, before the first load of a release whose printings are keyed by UUID,
and only when Step 0 says the database holds 0.2.0 ids. After it runs, a 0.3.0 load finds every stored printing present
(same ids), so `_STAGE_ABSENT` holds only the printings 0.3.0 really dropped and `MAX_REMOVED` is met as designed. Do not
raise `MAX_REMOVED` to get through the first load: before the migration the guard is doing its job (it stops 63,000
printings from being retired by mistake), and after the migration it is not near its limit. If a release does legitimately
retire more than 500, raise it for that run, with a note.

### Files

- `src/automana/core/services/yugioh_catalog/ygjson_build.py` (ids 74-98, `print_id` use at 304, `printing["uuid"]` check at 310)
- `src/automana/core/services/yugioh_catalog/ygjson_service.py` (a new migration service next to `ingest_printings`, 276)
- `src/automana/core/services/yugioh_catalog/ygjson_release.py` and
  `src/automana/core/repositories/app_integration/ygjson/ygjson_api_repository.py` (fetch `Ids.json` on demand)
- `src/automana/core/repositories/yugioh_catalog/ingest_repository.py` (a repository method for the rewrite; the
  `RETIRE_KEEPERS` and tier code at 276-343 and 596-609 are the models)
- a new migration if the foreign keys are re-added with `ON UPDATE CASCADE` for good (optional)
- `docs/pipelines/YGJSON_PIPELINE.md` (its release numbers are 0.2.0's)

### How to test it

- Unit, pure: a function from `Ids.json` data and stored `(printing_id, v)` pairs to the moves. Cases: `id` hit (a
  0.3.0 value, no move), `key` hit (a 0.2.0 readable id), `formerIds` hit, retired with one live successor (move),
  retired with two (kept, counted), retired with none (kept, counted), a chain through a retired id. The print id of a
  move is a UUID in every case (a readable `v` never reaches `uuid.UUID(...)`).
- Integration, with a database seeded in the 0.2.0 shape: print rows with `uuid5("print:<readable key>")` ids, printings
  with `uuid5("printing:<readable key>")` ids, ref 97 values that are readable keys, a collection row, an alert, a
  listing, a price in each tier, and a sealed-contents edge. Run the migration and assert: every printing and print id is
  the one `Ids.json` names; every user row still points at a live printing (same row count); the tiers moved; no print
  or printing was retired; a second run does nothing; then load the 0.3.0-shaped fixture and assert it writes no new
  printing and retires none. Extend `test_ygjson_retire.py`'s `pg_constraint` check to fail when a key onto a printing
  is neither handled by the migration nor by `RETIRE_KEEPERS`.
- A rehearsal on a production copy: counts before and after, and the time of the run.

## Part 2: sealed contents resolve by print UUID

### What to change

`ygjson_sealed._card_printing` (`ygjson_sealed.py:81-95`) takes the set slug of a `cards` entry from the print's id,
`print_key.split(":", 1)[0]`, because a 0.2.0 print id started with its set slug. Since 0.3.0 a sealed product's `cards`
entry names its print by UUID, so `slug not in set_editions` raises `YgjsonMappingError` (line 93) and `ingest_contents`
(`ygjson_service.py:355-385`) fails, with or without 3670. 201 products of 0.5.0 have card lists.

Fix: build a map print id -> set slug from `AllPrintings` (each printing has `print` and `set`), pass it in next to
`set_editions` and `print_editions`, and use it instead of parsing the id:

- `build_printing_rows`-adjacent helper `print_sets(printings) -> dict[str, str]`, next to `print_editions`
  (`ygjson_build.py:158`);
- `_card_printing(pid, print_key, set_editions, print_editions, print_sets)` reads `print_sets[print_key]`, and raises
  the same error when the print is not in `AllPrintings`;
- `contents_wants` (line 112) and `contents_snapshots` (131) take and pass it; `ingest_contents`
  (`ygjson_service.py:382-385`) builds it with `print_editions`.

The printing it names is still `printing_id(f"{print_key}:{LANGUAGE}:{default_edition(editions)}")` (line 95): the print's
UUID plus `:en:` plus the default edition, which is the printing's id from 0.3.0 on. Note that this means
`print_editions` must stay English-only when languages are stored (see the languages handoff).

### Files

`src/automana/core/services/yugioh_catalog/ygjson_sealed.py` (81-128, 131 on), `ygjson_build.py` (`print_editions`, 158),
`ygjson_service.py` (`ingest_contents`, 355-385).

### How to test it

- `tests/unit/core/services/yugioh_catalog/` (the sealed tests): a product whose `cards` entry names a print by UUID
  resolves to the English printing in the print's default edition; a print not in `AllPrintings` raises.
- `tests/integration/services/yugioh_catalog/test_ygjson_load.py`: load products and printings of the rekeyed fixture
  (Part 3) and assert the contents edges exist.

## Part 3: rekey the fixtures

### What to change

`tests/fixtures/ygjson/dist/*.json` is the `0.1.0-test` shape: printings keyed by readable id with `print` a readable
key, sealed `cards` entries by readable key, no `uuid`, no `key`/`printKey`. With it neither problem above can show in
a test, and `print_id = printing["print"]` (Part 1, item 3) would stage a readable string into a `uuid` column. Rekey it to
the 0.3.0 and later shape: UUID print ids (`id` is `<print uuid>:en:<edition>`, `print` the print's UUID, `key` the readable
id, `printKey` the print's readable key), a `uuid` on every set, card, archetype, sealed product and printing, sealed
`cards` entries by print UUID, and a small `Ids.json` (a live printing, one with `formerIds`, a retired one with a successor,
a retired one with none). Keep the fixture English-only; the languages handoff adds a French printing.

Files: `tests/fixtures/ygjson/dist/` (add `Ids.json`), `tests/integration/services/yugioh_catalog/ygjson_fixture.py`,
`conftest.py`, and the unit tests that read the fixture (`tests/unit/core/services/yugioh_catalog/test_ygjson_build.py`).
Test: the existing suite passes on the new fixture, with the ids in its assertions changed to the UUID ones.

## What done means

- The probe's result is recorded in the issue; if it showed 0.2.0 ids, the migration ran on a rehearsal copy and then
  on production, with its counts.
- A load of the latest release succeeds: no `ReleaseShrankError`, no `YgjsonMappingError` in `ingest_contents`, no
  printing or user row lost.
- The fixtures have the 0.3.0 shape and the tests above pass.
- It is deployed, with 3670, and the owner has told the ygjson session so. ygjson's pull request 42 will not be merged
  until the owner confirms both are deployed.
