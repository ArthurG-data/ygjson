# Printings in every Western language, card text, oracles and UUIDs

Date: 2026-11-28. Status: for approval.

## Why

ygjson is one of three sister datasets, with pkmjson (Pokémon) and rbjson (Riftbound), and AutoMana is the only
reader. It stores ygjson's ids, and AutoMana's API will accept them as input to fetch its data, once the site is
public. A review found two things ygjson lacks and its sisters have:

- **Printings in other languages.** Every printing is English (`<print uuid>:en:<edition>`). The schema accepts no
  other language. A card's name is given in ten languages, but there is no French or German printing with its own id.
- **Oracles.** There is no `oracleId` and no card text.

The owner wants ygjson to have the same features as pkmjson and rbjson. The field names don't have to match theirs.
Nobody outside AutoMana reads the data yet, so the shape can change. But every id already published must keep
resolving, as the stable-ids design requires.

## Goals

1. A printing per language for the Western Yu-Gi-Oh! TCG languages: English, French, German, Italian, Spanish and
   Portuguese. Each printing has its own id, number (`LOB-FR001`), rarity and editions.
2. Card text in each language YGOJSON has, credited to Konami.
3. An `oracleId` on every card and printing.
4. A `uuid` on every record: set, card, print, printing, archetype and sealed product. It never changes and is never
   reused.
5. A short written plan for the Asian sets (Japanese, Korean, Chinese), to come after this ships.
6. A handoff for AutoMana, so it reads the new shape, stores ygjson's UUIDs as they are, and accepts them on its API.

## Non-goals

- The Asian sets themselves (see [Later: the Asian sets](#later-the-asian-sets)).
- The French Canadian printings (YGOJSON locale `fc`, 228 printings). They have their own numbers and a handful of
  sets. They can join later as `fr` printings or as a region.
- Prices for non-English printings. TCGplayer sells English singles only, so `tcgplayer` and `tcgplayerPrice` stay
  on English printings. Cardmarket, which pkmjson and rbjson carry, is a separate project.
- Sealed products per language (pkmjson's product releases). TCGplayer's sealed catalogue is English.
- Translated enum labels (pkmjson's `AllTranslations.json`).
- Matching the other projects' file names, key formats or field names.

## Anti-goals

- **An id already published stops resolving.** Every English print and printing id from 0.3.0 stays live and keeps its
  key. Nothing in this change retires an id.
- **Text credited to Konami that is not Konami's.** YGOJSON marks 371 English texts `official: false`: fan
  translations of cards never printed in English. They are not shipped.
- **AutoMana's import breaks.** AutoMana downloads `releases/latest`, and its importer refuses a printing whose
  language is not English. The first release with French printings must not be published before AutoMana accepts it
  (see [Order of work](#order-of-work)).

## What exists today

- `tools/import_ygojson.py` already matches our sets to YGOJSON sets (five rules, English locales only), our cards to
  YGOJSON cards, and, in `match_scans`, each YGOJSON English printing to one of our prints. It does this to attach
  Yugipedia scans.
- A YGOJSON set lists its `contents` per locale. A YGOJSON printing (`{"id", "card", "suffix", "rarity"}`) keeps the
  same `id` in every locale that prints it. Its number is the locale's `prefix` plus `suffix` (`LOB-FR` + `001`).
- Measured on the cached aggregate, for the five non-English Western locales (`fr`, `de`, `it`, `sp`, `pt`):
  - 180,231 YGOJSON printing slots share their YGOJSON printing id with an English printing of the same set.
  - 354 are a printing the set's English list lacks: a rarity or card only that language has (238 of them Portuguese).
  - 59 sit in sets that have no English locale at all.
  - Of the 180,231, the reviewer measured 163,765 that reach exactly one of our prints through today's English match.
    3,278 reach two or three, in the 14 oldest sets: YGOJSON gives `LOB-`, `LOB-E` and `LOB-EN` one printing id,
    where YGOPRODeck lists three prints. About 11,700 reach none: 4,369 colour rarities whose English print is a
    TCGplayer colour variant (`:blue`), about 3,400 in sets whose English locale has no prefix, 2,946 at a number we
    have no print of, 550 whose card is not matched, and 348 whose only prints are variants or from TCGplayer.
- **YGOJSON stopped on 2025-10-25.** Its aggregate branch has not moved since. 717 of our cards have no YGOJSON card,
  and no set released since then has a non-English printing in it.
- YGOJSON gives card text as `text.<language>.{name, effect, pendulumEffect, official}`. `effect` exists for 14,329 of
  14,342 cards in English and in up to ten languages.
- No two cards share an English name, and a reprint keeps its card's passcode. So a ygjson card is already one
  gameplay card.
- The ledger `ids/` gives prints a UUID. Printing ids are `<print uuid>:<language>:<edition>`. Cards, sets,
  archetypes and sealed products have ledger entries but readable ids only (passcode, slugs).

## Approaches

Picked in the conversation:

1. **Western languages only.** These are printings of the sets ygjson already has. Prices stay where they are.
2. Western and Asian at once. This adds about 1,464 sets sold only in Japanese, Korean or Chinese, with their own
   numbering, rarities and no TCGplayer data.
3. **Western now, and a plan for the Asian sets later.** Chosen. The Western languages fit what ygjson already
   models. The Asian sets are a second catalogue, easier to design once printings carry a language.

For the source, YGOJSON stopped on 2025-10-25, so newer sets would get no other language. Three ways were considered:

1. YGOJSON only, with the gap stated and Yugipedia as a later project.
2. **YGOJSON for what it has, and Yugipedia for the sets and cards YGOJSON lacks.** Chosen. YGOJSON already did the
   matching for the older sets, and ygjson already reads Yugipedia, so no new source is added and the languages stay
   current.
3. Yugipedia for every language. This would be one current source, but it redoes the matching YGOJSON did for about
   164,000 printings.

On names, the owner chose "same features, not necessarily the same names". ygjson keeps its ids and its
print/printing split, and adds what is missing. It does not copy pkmjson's keys.

## Design

### Prints and printings

The model stays: a **card** (gameplay card), a **print** (the card in one set, at one slot and rarity) and a
**printing** (a print in one language and edition).

- A print gains its other languages. For each language other than English, the print records its `number`
  (`LOB-FR001`), its `editions` in that language and its YGOJSON printing id. English stays where it is today, so no
  English print or printing changes.
- A non-English YGOJSON printing whose id is the YGOJSON id of one of our prints (through the English match that
  `match_scans` makes) becomes that print's printing in that language.
- A non-English YGOJSON printing with no English twin (the 354) becomes a new print with `source: ygojson`. Its key
  uses its own number: `<set>:<card>:LOB-PT001:super_rare`. It has printings in its languages only.
- When one YGOJSON id reaches several English prints (`LOB-001`, `LOB-E001`, `LOB-EN001`), the printing's region
  picks one. A two-letter region (`LOB-FR`, `IOC-DE`) goes on the `EN` print, the modern numbering it shares. A
  one-letter region (`LDD-F`, `LOB-G`, `PMT-I`) goes on the `E` print, the European release it was printed with, else
  on the print with no region. Anything still ambiguous goes to review.
- A colour rarity (`ultra-blue`) goes on the colour-variant print (`:blue`) of that number, whoever minted it: the print
  is the physical card, whatever its source.
- In a set whose English locale has no prefix, the suffix is the whole number. The match reads it so.
- A YGOJSON printing still not placed after these rules (no print of ours at that number, card not matched, only
  TCGplayer prints), or in a set with no English locale (the 59), goes to a review file, not to the data. The README
  states how many.
- A printing's rarity is its print's rarity. No YGOJSON printing id has two rarities across the Western locales (0 of
  48,315), so a language that prints the card at another rarity has its own YGOJSON id, and the rule above makes it
  its own print.
- A printing's number is its own locale's prefix plus suffix, never derived from the English number: 1,481 YGOJSON
  printings have another suffix in some language than in English.
- A printing's editions are the editions that locale's `contents` entry lists. An edition YGOJSON leaves empty
  falls back to the set's editions, as English does today.
- A printing in another language has the `scan` of its own locale's `cardImages`, as English printings do today.
- `language` takes `en`, `fr`, `de`, `it`, `es`, `pt`. YGOJSON's `sp` is `es`. Regional English printings (`LOB-E001`,
  Asian English) stay what they are today: English prints that YGOPRODeck states, with their `region`.
- Printing ids keep their form, `<print uuid>:<language>:<edition>`, and their key `<print key>:<language>:<edition>`.
  French printings come in as new ledger entries, added like any other new id.

### Newer sets and cards, from Yugipedia

YGOJSON stays the source for what it has. Yugipedia fills what it lacks, through `tools/yugipedia.py` (the API, one
request a second, `maxlag`, the page cache).

- **Printings.** A set of ours with a Yugipedia page gets, for each language YGOJSON gives it no locale in, the page
  `Set Card Lists:<page title> (TCG-<XX>)`, where `XX` is `FR`, `DE`, `IT`, `SP` or `PT`. Such pages exist for 2026
  sets (`Set Card Lists:Burst Protocol (TCG-FR)`). The page is one `{{Set list|region=FR|rarities=<default>|...}}`
  of rows `<number>; <English name>; <rarities>`, a row without rarities taking the default. A row's card is the card
  of that English name (or alias). Its print is our print of the set with the same card, the same number after the
  region, and that rarity. The rules for several prints and colour variants above apply, and a row they do not place
  goes to review. A missing page means the set has no printing in that language.
- **Text.** A card with no YGOJSON text in a language takes `<lang>_text` from its Yugipedia card page (by
  `yugipediaIds`, else by its English name), with the pendulum effect where the page gives one. `translated_text` is
  an unofficial translation and is not shipped. A card printed recently may have its names before its text (a 2026
  card has `fr_name` but no `fr_text` yet); it gets the text on a later run.
- **Names.** A card with no YGOJSON name in a language takes `<lang>_name` from the same page.
- **Freshness.** Lists change in a set's first weeks, as rarities and numbers are confirmed. The set card lists of
  sets released in the last 90 days, and the card pages of cards first released in the last 90 days, are fetched
  again on every refresh. Older pages come from the cache.
- Yugipedia's `SP` is `es`. Its rarity names go through `rarities.py`, and a name it lacks is `unknown` with the raw
  text kept, as today.

### Set releases

A set gains a release per language, from YGOJSON's locales: `language`, `name` (YGOJSON's name in that language, else
the English name), `releaseDate`, `prefix` and key art. `releases[].language` widens to the six languages. English
stays the first release, so the code that reads `releases[0]` (eras, rename evidence) keeps reading English.

### Card text

- A card gains `text`: `{language: {"effect": ..., "pendulumEffect": ...}}`, for the ten languages `names` uses.
  English comes from YGOPRODeck (`desc`, and `pend_desc`/`monster_desc` on Pendulum monsters), which is current and
  covers every card. The other languages come from YGOJSON. `pendulumEffect` appears only on Pendulum monsters.
- A text marked `official: false` is not shipped, nor is an empty one.
- `NOTICE` says that card text is Konami's, reproduced as Konami published it, gathered by YGOPRODeck (English),
  YGOJSON and Yugipedia (the other languages), and that the per-language set lists come from Yugipedia. The line "No
  effect text ... is copied into the data" goes.
- The SQLite package gains the text, one row per card and language.

### Oracles

- Every card gets an `oracleId`, a UUID. Every printing carries its card's `oracleId`.
- An oracle is one gameplay card. Today each oracle holds exactly one card, because no two cards share a name and
  reprints share a passcode. The oracle is still its own record, so a later change (the Asian sets, a placeholder card
  replaced by its passcode) can put two card ids under one oracle without changing an `oracleId`.
- An oracle is minted from its first card: `uuid5(YGJSON_NAMESPACE, "oracle:<card id>")`. The ledger keeps it, and a
  card that succeeds another (the stable-ids rules) keeps its predecessor's oracle.

### UUIDs on every record

- Sets, cards, archetypes and sealed products gain a `uuid` in their ledger entry and in the release files, minted
  when first seen as `uuid5(YGJSON_NAMESPACE, "<kind>:<id>")` and kept by the ledger after that. A set or archetype
  renamed through the existing rename handling keeps its UUID.
- A printing gains `uuid`, `uuid5(YGJSON_NAMESPACE, "printing:<printing id>")`. Its id already rests on the print's
  UUID, so the printing's UUID is as stable as the print.
- A print's `id` is already a UUID. It stays as it is.
- `Ids.json` lists each record's UUID next to its readable id, so a reader holding either finds the other. This is
  what pkmjson's `AllUuids.json` gives.
- `meta.idsVersion` becomes `2`.

### Release files and size

The files keep their names. The five languages add about 180,000 print-and-language pairs, more printings than that
once editions are counted, against today's 89,730 printings. `AllPrintings.json` (47 MB today, 6 MB gzipped) and
`Ids.json` (36 MB) grow accordingly, and so does the SQLite package. That growth is accepted. GitHub's limit is 2 GB
per asset. A file committed to git is another matter: GitHub refuses one over 100 MB. `ids/printings.json` (20 MB
today) would reach 75 to 90 MB, so the ledger's printings are split (by language, or otherwise) so that no committed
file passes 50 MB.

### Checks

- Every non-English printing has a print and a number with that language's prefix.
- A print's languages name only `fr`, `de`, `it`, `es`, `pt`.
- A card's `text` names only the ten languages, and no text is unofficial.
- Every record has a `uuid`, no two records share one, and `ids.py --check-against` refuses a UUID or `oracleId` that
  changed.

## Order of work

ygjson's plan changes ygjson only. AutoMana's work is handed off as documents, for a session in AutoMana's repository.

1. **ygjson, additive.** UUIDs on every record, oracles, card text and set releases per language. AutoMana's
   importer loads these as they are (it ignores fields it does not know), so they can merge and the weekly refresh
   can release them. The first of these pull requests sets the version to 0.4.0.
2. **AutoMana, first handoff.** A short document: its importer skips a printing whose language is not English instead
   of failing (`ygjson_build.py:290` raises today). AutoMana reads `releases/latest`, so this must be deployed before
   step 3 merges.
3. **ygjson, the non-English printings,** from YGOJSON, then from Yugipedia for what YGOJSON lacks. These pull
   requests stay open until the owner confirms step 2 is deployed. Once they merge, the weekly refresh releases them.
4. **AutoMana, second (the handoff).** ygjson writes a handoff document for AutoMana, its issues to file there:
   - **Importer.** Store ygjson's UUIDs as AutoMana's external ids instead of hashing ygjson's id strings into its own
     (`ygjson_build.py` does `uuid5` of `print:<id>` today). Import the non-English printings, the card text and the
     `oracleId`.
   - **API.** Accept a ygjson UUID (set, card, print, printing, oracle) as input to fetch AutoMana's data.
   - **The underlying view.** `yugioh_catalog.card_search` already has one row per printing (a print in one
     language and edition), and its text falls back to the printing's language. Three things change:
     - It needs the printing's language as a column to filter on.
     - Its grid tile (`rep`) is per card with an English name. It has to choose English first, the way
       `riftbound_catalog.card_search` does, or become per card and language, the way One Piece's does.
     - `card_catalog.v_printing_lang` marks every Yu-Gi-Oh! printing `is_default_lang = true`. That has to compare
       the printing's language with the default instead.
   - **UI.** Display a printing's language, and filter the card grid, the search and a card page's print table by
     language.
5. **The Asian plan**, written once 0.4.0 is out.

## Later: the Asian sets

A separate design, after 0.4.0. What is known now:

- YGOJSON has 1,464 sets sold only in Asian languages: 26,238 Japanese, 18,183 Korean, 8,147 Simplified Chinese and
  556 Traditional Chinese printings. Most Asian sets are OCG products that YGOPRODeck, ygjson's spine, does not list.
- Their cards are the same gameplay cards (same passcodes), so they join existing cards and oracles. OCG-only cards
  that YGOPRODeck lacks would be new cards.
- They need their own set ids, numbers (`LOB-JP001`), and the OCG rarities `rarities.py` does not know yet.
- pkmjson keeps two trees, `international` and `asia`. Whether ygjson needs that, or only a language on each set, is
  that design's first question.
- `write_releases` (`tools/import_languages.py`) rebuilds a set's releases after the English one from the five Western
  languages only, so a Japanese or Korean release would be dropped on the next run. The Asian work has to keep them.

## Later: what this work left

Found while building and reviewing 0.4.0 and 0.5.0, and left for later. None of it blocks 0.5.0. The items under
Data change what the data says; the others do not.

### Data

- **The (POR) sets into `pt`.** YGOPRODeck lists the Portuguese OTS Tournament Packs 7 to 19 as thirteen sets of their
  own (region `PT`), so their 456 printings say `en`. Folding them into `pt` printings of the English OTS packs would
  also place the 455 Portuguese printings held in review as `number-taken`, whose numbers the (POR) sets hold. The two
  Falsebound Kingdom promos (`TFK-SP001`, `TFK-SP002`) and the 10 promos numbered `JP` say `en` too; decide whether
  they move with them.
- **Lost Art, doubled.** YGOPRODeck lists each Lost Art Promotion card twice in English, as the series' common and as
  the wave's ultra rare (59 numbers), so their printings in other languages are doubled too: 205 of them. Fold this in
  with the (POR) work.
- **Line breaks in Yugipedia text.** `_text` splits only on `<br />`, and `yugipedia.clean` joins the remaining lines
  with spaces, so a plain newline in the wikitext becomes a space. Seen in Lord of Darkness (`zh-CN`) and Clown Crew
  Soiree Operations.
- **Eight cards with no Yugipedia text.** The page under their English name is an archetype, set or disambiguation page
  (Azamina, Regenesis, Mind Scan, …). Retry `<name> (card)`, and take the page only when its password or database id
  agrees with the card's.
- **Art versions in Yugipedia's lists.** 230 rows (46 per language) for an extended-art, stamped or alternate-art
  printing beside a plain row of the same rarity go to review, though a TCGplayer version print exists for them. No
  rule places an art version from a list today; one that maps it to its version print would place these.
- **English scans of prints TCGplayer minted.** The 25th Anniversary and CH01 English prints that `import_tcgcsv` mints
  get no English scan, because `match_scans` runs in `import_ygojson`, before they exist. This predates this work.
- **Yugipedia text a card can lose.** A card's page is read only while YGOJSON lacks its text in one of `fr`, `de`,
  `it`, `es` and `pt`. If YGOJSON later covers all five, the card is no longer read: its Japanese, Korean and Chinese
  text from Yugipedia goes on the next run, while the names Yugipedia gave it stay, no longer refreshed. YGOJSON has
  not changed since October 2025, so this waits on YGOJSON. Decide which way it should go, and say so in the README.

### Checks and release files

- **Region against language.** No check compares a printing's region with its language (`FR` for `fr`, `SP` for `es`
  and so on). It has to allow the printings above that say `en`, and the Spanish Power of the Duelist printings, which
  both sources number `POTD-EN`.
- **YGOJSON's id on non-English printings.** A print's language entry keeps YGOJSON's printing id (`ygojsonId`), but a
  printing in `AllPrintings.json` takes its identifiers from the print, which has none, so the id is not published.
- **An index on `printings.language`** in the SQLite file. Filtering by language reads the whole table today.
- **An oracle with two live cards.** A hand successor applied after a rules successor can put two live cards in one
  oracle. The check accepts it and `review/ids.json` does not list it; a review row would show it.
- **The ledger's printing files.** `tools/ids.py` reads a printing id's language with `split(":")[1]`, a bare
  `IndexError` for an id with no `:`, and writes that language as a file name (`ids/printings/<language>.json`) without
  checking that it is `[a-z-]+`.

### Review files and docs

- **Unclaimed YGOJSON sets.** 1,494 Western printings in 206 YGOJSON sets that no set of ours claims show only as
  `ygojsonSetsUnclaimed` in `review/ygojson.json`, not as rows in `review/languages.json`.
- **`ambiguous` means four things:** several cards could take the row, the region rule picks no print, the print has
  the language already, or the list gives the printing twice. Split the reason, and keep the `// description` a list
  row gives. A printing YGOJSON lists twice in one locale goes there too, without its second listing's editions (none in
  the data).
- **A list row with no rarity and no default rarity** is dropped with no review row (none today).
- **The rule between the two sources' steps,** that a print YGOJSON gave with no English printing beats a later
  Yugipedia entry for the same printing, is written only in `yugipedia_languages`' docstring. None occurs today; the
  README should say a person settles such a row.
- **README wording.** The intro says every English print carries the TCGplayer product ids that sell it, but 2,160 have
  none (older wording). The Languages section lists `rarity-unknown`, which has no rows today. Three of its lines run
  past 120 columns.
- **`schema/sets.schema.json`:** the descriptions of `releaseDate` and `keyArt` still name the English sources only.

### Code and tests

- **Module size.** `tools/import_ygojson.py` (852 lines) holds about 270 lines of language code that only
  `import_languages` runs. `tools/import_languages.py` (550 lines) runs three steps, and its card-text step could stand
  alone (`tools/import_card_text.py`).
- **Repeated code.** `_DATE_REGIONS` repeats `REGIONS` lower-cased; `yugipedia_languages`' drop loop repeats
  `apply_languages`'; the choice between a page id and a title is written twice (`page_path`, `card_pages`); and
  `held=None` turns off the `number-taken` rule without saying so.
- **A Yugipedia release's `prefix`** never falls back to YGOJSON's release when Yugipedia's numbers give none. YGOJSON's
  releases that list no printing carry no prefix today, so nothing is lost yet.
- **`--from` after a legality run.** `legality.py` records Yugipedia in `sources.json` after the pipeline, so a later
  `--from` run is refused until a full run.
- **Cases the data does not have:** a Pendulum card whose effect is only whitespace gets no text; `package.py` leaves
  the `oracles` table empty, without an error, if `oracleId` is missing; `flatten` raises a bare `KeyError` on an
  inconsistent ledger (the build checks the ledger first); and the check that a set lists English first indexes
  `releases[0]`, so a set with no releases raises instead of being reported.
- **Tests.** The pipeline fixture caches every card page as missing, so the card-text step never runs end to end. The
  release-field tests never tell `fr_release_date`, the slashed key and `eu_release_date` apart, nor test Spanish's `sp`
  and `es_name`. No test pins that a renamed set or archetype keeps its UUID, or `stamp_uuids`' error for an unknown
  kind.

## Left to the builder

- The data-file shape of a print's other languages, provided English stays where it is.
- How `match_scans`' English match is shared with the new language step, and the name of the review file.
- How the SQLite package lays out printings per language and the text.
- README wording and the order of the commits within step 2.

## My calls (for the owner to check)

- Non-English printings with no English twin become their own prints. The alternative was leaving them out, which
  loses 354 printings.
- Unofficial (fan-translated) texts are left out, so nothing not Konami's is credited to Konami.
- `oracleId` is its own record even though it maps one-to-one onto cards today.
- French Canadian printings are left out for now.
- The non-English printings wait for AutoMana by holding their pull request, not by pausing the refresh.
- Old-set printings follow their region (two letters to `EN`, one letter to `E`), and colour rarities go on colour
  variants, even ones TCGplayer minted.
- Sets get a release per language, and non-English printings get their scans.
- English text comes from YGOPRODeck, not YGOJSON, because YGOJSON stopped in October 2025.
