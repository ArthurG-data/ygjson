# Handoff to AutoMana: skip non-English printings

For the session working in the AutoMana repository. It is one small change. Read it all before you start.

## Why

ygjson 0.5.0 adds printings in French, German, Italian, Spanish and Portuguese (`fr`, `de`, `it`, `es`, `pt`).
Each one is a record in `AllPrintings.json` with `language` set to that code. AutoMana reads `releases/latest`,
so it will see these printings as soon as 0.5.0 is released.

AutoMana's catalog has English printings only, and today the importer refuses anything else. That would fail the
whole `ingest_printings` step, and so the whole ygjson run, on the day 0.5.0 ships. The change below makes the
importer skip those printings instead. Deploy it before ygjson v0.5.0 is released (main already holds it; the weekly
refresh releases it). The refresh releases it with no further step, and AutoMana reads `releases/latest`.

**This is not the only prerequisite of 0.5.0.** ygjson 0.3.0, already `releases/latest`, changed the printing ids and
breaks AutoMana's run on its own (a shrink-guard failure and a sealed-contents failure), whatever this change does. The
fix is in `2026-11-28-automana-read-0.3.0.md`. Both must be deployed before ygjson v0.5.0 is released (main already
holds it; the weekly refresh releases it).

## The change

File: `src/automana/core/services/yugioh_catalog/ygjson_build.py`, function `build_printing_rows` (the check is
around line 290).

Today:

```python
if printing.get("language") != LANGUAGE:
    raise YgjsonMappingError(f"printing {key}: language {printing.get('language')!r} is not {LANGUAGE!r}")
```

Change it so that a printing whose `language` is not `en` is skipped, and counted:

1. Put the check at the top of the loop body, before the card lookup and the other checks. A skipped printing
   needs no validation. It must also come before the print is written: `build_printing_rows` writes a print from the
   first printing (in key order) that names it, at `if printing["print"] not in seen_prints:` and
   `seen_prints.add(...)` (`ygjson_build.py:305-306`). 141 prints in 0.5.0 have no English printing, and a
   skip placed after that block would still write their print rows, with a French or German number.
2. On a mismatch, add one to a count for that language and `continue`. Nothing is written for it: no print row, no
   printing row, no finish, no external id, no picture. It must not add its card to `printed_cards` either, so a
   card whose only printings are non-English gets no illustration rows from this function.
3. Keep treating a missing `language` as an error or as `en`, as you do today. ygjson always writes the field.
4. Record the counts so the caller can log them. `build_printing_rows` is pure and returns `PrintingRows`, so add a
   field to that dataclass, for example `skipped_languages: dict[str, int]` (default empty, one entry per language
   code). Do not log from the build module.
5. In `ingest_printings` in `ygjson_service.py` (around line 298), add the counts to the existing
   `logger.info("ygjson_printings_ingested", extra={...})` call, for example
   `"skipped_non_english": sum(rows.skipped_languages.values())` and the per-language dict. The log is where the
   owner will see that the new printings arrived and were skipped.

Check two more places that read all of `AllPrintings`.

`print_editions` in `ygjson_build.py` (around line 158) collects `printing["edition"]` for each print, with no
language filter. `ingest_contents` in `ygjson_service.py` (around line 382) passes the result to `contents_wants`
to resolve sealed-product contents. A French printing whose edition differs from the English ones would add an
edition to a print that has no printing row for it. Skip printings whose `language` is not `en` in
`print_editions` too.

Also `card_art_wants` in `ygjson_service.py` (around line 499) picks the cards "that have a
printing" from every entry of `AllPrintings`. After this change a card with only non-English printings has no
printing row, so skip non-English printings there as well. Otherwise it fetches pictures for a card the catalog
shows no print of. Real cards have English printings, so the effect is small, but the two functions should agree.

Do not widen the catalog to other languages in this change. That is a separate decision.

## What the new fields are

ygjson 0.4.0 adds these. The importer may ignore all of them.

- `uuid` on every record (cards, printings, sets, archetypes).
- `oracleId` on cards and on printings.
- `text` on cards (the card text, per language).
- Set `releases` in other languages. A set can now list a release in `fr`, `de`, `it`, `es` or `pt`.

The importer already writes one set translation per release language (`build_set_rows`, which maps each release's
`language` through `language_code`). So the new set releases land as set translations with no change.

## The test to add

File: `tests/unit/core/services/yugioh_catalog/test_ygjson_build.py`, class `TestPrintings`.

Add a test: take the `dist` fixture's `AllPrintings`, deep-copy one printing, set its `language` to `de` (give it a
new key; `de` sorts before `en`, so a skip placed after the print is written would be caught, where `fr`, which sorts after, would not), and call `build_printing_rows` with the copy. Assert that:

- it returns without error;
- no row in `rows.prints` or `rows.printings` comes from the `de` printing (compare with the `printing_id` of its
  key), and the other printings are unchanged;
- the print row of the copied printing keeps the English number: give the copy its own `number` (`LOB-DE001`) and assert
  `rows.prints` holds the English one, which fails if the skip comes after the print is written;
- `rows.skipped_languages == {"de": 1}`.

Also test the all-skipped case: an `AllPrintings` holding only that one `de` printing gives empty `prints` and
`printings`.

The existing test `test_a_language_or_edition_the_catalog_lacks_is_refused` has `("language", "ja")` as a
parameter. That case now skips instead of raising. Remove the `language` parameter and keep the `edition` one.

Add a test for `print_editions` as well (next to `test_print_editions_lists_the_editions_each_print_exists_in`):
copy one English printing, set its `language` to `de` and its `edition` to one the print has no English printing
in, and assert `print_editions` returns the same editions as before.

Run `pytest tests/unit/core/services/yugioh_catalog` and confirm it passes. The integration tests under
`tests/integration/services/yugioh_catalog/` use fixtures in English only, so they should not change; run them if
your environment can.

## What done means

- The change, the log counts and the tests are merged.
- It is deployed, with the one in `2026-11-28-automana-read-0.3.0.md`, before ygjson v0.5.0 is released (main
  already holds it; the weekly refresh releases it).
- The owner has told the ygjson session so. ygjson's pull request adding non-English printings (42) is already
  merged, so nothing in ygjson waits for this: deploy before the refresh releases 0.5.0.
