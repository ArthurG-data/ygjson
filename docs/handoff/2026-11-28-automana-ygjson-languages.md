# Handoff to AutoMana: ygjson's languages, card text, oracles and UUIDs

For the session working in the AutoMana repository. It is the second handoff. The first one,
`2026-11-28-automana-skip-non-english-printings.md` (AutoMana issue 3670, still open), makes the importer skip printings
that are not English. This one makes AutoMana use them. It has four parts: the importer, the API, the view and the UI.
Read it all before you start. Each part says what to change, the files, and how to test it. The owner decides whether
each part becomes an AutoMana issue.

Every AutoMana path and line below is on `origin/main` at commit `55e9f1ffe`. Read it with
`git show origin/main:<path>`; a line number may have moved.

## Why

ygjson 0.5.0 (pull request 42 in the ygjson repository, held until 3670 is deployed) adds:

- printings in French, German, Italian, Spanish and Portuguese (`fr`, `de`, `it`, `es`, `pt`), 254,007 of them next to
  63,307 English ones;
- a card's `text` (its effect, and `pendulumEffect` on a Pendulum monster) in ten languages;
- a `uuid` on every set, card, archetype, sealed product and printing, and an `oracleId` on every card and printing;
- `Ids.json`, which lists every UUID and every id the data has ever used.

After 3670, AutoMana ignores all of it. The goal here is that AutoMana shows a printing's language, lets a visitor
filter by it, stores ygjson's UUIDs as its own ids, and accepts them on its API.

## The order

1. 3670's skip is deployed. ygjson's 0.5.0 stays unmerged until the owner says so.
2. **Importer.** It comes first. It stores languages only when a setting is on (see below), so it can be merged and
   deployed with the setting off, which behaves as 3670's skip does.
3. **View**, then **API**, then **UI**, each deployed in turn. All three work on English-only data, so they can ship
   before any French printing is stored.
4. Turn the setting on. This is the moment 3670's skip is lifted: it is lifted only once the importer stores
   languages, the view ranks English first and the API and UI can show them. Lifting it earlier shows a French
   printing as a card's tile (the view's `rep` picks it), counts it in coverage metrics (`is_default_lang`), and gives
   the print table rows nobody can filter.
5. Tell the ygjson session when step 4 is done. After that, ygjson's pull request 42 can merge and its weekly refresh
   releases 0.5.0.

Suggested setting: `YGJSON_IMPORT_LANGUAGES`, read by `ingest_printings`; off keeps 3670's skip and its
`skipped_languages` count, on writes every printing whose language the catalogue has in `card_catalog.language_ref`.
If the owner would rather not have a flag, the importer, the view and the UI can instead ship as one release; the
order inside it is the same.

## What ygjson 0.5.0 holds (the facts all four parts use)

- **Printing id:** `<print uuid>:<language>:<edition>` (`0000cab0-1cf8-57e2-b855-9cdaa0c286ec:de:first`). The printing's
  `uuid` is `uuid5(YGJSON_NAMESPACE, "printing:<printing id>")`, and `YGJSON_NAMESPACE` is
  `uuid5(NAMESPACE_URL, "https://github.com/ArthurG-data/ygjson")`, the namespace AutoMana already uses
  (`ygjson_build.py:26`).
- **A print is shared by its languages.** All six languages' printings of a print carry the same `print` UUID. The print's
  own `number` and `region` are the English ones. A French printing has its own `number` (`LOB-FR001`) and `region`
  (`FR`) and no TCGplayer ids or price. A print can have no English printing at all (144 do); then its `source` is
  `ygojson` or `yugipedia` and its `number` is its first language's.
- **`Ids.json`** is `{"meta", "data"}`, and `data` has one object per kind: `prints`, `printings`, `cards`, `sets`,
  `archetypes`, `sealed`, `oracles`. An entry is `{"id", "key", "status", "successors", ...}`; a print has
  `formerKeys`, a printing `formerIds`, and a printing's entry also has its `uuid`.
- **`oracleId`** is a UUID on each card and printing. One oracle holds one card today (`oracles` lists the card ids).
- **Card `text`:** `{"en": {"effect", "pendulumEffect"?}, "fr": {...}, ...}`, never an empty string. An entry may carry
  `"source": "yugipedia"`.
- The ids AutoMana computes today already equal ygjson's UUIDs. Checked on the 0.3.0 files: `uuid5(NS, "set:<slug>")`
  equals every set's `uuid` (1,066 of 1,066), `uuid5(NS, "card:<id>")` every card's (14,708 of 14,708),
  `uuid5(NS, "archetype:<slug>")` every archetype's (913 of 913), and `uuid5(NS, "printing:<printing id>")` every
  printing's (63,307 of 63,307). **A print is the exception:** AutoMana's `print_id` is `uuid5(NS, "print:<print uuid>")`
  (`ygjson_build.py:86-89`), which is not the print's UUID.

## Part 1: the importer

### What to change

1. **Read the UUID, do not compute it.** In `ygjson_build.py` the id helpers (`set_id`, `card_id`, `print_id`,
   `printing_id`, `archetype_id`, lines 78-98) hash the id string. Make the build functions take each record's `uuid`
   instead (`entry["uuid"]` for sets, cards and archetypes; the print's own id for a print, since a print's `id` is its
   UUID; `printing["uuid"]` for a printing). Why: a ygjson set or archetype that is renamed keeps its `uuid`, but
   `uuid5("set:<new slug>")` would be a different id and fork the set. Keep a check that fails the load when a
   printing's `uuid` is not the uuid5 of its id (it is today, for every record), so a mistake in either project shows at once.
   Keep `NAMESPACE` for the illustration ids (`illustration_id`, line 101), which ygjson does not give a UUID.
2. **Stop hashing prints.** `print_id` becomes the print's UUID (`printing["print"]`), `ygjson_build.py:304`. This
   changes a stored id, so it needs the migration in "Migrating the stored ids" below.
3. **Lift the skip** (3670's `if printing.get("language") != LANGUAGE` check, `ygjson_build.py:290`, and the matching
   ones in `print_editions`, line 165, and `card_art_wants`, `ygjson_service.py:508`) when the setting is on. Map
   `printing["language"]` through `language_code` (line 105) into `rows.printings` (line 311, which writes the constant
   `LANGUAGE` today). The language must have a row in `card_catalog.language_ref`; the staging step already fails with
   `missing_language_sql("tmp_printing")` (`ingest_repository.py:102`) when a code is not seeded, so seed `fr`, `de`,
   `it`, `es` and `pt` first. Check that they are.
4. **A printing's own number and region.** `build_printing_rows` writes a print "from the first printing (in key order)
   that names it" (`ygjson_build.py:305-309`) with that printing's `number` and `region`. Key order puts
   `<uuid>:de:first` before `<uuid>:en:first`, so with languages on, the print would take the German number. Write the
   print from its English printing when it has one, else from its first language in the order `de`, `es`, `fr`, `it`,
   `pt`, as ygjson does. Add `set_number` and `region_code` columns to `yugioh_catalog.printing` (null for an English
   printing, whose number is the print's) and write them for the other languages. The view then reads
   `COALESCE(pr.set_number, p.set_number)`. A print with no English printing still needs a `print` row: take its
   `number`, `region` and `source` from that first language.
5. **Card text.** `build_card_rows` (line 221) says "No effect text" and `ingest_repository.py:222` leaves the effect
   columns "to the text loader", which does not exist. `yugioh_catalog.card_translation` already has `effect` and
   `pendulum_effect` (migration `V20261028003059__yugioh_catalog.sql:184-185`). Add them to the `tmp_card_translation`
   staging (`ingest_repository.py:62`) from `card["text"][lang]`, and to the upsert at lines 223-229 (its `WHERE ... IS
   DISTINCT FROM` must compare them). A language with a name and no text keeps a null effect. Do not write the
   `source` flag unless you want to show where a text came from.
6. **Oracle.** Add `oracle_id uuid` to `yugioh_catalog.card` and write `card["oracleId"]` in `build_card_rows`
   (line 232). Index it (not unique: two cards can share an oracle later). A printing's `oracleId` is its card's; do not
   store it twice.
7. **Download `Ids.json`.** `ygjson_release.py:12-31` lists six stems and `ygjson_api_repository.py` fetches them. Add
   `IDS_STEM = "Ids"`, put it in `RELEASE_STEMS` and `CATALOG_STEMS` (its `data` is an object of objects) and in the
   `key_names`. The migration step below reads it.
8. **Log it.** Extend `ingest_printings`' `logger.info("ygjson_printings_ingested", ...)` (`ygjson_service.py:303`) with
   the number of printings per language.
9. **Mind the guards.** `MAX_REMOVED = 500` (`ingest_repository.py:343`) fails a release that retires more printings
   or product links than that. The first load with languages retires nothing, so it should not trip; the id migration
   below must not either.

Prices: TCGplayer sells English only, so `tmp_external_id` rows with ref 4 exist for English printings only, and a
French printing has no price. Nothing else needs to change for that; the grid shows no price for it (Part 4).

### Migrating the stored ids

What AutoMana stored from 0.3.0 is: `yugioh_catalog.printing.printing_id`, which equals the 0.5.0 UUID, and a
`card_external_identifier` row with ref 97 (`YGJSON_PRINTING_ID_REF`, line 35) holding the printing id string
`<print uuid>:en:<edition>`. So:

- **Printings, cards, sets, archetypes need no rewrite.** Their stored ids equal the UUIDs. The importer's new check
  proves it on the first load. A set or archetype whose `uuid` is not `uuid5(NS, "<kind>:<slug>")` (none today, but a
  rename makes one) is the only case that needs a rewrite, and the load should fail with the slug and both ids
  rather than create a second row.
- **Prints do.** Each stored `print_id` is `uuid5(NS, "print:<print uuid>")` and must become `<print uuid>`. The
  print's UUID is already stored: it is the first segment of the ref 97 value of any of its printings
  (`split_part(value, ':', 1)::uuid`). Write one migration that, in one transaction, for each print inserts the new
  row (copying the others' columns), repoints its printings (`UPDATE yugioh_catalog.printing SET print_id`), and
  deletes the old row. Order matters: `printing.print_id` has a plain foreign key (`V20261028003059__yugioh_catalog.sql:275`)
  and there is a trigger on `printing` (line 301) that checks the card. Find every other holder of a print id with
  `pg_constraint`, as `tests/integration/services/yugioh_catalog/test_ygjson_retire.py` does for printings, and the
  views and routes that take one (`/prints/{print_id}/prices`, `card_repository.py:158-165`; the
  `copy_for_sale` view, `V20261106173325__copy_for_sale_yugioh_riftbound.sql:83`). A print id a visitor bookmarked
  changes, so say so in the release notes, or keep a small `old_print_id -> print_id` table the route consults for a
  release.
- **The ledger, for ids that are not live.** A 0.3.0 id can be retired since: ygjson never reuses one, and `Ids.json`
  says what replaced it. This is what `formerKeys` and `formerIds` are for, and what `ingest_repository.py:297-322`
  (`_STAGE_PRICE_MERGE`) approximates today by matching print and language. Replace that heuristic with the ledger.
  For each stored printing, take its ref 97 value `v` and resolve it in `Ids.json` `data.printings` as ygjson's README
  says: the entry whose `id` is `v`, else whose `key` is `v`, else whose `formerIds` holds `v`; of several, the `live`
  one; if the entry is `retired`, follow `successors`, through retired ones too, to the live ids. Exactly one live id:
  that printing is what it became, so move the stored printing's history, products, user rows and listings to the
  printing whose id is that entry's `uuid` (the existing price-merge and `printing_reroll_queue` steps do the move; they
  only need the target from the ledger). Several or none: the data cannot tell which printing it was, so keep the
  stored one, count it, and log it for the owner, which is what the retire step does today for a held printing. Do
  the same for prints with `data.prints` and `formerKeys`, using the print UUID from the same ref 97 value.
  A ref 97 value that is a pre-0.3.0 readable key resolves the same way (it is a `key` or a `formerIds` entry).
- Run the ledger step before `_STAGE_ABSENT` (`ingest_repository.py:268`) so a printing that moved is not counted as
  absent and retired.

### Files

- `src/automana/core/services/yugioh_catalog/ygjson_build.py` (ids 74-98, `build_card_rows` 221, `build_printing_rows` 273)
- `src/automana/core/services/yugioh_catalog/ygjson_service.py` (`ingest_cards` 241, `ingest_printings` 276,
  `ingest_contents` 355-385, `card_art_wants` 499)
- `src/automana/core/services/yugioh_catalog/ygjson_release.py` (stems, 12-31)
- `src/automana/core/repositories/app_integration/ygjson/ygjson_api_repository.py` (nothing but the stem list, if the
  base class fetches by stem)
- `src/automana/core/repositories/yugioh_catalog/ingest_repository.py` (staging 46-76, card text 222-229, retire and
  merge 268-343, identifier check 469-480, `upsert_printings` 573)
- a new migration: `card.oracle_id`, `printing.set_number` and `region_code`, the print id rewrite
- `src/automana/database/SQL/schemas/core/` mirror of the tables, as the migrations say they are mirrored
- `docs/pipelines/YGJSON_PIPELINE.md`

### How to test it

- `tests/unit/core/services/yugioh_catalog/test_ygjson_build.py`: with languages on, a `fr` printing of an English
  print gives a printing row with `language_code` `fr`, its own number and region, and no new print row; the print row
  keeps the English number (key order puts `de` first, so test that case); a print with no English printing is
  written from its first language; every id equals the record's `uuid`; a mismatched `uuid` raises. With languages
  off, 3670's tests still pass.
- Card text: a card with `text` in two languages gives two `card_translation` rows with their effects; a Pendulum
  card gives `pendulum_effect`; a language with a name and no text gives a null effect.
- The ledger step: a pure function that takes `Ids.json` data and the stored `(printing_id, ref 97 value)` pairs and
  returns the moves. Cases: live id (no move), `formerIds` hit, retired with one live successor (move), retired with
  two (no move, counted), retired with none (no move, counted), a successor chain through a retired id.
- `tests/fixtures/ygjson/dist/` holds English files only: add a `uuid` and `oracleId` to each record, one `fr` printing
  with its own number, card `text`, one retired printing and an `Ids.json`.
- `tests/integration/services/yugioh_catalog/test_ygjson_load.py` and `test_ygjson_retire.py`: load the fixture twice
  (the second run writes nothing), then a release in which a printing is retired with a successor, and assert its
  price rows moved. A migration test: seed a database with `uuid5("print:...")` print ids, run the rewrite, assert
  every printing still joins to a print, no print id is left that is not a UUID of a ref 97 value, and
  `test_yugioh_catalog_spine.py` passes.
- Run `pytest tests/unit/core/services/yugioh_catalog` and, if your environment can, the integration tests under
  `tests/integration/services/yugioh_catalog/`.

## Part 2: the API

### What to change

1. **Accept a ygjson UUID.** Most lookups already take a UUID, and a ygjson card UUID is already AutoMana's card id, so
   `GET /ygo/card-reference/{id}` (`api/routers/ygo/card_reference.py:215-238`, which reads a printing id or a card id
   through `uuid_or_404`) already works with a ygjson printing or card UUID. What is missing:
   - a **print** UUID on `/{id}`: today only `/prints/{print_id}/prices` takes one (line 159). After the id rewrite in
     Part 1, make `get_card_detail` (`card_repository.py:391`, SQL at 132-137) match a print id as a third case, after
     the printing and the card, and open the print's English printing, else its first;
   - an **oracle** UUID: the same lookup by `card.oracle_id` (Part 1). It resolves to the card's representative
     printing;
   - a **set** UUID: `/sets/{slug}` and `/sets/{slug}/cards` (`set_reference.py:61-85`) take a slug through a pattern
     (`^[a-z0-9-]+$`) that also matches a UUID's characters, so a UUID today is a 404. Accept either: a value that
     parses as a UUID reads the set by `set_id`, else by slug (`_GET_SET_SQL`, `card_repository.py:84-86`). The same for
     an archetype UUID on `/archetypes/{slug}` (`archetype_reference.py:53-71`, `archetype_repository.py`);
   - a **ledger fallback** for a retired id: if the id is not live, look it up in a stored copy of `Ids.json`'s
     `successors` and answer with a redirect or the successor's data. Without it, a UUID a client stored from 0.3.0
     that has since been retired is a 404. Optional for the first release; say so in the issue.
2. **Return the new ids.** Add `uuid` (the id, so a client can see it equals ygjson's) and `oracle_id` to the card and
   print models (`core/models/yugioh_catalog/card.py`, `YugiohFacts` line 24, `YugiohPrint` line 59 and the mapping
   at 128-155), `language` to the printing (Part 3 supplies it), and the effect and pendulum effect of the printing's
   language (Part 3).
3. **A `language` filter** on `GET /ygo/card-reference/search` and `/search/meta` (`ygo_filter_params`, lines 35-54, and
   `_filters` in `services/yugioh_catalog/card_service.py:56`): `language: Optional[Literal["en","fr","de","it","es","pt"]]`.
   Add `language` to `YugiohCardFilters` (`card_repository.py:221`) as a printing-level filter (add it to
   `printing_level`, lines 254-257, so it folds to one row per card as `edition` does) and a clause in `_search_where`
   (line 277): `cs.language_code = $n::text`, next to the `edition` clause (line 305). Add `language` to the counted
   facets (`_FACETS`, line 269, and `fetch_search_facets`, line 474) so the toolbar can show a count per language.
   An unset `language` must keep today's result: one row per card, its English representative.
4. **Per-language reads.** The repository docstring says "Every read is English" (`card_repository.py:4`). The card
   page's print table (`_CARD_PRINTINGS_SQL`, lines 141-151) and a set's prints (`_SET_PRINTS_SQL`, lines 91-115) read
   every printing, so they will start returning French rows. Return `language` on each row and an optional `language`
   query parameter on `/{id}` and `/sets/{slug}/cards` that keeps one language; with none, the print table returns every
   language and the set page returns English only (see Part 3). Name autocomplete (`_LIST_NAME_SUGGESTIONS_SQL`,
   330-345) reads `rep` rows, so it stays English once `rep` does.

### Files

- `src/automana/api/routers/ygo/card_reference.py`, `set_reference.py`, `archetype_reference.py`
- `src/automana/core/services/yugioh_catalog/card_service.py` (56, 66-70, 127-217), `set_service.py`, `archetype_service.py`
- `src/automana/core/repositories/yugioh_catalog/card_repository.py`, `archetype_repository.py`
- `src/automana/core/models/yugioh_catalog/card.py`, `set.py`, `search_facets.py`
- `src/automana/api/schemas/card_search.py` if the shared search schema lists the filters

### How to test it

- `tests/integration/api/test_yugioh_catalog_api.py`: `GET /{id}` with a printing UUID, a card UUID, a print UUID and an
  oracle UUID each returns the card; a set UUID and a set slug return the same set; an unknown UUID and a malformed
  id are 404. A `language=fr` search returns French printings, one row per card, with `language` set; no `language`
  returns the same rows as before.
- `tests/unit/api/routers/test_ygo_card_reference_search_meta.py`: the new parameter is validated (`language=ja` is a
  422) and appears in the meta counts.
- `tests/integration/services/yugioh_catalog/test_card_search_fold.py`: a `language` filter folds like `edition`.

## Part 3: the underlying view

Three things change in `yugioh_catalog.card_search` and `card_catalog.v_printing_lang`.

### What to change

1. **`language_code` on `card_search`.** The view has one row per printing already, and `pr.language_id` is in its
   `base` CTE (`V20261028185220__yugioh_catalogue_views.sql:100-124`) but not selected. Add
   `l.language_code::text AS language_code` (join `card_catalog.language_ref l ON l.language_id = pr.language_id`) to
   `base` and to the final SELECT (lines 141-152), and an index `(language_code)` or `(card_id, language_code)`.
   `riftbound_catalog.card_search` is the model: `vs.language AS language_code` at
   `V20261103190824__riftbound_catalogue_views.sql:61`, selected at line 108.
2. **`rep` English first.** Today `rep_rank` orders by `edition_code <> 'first'`, `released_at DESC`, `rarity_tier DESC`,
   `set_number`, `printing_id` (lines 132-137), per card, not per language. With French printings stored, a
   French first edition printed after the English one becomes the grid tile. Riftbound's order starts
   `b.language_code <> 'en'` (`V20261103190824...sql:99`). Do the same: `ORDER BY b.language_code <> 'en',
   b.edition_code <> 'first', ...`. A card with no English printing (rare) then falls to its first other language.
   Decision for the owner, not for you: the alternative is one tile per card and language, as One Piece does
   (`V20261026124118__onepiece_card_search_first_release_per_language.sql`); it makes the grid six times larger for the
   same card, so English first is the recommendation.
3. **What else reads languages.** Four columns of `card_search` now mix languages and need a rule:
   - `print_count`, `set_count` (`per_card`, lines 125-131) count distinct prints and sets. A print that exists only
     in French (144 of them) would count; count English-bearing prints only, or count them all and say so on the card page.
   - `first_released_at` and `is_reprint` (lines 129, 151): `released_at` uses the printing's language set release
     (`COALESCE(st.release_date, st_en.release_date, ...)`, line 99), so a French printing released a year after the
     English one is a "reprint" by MTG's rule. Compute both over English printings (`WHERE language_code = 'en'`
     inside `per_card`), or the French rows will all be reprints.
   - `set_number` and `number_sort` come from the print (lines 75-76): read the printing's own, `COALESCE(pr.set_number,
     p.set_number)` (Part 1), or a French row shows the English number. `region_code` the same.
   - `effect` and `pendulum_effect` (line 93, and `v_card_detail` lines 270, 289-292): the rule is "English, else the
     printing's language". With text stored in six languages, a French printing should show French text. Change the CASE
     to the printing's language first, else English; the English representative is unchanged.
   - `name` stays English (`COALESCE(ct_en.name, ct.name)`, line 86): ygjson gives every card an English name. `names`
     (line 47) already lists every language, so a search by a French name finds the card.
   - `v_joined_set_materialized` (lines 172-204) counts `printing_count` and `print_count` over `card_search`: a set's
     `printing_count` will be six times larger; filter to English or add a column per language, whichever the set page
     wants. Its `card_key_art_uri` picks the best `image_url` over all printings, which stay the card's picture.
4. **Rebuild order.** `v_joined_set_materialized`, `v_card_detail` and `archetype_search` read `card_search` ("drop them
   first to change it", line 38). The migration drops the three and the matview, recreates all four in order with their
   indexes, grants and `refresh_card_search()` (lines 367-390), and refreshes. Name it with the next timestamp after
   `V20261106173325`. Mirror it into `schemas/core/23_yugioh_catalog_views.sql`.
5. **`v_printing_lang`.** Its Yu-Gi-Oh! arm marks every printing `is_default_lang = true`. The current definition is not
   the one `V20261028003102__yugioh_views.sql:163-182` makes: `V20261102135451__riftbound_views.sql:188-212` replaced
   it with five arms (mirrored in `schemas/core/23_cross_game_views.sql:517-541`), so the new migration must
   `CREATE OR REPLACE` that five-arm definition and change only the Yu-Gi-Oh! arm to
   `(p.language_id = card_catalog.default_language_id()) AS is_default_lang`, the MTG arm's rule. Columns do not change,
   so the views that read it are untouched. Who reads `is_default_lang`: the `*_default_lang` price views
   (`V20261002190602__price_lang_views_use_printing_lang.sql:40-75`), `snapshot_repository.py:75,121,145` and the coverage
   denominator at `pricing_metrics_repository.py:707`. Counting every French printing in that denominator would make
   price coverage look like it fell by 80% when the French ones can never be priced. Do this in the same
   migration as the view, so the two never disagree.

### Files

- a new migration under `src/automana/database/SQL/migrations/core/` (the view and `v_printing_lang` can be one or two)
- `src/automana/database/SQL/schemas/core/23_yugioh_catalog_views.sql` and `23_cross_game_views.sql` (the mirrors)
- the originals to start from: `V20261028185220__yugioh_catalogue_views.sql` (`card_search`), `V20261028003102__yugioh_views.sql`
  (`v_printing_lang`, superseded by `V20261102135451__riftbound_views.sql`), `V20261103190824__riftbound_catalogue_views.sql`
  (the model)
- `src/automana/core/services/yugioh_catalog/card_search_refresh_service.py` (nothing to change if it only calls the
  procedure)

### How to test it

- `tests/integration/services/yugioh_catalog/test_catalogue_views.py` and `test_card_search_fold.py`: seed a card with
  an English printing and a later French printing; assert `rep` is on the English row, the French row has
  `language_code = 'fr'`, `is_reprint` is false for both, `print_count` counts the print once, the French row has its own
  number and its own text, and `names` still finds the card by its French name. Seed a card with only a French printing:
  its French row is `rep`.
- `tests/integration/database/test_yugioh_catalog_spine.py` and `tests/unit/core/repositories/test_metric_language_denominators.py`:
  a French printing has `is_default_lang = false`, an English one `true`, and the other games' arms are unchanged.
  `tests/integration/database/test_pricing_metrics_freshness.py` still passes.
- The migration on a copy of the production data: row counts of `card_search` before (one per English printing) and after
  loading languages; `EXPLAIN` of the grid query and the set page query to see the new index is used.

## Part 4: the UI

### What to change

1. **Show a printing's language.** Add `language: string` to the printing and print types (`features/yugioh/types.ts`,
   `YugiohFacts` around lines 34-37, `YugiohEditionPrice` 60-70, `YugiohPrint` 72-87, the set page row 146-167). Show it:
   - on the card page's print table (`components/YugiohPrintTable.tsx`): a language column after the number, or a flag
     chip in the number cell. `editionColumns` (line 22) builds one column per edition across all prints; with six
     languages group the rows by language first (one table per language, or a language filter above one table), so a
     row is still one print;
   - on a grid tile and a list row (`YugiohCardTile.tsx`, `YugiohSearchResultsList.tsx`) only when the search is filtered
     to a language other than English, as the tile shows the card's English representative otherwise;
   - a French printing has no price: show a dash, as a print with no edition does (`YugiohPrintTable.tsx` line 57-70),
     not zero.
   The word "language" already means the interface language in this code (`i18n/french.ts`, `YugiohFrench.test.tsx`,
   `t.ts`); call the new field `printing language` or `card language` in code and copy so the two are not mixed up.
2. **Filter by language.** Add a `language` facet:
   - the URL's `YugiohUrlSearch` and `yugiohParams` (`features/yugioh/searchFacets.tsx:71-112`) get
     `language?: string`, validated against `en|fr|de|it|es|pt`, as `edition` is (`EDITION_PICKS`, lines 63-64, 109);
   - the facet groups (lines 153-185), `clearAll` (230) and `case` (220) get an entry, with a count from the meta
     endpoint (`YugiohSearchMeta`, `types.ts:226`);
   - `YugiohSearchParams` (`types.ts:263`) and `fetchYugiohCardSearch`/`yugiohSearchMetaQueryOptions` (`api.ts:39-62`)
     pass it to Part 2's parameter;
   - the Filters sheet in `YugiohSearchView.tsx` shows it next to Edition; the default is "any language", which is the
     English-representative grid;
   - the card page's print table gets the same filter, kept in component state or the URL.
3. **The set page** (`routes/ygo.sets.$slug.tsx`) lists a set's prints with their editions folded. Keep it English by
   default (Part 2's `language` parameter) and let it switch language, because a set's French release has its own
   numbers. A set's release in another language (`releases` in `AllSets.json`) already lands as a set translation, so
   the set page header can show a French name.
4. **Strings.** Add the language names and the facet label to the `yugioh` namespace in both interface languages
   (`i18n/namespaces.ts`, `i18n/resources.ts`, `i18n/french.ts`).

### Files

- `src/frontend/src/features/yugioh/types.ts`, `api.ts`, `searchFacets.tsx`, `number.ts`, `t.ts`
- `src/frontend/src/features/yugioh/components/YugiohPrintTable.tsx`, `YugiohCardTile.tsx`, `YugiohSearchResultsList.tsx`,
  `YugiohSearchView.tsx`, `YugiohCardDetailView.tsx`
- `src/frontend/src/routes/search.tsx` (the `ygo` case, line 225 and the URL schema), `ygo.cards.$id.tsx`, `ygo.sets.$slug.tsx`
- `src/frontend/src/i18n/namespaces.ts`, `resources.ts`, `french.ts`
- `src/frontend/src/mocks/handlers.ts` and `features/yugioh/__tests__/fixtures.ts` (the mocks)

### How to test it

- Unit: `features/yugioh/__tests__/searchFacets.test.ts` and `searchFacetCounts.test.ts` (the `language` param is
  parsed, a bad value is dropped, the counts are read); `api.test.ts` (the parameter is sent).
- Component: `YugiohSearchView.test.tsx` (picking a language changes the request and the grid),
  `YugiohCardDetailView.test.tsx` (the print table shows a language and a dash for a French price, and its filter hides
  other languages), `YugiohFrench.test.tsx` (the new strings exist in French).
- `src/frontend/src/routes/__tests__/search.yugioh.test.tsx`: a `?language=fr` URL round-trips.
- By hand, against a database that holds languages: the grid with no filter looks as it does now; `language=fr` shows
  French tiles; a card page shows its French printings; nothing shows a French price.

## What done means

- Part 1 is merged and deployed with the setting off, and a database that was loaded with 0.3.0 migrates cleanly: the
  prints carry their UUIDs, the ledger step reports its moves, no stored printing is retired by mistake.
- Parts 3, 2 and 4 are deployed.
- The setting is on, the first load with 0.5.0 stored the languages (the log line from item 8 shows the counts), and
  the grid, search, card page and set page behave as above.
- The owner has told the ygjson session, which then merges pull request 42.
