# Handoff to AutoMana: ygjson's languages, card text, oracles and UUIDs

For the session working in the AutoMana repository. It is the third of three handoffs, and it builds on the other two:

1. `2026-11-28-automana-read-0.3.0.md`: read ygjson 0.3.0 and later (the id migration, sealed contents, the fixtures);
2. `2026-11-28-automana-skip-non-english-printings.md` (AutoMana issue 3670, still open): skip printings that are not
   English.

This one makes AutoMana use the languages. It has four parts: the importer, the API, the view and the UI. Read it all
before you start. Each part says what to change, the files, and how to test it. The owner decides whether each part
becomes an AutoMana issue.

Every AutoMana path and line below is on `origin/main` at commit `55e9f1ffe`. Read it with
`git show origin/main:<path>`; a line number may have moved.

## Why

ygjson 0.5.0 (pull request 42 in the ygjson repository, merged: main already holds it, and the weekly refresh releases
it; 3670 and the read-0.3.0 change must be deployed before ygjson v0.5.0 is released) adds:

- printings in French, German, Italian, Spanish and Portuguese (`fr`, `de`, `it`, `es`, `pt`), 254,004 of them next to
  63,307 English ones;
- a card's `text` (its effect, and `pendulumEffect` on a Pendulum monster) in ten languages;
- a `uuid` on every set, card, archetype, sealed product and printing, and an `oracleId` on every card and printing;
- `Ids.json`, which lists every UUID and every id the data has ever used.

After 3670, AutoMana ignores the languages and the text. The goal here is that AutoMana shows a printing's language,
lets a visitor filter by it, stores the card text and oracle, and accepts ygjson's UUIDs on its API. (Storing ygjson's
UUIDs as AutoMana's own ids, and migrating the ids AutoMana stored from 0.2.0, is the read-0.3.0 handoff.)

## The order

0. **Before this handoff:** the read-0.3.0 handoff and 3670 are both deployed, before ygjson v0.5.0 is released (pull
   request 42 has merged, main already holds 0.5.0, and the weekly refresh releases it). Everything below assumes
   AutoMana already reads UUID-keyed printings and skips the non-English ones.
1. **Importer.** It comes first. It stores languages only when a setting is on (see below), so it can be merged and
   deployed with the setting off, which behaves as 3670's skip does.
2. **View**, then **API**, then **UI**, each deployed in turn. All three work on English-only data, so they can ship
   before any French printing is stored.
3. Turn the setting on. This is the moment 3670's skip is lifted: it is lifted only once the importer stores
   languages, the view ranks English first and the API and UI can show them. Lifting it earlier shows a French
   printing as a card's tile (the view's `rep` picks it), counts it in coverage metrics (`is_default_lang`), and gives
   the print table rows nobody can filter.
4. Tell the ygjson session when step 3 is done, for its records. Nothing in ygjson waits for it.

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
  own `number` and `region` are the English ones. A non-English printing has its own `number` (`LOB-FR001`) and `region`,
  and no TCGplayer ids or price. Region codes are not the language codes: French is `FR` (and the older `F`), Spanish `SP`
  (and `S`; 85 Spanish printings say `EN`), German `DE` (older `G`), Italian `IT` (older `I`), Portuguese `PT` (older `P`),
  and 16 printings of 4 prints have none (three token cards in each of the five languages, and `PMT-015` in `pt`). Store the code as given; do not derive the language from it.
- **`language: "en"` is not only English.** 456 Portuguese printings of YGOPRODeck's 13 "OTS Tournament Pack 7–19
  (POR)" sets (region `PT`), the 2 Spanish Falsebound Kingdom promos `TFK-SP001` and `TFK-SP002` (region `SP`) and 10
  promos numbered `JP` carry `language: "en"`. They predate 0.5.0 (0.3.0 has them as English printings too), because
  YGOPRODeck lists them as English prints; folding the (POR) sets into `pt` is later ygjson work. Store `language` as
  ygjson gives it, and do not "correct" these from their region, for the reason above.
- **A print can have no English printing** (141 do). Its printings' `source` is `ygojson` (203 printings; the schema
  also allows `yugipedia`, which no ygjson stage mints: Yugipedia's set card lists only add languages to existing
  prints). Its print number is the number of its first language in the order `de`, `es`, `fr`, `it`, `pt` **when it is
  born**; it does not change when another source later adds a language. The authoritative print number is the third
  segment of any printing's `printKey` (`<set>:<card>:<number>:<rarity>`), so read it from there, not from the first
  language's `number` and not from the order.
- **`Ids.json`** is described in the read-0.3.0 handoff (its shape, its size, how to resolve an id). This handoff needs it
  only for the retired-id fallback in Part 2.
- **`oracleId`** is a UUID on each card and printing. One oracle holds one card today (`oracles` lists the card ids).
- **Card `text`:** `{"en": {"effect", "pendulumEffect"?}, "fr": {...}, ...}`, never an empty string. An entry may carry
  `"source": "yugipedia"`.
## Part 1: the importer

### What to change

1. **Ids.** Done by the read-0.3.0 handoff: a print's id is its UUID, a printing's is `uuid5(NS, "printing:<id>")`, which
   is the printing's `uuid` (checked on 0.5.0's files for every English printing; sets, cards and archetypes hash their
   unchanged slug or card id to their `uuid`). Keep the derivations, and keep a check that fails the load when they
   differ, only where the record has a `uuid` (0.4.0 and later; 0.3.0 has none). A rename does not trip it: ygjson keeps
   a set's or archetype's slug through a rename, and its `uuid` is `uuid5` of that slug. The check fires only on a
   defect in ygjson's data; see "What the `uuid` check catches" in the read-0.3.0 handoff. `NAMESPACE` stays for
   `illustration_id` (line 101).
2. **The new `source` values.** The 203 printings of the 141 prints with no English printing have `source: "ygojson"`
   (the schema also allows `"yugipedia"`, which none has today). `PRINT_SOURCES` (`ygjson_build.py:60`) maps `ygoprodeck` and `tcgplayer` only, so
   the load raises at lines 299-301, and `print.source` and `printing.source` are `CHECK (source IN ('ygjson', 'tcgplayer'))`
   (`V20261028003059__yugioh_catalog.sql:221, 279`), which would refuse them. Map `ygojson` and `yugipedia` (to `ygjson` and
   `yugipedia`) and widen both CHECKs in the migration. A printing with no `source` field comes from YGOPRODeck, as today.
3. **Lift the skip** (3670's `if printing.get("language") != LANGUAGE` check, `ygjson_build.py:290`, and the one in
   `card_art_wants`, `ygjson_service.py:508`) when the setting is on. **Keep the skip in `print_editions`** (line 165):
   `_card_printing` always names the English printing (`:{LANGUAGE}:`, `ygjson_sealed.py:95`), so counting a French
   printing's edition would change the default edition of 367 prints (22 of them named by sealed products), and their contents
   edges would point at English printings that do not exist. Map
   `printing["language"]` through `language_code` (line 105) into `rows.printings` (line 311, which writes the constant
   `LANGUAGE` today). The language must have a row in `card_catalog.language_ref`; the staging step already fails with
   `missing_language_sql("tmp_printing")` (`ingest_repository.py:102`) when a code is not seeded, so seed `fr`, `de`,
   `it`, `es` and `pt` first. Check that they are.
4. **A printing's own number and region.** `build_printing_rows` writes a print "from the first printing (in key order)
   that names it" (`ygjson_build.py:305-309`) with that printing's `number` and `region`. Key order puts
   `<uuid>:de:first` before `<uuid>:en:first`, so with languages on, the print would take the German number. (3670 skips
   the other languages before that block, so it cannot happen until the skip is lifted.) Write the print from its English
   printing when it has one. A print with none takes its number from the third segment of its printings' `printKey` (all of its printings agree on
   it), its `region` from the printing whose own `number` equals that number (the number's region: `ROD-DE003` is `DE`), and
   its `source` from that same printing (`ygojson` for all 141 today). If no printing carries that number (another source
   later added an earlier language), leave `region` null rather than guess. Add `set_number` and `region_code` columns to `yugioh_catalog.printing` (null for an English
   printing, whose number is the print's) and write them for the other languages. The view then reads
   `COALESCE(pr.set_number, p.set_number)`. A print with no English printing still needs a `print` row, written as just described.
5. **Card text.** `build_card_rows` (line 221) says "No effect text" and `ingest_repository.py:222` leaves the effect
   columns "to the text loader", which does not exist. `yugioh_catalog.card_translation` already has `effect` and
   `pendulum_effect` (migration `V20261028003059__yugioh_catalog.sql:184-185`). Add them to the `tmp_card_translation`
   staging (`ingest_repository.py:62`) from `card["text"][lang]`, and to the upsert at lines 223-229 (its `WHERE ... IS
   DISTINCT FROM` must compare them). A language with a name and no text keeps a null effect. **A text in a language with
   no name:** `card_translation.name` is `NOT NULL` (`V20261028003059__yugioh_catalog.sql:183`), and three cards have text
   in a language `names` lacks (10476868 `pt`, 22419772 `es`, 47658965 `pt`). Skip that text and count it in the log; do
   not invent a name. Do not write the `source` flag unless you want to show where a text came from.
6. **Oracle.** Add `oracle_id uuid` to `yugioh_catalog.card` and write `card["oracleId"]` in `build_card_rows`
   (line 232). Index it (not unique: two cards can share an oracle later). A printing's `oracleId` is its card's; do not
   store it twice.
7. **`Ids.json`** is fetched by the read-0.3.0 handoff's migration step; nothing to add here.
8. **Log it.** Extend `ingest_printings`' `logger.info("ygjson_printings_ingested", ...)` (`ygjson_service.py:303`) with
   the number of printings per language.
9. **Mind the guard.** `MAX_REMOVED = 500` (`ingest_repository.py:343`) fails a release that retires more printings
   or product links than that. The first load with languages adds printings and retires none, so it should not trip.

Prices: TCGplayer sells English only, so `tmp_external_id` rows with ref 4 exist for English printings only, and a
French printing has no price. Nothing else needs to change for that; the grid shows no price for it (Part 4).

### Files

- `src/automana/core/services/yugioh_catalog/ygjson_build.py` (ids 74-98, `build_card_rows` 221, `build_printing_rows` 273)
- `src/automana/core/services/yugioh_catalog/ygjson_service.py` (`ingest_cards` 241, `ingest_printings` 276,
  `ingest_contents` 355-385, `card_art_wants` 499)
- `src/automana/core/repositories/yugioh_catalog/ingest_repository.py` (staging 46-76, card text 222-229, retire and
  merge 268-343, identifier check 469-480, `upsert_printings` 573)
- a new migration: `card.oracle_id`, `printing.set_number` and `region_code`, the `source` CHECKs (item 2). Give it a fresh
  timestamp: the newest migration on `origin/main` is `V20261126120259__retire_unused_tables.sql`, and dev runs Flyway
  with `outOfOrder=false` (`CHANGELOG.md:5201`), so a lower one is never applied
- `src/automana/database/SQL/schemas/core/` mirror of the tables, as the migrations say they are mirrored
- `docs/pipelines/YGJSON_PIPELINE.md`

### How to test it

- `tests/unit/core/services/yugioh_catalog/test_ygjson_build.py`: with languages on, a `fr` printing of an English
  print gives a printing row with `language_code` `fr`, its own number and region, and no new print row; the print row
  keeps the English number (key order puts `de` first, so test that case); a print with no English printing is
  written as item 4 says (number from `printKey`, region and source from the printing carrying that number); every id equals the record's `uuid` when it has one (0.4.0 and later) and a mismatch raises; `source` `ygojson` loads. With languages
  off, 3670's tests still pass.
- Card text: a card with `text` in two languages gives two `card_translation` rows with their effects; a Pendulum
  card gives `pendulum_effect`; a language with a name and no text gives a null effect.
- `tests/fixtures/ygjson/dist/` (rekeyed to the 0.3.0 shape by the read-0.3.0 handoff): add one `fr` and one `de`
  printing with their own numbers, a print with no English printing (`source: "ygojson"`), card `text`, and a text with no
  name.
- `tests/integration/services/yugioh_catalog/test_ygjson_load.py`: load the fixture twice (the second run writes nothing),
  with the setting off (3670's result) and on (the languages appear, the print keeps its English number).
- Run `pytest tests/unit/core/services/yugioh_catalog` and, if your environment can, the integration tests under
  `tests/integration/services/yugioh_catalog/`.

## Part 2: the API

### What to change

1. **Accept a ygjson UUID.** Most lookups already take a UUID, and a ygjson card UUID is already AutoMana's card id, so
   `GET /ygo/card-reference/{id}` (`api/routers/ygo/card_reference.py:215-238`, which reads a printing id or a card id
   through `uuid_or_404`) already works with a ygjson printing or card UUID. What is missing:
   - a **print** UUID on `/{id}`: today only `/prints/{print_id}/prices` takes one (line 159). A print's id is its UUID after
     the read-0.3.0 handoff. Make `get_card_detail` (`card_repository.py:391`, SQL at 132-137) match a print id as a third case, after
     the printing and the card, and open the print's English printing, else its first;
   - an **oracle** UUID: the same lookup by `card.oracle_id` (Part 1). It resolves to the card's representative
     printing;
   - a **set** UUID: `/sets/{slug}` and `/sets/{slug}/cards` (`set_reference.py:61-85`) take a slug through a pattern
     (`^[a-z0-9-]+$`) that also matches a UUID's characters, so a UUID today is a 404. Accept either: a value that
     parses as a UUID reads the set by `set_id`, else by slug (`_GET_SET_SQL`, `card_repository.py:84-86`). The same for
     an archetype UUID on `/archetypes/{slug}` (`archetype_reference.py:53-71`, `archetype_repository.py`);
   - a **ledger fallback** for a retired id: if the id is not live, look it up in a stored copy of `Ids.json`'s
     `successors` (the shape and size are in the read-0.3.0 handoff) and answer with a redirect or the successor's data.
     Without it, a UUID a client stored that has since been retired is a 404. Optional for the first release; say so in
     the issue.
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
4. **Per-language reads.** The repository docstring says "Every read is English" (`card_repository.py:4`). Three reads
   take every printing of a print, so each starts returning other languages' rows when the setting is on:
   - the card page's print table (`_CARD_PRINTINGS_SQL`, lines 141-151). `prints_of` groups its rows by `print_id` alone
     (`models/yugioh_catalog/card.py:194-199`), so a print's French editions would fold into its English `editions`, and
     the front end's `editions.find((x) => x.edition === c.edition)` (`YugiohPrintTable.tsx:85`) would pick an arbitrary
     language. Group by `(print_id, language_code)`, so a row is one print in one language, and return `language` on the
     print and on each edition;
   - a set's prints (`_SET_PRINTS_SQL`, lines 91-115), which folds `editions` per `print_id` the same way;
   - the print prices route `/prints/{print_id}/prices` (`_PRINT_PRINTINGS_SQL`, lines 160-165, `list_print_printings`
     at 410-413). It returns one series per priced edition; with other languages it would return a French series with no
     price. Keep it to English (`cs.language_code = 'en'`, since only English is priced), or take an optional `language`.
   Add an optional `language` query parameter on `/{id}` and `/sets/{slug}/cards` that keeps one language; with none, the
   print table returns every language (one row per print and language) and the set page returns English only. Name autocomplete (`_LIST_NAME_SUGGESTIONS_SQL`,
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
     in French (141 of them) would count; count English-bearing prints only, or count them all and say so on the card page.
   - `first_released_at` and `is_reprint` (lines 129, 151): `released_at` uses the printing's language set release
     (`COALESCE(st.release_date, st_en.release_date, ...)`, line 99), so a French printing released a year after the
     English one is a "reprint" by MTG's rule. Compute `first_released_at` per card **and language** (`GROUP BY card_id,
     language_code` in `per_card`, joined on both), so `is_reprint` means "released after the first release of this card
     in this language". Then the first French printing is not a reprint, and a later French reprint is. (Computing it over
     English printings only would still mark every French row a reprint, because line 151 compares the row's own
     `released_at` with it.) `print_count` and `set_count` stay per card.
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
4. **Rebuild order.** `v_joined_set_materialized` (172), `v_set_browse` (216), `v_card_detail` (267) and `archetype_search`
   read `card_search`, directly or through each other: `v_set_browse` reads `v_joined_set_materialized` (242) and
   `v_card_detail` reads `v_set_browse` (293). "Drop them first to change it" (line 38) therefore means all four, in
   dependency order: `v_card_detail`, `archetype_search`, `v_set_browse`, `v_joined_set_materialized`, then `card_search`.
   `DROP ... CASCADE` would drop them silently without recreating them, so do not use it. Recreate all five with their
   indexes, grants and `refresh_card_search()` (lines 367-390), and refresh. Give the migration a fresh timestamp, after
   `V20261126120259__retire_unused_tables.sql`, the newest on `origin/main`: dev runs Flyway with `outOfOrder=false`
   (`CHANGELOG.md:5201`), so a lower one is never applied. Mirror it into `schemas/core/23_yugioh_catalog_views.sql`.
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
  `language_code = 'fr'`, `is_reprint` is false for both (the French one is the first French release), a later French printing is a reprint, `print_count` counts the print once, the French row has its own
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
     languages the API (Part 2 item 4) returns one row per print and language, so show them as one table with a language
     filter above it, or one table per language, and make sure a row's cells read that row's own editions;
   - on a grid tile and a list row (`YugiohCardTile.tsx`, `YugiohSearchResultsList.tsx`) only when the search is filtered
     to a language other than English, as the tile shows the card's English representative otherwise;
   - a French printing has no price: show what a null price already shows (`ts('tile.noPrice')`, `YugiohPrintTable.tsx:87`), not zero;
     a print with no such edition shows the dash (line 86).
   The word "language" already means the interface language in this code (`i18n/french.ts`, `YugiohFrench.test.tsx`,
   `t.ts`); call the new field `printing language` or `card language` in code and copy so the two are not mixed up.
2. **Filter by language.** Add a `language` facet:
   - the URL's `YugiohUrlSearch` and `yugiohParams` (`features/yugioh/searchFacets.tsx:71-112`) get
     `language?: string`, validated against `en|fr|de|it|es|pt`, as `edition` is (`EDITION_PICKS`, lines 63-64, 109);
   - the facet groups (lines 153-185), `yugiohCleared` (`searchFacets.tsx:228`) and `yugiohPatch` (line 207; add a `case 'language'`) get an
     entry, with a count from the meta endpoint (`YugiohSearchMeta`, `types.ts:235`, whose `facets` is
     `YugiohSearchFacets`, line 223);
   - `YugiohSearchParams` (`types.ts:263`) and `yugiohCardSearchQueryOptions` and `yugiohSearchMetaQueryOptions` (`api.ts:39, 54`)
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
  `YugiohCardDetailView.test.tsx` (the print table shows a language and the no-price text for a French price, and its filter hides
  other languages), `YugiohFrench.test.tsx` (the new strings exist in French).
- `src/frontend/src/routes/__tests__/search.yugioh.test.tsx`: a `?language=fr` URL round-trips.
- By hand, against a database that holds languages: the grid with no filter looks as it does now; `language=fr` shows
  French tiles; a card page shows its French printings; nothing shows a French price, only the no-price text.

## What done means

- The read-0.3.0 handoff and 3670 are deployed before ygjson v0.5.0 is released (main already holds it; the weekly
  refresh releases it), and 0.5.0 is released.
- Part 1 is merged and deployed with the setting off; the view (Part 3), the API (Part 2) and the UI (Part 4) are deployed.
- The setting is on, the first load with 0.5.0 stored the languages (the log line from item 8 shows the counts per language), and
  the grid, search, card page and set page behave as above.
- The owner has told the ygjson session, for its records.
