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
- ygjson 0.5.0 adds French, German, Italian, Spanish and Portuguese printings and ships the same id layout. Its pull
  request (42 in the ygjson repository) is merged: ygjson's main already holds 0.5.0, untagged, and the weekly refresh
  (Mondays 07:00 UTC) releases it as soon as the data changes. Nothing on ygjson's side waits for AutoMana.

**The order, in both this and the languages handoff:** this handoff and 3670 must both be deployed before ygjson v0.5.0
is released (main already holds it; the weekly refresh releases it). The languages handoff comes after. ygjson 0.4.0
(merged, untagged) will not be released on its own, as the refresh releases 0.5.0, which includes it; nothing here
depends on which release is `latest` (see "Which release has which fields").

## Step 0: the probe

Before anything else, find out what the database holds:

```sql
SELECT value FROM card_catalog.card_external_identifier WHERE card_identifier_ref_id = 97 LIMIT 5;
```

(ref 97 is `YGJSON_PRINTING_ID_REF`, `ygjson_build.py:35`). A value that starts with a set slug
(`legend-of-blue-eyes-white-dragon:...`) is a 0.2.0 id: do all of this handoff. A value that starts with a UUID
(`0000cab0-...:en:first`) means a 0.3.0 or later load already ran: the printing migration below is not needed. The sealed contents fix and the
fixtures still apply, and so does the print-id rewrite (a print's stored id is `uuid5(NS, "print:<uuid>")` and must become
the UUID itself, see item 3; it is a plain one-to-one rename, none of the many-to-one cases below arise), and so does
"A print that moves to another card", which ships with it. Pin the release while you work: set the loader's
release tag (the `YGJSON_RELEASE_BASE_URL` setting, `ygjson_api_repository.py:21`) to a tag that is not `latest`, or
pause the pipeline, until the migration is deployed.

## Which release has which fields

- **0.3.0** is `releases/latest` today. Its printings are keyed `<print uuid>:en:<edition>`, with `key`, `print` (the
  print's UUID) and `printKey`. It has **no `uuid` field** on any record, and its `Ids.json` has no `oracles` kind and no
  `uuid`.
- **0.4.0** is merged in ygjson but not tagged. It adds `uuid` on sets, cards, archetypes, sealed products and
  printings, and `oracleId`. It will not be released on its own: 0.5.0 includes it.
- **0.5.0** adds the languages (the other two handoffs). ygjson's main holds it, and the weekly refresh releases it
  as the next `latest`.

Nothing here may depend on which of them is `latest`. The rules: a print's id is the printing's `print` (a UUID since
0.3.0). Set, card, archetype and printing ids keep AutoMana's `uuid5` derivations (`set_id`, `card_id`, `archetype_id`,
`printing_id`, `ygjson_build.py:78-98`), which equal ygjson's `uuid` wherever it exists (checked on 0.5.0's files for every
English printing, set, card and archetype). The `uuid` fields are compared only when present: on 0.4.0 and later a
mismatch fails the load with both values; on 0.3.0 there is nothing to compare, and that is not a failure.

## What `Ids.json` is, for this handoff

`releases/latest/download/Ids.json`, `{"meta", "data"}`. `data` has one object per kind, keyed by id:

| kind | entries (0.5.0) | fields |
|---|---|---|
| `printings` | 343,739 | `id`, `key`, `formerIds`, `status`, `successors`, `uuid` (0.4.0 and later) |
| `prints` | 48,811 | `id`, `key`, `formerKeys`, `products`, `status`, `successors` (a print's `id` is its UUID) |
| `cards` | 14,805 | `id`, `konamiId`, `name`, `status`, `successors`, `uuid` |
| `sets` | 1,067 | `id`, `code`, `names`, `releaseDate`, `identity`, `status`, `successors`, `uuid` |
| `archetypes` | 914 | `id`, `names`, `identity`, `status`, `successors`, `uuid` |
| `sealed` | 1,160 | `id`, `tcgplayerProductId`, `status`, `successors`, `uuid` |
| `oracles` | 14,708 | `id`, `cards`, `status`, `successors` |

Only prints and printings have a readable `key` and `formerKeys`/`formerIds`. The other kinds are keyed by the id
AutoMana already uses (a set's slug, a card's id) and carry their `uuid` (0.4.0 and later). `status` is `live` or `retired`; a retired
entry's `successors` lists what replaced it, and is empty when nothing did.

**Size.** 0.5.0's file is about 110 MB uncompressed (17 MB as `Ids.json.gz`), because it lists every printing in six
languages. 0.3.0's, with English printings only, is much smaller. Do not download it on every daily run. Download it
only when the migration is pending (see "When to run it") and keep it in the `ygjson` storage as the other files are.
`ygjson_release.py:12-31` lists the six stems the loader downloads; the migration step fetches `Ids` on its own, not as
a seventh stem of every run.

## Part 1: migrate the stored 0.2.0 ids

### What to change

The id formulas in `ygjson_build.py` (lines 74-98) are already right for 0.3.0 and later: `printing_id(key)` of a 0.3.0
key is the printing's `uuid` (checked on 0.5.0's files for all 63,307 English printings; the same holds for sets, cards
and archetypes, which hash their unchanged slug or card id). What is
wrong is the data: the stored ids are the 0.2.0 ones. Write a one-off migration step that rewrites them, run before the
first load of a 0.3.0 or later release.

1. **Resolve each stored printing.** Read every `(printing_id, ref 97 value v)` of `yugioh_catalog.printing`. Look `v` up in
   `Ids.json` `data.printings`: the entry whose `id` is `v`, else whose `key` is `v`, else those whose `formerIds` hold
   `v`. Of several, take the `live` one. A `retired` entry: follow `successors`, through retired ones too, to the live
   entries. Exactly one live entry is what the printing became; `uuid5(NS, "printing:<its id>")` is the new `printing_id` (its
   `uuid` field when the release has one), and its `id` (`<print uuid>:<language>:<edition>`) gives the new print id (the segment before the first colon, which is a UUID
   because it comes from the resolved id, never from `v`). Several, or none, means the data cannot tell: keep the stored
   printing, count it and log it. That is what the existing code does for a printing a user row holds. This is only the
   first step: the mapping is many-to-one, see item 4.
2. **Resolve each stored print.** Each stored print takes the new print id of its printings (step 1). A print with no
   resolvable printing: look its readable key up in `data.prints` by `key`, else `formerKeys`, with the same live and
   successor rules, and take that entry's `id` (it is the UUID).
3. **Store ygjson's UUID for prints from now on.** Today `print_id` is `uuid5(NS, "print:<print id>")`
   (`ygjson_build.py:86-89`, 304). Change it to the print's own id (`printing["print"]`, a UUID), so the migration
   rewrites the print ids once to their final value, not to a hash that the languages work would rewrite again. A
   print's UUID is ygjson's permanent id for it. Printings keep `uuid5(NS, "printing:<id>")`, which is already the
   printing's `uuid`. When a record has a `uuid` (0.4.0 and later) check on every load that it equals the derived id, and
   fail with both values when it does not; when it has none (0.3.0) skip the check. Once print ids are UUIDs, the
   comment "A print's card and set are part of its id and never change" (`ingest_repository.py:356`) no longer holds:
   ygjson keeps a print's UUID when it moves the print to another set or card. The print upsert (lines 357-368) never
   rewrites `set_id`, so make it rewrite `set_id`, or a moved print stays under its old set. A move to another card
   would fail every daily run from then on, so this item ships only together with "A print that moves to another
   card" below. No live print of 0.3.0 changed set or card by 0.5.0, so neither move occurs in a load of 0.5.0.
4. **The mapping is many-to-one, and the rename must respect that.** Checked by resolving all 63,155 printing ids of
   0.2.0 through 0.3.0's `Ids.json` and, separately, through 0.5.0's; every count in this item is the same for both
   releases unless it says otherwise. Every stored id resolves to exactly one live id (none to none, none to several),
   but not one-to-one:
   - **94 live printings are the target of 193 stored printings.** Example: `f6e955ed...:en:first` is the target of both
     `MAMO-EN009` `en:first` and `en:unlimited`; the second was retired with the first as its successor.
   - **4 live prints are the target of 2 stored prints each:** `SOD-EN049` short print (from `SOD-EN049` common and short
     print), `MAMS-EN114` ultra rare (from `MAMS-EN114` and `MAMS-EN117`), and `25LP-EN000` in ultra rare and in secret
     rare (each from its two set slugs, `limited-pack-world-championship-2025` and `wcs-2025-limited-pack`).
   - **3 stored prints changed card** (`90740329` became `90740330`): `DR3-EN049` common, `SOD-EN049` common and
     `SOD-EN049` short print. They hold 5 printings. (`SOD-EN049` common reaches the moved print through its retired
     successor.) Two of the 94 shared printing targets have only such printings stored.

   The required outcome: after the migration no two rows share a key, no user row is lost, and every stored print and
   printing either carries its ygjson id or is deliberately left for the loader's retire-and-merge path (item 5), counted
   and listed in the log. The rules apply **in this order**; the order matters, and a different one gives a key violation
   (below):
   1. **Prints that moved card are not renamed.** `print.card_id` cannot be updated (`tr_print_card_immutable`,
      `V20261028003059__yugioh_catalog.sql:237-239`, blocks it), and a printing whose `card_id` differs from its print's is
      refused (`tr_printing_card_matches_print`, lines 288-302). Leave each such stored print and all its printings under
      their old ids and absent; the loader creates the new print under the new card. Do not disable the triggers. Take
      them out of every later step.
   2. **Which stored print keeps a shared print target id** (among those left): the one whose 0.2.0 print key equals the
      target's `key`; else the one in the target's set (the set slug that starts the target's `key`); else the smallest
      stored `print_id`, among those in the target's set when several are, and among all when none is. The set step is
      needed because the print upsert does not rewrite `set_id` today (`ingest_repository.py:356-368`). Item 3 asks for
      that change, but the migration must not depend on it. Without the step, a keeper from another set would stay
      there, where the live set's page and its booster pool never see it (`_POOL_PRINTINGS`,
      `ingest_repository.py:524-532`, joins on the set's slug). This happens in the real data. For `25LP-EN000` secret
      rare, neither stored print matches the target's `key`. The smaller `print_id` (`5d38f445...`, against
      `83322bc9...`) is the print under `wcs-2025-limited-pack`, which 0.3.0 retires with
      `limited-pack-world-championship-2025` as its successor.
   3. **Which stored printing keeps a shared printing target id**, chosen **only among the printings of the print that
      keeps its target** (a printing of a stored print that lost rule 2, or lost rule 1, is never a keeper): the one whose
      0.2.0 id equals the target's `key`, else the one in the same edition as the target, else the smallest stored
      `printing_id`, among those in that edition when several are, and among all when none is.
   4. **Everything else is not renamed.** It stays under its old ids and is absent from the release, so the existing
      retire path finds it (`_STAGE_ABSENT`, `ingest_repository.py:268-270`). What that path does with it is the thing to
      check in your code and not assume: `_STAGE_PRICE_MERGE` moves prices of a priced printing nothing holds to the one
      printing of the same print and language (`ingest_repository.py:302-322`), a printing a user row holds is kept and
      counted (`absent_printings`), and neither moves user rows. So decide, for the printings in this case, whether their
      user rows are moved to the keeper (new work) or the printings stay as counted orphans.

   **Why the order.** The two stored printings `MAMS-EN114:...:en:unlimited` and `MAMS-EN117:...:en:unlimited` both resolve
   to `5ef281e8...:en:first`. Neither matches that printing's `key` or edition, so choosing printing keepers first, by
   the smallest id, picks the `MAMS-EN117` printing, while the print rule (item 2) keeps `MAMS-EN114`, whose key matches the
   target print's. Both printings then sit under print `5ef281e8...` with stored edition `unlimited`, which violates
   `printing UNIQUE (print_id, language_id, edition_promo_id)` (`V20261028003059__yugioh_catalog.sql:282`). Choosing
   printing keepers only inside the keeper print avoids it. Likewise rule 1 first matters because both stored `SOD-EN049`
   prints moved card: picking keepers first would rename rows that rule 1 says to leave alone.

   **Result, simulated on the real data.** The 63,155 printing ids of 0.2.0 were resolved through 0.3.0's `Ids.json` and,
   separately, through 0.5.0's, with these rules in this order, then the first load of that release was run. The numbers
   are the same for both releases unless a release is named:
   - the print rule: 4 shared print targets, of which rule 1 takes `SOD-EN049` short print (both its stored prints moved
     card); of the other 3, the key decides `MAMS-EN114` and the set step decides both `25LP-EN000` targets; the
     `print_id` tie decides none;
   - the printing rule, over the 94 shared printing targets: the key decides 89, the edition 2 and the smallest
     `printing_id` 1, and 2 have no candidate (their stored printings all belong to prints that moved card);
   - 63,053 printings renamed and **102 left alone**: 97 shared-target losers and the 5 printings of the moved prints.
     That is the count the shrink guard sees, well under `MAX_REMOVED`;
   - no key violation after the migration or after the first load, and no renamed print under a set other than its
     live record's, so these numbers hold whether or not the upsert rewrites `set_id` (item 3);
   - the first load creates the live English printings that no stored printing was renamed to: 252 on 0.3.0 (of its
     63,305) and 254 on 0.5.0 (of its 63,307);
   - 293 renamed printings are in a different edition from their target. The load corrects them, because it rewrites a
     printing's edition from its id.

   Rerun the resolution against the release you load.

   The constraints the rename must respect, whatever the mechanism:
   - `print_id` and `printing_id` are primary keys;
   - `print_natural_key UNIQUE NULLS NOT DISTINCT (set_id, card_id, set_number, rarity_id, variant)`
     (`V20261106163353__yugioh_print_variant_card_aliases.sql:11-12`);
   - `printing UNIQUE (print_id, language_id, edition_promo_id)` (`V20261028003059...sql:282`);
   - the foreign key `printing.print_id -> print(print_id)` (line 275), and the keys onto `printing_ref(printing_id)` and
     `printing(printing_id)` (item 5), have no `ON UPDATE CASCADE`, so an id cannot simply be updated while a row
     points at it;
   - `card_catalog.printing_ref` is filled by insert and delete triggers only (`V20261028003059...sql:370-378` has no
     UPDATE trigger), so a printing id updated in place must have its `printing_ref` row updated by the migration itself.

   Two mechanisms satisfy these:
   - **Copy, repoint, delete, in plain DML.** Insert the new row, move every holder (item 5) to it, then delete the old
     row. Inserting a printing writes its `printing_ref` row through the trigger, and deleting the old one removes its
     row. For a print, first change the old row's natural key, or the copy collides with it, and move the old print's
     printings to the new one. Copy the `ON DELETE CASCADE` children (`printing_finish`, `printing_promo_type`, lines
     304-316) before the delete.
   - **Update in place.** Drop each key that points at an id and re-add it afterwards, which needs the table's owner,
     or defer it (only a key declared `DEFERRABLE` can be deferred).

   Item 6 says who may run them.
5. **Everything that holds a printing id must move with it.** Do not trust any list in this document to be complete.
   Find the holders with two searches: the foreign keys onto `card_catalog.printing_ref(printing_id)` and
   `yugioh_catalog.printing(printing_id)` (`pg_constraint`), **and** the columns with no foreign key (search the schema
   files for `card_version_id` and `printing_id` columns). Known examples, to test your searches against: with a foreign key,
   `pricing.print_price_latest.card_version_id` (`06_prices.sql:2056-2058`) and
   `card_catalog.card_external_identifier.card_version_id` (`02_card_schema.sql:1278`), plus the user tables (collections,
   alerts, listings) and `pricing.card_products`; with none, `pricing.listed_consensus` (`06_prices.sql:3259`),
   `markets.card_products_ref.card_version_id` (`08_markets_prices.sql:71`) and the daily and weekly price tiers
   (`ingest_repository.py:331-332`; they are compressed hypertables, so lift the decompression cap as
   `_delete_retired_tiers` does, lines 596-609). `test_ygjson_retire.py`'s `pg_constraint` query is a poor model: it
   filters out cascading keys and the catalogue schemas. After the rename, rewrite the ref 97 values (`<print
   uuid>:en:<edition>`) so `_IDENTIFIER_DISAGREEMENTS` (`ingest_repository.py:472-485`) agrees on the first load, and
   call `yugioh_catalog.refresh_card_search()` so the views see the new ids.
6. **Who runs the rename.** The pipeline runs as `app_celery`, a member of `app_rw`
   (`docs/infrastructure/DATABASE_ROLES.md:98`). What that role may do depends on how the database was built, so check
   it on the database you target (`has_table_privilege`) and do not assume it:
   - the schema files grant it SELECT, INSERT and DELETE on `printing_ref` (`02_card_schema.sql:970`), and UPDATE of
     `card_id` only (`22_pokemon_catalog.sql:673`);
   - a comment says it reads no user table (`22_pokemon_catalog.sql:675-683`). But
     `V20261014020341__app_role_table_grant_sweep.sql` (lines 9-16, 29-33) gives `app_rw` SELECT, and nothing more, on
     each table of the app schemas, `user_collection` and `app_integration` among them, where neither `app_rw` nor a
     member of it had a grant. That is the access a fresh install gets from
     `schemas/pipeline/99_default_privileges.sql`, so the worker may well read user tables;
   - on a dev database, `rebuild_dev_db.sh` and `bootstrap_dev_from_prod.sh` run `apply_schema_grants.sql`. It grants
     `app_rw` SELECT, INSERT and UPDATE on every table of every schema it lists, `user_collection`, `app_integration`
     and `card_catalog` among them (lines 91, 94, 148-151). There, the worker can read and update the user tables and
     every column of `printing_ref`.

   Do not build on the wider grants. AutoMana's own rule is that the worker holds no UPDATE on the user tables
   (`02_card_schema.sql:1826-1828`), and that rule is why its precedent for moving user rows,
   `card_catalog.repoint_retired_versions()` (`02_card_schema.sql:1829`, `SECURITY DEFINER`, `EXECUTE` granted to
   `app_celery` and `app_admin` only, lines 2060-2061), is a definer function. So the rewrite is one of these:
   - (a) a migration or command run by the owner role, fed by a mapping the pipeline stages. The pipeline resolves
     against `Ids.json`, and the owner-run step applies the mapping;
   - (b) a `SECURITY DEFINER` function the pipeline calls.

   Item 4's update in place, which drops and re-adds keys, needs the owner in any case. Its copy, repoint, delete needs
   only DML privileges, but they include UPDATE on the user tables, so it too runs under (a) or (b). **Tests that run as
   the owner hide all of this.** Run at least one test of the rewrite as `app_celery`, on a database whose grants come
   from the schema files and migrations, not from `apply_schema_grants.sql`.
7. **Report.** Return and log the counts: prints and printings renamed, left alone as shared-target losers, left alone
   (several or no successor), left alone because their print's card changed (counted in stored prints, 3, and in
   printings, 5), and user rows touched per table.

### A print that moves to another card (ships with item 3)

ygjson keeps a print's UUID when it moves the print to another card. When a card is retired with one successor,
`rekey_card` (`tools/reconcile.py:44-50` in the ygjson repository) gives its prints the successor card and keeps their
ids. It has happened before. `706d6a75...` (`DR3-EN049` common) and `9a3cbbac...` (`SOD-EN049` short print) moved
from `90740329` to `90740330` between 0.2.0 and 0.3.0, and 0.5.0's ledger lists 97 retired cards, 96 of them with one
successor. While AutoMana's print ids were hashes of the readable key, a move produced new ids and went down the
retire path. Once item 3 makes them UUIDs, the next move stops every daily run:
- the print upsert leaves `print.card_id` as it was (`ingest_repository.py:357-368`);
- the printing upsert writes the new `card_id`;
- `tr_printing_card_matches_print` refuses it.

So this ships with item 3, not after it.

**The required outcome.** A release in which a print's card changes under the same UUID loads without failing.
Afterwards, the print, every printing of it, and their `printing_ref` rows name the new card. Every id stays as it was:
the print's, its printings', and those in every row that holds them.

**The constraints** (on `origin/main`):
- `tr_print_card_immutable` (`V20261028003059__yugioh_catalog.sql:227-239`) is a `BEFORE UPDATE OF card_id` trigger
  that raises without comparing values. So it refuses any UPDATE that names `print.card_id`, even one that sets it to
  its own value. Adding `card_id` to the upsert's SET list with the trigger as it stands would fail every load that
  updates any print, not only a move.
- `tr_printing_card_matches_print` (lines 287-302) refuses a printing whose `card_id` is not its print's, on insert
  and on an update of `print_id` or `card_id`. The print's card must change before its printings' cards do.
- `print_natural_key` (`set_id, card_id, set_number, rarity_id, variant`) must be free at the new card. A stored print
  left absent at that place (item 4) blocks the move.
- `card_catalog.printing_ref.card_id` (`02_card_schema.sql:955-957`) is written for a Yu-Gi-Oh printing by the insert
  trigger only (`V20261028003059...sql:372-374`; there is no UPDATE trigger), so the same step must move it.
- A printing's Konami (ref 98) and YGOPRODeck (ref 99) identifiers are its card's (`ygjson_build.py:315-319`), and the
  load only adds them (`ingest_repository.py:398-402, 429`). After a move, the printings would hold both cards'
  values, so remove the old card's.
- On `origin/main`, no user, listing or price table holds a Yu-Gi-Oh card id. They hold the printing id
  (`card_version_id`, `printing_id`), which a move does not change. Confirm this with item 5's two searches, run for
  `card_id` and `unique_card_id` columns.

**The options.** The AutoMana owner chooses.
- **A controlled card move (recommended).** Before the print upsert, one step finds each staged print whose stored card
  differs. For each, it changes `card_id` on the print, its printings and their `printing_ref` rows together, and
  replaces the ref 98 and 99 values. A migration changes `tr_print_card_immutable` so that this step can pass. One
  way keeps a guard: the trigger raises only when the card really changes and a transaction-local setting that the
  step sets is absent. Another drops the guard, as Pokemon does: its `print.card_id` can change, and
  `tr_print_card_move` keeps `printing_ref.card_id` in step (`22_pokemon_catalog.sql:370-372, 566-604`). Unlike item 6,
  this step touches no user table. The worker already holds UPDATE on `print` and `printing`
  (`V20261028003059...sql:441-443`) and on `printing_ref.card_id` (`22_pokemon_catalog.sql:673`). So the step can run
  in the load itself, or in a `SECURITY DEFINER` function if the owner wants it in one place.
- **Retire and re-mint, keyed by the old card.** Before the load, rename the stored print and its printings to ids
  derived from the old card, for instance `uuid5(NS, "print:<uuid>:<old card id>")`. The load then creates the print
  and printings fresh under the new card, and the old rows go down the retire path. But a new printing's id equals the
  old one's (`uuid5` of `<print uuid>:<language>:<edition>`), so the rename moves every holder (item 5) away from the
  ids that collections, alerts, listings, prices and API clients store. Those rows then either come back through item
  4's machinery, under item 6's privilege rules, or stay on retired rows. This repeats on every move, and it gives two
  prints where ygjson has one.

The recommendation is the controlled move. It keeps every id meaning what ygjson says it means: one print, now of
another card. It needs no rename, no user-table access and no owner-run data step; the trigger change is an ordinary
migration.

**The test** (integration, on the fixtures of Part 3):
- Set up two releases with the same print UUID. The print has printings in two editions, on card A in the first release
  and on card B in the second, where A is retired with B as its successor. Seed a collection row and a price on one of
  its printings.
- The second load succeeds. The print, both printings and their `printing_ref` rows are on card B, and the print and
  printing ids are unchanged. The collection row and the price still point at the same printing. The printings hold
  B's Konami and YGOPRODeck values and no longer A's.
- A load that changes another fact of a print, such as its rarity, still succeeds. This catches a trigger that fires
  on any UPDATE naming `card_id`.
- If the trigger keeps a guard, a direct UPDATE of `print.card_id` outside the step still raises.

### When to run it and the shrink guard

Run the migration of items 1 to 7 as a separate pipeline step, or a command, before the first load of a release whose
printings are keyed by UUID, and only when Step 0 says the database holds 0.2.0 ids. After it runs, a 0.3.0 load finds
every renamed printing present, so `_STAGE_ABSENT` holds only the printings left alone by the rules in item 4 (102 on
0.3.0's ledger and on 0.5.0's: 97 shared-target losers and 5 printings of the 3 prints that moved card) and what the
release really dropped, which is under `MAX_REMOVED`. Do not raise `MAX_REMOVED` to get through the first load: before the migration the guard
is doing its job (it stops 63,000 printings from being retired by mistake), and after the migration it is not near its
limit. If a release does legitimately retire more than 500, raise it for that run, with a note.

### Files

- `src/automana/core/services/yugioh_catalog/ygjson_build.py` (ids 74-98, `print_id` use at 304, `printing["uuid"]` check at 310)
- `src/automana/core/services/yugioh_catalog/ygjson_service.py` (a new migration service next to `ingest_printings`, 276)
- `src/automana/core/services/yugioh_catalog/ygjson_release.py` and
  `src/automana/core/repositories/app_integration/ygjson/ygjson_api_repository.py` (fetch `Ids.json` on demand)
- `src/automana/core/repositories/yugioh_catalog/ingest_repository.py` (a repository method for the rewrite; the
  `RETIRE_KEEPERS` and tier code at 276-343 and 596-609 are the models)
- a migration that changes `tr_print_card_immutable` for the card move ("A print that moves to another card")
- a new migration if the rename ships as one, or a `SECURITY DEFINER` function (item 6). Give it a fresh timestamp, after
  `V20261126120259__retire_unused_tables.sql`, the newest on `origin/main`: dev runs Flyway with `outOfOrder=false`
  (`CHANGELOG.md:5201`), so a lower one is never applied
- `docs/pipelines/YGJSON_PIPELINE.md` (its release numbers are 0.2.0's)

### How to test it

- Unit, pure: a function from `Ids.json` data and stored `(printing_id, v)` pairs to the moves. Cases: `id` hit (a
  0.3.0 value, no move), `key` hit (a 0.2.0 readable id), `formerIds` hit, retired with one live successor (move),
  retired with two (kept, counted), retired with none (kept, counted), a chain through a retired id. The print id of a
  move is a UUID in every case (a readable `v` never reaches `uuid.UUID(...)`). One test per many-to-one case of item 4:
  two stored printings with one target (the `key` match keeps it, else the same edition, else the smallest id; the other
  is untouched), two stored prints with one target (the `key` match keeps it, else the one in the target's set, else the
  smallest `print_id`; the other and its printings are not renamed), a print whose card changed (not renamed, its
  printings untouched, no trigger fires). **The 25LP case:** two stored prints of `25LP-EN000` secret rare, neither
  matching the target's `key`, one under `wcs-2025-limited-pack` with the smaller `print_id` and one under
  `limited-pack-world-championship-2025`, the target's set. Assert that the one under the target's set keeps the print
  id, and that the other and its printing stay under their old ids. **The MAMS case:** two stored prints `MAMS-EN114`
  and `MAMS-EN117`, each with an `en:unlimited` printing, both resolving to one print and one `en:first` printing.
  Assert that the print of `MAMS-EN114` is the keeper, that its printing (not the smaller-id `MAMS-EN117` one) is the
  keeper, that `MAMS-EN117`'s print and printing stay under their old ids, and that no unique key is violated after the
  migration or after the load. Also assert the order: with both stored `SOD-EN049` prints moved, no keeper is chosen for
  their targets.
- Integration, with a database seeded in the 0.2.0 shape: print rows with `uuid5("print:<readable key>")` ids, printings
  with `uuid5("printing:<readable key>")` ids, ref 97 values that are readable keys, a collection row, an alert, a
  listing, a price in each tier, and a sealed-contents edge. Run the migration and assert: every renamed printing and print id
  is the one `Ids.json` names; every user row of a renamed printing still points at a live printing (same row count) and
  the tiers moved; the printings left alone are exactly those of item 4, with their user rows where item 4 says; a second
  run does nothing; then load the 0.3.0-shaped fixture and assert it creates a printing only for the ones left alone
  and for ones new to the release, retires only what item 4 lists, and leaves every print the release names under the
  set the release gives it (a keeper taken from a retired set fails this). Load it again with one print moved to another
  set under the same UUID, and assert the print's `set_id` follows (item 3). Run the rename as `app_celery` once
  (item 6). Add a check that fails when a column that holds a printing id, with or without a foreign key (item 5), is
  neither handled by the rename nor by `RETIRE_KEEPERS`.
- The card move: the test in "A print that moves to another card".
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
key, sealed `cards` entries by readable key, no `key`/`printKey`. With it neither problem above can show in a test, and
`print_id = printing["print"]` (Part 1, item 3) would stage a readable string into a `uuid` column. Rekey it to the
0.3.0 shape: UUID print ids (`id` is `<print uuid>:en:<edition>`, `print` the print's UUID, `key` the readable id,
`printKey` the print's readable key), sealed `cards` entries by print UUID, and a small `Ids.json` (a live printing, one
with `formerIds`, a retired one with a successor, a retired one with none, and the many-to-one cases of Part 1 item 4),
and a second release in which one print moves to another card under the same UUID (the card-move test of Part 1).
Provide **both shapes**: the 0.3.0 one (no `uuid`) and the 0.4.0 one (a `uuid` on every set, card, archetype, sealed
product and printing, and an `oracleId`), because `latest` may be either and a load must pass on both. A test that loads
the 0.4.0 fixture with one wrong `uuid` expects the failure; the same wrong value cannot exist in the 0.3.0 one. Keep the
fixtures English-only; the languages handoff adds a French printing.

Files: `tests/fixtures/ygjson/dist/` (add `Ids.json`), `tests/integration/services/yugioh_catalog/ygjson_fixture.py`,
`conftest.py`, and every reader of the fixture: `tests/unit/core/services/yugioh_catalog/test_ygjson_build.py`,
`test_ygjson_sealed.py`, `test_ygjson_service.py`, `test_ygjson_set_art.py`, `test_ygjson_legality.py`, the integration
tests `test_ygjson_load.py`, `test_ygjson_retire.py`, `test_ygjson_price_retired.py`, `test_ygjson_variant_load.py`, and
`tests/integration/repositories/test_tcgplayer_history_worklists.py`. Test: the existing suite passes on the new
fixtures, with the ids in its assertions changed to the UUID ones.

## What the `uuid` check catches

Once a release with `uuid` fields (0.4.0 or later) is loaded, the importer compares each set's, card's and archetype's
`uuid` with its derivation (`uuid5(NS, "set:<slug>")` and so on).

**A rename does not trip the check.** ygjson keeps a set's or archetype's slug through a rename. The old ledger entry
stays live and takes the new name, and the new slug gets no entry. The pipeline then runs again so the data carries the
old slug (in the ygjson repository: `reconcile_slugs`, `tools/reconcile.py:240-249`, and `tools/ids.py:444-456`). The
`uuid` is minted once as `uuid5` of that kept slug and never changed (`stamp_uuids`, `tools/reconcile.py:311-318`). In
0.5.0 every set's, card's, archetype's and sealed product's `uuid` equals `uuid5` of its id, the retired ones included.
So after a rename AutoMana sees the same slug and `uuid`, with a new name.

**A merge does not trip it either.** When two records become one, ygjson retires one id and lists the survivor in its
`successors`. The 0.3.0 and 0.5.0 ledgers have one such set, `wcs-2025-limited-pack` (successor
`limited-pack-world-championship-2025`), and one such archetype, `supports-archetypes-power-patron` (successor
`power-patron`).

**So the check fires only on a defect in ygjson's data.** When it does, fail the load with both values and report it to
ygjson's owner. Do not work around it in AutoMana. The languages handoff refers to this section.

## What done means

- The probe's result is recorded in the issue; if it showed 0.2.0 ids, the migration ran on a rehearsal copy and then
  on production, with its counts.
- A load of the latest release succeeds: no `ReleaseShrankError`, no `YgjsonMappingError` in `ingest_contents`, no
  printing or user row lost.
- The fixtures have both shapes of Part 3 (0.3.0, and 0.4.0 with `uuid`) and the tests above pass.
- The card move ("A print that moves to another card") is deployed with item 3's UUID print ids, not after them.
- It is deployed, with 3670, before ygjson v0.5.0 is released (main already holds it; the weekly refresh releases it),
  and the owner has told the ygjson session so. ygjson's pull request 42 is already merged, so nothing in ygjson waits
  for this: deploy before the refresh releases 0.5.0.
