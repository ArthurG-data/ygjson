# ygjson

An open dataset of Yu-Gi-Oh! TCG and OCG sets, cards, printings, archetypes, sealed products and Forbidden & Limited
history, covering TCG printings in English, French, German, Italian, Spanish and Portuguese, and OCG printings in
Japanese, Korean, Asian-English, Simplified Chinese and Traditional Chinese. Every English TCG print carries the
TCGplayer product ids that sell it, and uniquely matched cards, prints and sealed products carry Cardmarket metacard
and product ids. YGOPRODeck leads the TCG data: it decides which TCG sets, cards and prints exist and
gives their facts. Konami's Official Card Database supplies official non-English card names, card text,
set ids, language-independent artwork illustration ids and official TCG/OCG Forbidden & Limited lists. Yugipedia's
set card lists supply non-English TCG printings (French, German, Italian, Spanish and Portuguese) and all OCG sets
and printings, its `Set Card Galleries:` supply TCG and OCG scans, its card pages backfill the card text, names and
Konami database ids Konami's search index lacks, its categories and Semantic MediaWiki supply archetype names and
memberships, and its set infoboxes give each set its type, series, parent, editions, key art and Konami database ids.
TCGCSV, a mirror of TCGplayer's catalogue, gives the product ids, the editions each product is priced in, and the
sealed products; Cardmarket's public Yu-Gi-Oh! catalogue adds Cardmarket metacard and product ids. Nothing is matched
by name order, and a product or artwork that no rule can settle goes to a review file instead of into a guess.

Release <!--n:release.version-->0.6.0<!--/n--> holds <!--n:release.sets-->3,526<!--/n--> sets, <!--n:release.cards-->14,751<!--/n--> cards, <!--n:release.prints-->155,416<!--/n--> prints, <!--n:release.printings-->62,424<!--/n--> English printings,
<!--n:release.archetypes-->820<!--/n--> archetypes, <!--n:release.sealed-->1,165<!--/n--> sealed products and <!--n:release.events-->3,897<!--/n--> legality events. <!--n:release.prints_with_product-->46,684<!--/n--> prints have a TCGplayer
product. On `main`, the dataset holds <!--n:sets-->3,526<!--/n--> sets (<!--n:sets.tcg-->1,047<!--/n--> TCG and <!--n:sets.ocg-->2,479<!--/n--> OCG) and <!--n:prints-->155,416<!--/n--> prints (<!--n:prints.tcg-->48,510<!--/n--> TCG and <!--n:prints.ocg-->106,906<!--/n--> OCG). Beside the <!--n:printings-->62,424<!--/n--> English TCG printings come <!--n:printings.fr-->51,217<!--/n--> in French, <!--n:printings.de-->52,467<!--/n--> in German, <!--n:printings.it-->51,327<!--/n--> in Italian, <!--n:printings.es-->48,632<!--/n--> in Spanish and <!--n:printings.pt-->36,703<!--/n--> in Portuguese, plus <!--n:printings.ocg-->106,906<!--/n--> OCG printings (<!--n:printings.ja-->42,613<!--/n--> Japanese, <!--n:printings.ko-->35,374<!--/n--> Korean, <!--n:printings.zh-CN-->15,761<!--/n--> Simplified Chinese, <!--n:printings.en-AE-->12,106<!--/n--> Asian-English and <!--n:printings.zh-TW-->1,052<!--/n--> Traditional Chinese). The numbers below
describe the data on `main`.

## Using the data

Each tagged release attaches nine JSON files to a GitHub release:

```
https://github.com/ArthurG-data/ygjson/releases/latest/download/AllSets.json
https://github.com/ArthurG-data/ygjson/releases/latest/download/AllCards.json
https://github.com/ArthurG-data/ygjson/releases/latest/download/AllPrintings.json
https://github.com/ArthurG-data/ygjson/releases/latest/download/AllArchetypes.json
https://github.com/ArthurG-data/ygjson/releases/latest/download/AllProducts.json
https://github.com/ArthurG-data/ygjson/releases/latest/download/Legality.json
https://github.com/ArthurG-data/ygjson/releases/latest/download/Ids.json
https://github.com/ArthurG-data/ygjson/releases/latest/download/Uuids.json
https://github.com/ArthurG-data/ygjson/releases/latest/download/Changes.json
```

Every file is `{"meta": {"version": "X.Y.Z", "date": "YYYY-MM-DD", "contractVersion": 2, "sources": {...}, "idsVersion": 2,
"reviewCounts": {...}}, "data": {...}}` with no other top-level key, except `Uuids.json`, whose `meta` is
`{"version", "date", "uuidsVersion": 1}`, and `Changes.json`, whose `meta` is `{"version", "date", "since"}`. All nine
come from one build, so a reader that downloads them separately can check that the versions agree.

- `meta.version` is the release version, without a leading `v`.
- `meta.date` is the date of the data, not of the build: the UTC day of the last commit that changed `sets/`, `data/`,
  `ids/` or `legality/`. A release that changes only code keeps the earlier date, so building one commit twice gives
  the same bytes.
- `meta.contractVersion` is the version of the contract the four datasets ygjson, opjson, rbjson and pkmjson share
  (`docs/architecture/DATASET_UUID_CONTRACT.md` in [AutoMana](https://github.com/ArthurG-data/AutoMana)): the same
  release files, wrapper and record ids, so one reader handles all four. It is `2`.
- `meta.sources` is the committed [`sources.json`](sources.json): the snapshot of each source the data was imported
  from (see [Rebuilding a release](#rebuilding-a-release)).

In `AllSets.json`, `AllCards.json`, `AllPrintings.json` and `AllProducts.json`, a record's `id` is its key in `data`.

| File | Keyed by | Holds |
|---|---|---|
| `AllSets.json` | set id (`legend-of-blue-eyes-white-dragon`, `phantom-nightmare-jp`) | `uuid`, `market` (`tcg` or `ocg`), optional `counterpart` (TCG↔OCG link), name, code, type, series, parent, era, editions, TCGplayer group ids, identifiers, and its releases (English + fr/de/it/es/pt for TCG sets, or the set's primary OCG language `ja`/`ko`/`en-AE`/`zh-CN`/`zh-TW`) with their dates and key art |
| `AllCards.json` | card id (`89631139`) | the card's `uuid` and `oracleId`, the facts every print of the card shares, `images[]` (each carrying its deterministic `illustrationId` UUID), `identifiers` (including `cardmarketMetacardId`), playability flags (`isTournamentLegal`, `isMatchWinner`, `isPhysical`, `games`), evaluated `legalities` across all seven formats as of `meta.date`, its name and its text in each language, and the permanent ids of its prints |
| `AllPrintings.json` | printing id, `<print uuid>:<language>:<edition>` (`7fb2b3b7-22d1-5e78-8f11-31cfa734fbe9:en:first`) | its `market` (`tcg` or `ocg`), `language` (`en`, `fr`, `de`, `it`, `es`, `pt`, `ja`, `ko`, `en-AE`, `zh-CN` or `zh-TW`), its readable `key`, `print` (the print's UUID), `printKey`, set, number, region, rarity and its tier, edition (`first`, `unlimited`, `limited`, or `standard` for OCG), finish, `illustrationId` / `artworkId` / `konamiIllustrationId`, TCGplayer and Cardmarket product ids, `tcgplayerPrice`: the product and price subtype of its edition, and `scan`: Yugipedia's picture of it. Non-English TCG printings and OCG printings carry no TCGplayer product (see [Languages](#languages) and [OCG sets](#sets)) |
| `AllArchetypes.json` | archetype slug (`blue-eyes`) | name, names by language, whether Konami calls it an archetype, and the ids of its member cards |
| `AllProducts.json` | sealed product id (`legend-of-blue-eyes-white-dragon-booster-box`) | category, set, TCGplayer and Cardmarket product ids, release date, contents and the sources that state them |
| `Ids.json` | kind (`prints`, `printings`, `cards`, `sets`, `archetypes`, `sealed`, `oracles`, `illustrations`), then permanent id | the id ledger: each id's readable `key`, its `formerKeys` or `formerIds`, `successors` and `status` (see [Ids](#ids)) |
| `Uuids.json` | kind (`printings`, `oracles`, `sets`, `products`, `cards`, `prints`, `archetypes`, `illustrations`), then UUID | every UUID ygjson has published, in the shape the four datasets share: its record's `id`, a printing's `oracleId`, and a retired UUID's `successors` (see [Uuids.json](#uuidsjson)) |
| `Legality.json` | `formats`, `events` | the seven formats (with their card-pool rules) and every change of a card's status in them |
| `Changes.json` | kind, then `added`, `retired`, `renamed` | the ids added since `meta.since` (the previous release), the ids retired with the live ids they lead to, and the ids whose readable name changed, `from` and `to`. The release notes open with the same counts. `since` is `null` in the first release to publish the ledger, where every id is added |

Beside them the release attaches:

- `<file>.json.gz` for each JSON file, gzipped: `AllPrintings.json` is about 326 MB and `AllPrintings.json.gz` about 45 MB.
- `ygjson.sqlite.gz`, the same data as one SQLite database (about 151 MB, 657 MB unpacked). Each table is a kind of
  record: `sets`, `cards`, `card_names`, `card_texts`, `card_legalities`, `printings`, `archetypes`, `archetype_members`,
  `products`, `formats`, `legality_events`, `ids` and `former_keys`, and `meta` holds the build's `meta`. The fields most
  queries filter on are columns (`sets` has `market`, `counterpart`, `type`, `era`, `release_date`; `cards` has
  `kind`, `frame`, `monster_type`, `spell_trap_subtype`, `skill_character`, `atk`, `def`, `atk_unknown`, `def_unknown`,
  `treated_as_name`, `is_tournament_legal`, `is_match_winner`, `is_physical`; `card_texts` has `effect`, `flavor_text`,
  `pendulum_effect`; `card_legalities` holds `(card, format, status)` indexed by `(format, status)`; `printings` has
  `card`, `set`, `market`, `language`, `number`, `region`, `rarity`, `edition`, `illustration_id`, `artwork_id`, `scan`,
  `tcgplayer_product_id`, `tcgplayer_subtype`, `cardmarket_product_id` and so on; `products` has
  `cardmarket_product_id`), and `data` holds the record's other fields as JSON.
  `tools/package.py` lists them all.
- `AllSets.schema.json`, `AllCards.schema.json`, `AllPrintings.schema.json` and `AllProducts.schema.json`, the JSON
  Schema (draft 2020-12) each of the four record files was checked against before the release was written. Each
  extends a record of `dataset_release.schema.json` and allows no field it does not name.
- `dataset_release.schema.json` and `dataset_uuids.schema.json`, copies of the two schemas the four datasets share.
  Neither has an `$id`: a validator finds them by file name. In Python, register both under their file names in a
  `referencing.Registry` and pass it to `Draft202012Validator(schema, registry=...)`. `Uuids.json` validates against
  `dataset_uuids.schema.json`.
- `SHA256SUMS`, the SHA-256 of every file above. `sha256sum -c SHA256SUMS` checks the ones you downloaded
  (add `--ignore-missing` when you did not download them all).

```sql
-- The TCGplayer product and price subtype of each printing of Dark Magician in LOB
SELECT p.number, p.rarity, p.edition, p.tcgplayer_product_id, p.tcgplayer_subtype
FROM printings p JOIN card_names n ON n.card = p.card AND n.language = 'en'
WHERE n.name = 'Dark Magician' AND p."set" = 'legend-of-blue-eyes-white-dragon';

-- The id a stored print key belongs to, whether it is the current key or a former one
SELECT id FROM ids WHERE kind = 'prints' AND key = :key
UNION SELECT id FROM former_keys WHERE kind = 'prints' AND key = :key;
```

## Layout

- `sets/sets.json` lists every set, sorted by id. A set has a `market` (`tcg` or `ocg`), a `type`, and may have a
  `series`, a `parent`, an `era` and a `counterpart` (linking a TCG set and its OCG counterpart). It lists the
  `editions` it was printed in, the TCGplayer groups that sell it (`tcgplayerGroupIds`: each group is on the one set
  its latest TCGCSV import matched it to), and `identifiers` for Yugipedia and Konami's card database.
  `source` is `ygoprodeck` for a TCG set YGOPRODeck lists, `tcgplayer` for a TCG set minted for a TCGplayer group
  YGOPRODeck lacks (such as `Speed Duel: Battle City Finals`), and `yugipedia` for an OCG set imported by
  `import_ocg.py`.
- `sets/eras.json` holds the seven eras and their date windows.
- `data/cards/<bucket>.json` holds the cards, bucketed by the millions of the card id (`89631139` lives in
  `089.json`). A card holds its facts and its `prints`.
- `data/archetypes.json` lists the archetypes, sorted by slug.
- `data/sealed/<set>.json` holds the sealed products of a set.
- `legality/` holds `formats.json` and `bans.json`.
- `mappings/` holds hand-kept inputs to the tools. `set_types.json` maps the type and series on a Yugipedia set
  infobox to a set type. `yugipedia_sets.json` maps a TCG set whose YGOPRODeck name differs from its Yugipedia page
  title (for example `Dark Side of Dimensions Movie Pack` -> `Yu-Gi-Oh! The Dark Side of Dimensions Movie Pack`).
  `tcgplayer_groups.json` ties a TCGplayer group to a set where the automatic match fails.
  `tcgplayer_products.json` names the card of a TCGplayer single whose number no print has and whose name is no
  card's (`Synch Realm` is `Synchronized Realm`), so its print is minted.
  `ygoprodeck_set_aliases.json` names a YGOPRODeck set that is another set under a second name: the alias is not
  written and its prints go to the owner (`WCS 2025 Limited Pack` is `Limited Pack World Championship 2025`). Each
  entry cites its evidence. `cardmarket_expansions.json` holds curated Cardmarket `idExpansion` overrides (and
  optional `artworks.json` holds curated `ciid` / per-print artwork overrides). `ids.json` holds the hand decisions on
  the id ledger (see [Ids](#ids)). `ignore.json`
  and `print_overrides.json` hold the review items accepted as they are and the print facts set by hand (see
  [Hand decisions](#hand-decisions)).
- `review/` lists what the tools could not decide, file by file (see [Review files](#review-files)).
- `schema/` holds a JSON Schema (draft 2020-12) for sets, eras, cards, archetypes, sealed products and legality events.
  None allows a property it does not name. `schema/release/` holds unchanged copies of the two schemas the four
  datasets share (from AutoMana's `docs/architecture/`), which the release schemas extend and a release ships.

### Ids

- **Set id.** For a TCG set, the slug of the YGOPRODeck set name: lower case, every run of characters outside `a-z0-9`
  becomes one hyphen. Names that slug alike are sorted, the first keeps the slug and the others get `-2`, `-3`. The one
  collision today is `Yu-Gi-Oh! 5D's Tag Force 5 Promotional Cards` (`yu-gi-oh-5d-s-tag-force-5-promotional-cards`) and
  `Yu-Gi-Oh! 5D's Tag Force 5 promotional cards` (`...-promotional-cards-2`). A set minted from a TCGplayer group gets
  its parent's id plus `-2020-reprint` or `-25th-anniversary-edition`. An OCG set takes its base set slug plus its
  regional suffix (`-jp`, `-ja`, `-kr`, `-ae`, `-sc`, `-tc`), such as `phantom-nightmare-jp` and `phantom-nightmare-kr`.
  `code` is the prefix (`LOB`, `PHNI`) and is not unique: <!--n:prefixes_shared-->674<!--/n--> prefixes belong to more than one set.
- **Card id.** YGOPRODeck's card id, as a string. `passcode` is the same number when it is below 100,000,000, which is
  the 8-digit number printed on the card. YGOPRODeck gives cards that have no passcode an id above that line, and
  those cards have no `passcode`.
- **Print key.** `<set id>:<card id>:<set number or empty>:<rarity code>[:<variant>]`. The same card in the same set at
  another rarity is another print. `legend-of-blue-eyes-white-dragon:89631139:LOB-001:ultra_rare` is the Ultra Rare
  Blue-Eyes White Dragon in Legend of Blue Eyes White Dragon. The data files use the key as the print's `id`.
- **Printing key.** `<print key>:<language>:<edition>`, where the edition is `first`, `unlimited` or `limited` for TCG
  sets, or `standard` for OCG sets. Printings are built from prints, never stored in the data files.
- **Archetype slug.** The slug of the name, deduplicated the same way as sets. Five pairs differ only in case or
  punctuation: `D.D.` (`d-d`) and `D/D` (`d-d-2`), `Roid` and `roid` (`roid-2`), `Sphinx` and `sphinx`
  (`sphinx-2`), `Tellarknight` and `tellarknight` (`tellarknight-2`), and `/Assault Mode` (`assault-mode`) and
  `Assault Mode` (`assault-mode-2`).
- **Sealed product id.** The slug of the TCGplayer product name without its edition tag, with `-2`, `-3` on a
  collision. The 1st Edition and Unlimited products of one box share a slug, so the first edition keeps it.

#### Permanent ids

A key is readable and may change: a rename of a set, a new rarity code or a corrected number moves it. The release
files name a print and a printing by a permanent id that never changes. `ids/` holds the ledger, one file per kind,
and `Ids.json` ships it.

- A print's `id` is a UUID. A printing's `id` is `<print id>:<language>:<edition>`, so it carries the print's UUID.
  `AllPrintings.json` is keyed by it. Each printing also holds `key` (its readable id), `print` (the print's UUID)
  and `printKey` (the print's readable key). `AllCards.json` lists a card's prints, and a sealed product's `cards`
  name prints, by UUID.
- An entry in `Ids.json` is `{"id", "key", "status", ...}`. `key` is the readable key the id has now. A print's
  `formerKeys` lists the keys it had before, and a printing's `formerIds` the readable ids it had.
- `status` is `live` for an id the data still has, and `retired` for one it no longer has. A retired id is never
  reused or removed. Its `successors` lists the ids that replaced it, and is empty when nothing did. A retired
  printing's successors stay in its own language except when a misfiled printing is reclassified to its true language
  (such as the Portuguese `(POR)` OTS packs and Japanese/Spanish promos reclassified from `en` in 0.6.0).
- To resolve a stored id or key, in `data.prints` (or `data.printings`):
  1. take the entry whose `id` is it, else the entry whose `key` is it, else the entries whose `formerKeys`
     (`formerIds` for a printing) hold it;
  2. of several, prefer the `live` one;
  3. if it is `retired`, follow its `successors`, through retired successors too, to the live ids. One live id is
     what it became. Several, or none, means the data cannot tell which print it was: ask the holder.
- Cards, sets, archetypes and sealed products keep their ids and have entries too, so `Ids.json` lists every id the
  data has ever used.
- Every record has a `uuid`: sets, cards, archetypes, sealed products and printings. A set's, card's, archetype's
  or product's is minted once and kept by the ledger, so a renamed set keeps it. A printing's is derived from its id.
  `Ids.json` lists each UUID next to its readable id (a printing's entry carries its `uuid` too, derived when
  the file is built), so a reader holding either finds the other.
- `oracleId` (on a card and on each of its printings) groups a card and its reprints. Today one oracle holds one card.
  `Ids.json`'s `oracles` lists each oracle and its cards.
- `illustrationId` (on each `card.images[]` entry in `AllCards.json` and on resolved printings in `AllPrintings.json`)
  is a deterministic UUID5 grouping printings that share the same artwork, backed by `ids/illustrations.json` (keyed by
  `<card>:<artworkId>` when linked to a YGOPRODeck image or `<card>:konami:<ciid>` when known only by Konami's
  illustration id).
- `meta.idsVersion` is the version of this layout. It is `2`.

#### Uuids.json

`Uuids.json` lists every UUID ygjson has published, keyed by kind and then by UUID, in the shape opjson, rbjson and
pkmjson publish too, so one reader handles all four. `Ids.json` stays as it is beside it.

```json
{"meta": {"version": "0.6.0", "date": "2026-12-14", "uuidsVersion": 1},
 "data": {"printings": {"<uuid>": {"id": "<print uuid>:en:first", "oracleId": "<uuid>"},
                        "<uuid>": {"status": "retired", "successors": ["<uuid>"], "id": "<print uuid>:en:unlimited"}},
          "oracles": {"<uuid>": {"id": "89631139"}},
          "sets": {"<uuid>": {"id": "legend-of-blue-eyes-white-dragon"}},
          "products": {"<uuid>": {"id": "legend-of-blue-eyes-white-dragon-booster-box"}},
          "cards": {"<uuid>": {"id": "89631139"}},
          "prints": {"<uuid>": {"id": "legend-of-blue-eyes-white-dragon:89631139:LOB-001:ultra_rare",
                                "aliases": ["..."]}},
          "archetypes": {"<uuid>": {"id": "blue-eyes"}},
          "illustrations": {"<uuid>": {"id": "89631139:89631139"}}}}
```

- The contract's kinds are `printings`, `oracles`, `sets` and `products` (the ledger's `sealed`). `cards`, `prints`,
  `archetypes` and `illustrations` are ygjson's own; a reader that does not know a kind ignores it. No UUID is in two
  kinds.
- A live entry's `id` is the record's key: a printing's in `AllPrintings.json`, a set's, card's or product's in its
  file, an archetype's slug. A print's is its readable key, the `printKey` of its printings. An oracle has no record
  of its own, so its `id` is its first card, the card its UUID was minted from, which never changes; today every
  oracle holds one card, so it is that card's id in `AllCards.json`. A live printing also has its `oracleId`.
- A retired entry has `"status": "retired"`, the `id` it had, and `successors`: the UUIDs of its kind that replaced
  it, empty when nothing did. A live entry has no `status`.
- An id or alias names one entry of its kind. When a retired print's key belongs to its successor now, or several
  retired prints had one key, the live entry keeps it, then the retired entry with the smallest UUID; the others
  leave it out.
- `aliases` lists the readable keys a print had before (its `formerKeys`). A printing's `formerIds` are readable keys,
  not ids of the form its `id` has, so they are not aliases: `Ids.json` and the `former_keys` table hold them.
- Every UUID is the ledger's: a set's, card's, archetype's or product's `uuid`, a print's or oracle's id, and a
  printing's UUID derived from its id, as `AllPrintings.json` has it. `build.py` checks that every record's UUID is
  in the file once, live, under its kind and with its key as `id`, and that every successor is a UUID of its kind.

#### Migrating from 0.5.0

See [`docs/handoff/2026-12-14-automana-v0.6.0-cutover.md`](docs/handoff/2026-12-14-automana-v0.6.0-cutover.md) for the
full cutover guide, exact `MAX_REMOVED` counts, and SQLite column additions. Summary of changes:

- **OCG sets & printings.** `AllSets.json` and `AllPrintings.json` carry a required `market` (`"tcg"` or `"ocg"`),
  OCG sets (`ja`, `ko`, `en-AE`, `zh-CN`, `zh-TW`), `"standard"` as an edition, and optional `counterpart` links
  between TCG and OCG sets. Consumers that only want TCG sets should filter `AllSets.json` on `market == "tcg"`.
- **Reclassified & deduplicated printings.** 532 English printings from `0.5.0` are retired, all with 1:1 live
  successors: 456 from the 13 Portuguese `(POR)` OTS sets, 10 Japanese promos, 2 Spanish promos, 59 duplicate
  `the-lost-art-promotion-series` prints, and 5 duplicate-set/edition fixes. 12 TCGplayer product ids on the
  reclassified Japanese/Spanish prints are dropped.
- **New rarities.** 9 rarity codes are added: `secret_pharaohs_rare` (21 English prints, including the 18
  `magnificent-mavens` prints) and 8 OCG codes (`20th_secret_rare`, `extra_secret_parallel`,
  `holographic_parallel_rare`, `holographic_rare`, `kc_common`, `kc_rare`, `kc_ultra`, `rare_parallel_rare`).
- **Card schema splits.** `monsterType` now holds official Monster Types only; Spell/Trap subtypes move to
  `spellTrapSubtype` and Speed Duel characters to `skillCharacter`. Normal and Normal Pendulum monster lore moves from
  `text.<lang>.effect` to `text.<lang>.flavorText`. `?` ATK/DEF omit `atk`/`def` and set `atkUnknown`/`defUnknown`.
  New optional fields: `subtypes`, `abilities`, `treatedAsName`, `treatedAsArchetypes`, `rulings`,
  `identifiers.cardmarketMetacardId`. Retired `identifiers.ygojsonId` is removed everywhere.
- **Scryfall-grade legality.** `Legality.json` grows to 7 formats (`tcg`, `ocg`, `traditional`, `goat`, `edison`,
  `speed_duel`, `master_duel`) with card-pool rules; `AllCards.json` carries required precomputed `legalities` (5-state:
  `legal`, `limited`, `semi_limited`, `banned`, `not_legal`), `isTournamentLegal`, `isMatchWinner`, `isPhysical`, and
  `games`.
- **Artwork identity, scans & Cardmarket.** Every `card.images[]` entry and resolved printing carries a deterministic
  `illustrationId` UUID5 (backed by the new `illustrations` kind in `Ids.json` and `Uuids.json`), alongside optional
  `artworkId`, `konamiIllustrationId`, verified Yugipedia `scans`, and `identifiers.cardmarketProductId` on prints and
  sealed products.
- `meta.contractVersion` stays `2`, `meta.idsVersion` stays `2`, and `meta.uuidsVersion` stays `1`. `meta.sources`
  drops `ygojson` and adds `konami`, `babelcdb`, and `cardmarket`.

#### Migrating from 0.4.0

Everything is additive: nothing is removed or renamed, every id 0.4.0 published is still live with the same key, and
every English printing is as it was. 0.5.0 includes 0.4.0's changes, whether or not 0.4.0 was released on its own, so
a consumer coming from 0.3.0 should read both sections.

- New: printings in French, German, Italian, Spanish and Portuguese. `AllPrintings.json` holds the printings in all
  six languages, not only the English ones (the count in each is at the top). A printing's `language` says which
  language it is in (`fr`, `de`, `it`, `es`, `pt`), and its id is `<print uuid>:<language>:<edition>`.
- New: a print's `languages`, and prints that have no English printing (see [Languages](#languages)).
- New: `ids/printings/<language>.json` in the repository, one file per language (the ledger for printings in that
  language).
- New: card text and names from Yugipedia where YGOJSON has none; those text entries carry `"source": "yugipedia"`.
- New: `review/languages.json`, and the stage `import_languages`.
- A consumer that wants English only must filter on `language == "en"`. Printings in other languages have no TCGplayer
  product and no `tcgplayerPrice`, so code that reads a product from every printing must skip them. A printing's `print`
  can lead to a print whose `source` is `ygojson`, which has no English printing at all.
- `language == "en"` holds a few printings that are not in English, as it did before 0.5.0: YGOPRODeck lists the
  Portuguese OTS Tournament Packs 7 to 19 as thirteen sets of their own ("OTS Tournament Pack 7 (POR)" and so on,
  region `PT`), and some promos by a number of another region (the Spanish Falsebound Kingdom promos `TFK-SP001` and
  `TFK-SP002`, region `SP`, and a few promos numbered `JP`), and ygjson keeps them as English prints. Folding the
  (POR) sets into `pt` is later work. Until then, a consumer that must leave them out picks them by set or number,
  not by reading a language from every printing's `region`: a number's region is not its language (the Spanish Power
  of the Duelist cards carry `POTD-EN`).
- New: `Uuids.json`, the UUID registry the four datasets share (see [Uuids.json](#uuidsjson)), the release schema of
  each record file, and copies of the two shared schemas (see [Using the data](#using-the-data)).
- New: `meta.contractVersion`, `2`.
- Changed: `meta.date` is the UTC day of the last commit that changed the data, no longer the day of the build.
- `meta.idsVersion` is still `2`.

#### Migrating from 0.3.0

Everything is additive: nothing is removed or renamed, and every id 0.3.0 published is still live with the same key.

- New: a `uuid` on every set, card, archetype, sealed product and printing, and an `oracleId` on every card and printing.
- New: a card's `text` in each language that has one (English from YGOPRODeck, the rest from YGOJSON).
- New: a set's `releases` in French, German, Italian, Spanish and Portuguese, next to the English one.
- `meta.idsVersion` is `2`, and `Ids.json` has a new `oracles` kind.

#### Migrating from 0.2.0

- `AllPrintings.json` is keyed by `<print uuid>:en:<edition>` instead of the readable printing id.
- A printing's `print` is the print's UUID. `printKey` holds the readable print key (what `print` held in 0.2.0) and
  `key` the readable printing id (what keyed it). Both are today's and may differ from the ones 0.2.0 published.
- Look each stored 0.2.0 id up in `Ids.json` as above (it is a `key` or a `formerKeys`/`formerIds` entry) and store
  the `id` it resolves to.

#### The ledger

`uv run python tools/ids.py` reconciles the data with the ledger after the imports. `mappings/ids.json` holds the
decisions a person makes where it cannot: which retired print a new key continues (`prints`), and which prints replace
a retired print or which card replaces a retired card (`successors`, keyed by the retired id). Each cites its evidence.
A `prints` decision follows its print: when the print's key changes later, the decision's key stays in its
`formerKeys` and still holds. A card given one successor takes its prints with it. `review/ids.json` lists the retired prints and cards
whose successors lead to no live id (`dead-end`) or to several (`several`), and this run's set and archetype renames.
A set's `identity` holds its Yugipedia and Konami ids and its TCGplayer groups (`tcgplayer:<groupId>`), and
a new slug sharing one with exactly one vanished slug is that set renamed. So a set `import_tcgcsv.py` minted for an
unclaimed group hands its slug to the later set that holds the group, instead of standing beside it under a `-2`.

To settle a review row:

1. Restore the ledger from the base branch, so the run that decides it starts from what was published:
   `git checkout origin/main -- ids/`.
2. Add the entry to `mappings/ids.json` (under `prints` or `successors`) with its `why`.
3. Run `uv run python tools/ids.py` again.

## Sets

`type` is the set's product line. YGOPRODeck states none, so `import_ygoprodeck.py` guesses it from the name and
`import_yugipedia.py` replaces the guess with the set infobox's type, through `mappings/set_types.json`. Today:

| type | Sets | AutoMana / MTG set type |
|---|---|---|
| booster | <!--n:type.booster-->1,529<!--/n--> | expansion |
| structure_deck | <!--n:type.structure_deck-->229<!--/n--> | structure_deck |
| starter_deck | <!--n:type.starter_deck-->134<!--/n--> | starter |
| tin | <!--n:type.tin-->49<!--/n--> | tin |
| special_edition | <!--n:type.special_edition-->119<!--/n--> | special_edition |
| sneak_peek | <!--n:type.sneak_peek-->61<!--/n--> | sneak_peek |
| duel_terminal | <!--n:type.duel_terminal-->33<!--/n--> | duel_terminal |
| speed_duel | <!--n:type.speed_duel-->29<!--/n--> | speed_duel |
| promo | <!--n:type.promo-->1,237<!--/n--> | promo |
| box_set | <!--n:type.box_set-->106<!--/n--> | box |

The schema also allows `other` for a set no rule places. No set has it today. `series` is Yugipedia's series for the
set (`Core Booster`, `Duelist Pack`, `Battles of Legend`), and <!--n:sets_with_series-->1,521<!--/n--> sets have one.

**Parents.** A TCG sneak peek, special edition or promo that accompanies a booster names it in `parent` (`import_yugipedia.py`
picks the one booster that shares the child's code, whose name the child's name starts with, or that the two infoboxes'
`other_sets` name), and an OCG sub-set (`+1 Bonus Pack`, `+1 Assist Pack`, `+1 Expansion Pack`, `Complement Pack`,
`Vendor Edition`, Structure/Starter Deck bonus pack, or regional special edition) names its same-region parent OCG set
(`import_ocg.py` resolves `main_set`, `parent_set`, `other_sets`, `special_edition`, `deluxe_edition`, and clean
name/prefix rules strictly within the same OCG region). If two or more parents qualify, nothing is set and the set goes
to review. <!--n:sets_with_parent-->411<!--/n--> sets have a parent: <!--n:type.sneak_peek.with_parent-->61<!--/n--> of the <!--n:type.sneak_peek-->61<!--/n--> sneak peeks, <!--n:type.special_edition.with_parent-->90<!--/n--> of the <!--n:type.special_edition-->119<!--/n--> special editions,
and other TCG/OCG sub-sets.

- `absolute-powerforce-sneak-peek-participation-card` has parent `absolute-powerforce`.
- `absolute-powerforce-special-edition` has parent `absolute-powerforce`.
- `rise-of-the-duelist-premiere-promotional-card` has parent `rise-of-the-duelist`.
- `retro-pack-2020-reprint` has parent `retro-pack`.
- `phantom-nightmare-1-bonus-pack-jp` has parent `phantom-nightmare-jp`.
- `structure-deck-r-onslaught-of-the-fire-kings-second-coming-of-the-eternal-flames-ruler-pack-jp` has parent `structure-deck-r-onslaught-of-the-fire-kings-jp`.

**Eras.** A set's `era` is the era whose window holds its release date (beginning `1999-02-04` for the OCG launch). A
set with no date takes its parent's. <!--n:sets_no_era-->0<!--/n--> undated sets have no era.

| era | Name | Mechanic | From | To | Sets |
|---|---|---|---|---|---|
| `dm` | Duel Monsters | Fusion | 1999-02-04 | 2005-05-31 | <!--n:era.dm-->322<!--/n--> |
| `gx` | GX | Fusion | 2005-06-01 | 2008-09-01 | <!--n:era.gx-->407<!--/n--> |
| `5ds` | 5D's | Synchro | 2008-09-02 | 2011-08-15 | <!--n:era.5ds-->398<!--/n--> |
| `zexal` | ZEXAL | Xyz | 2011-08-16 | 2014-08-14 | <!--n:era.zexal-->407<!--/n--> |
| `arc_v` | ARC-V | Pendulum | 2014-08-15 | 2017-08-03 | <!--n:era.arc_v-->363<!--/n--> |
| `vrains` | VRAINS | Link | 2017-08-04 | 2020-08-06 | <!--n:era.vrains-->436<!--/n--> |
| `sevens` | SEVENS and beyond | None | 2020-08-07 | | <!--n:era.sevens-->1,193<!--/n--> |

**Editions.** A TCG set lists the editions it was printed in: `first`, `unlimited` and `limited`. Every run states them
afresh, so nothing an earlier run wrote stays. YGOPRODeck states none. Yugipedia's set page states the editions of each
TCG set from the English card galleries it links, by their edition (`(TCG-EN-1E)`, and the `NA`, `EU` and `AU` regions
alike). TCGCSV then adds every edition its prices show for the set's singles, where TCGplayer names the subtypes
`1st Edition`, `Unlimited` and `Limited`. A set neither gives an edition is guessed: `limited` for a name that holds
"Limited Edition", `unlimited` for the rest. A guess never stands beside an edition a source states. OCG sets do not
carry 1st/Unlimited stamps and use the single edition `standard`.

TCGplayer sometimes prices a set's singles in an edition the set never had: Starstrike Blast has Unlimited SKUs, though
Yugipedia calls it the only core booster with no English Unlimited release. A hand decision in
`mappings/set_overrides.json` then gives the set its editions, and a SKU in another edition prices nothing (see [Hand
decisions](#hand-decisions)). `review/tcgplayer-2.json` lists in `unpricedEditions` each edition of a set that none of
its priced products is priced in, for a person to check.

A print lists its own `editions` only when they differ from its set's: <!--n:prints_own_editions-->6,698<!--/n--> prints do. A print holding products
has the editions they are priced in. That is mostly fewer than its set's, but a product of another group that lands in
a 2020 reprint set keeps the original's editions on its print. A print whose products TCGplayer prices in no edition
has the editions of the set it has a scan in (The Sacred Cards' Graceful Dice is Unlimited). Otherwise a print with
no priced product has its set's editions, except in a set that mixes `limited` with other editions. There Limited is
usually a few special prints (the God cards of Yugi's Legendary Decks) or all of them (a Duel Terminal set), so the
print has the editions most of the set's priced prints have, unless two lists tie. <!--n:prints_voted_editions-->80<!--/n--> prints get their editions
this way. A scan alone does not narrow a print with no product: most European prints of the early sets have a 1st
Edition scan and no Unlimited one, though both were printed.

**Key art.** `releases[0].keyArt` links to YGOPRODeck's set image (<!--n:keyart.ygoprodeck-->906<!--/n--> TCG sets), else to the pack art from
Yugipedia's set infobox (<!--n:keyart.yugipedia-->125<!--/n--> TCG sets and <!--n:keyart.ocg-->2,464<!--/n--> OCG sets). The `source` is the page the image is on. The images are links and are never copied. No source
hosts set logos: Konami's product pages show pack mockups and Yugipedia has no logo file for a set. So ygjson has key
art and no logos.

**OCG sets.** `import_ocg.py` imports <!--n:sets.ocg-->2,479<!--/n--> OCG sets (`market: "ocg"`, `source: "yugipedia"`, `editions: ["standard"]`)
across five OCG languages: <!--n:sets.ocg.ja-->1,487<!--/n--> Japanese (`ja`), <!--n:sets.ocg.ko-->631<!--/n--> Korean (`ko`), <!--n:sets.ocg.zh-CN-->191<!--/n--> Simplified Chinese (`zh-CN`),
<!--n:sets.ocg.en-AE-->152<!--/n--> Asian-English (`en-AE`) and <!--n:sets.ocg.zh-TW-->18<!--/n--> Traditional Chinese (`zh-TW`). Set card lists come from Yugipedia's
namespace 3006 (`Set Card Lists:<Set> (OCG-JP|JA|KR|AE|SC|TC)`), skipping Rush-Duel-only sets and `RD/` cards, and
cross-referencing Konami's official OCG pack lists (`ja`, `ko`, `ae`, `cn`) for `konamiDatabaseIds`, official localized
names and release dates. Where an OCG set shares a Yugipedia set page with a TCG set, `counterpart` links the OCG set
to its TCG counterpart (<!--n:sets.ocg.with_counterpart-->439<!--/n--> OCG sets) and links the TCG set back to its Japanese OCG counterpart (<!--n:sets.tcg.with_counterpart-->198<!--/n--> TCG sets).
OCG prints attach directly to the same card records as TCG prints and emit printings in the set's primary language,
tracked in `ids/printings/{ja,ko,en-AE,zh-CN,zh-TW}.json`.

## Cards and prints

A card has an `id`, an optional `passcode`, a `name` that equals `names.en`, and `names` in up to ten languages (`en`, `fr`,
`de`, `it`, `pt`, `es`, `ja`, `ko`, `zh-CN`, `zh-TW`) from Konami's Official Card Database and Yugipedia. Romanisations
(`romaji_name`, `ko_rr_name`, `sc_pinyin_name`) are not names and are left out. The other fields are:

- `kind`: monster, spell, trap, token or skill. <!--n:cards_monster-->9,479<!--/n--> cards are monsters.
- `frame`: YGOPRODeck's `frameType`.
- `attribute` (lower case), `monsterType` (on monsters and tokens: the 26 official monster types), `spellTrapSubtype`
  (on spells and traps: `Normal`, `Quick-Play`, `Continuous`, `Field`, `Equip`, `Ritual`, `Counter`), `skillCharacter`
  (on Speed Duel Skill Cards: the character name, with YGOPRODeck truncations fixed), `level`, `rank`, `linkRating`,
  `linkArrows`, `scale`, `atk`, `def`, `atkUnknown` and `defUnknown`. `rank` is the level of a Xyz monster, which
  YGOPRODeck reports as `level`. A monster that prints `?` omits `atk`/`def` and sets `atkUnknown: true` /
  `defUnknown: true`; a Link monster has neither `def` nor `defUnknown`.
- `hasEffect`, `isTuner`, `typeline` (the tokens of the type line in order, e.g. `["Cyberse", "Link", "Effect"]`),
  `subtypes` (summoning/card subtypes from the type line: `Normal`, `Effect`, `Ritual`, `Fusion`, `Synchro`, `Xyz`,
  `Pendulum`, `Link`), and `abilities` (monster abilities from the type line: `Flip`, `Gemini`, `Spirit`, `Toon`,
  `Tuner`, `Union`).
- `treatedAsName` and `treatedAsArchetypes`: structured rules parsed from `"always treated as"` clauses in the
  English card text (e.g. `A Legendary Ocean` -> `treatedAsName: "Umi"`, `Summoned Skull` ->
  `treatedAsArchetypes: ["Archfiend"]`).
- `rulings`: links to Konami's Official Card Database FAQ (`konami`) and YGOResources (`ygoresources`) for every card
  with an `identifiers.konamiId`.
- `isTournamentLegal`, `isMatchWinner`, `isPhysical` and `games`: whether the card is legal for official tournament play
  (<!--n:cards_tournament_legal-->14,505<!--/n--> cards; false for Tokens, Skill Cards, Konami-marked illegal prize Match
  Winners, illegal promos such as `Get Your Game On!`, 1-of-1 gifts `Tyler the Great Warrior` and `Decoy`, and
  non-physical cards), whether its text has a Match-winning condition (<!--n:cards_match_winner-->12<!--/n--> cards,
  including tournament-legal-but-banned `Victory Dragon` plus the 11 WCS prize cards), whether it has a physical paper
  release (<!--n:cards_non_physical-->71<!--/n--> digital-only/unprinted cards have `isPhysical: false`), and the games
  it exists in (`paper`, `master_duel`, `duel_links`). `AllCards.json` also adds evaluated `legalities` across all seven
  formats (see [Legality](#legality)).
- `text`: the card's effect text, flavor text (on Normal and Normal Pendulum monsters) and Pendulum effect by language
  (see Card text below).
- `archetypes`: archetype slugs.
- `tcgDate` and `ocgDate`: the card's first release in each (YGOPRODeck, backfilled from dated TCG prints, Konami's Card Database and OCG sets).
- `images`: links to YGOPRODeck's full image, small image and cropped art, one entry per artwork, plus
  `konamiIllustrationId` when linked to Konami's Card Database (`AllCards.json` adds each entry's deterministic
  `illustrationId` UUID).
- `identifiers`: `ygoprodeckId`, and `konamiId` (<!--n:cards_konami-->14,630<!--/n--> cards),
  `cardmarketMetacardId` (<!--n:cards_cardmarket-->14,433<!--/n-->) and `yugipediaIds` where known.
- `prints`: every print of the card.

<!--n:cards_no_print-->110<!--/n--> cards have no print. YGOPRODeck lists every card, but a print needs a set that lists it:
<!--n:cards_no_print.token-->70<!--/n--> are tokens no set lists, <!--n:cards_no_print.ocg-->38<!--/n--> are upcoming OCG cards whose set list is not yet
published or whose unofficial English name differs on Yugipedia, and <!--n:cards_no_print.other-->2<!--/n--> are announced cards still under a temporary id or from video games. They are kept, so a deck list or a legality event can
name them, and gain prints once a set lists them. YGOPRODeck's placeholder for unrevealed cards in deck lists
(`???`, `149694341`) is not a card and is left out.

A print has `id`, `set`, `number` (`LOB-001`), `region`, `rarity`, `editions` where they differ from the set's,
optional `artworkId` / `konamiIllustrationId`, `identifiers.tcgplayerProductIds`, `identifiers.cardmarketProductId`
and `tcgplayer`. `region` is the region/language letters between the set prefix and
the digits of the number: `LOB-EN001` has `EN`, `LOB-001` and `IOC-SE1` have none (`SE` marks a Special Edition slot;
`EXPP-SEKR1` has `KR`), `LAVD-ENS05` has `EN` because the letter after the region is a slot, and `TDIL-ENSE3` has `EN`
because `SE` marks a special edition. The commonest regions are `EN` (<!--n:region.EN-->45,580<!--/n--> prints), `JP` (<!--n:region.JP-->38,144<!--/n-->), `KR` (<!--n:region.KR-->34,756<!--/n-->), `SC` (<!--n:region.SC-->15,760<!--/n-->), `AE` (<!--n:region.AE-->10,987<!--/n-->), `TC` (<!--n:region.TC-->1,052<!--/n-->), `E` (<!--n:region.E-->732<!--/n-->) and `PT` (<!--n:region.PT-->239<!--/n-->).

**Artwork identity.** `import_artworks.py` resolves which artwork each print depicts (`<!--n:prints_with_artwork-->152,046<!--/n-->`
prints). Single-art cards carry their sole `card.images[0].id` as `artworkId` on every print. Multi-art candidates
(cards with multiple `images`, BabelCDB alternate-art passcodes, or art-related print variants) are matched against
Konami's Official Card Database (`card_en_<cid>.html` and `card_ja_<cid>.html`), whose `pack_iid_<N>` illustration
id (`konamiIllustrationId`) is language-independent across TCG and OCG. Prints with an unresolved or ambiguous
multi-art match go to `review/artworks.json` rather than into a guess. At build time, `AllPrintings.json` emits each
resolved artwork's deterministic `illustrationId` UUID (tracked in `ids/illustrations.json`), matching the
corresponding `card.images[].illustrationId` in `AllCards.json`.

**Scans.** A print's `scans` links Yugipedia's picture of that print in each edition (`{"first": ..., "unlimited":
...}` for TCG, `{"standard": ...}` for OCG), and a non-English language entry carries its own `scans`; a printing has
the one of its language and edition as `scan`. `import_scans.py` populates scans from Yugipedia's `Set Card Galleries:`
(namespace `3024`), verifying that each referenced `File:` is uploaded (never emitting redlinks) and matching filenames
uniquely by card name, set, region and rarity. Today <!--n:prints_with_scan-->99,209<!--/n--> prints have scans, with
<!--n:printings_with_scan-->111,361<!--/n--> primary (English TCG and OCG) printings and
<!--n:printings_with_scan.non_en-->59,939<!--/n--> non-English TCG printings carrying a `scan`.

**Cardmarket.** `import_cardmarket.py` reads Cardmarket's public Yu-Gi-Oh! (`idGame=3`) S3 catalogues
(`products_singles_3.json` and `products_nonsingles_3.json`) and attaches strictly 1:1 `cardmarketMetacardId` on cards
(<!--n:cards_cardmarket-->14,433<!--/n--> cards) and `cardmarketProductId` on prints (<!--n:prints_cardmarket-->49,717<!--/n-->
prints) and sealed products (<!--n:sealed.cardmarket-->333<!--/n--> products). Expansions are matched market-aware
(skipping legacy European split-code sets and guarding TCG vs OCG overlap), with curated overrides in
`mappings/cardmarket_expansions.json`. Multi-rarity / multi-print collisions inside an expansion and metacard
collisions are never guessed and go to `review/cardmarket.json`.

**Rarity.** A print's `rarity` is a code from `tools/rarities.py`, which maps YGOPRODeck's, TCGplayer's and Yugipedia's
free text onto <!--n:rarity_codes-->50<!--/n--> codes (`common`, `rare`, `super_rare`, `ultra_rare`, `secret_rare`, `qc_secret_rare`, `starlight_rare`,
`dt_normal_parallel`, `holographic_rare`, `20th_secret_rare` and so on). Text the table does not know becomes `unknown`, and the print keeps the source's
string as `rawRarity`, also once TCGplayer's rarity replaces `unknown` (`number+rarity-from-tcgplayer` below). The text
is often a note rather than a rarity: YGOPRODeck lists each new card of Magnificent Monsters a fourth time at `New`,
beside its Ultra, Starlight and Grand Master Rare. A print still `unknown` after TCGplayer, holding no product, is
dropped when its card has a print of a known rarity at the same set and number, because the note names no print of its
own. <!--n:prints_unknown-->0<!--/n--> prints are `unknown`; `review/rarities.json` counts each raw string. The table is the one
place that decides a rarity, its finish and its tier. TCGplayer's `Emblazoned Ultra Rare` and `Emblazoned Secret Rare`
are `ultra_rare` and `secret_rare`: Emblazoned is a treatment, and the product's `(EUR)` or `(ESR)` makes it a version
(see [Variants](#cards-and-prints)).

**Finish.** A printing is `nonfoil` for four rarities, `common`, `short_print`, `super_short_print` and `rare`.
Every other code is `foil`. An `unknown` rarity gives `null`: <!--n:printings_no_finish-->0<!--/n--> printings have no finish. TCGplayer prices a single
by edition and not by finish, so the finish is a property of the rarity.

**Tier.** `rarityTier` is a value ladder from 1 to 5, with a parallel rarity ranking with its base. The printing has
no tier when its rarity is `unknown`.

| Tier | Rarities |
|---|---|
| 1 | `common`, `short_print`, `super_short_print` |
| 2 | `rare`, `rare_parallel_rare`, `normal_parallel_rare`, `dt_normal_parallel`, `dt_rare_parallel`, `kc_common`, `kc_rare` |
| 3 | `super_rare`, `super_parallel_rare`, `dt_super_parallel` |
| 4 | `ultra_rare`, `ultimate_rare`, `ultra_parallel_rare`, `dt_ultra_parallel`, `gold_rare`, `premium_gold_rare`, `platinum_rare`, `starfoil_rare`, `mosaic_rare`, `shatterfoil_rare`, `kc_ultra`, and the Millennium rare, super and ultra |
| 5 | every other code: the secret families (including `20th_secret_rare` and `extra_secret_parallel`), ghost, holographic, starlight, collector's, grand master, Pharaoh's, Millennium secret and gold |

**Child sets.** TCGplayer sells some reprints under a group of their own. A group named `<set> (2020 Date Reprint)`
or `(2020 Reprint)` becomes a set `<parent id>-2020-reprint`, with the parent's code and type and the
parent set as its `parent`; its era follows its own release date. Its editions are the ones its own group's singles are priced in, or the parent's when
TCGplayer prices none. Its prints are copies of the parent's prints that the group's products name. Nine such
sets exist. The group `Invasion of Chaos (25th Anniversary Edition)` becomes `invasion-of-chaos-25th-anniversary-edition`
the same way. YGOPRODeck lists the other 25th Anniversary Edition sets itself, so they are ordinary sets.

**TCGplayer products.** A TCGCSV single is a product with a card number or a rarity. It is tied to a print in three
passes, so a loose match never takes a print an exact one wants. The first pass ties the number and the canonical
rarity within the group's set. The second takes the group's set and the number alone. The third looks for the number in
the other sets, for a set TCGplayer names differently. A product lands on one print only. A print holds several
products only when they are the same card at the same rarity, like the Red and Blue tin promos. Each print's
`tcgplayer.match` names the rule that tied it:

| `match` | Prints | Evidence |
|---|---|---|
| `number+rarity` | <!--n:match.number+rarity-->42,298<!--/n--> | the group's set has a print with this number and this rarity |
| `number+rarity-from-tcgplayer` | <!--n:match.number+rarity-from-tcgplayer-->193<!--/n--> | one print of the number had an `unknown` rarity, which takes TCGplayer's rarity and a new id |
| `number` | <!--n:match.number-->437<!--/n--> | the group's set has exactly one print of this number |
| `number-other-set` | <!--n:match.number-other-set-->3,059<!--/n--> | the group's set lacks the number, and exactly one other set has it |
| `minted` | <!--n:match.minted-->697<!--/n--> | no print has the number, or the number is held at another rarity, and the product's name is one card: the print is created from the product |

**Prints from TCGplayer.** YGOPRODeck lags TCGplayer and omits whole sets. When no print anywhere has a product's number
and its name is exactly one card, `import_tcgcsv.py` creates the print with `source: "tcgplayer"`, in the group's set, or
in a set it creates for a group that matched none. The same card at a second rarity under one number gets its own print
too. A token product lands only on a token card: `Token: Grinder Golem` is not the card Grinder Golem. Each run drops
and creates these prints again.

**Variants.** A product whose name carries a foil colour (`Blue`, `Green`, `Purple`, `Red`, `Silver`, `Bronze`), an art
letter (`A` to `G`) or `Version <n>` has a price of its own: Zaborg the Thunder Monarch lists at 129.99 in Blue and 4.49 in
Green under one number and rarity. It lands on its own print, a copy of the base print with `variant` set (`blue`, `b`,
`version-2`) and that variant at the end of the print id. A base print whose products are all versions keeps no product
and stays if YGOPRODeck lists it, and its id does not change.

A treatment does the same when another product shares its number and rarity and would stay on the base print: a stamp
(`judge-stamp`), an art (`alternate-art`, `extended-art`, `7th-art`), `emblazoned`, a misprint or a reissue
(`25th-anniversary-edition`). Cyberse Code Magician is 0.29 plain and 8.80 in Extended Art under `MAMO-EN017`. Alone under
its number a treatment is the print: Ghost Reaper & Winter Cherries (Alternate Art) is `RA03-EN014`, and no plain card has
that number.

A colour or art with a treatment is one version, with the tags joined in the order the name gives them
(`alternate-art-silver`, `a-alternate-art`). A product naming two colours or two treatments goes to review.

A print has one price per edition, so it holds several products only when they price different editions: <!--n:prints_several_products-->10<!--/n--> prints hold an
original and its 2020 reprint, which is sold as another edition. When two products of one card, rarity and version price
the same edition, the print keeps the one pricing the most editions, then the oldest, and the other goes to review
`conflicts`. Such a print's `tcgplayer.editionProducts` names the product pricing each edition (`{"limited": 108330,
"unlimited": 616043}`).

**Prices.** A printing's `tcgplayerPrice` is `{"productId", "subTypeName"}`, the two fields a TCGCSV price row is
keyed by, so a price joins a printing without guessing: `first` is priced as `1st Edition`, `unlimited` as `Unlimited`
and `limited` as `Limited`, on the print's one product or the one `editionProducts` names. A printing whose print has no
product has no `tcgplayerPrice`.

**Aliases.** A card's `aliases` are other English names shops sell it under: YGOPRODeck's `beta_name` (`Red-Eyes B.
Dragon`), which the card also carries as `betaName`, and TCGplayer's product name at any of its prints (`Stellarnova
Binding`). A name another card has is never an alias, so `Luster Dragon` is not an alias of `Luster Dragon #2`. Each
run of `import_tcgcsv` starts a card's aliases from its `betaName` and adds TCGplayer's names from the products it ties
in that run, so a name it wrote before never mints a print by itself, and a beta name TCGplayer spells the same way
stays when the product moves.

<!--n:prints_no_product-->1,470<!--/n--> prints have no product. A single no rule settles goes to `review/tcgplayer-2.json`: `unmatched` has the product
and the reason, and `conflicts` lists a product that would share a print with another card, another rarity, or an edition
another product already prices.
`tools/coverage_report.py` accounts for every product in category 2.

**Card text.** A card's `text` maps a language to `effect` (or `flavorText` on Normal and Normal Pendulum monsters)
and, on a Pendulum monster, `pendulumEffect`. The text is Konami's, reproduced as Konami published it, with leaked
wiki markup stripped and rejected by `validate.py`. English comes from YGOPRODeck (`desc`, or `monster_desc` and
`pend_desc` on a Pendulum monster). The other eight languages (`de`, `fr`, `it`, `es`, `pt`, `ja`, `ko`, `zh-CN`) come
from Konami's Official Card Database (`"source": "konami"`), with Yugipedia (`"source": "yugipedia"`) filling what
Konami's database lacks (including `zh-TW`). An empty text and Yugipedia's unofficial `translated_text` are never
shipped. `import_konami` and `import_languages` rewrite their non-English texts on each run.
The database holds it in `card_texts`. ygjson still copies no product description or card art, and its image fields
are links. See `NOTICE`.

## Languages

Every printing has a `language`: `en`, `fr`, `de`, `it`, `es` or `pt` for TCG printings, or `ja`, `ko`, `en-AE`,
`zh-CN` or `zh-TW` for OCG printings (where each OCG set has its own set record and prints in its primary language; see
[OCG sets](#sets)). `validate.py` checks every printing's `region` against its `language` (allowing only documented
Konami printing anomalies such as Spanish `POTD-EN*` prints and WCS 2015 Kyoto Asian-English `2015-JPP*` promos).
English TCG printings come from the print itself. A TCG print holds its printings in the other five TCG languages as
`languages`, one entry per language:

```json
"languages": {"fr": {"number": "LOB-FR001", "editions": ["unlimited"],
                     "scans": {"unlimited": "https://..."}, "source": "yugipedia"}}
```

`number` and `source` are always there. `editions` and `scans` are optional: with no `editions`, the set's
apply. `import_languages.py` reads Yugipedia's set card lists (`Set Card Lists:<set> (TCG-FR)` and so on) for every
TCG set (<!--n:languages.yugipedia-->189,812<!--/n--> entries). Its `editions` are parsed from the set page's
Yugipedia card galleries for that language when present.

Each language's printings are a flat list in `AllPrintings.json`. A printing in another language takes its `number`,
`region` (`FR` for `LOB-FR001`), `editions` and `scan` from its entry. It has
no `tcgplayer`, no `tcgplayerPrice` and no `tcgplayerProductIds`, since TCGplayer's catalogue lists English cards. Its
`uuid` and `oracleId` are derived as the English ones are. Its `source`, when it has one, is its print's: a French
printing of a colour version TCGplayer minted says `tcgplayer`, so `source` on a non-English printing never says who
gave the language, only the entry's `source` does.
Today <!--n:printings.fr-->51,217<!--/n--> printings are French, <!--n:printings.de-->52,467<!--/n--> German, <!--n:printings.it-->51,327<!--/n--> Italian, <!--n:printings.es-->48,632<!--/n--> Spanish and <!--n:printings.pt-->36,703<!--/n--> Portuguese, and <!--n:printings.ja-->42,613<!--/n--> are Japanese, <!--n:printings.ko-->35,374<!--/n--> Korean, <!--n:printings.zh-CN-->15,761<!--/n--> Simplified Chinese, <!--n:printings.en-AE-->12,106<!--/n--> Asian-English and <!--n:printings.zh-TW-->1,052<!--/n--> Traditional Chinese.

**Prints with no English printing.** <!--n:prints_no_english-->356<!--/n--> TCG prints have no English printing. Each is in a set with an English
release (most in the OTS Tournament Packs, promotional sets and regional exclusives), but is a printing the set's
English list lacks: a card it does not list, or a rarity of a card it does not give. `import_languages.py` groups
matching non-English set-list rows for the same `(set, card, rarity)` and mints a print with `source: "yugipedia"`, a
`languages` map and no English printing; its `number` is the number of its first language in the order `de`, `es`, `fr`,
`it`, `pt`. It carries no TCGplayer product, which is why `prints_no_product` leaves it out.

**The ledger.** `ids/printings/en.json` is the English printings' ledger; `de.json`, `es.json`, `fr.json`, `it.json`
and `pt.json` hold the other TCG languages, and `ja.json`, `ko.json`, `en-AE.json`, `zh-CN.json` and `zh-TW.json` hold
the OCG languages — each `{"printings": [...]}` sorted by id, with the same fields. A printing is
`<print uuid>:<language>:<edition>` in every language.

**Review.** `review/languages.json` lists what no rule placed, under `yugipedia`
(<!--n:review.languages.yugipedia-->746<!--/n-->). A row has the card, language, number, rarity and a `reason`:
`card-unmatched` (no card of ours has that name), `no-print` (we hold no matching print for it), `ambiguous` (several
prints or cards could take it, or the print already holds that language), `duplicate-row`, `rarity-unknown`, or
`number-taken` (the same card already holds that number in another set, so the printing would give one card a second
printing id; a printing on an English print is never refused by another such printing, as English prints of different
sets can share a number, as Dark Crisis and its 25th Anniversary Edition do).

**Card text from Yugipedia.** The names, card text and Konami database ids Konami's search index lacks come from the
card's Yugipedia page. Its text entries carry `"source": "yugipedia"` (see Card text), and the names it gives fill any
language Konami's database did not supply. A card is read when Konami's database lacks text in `fr`, `de`, `it`, `es`
or `pt`, lacks a Japanese text (for non-skill cards), or lacks a `konamiId`; its Yugipedia text is dropped and written
again on each run.

## Archetypes

`data/archetypes.json` holds the archetypes YGOPRODeck names (<!--n:archetypes.ygoprodeck-->673<!--/n-->) plus the TCG/OCG archetypes
Yugipedia lists (`Category:TCG and OCG archetypes`) with member cards that YGOPRODeck lacks (<!--n:archetypes.yugipedia-->147<!--/n-->).
`source` says which. `import_yugipedia.py` matches YGOPRODeck archetypes against Yugipedia's `Category:TCG and OCG
archetypes` and `Category:TCG and OCG series` (with Semantic MediaWiki printouts) to add localized `names`,
`isArchetype` and `identifiers.yugipediaId`. `isArchetype` is false for a series Konami does not call an archetype
(<!--n:archetypes.not_archetype-->123<!--/n--> today). A card's `archetypes` lists slugs, and `AllArchetypes.json` derives `members`, the card
ids of the archetype in numeric order, at build time. <!--n:archetypes.no_member-->0<!--/n--> archetypes have no member card yet.

## Sealed products

A sealed product is a TCGCSV product with neither a card number nor a rarity, in a group matched to a set. It lives
in `data/sealed/<set id>.json`. <!--n:sealed-->1,165<!--/n--> are listed.

`category` is one of booster_pack (<!--n:sealed.booster_pack-->395<!--/n-->), booster_box (<!--n:sealed.booster_box-->288<!--/n-->), display (<!--n:sealed.display-->114<!--/n-->),
structure_deck (<!--n:sealed.structure_deck-->79<!--/n-->), special_edition (<!--n:sealed.special_edition-->64<!--/n-->), tin (<!--n:sealed.tin-->43<!--/n-->),
collectors_set (<!--n:sealed.collectors_set-->74<!--/n-->), starter_deck (<!--n:sealed.starter_deck-->37<!--/n-->), deck (<!--n:sealed.deck-->22<!--/n-->),
mega_tin (<!--n:sealed.mega_tin-->15<!--/n-->), case (<!--n:sealed.case-->16<!--/n-->), bundle (<!--n:sealed.bundle-->6<!--/n-->),
promo_pack (<!--n:sealed.promo_pack-->5<!--/n-->) or other (<!--n:sealed.other-->7<!--/n-->). The category comes from ordered name rules, first match wins. A product that is an accessory, such as a
binder or a card box for a field center, is skipped and appears in no file. <!--n:sealed.no_set-->56<!--/n--> products in groups
with no set go to `review/sealed.json` under `noSet`.

`contents` lists only what a rule states:

- a booster box holds its series's standard pack count of the group's one booster pack with the same edition tag
  (`complete`: 24 for standard boosters, 36 for Duelist Pack 5D's/Yugi/Battle City/Rivals/Dimensional, Hidden Arsenal
  1–7, Battle Pack and Millennium Pack, 30 for Duelist Pack GX/Kaiba, 50 for Star Pack, and 5 for Gold Series 3). A
  mini box lists the pack without a count (`partial`);
- a case holds 12 of the group's one booster box (`complete`);
- a display lists the group's one pack, structure deck or starter deck without a count (`partial`);
- a booster pack has a `pool` of its set, with the edition from its tag (`partial`);
- a structure deck, starter deck, deck, tin, mega tin or special edition lists the prints of its set, without counts
  (`partial`), only when the set holds just that product's cards;
- anything else has no contents.

`contentsStatus` is `complete` when every item and count is stated (<!--n:sealed.status.complete-->239<!--/n--> products), `partial` when what is listed is
right but items or counts are missing (<!--n:sealed.status.partial-->690<!--/n-->), and `unknown` when nothing is stated (<!--n:sealed.status.unknown-->236<!--/n-->). Each product's `sources` cite
TCGplayer's product page.

## Legality

`legality/formats.json` defines seven formats: `tcg`, `ocg`, `traditional`, `goat`, `edison`, `speed_duel` and
`master_duel`. Each format carries a declarative `pool` object specifying which cards belong to its playable card pool
(allowed card `kind`s, `requireTournamentLegal`, release `market` and optional `releaseCutoff`/`excludePrintSets`/
`excludeCards`, required `setTypes` for Speed Duel, or digital `game` for Master Duel). `traditional` derives from `tcg`
via `derivesFrom` and `statusMap: {"banned": "limited"}`.

`legality/bans.json` holds events, sorted by card id, format and date. An event says a card's status in a format
changed. Stored event statuses are copies allowed: `banned` 0, `limited` 1, `semi_limited` 2 and `legal` 3. `not_legal`
is never stored as an event: at build time `build.py` evaluates every card against every format's `pool` and replays
events as of `meta.date`, emitting five-state `legalities` (`legal`, `limited`, `semi_limited`, `banned`, `not_legal`)
on every card in `AllCards.json` and in the SQLite `card_legalities` table. A card outside a format's card pool
(unreleased in that market, after a historical cutoff, non-tournament-legal, missing from Speed Duel sets, or absent
from Master Duel) evaluates as `not_legal`.

An event has `effective`, the date a source states, or `inForceBy`, the date the tool first saw the status. An
`inForceBy` date is a latest date: the change may have started earlier, and no source says when.

- **History.** Historical `tcg`, `ocg` and `speed_duel` events through October 2025 come from the retired YGOJSON
  snapshot and are retained verbatim in `legality/bans.json` with source `ygojson` (<!--n:events.ygojson-->2,847<!--/n-->
  events). `tools/legality.py` never rewrites or removes committed dated events, so this historical baseline stays
  intact without depending on YGOJSON at runtime.
- **Official Konami F&L lists.** For `tcg` (`en`) and `ocg` (`ja`), `tools/legality.py` reads Konami's official
  Forbidden & Limited pages (`db.yugioh-card.com/yugiohdb/forbidden_limited.action`), mapping cards directly by
  `identifiers.konamiId` with zero name matching (source `konami`, <!--n:events.konami-->0<!--/n--> events) and serving
  as the authoritative lead source for `tcg` and `ocg`.
- **Yugipedia dated lists.** From October 2025 onward for `tcg` and `ocg`, July 2025 onward for `speed_duel`, January
  2022 onward for `master_duel`, and on the static historical pages `April 2005 Lists` (`goat`, `2005-04-01`) and
  `March 2010 Lists (TCG)` (`edison`, `2010-03-01`), `tools/legality.py` parses Yugipedia's limitation list pages and
  follows each page's `next` link (source `yugipedia`, <!--n:events.yugipedia-->1,050<!--/n--> events). A complete list
  moves cards it leaves out back to `legal`; a list with an unmatched name moves only the cards it names (including
  explicit `limited_3` and `no_longer_on_list` entries in Speed Duel). The walk stops at a page of another medium or
  format, at a date that does not move forward, or at a page that drops over a quarter of the last list.
- **Exact dates replace undated ones.** `tools/legality.py` loads `bans.json` first and never rewrites or removes an
  event with `effective`. When a lead source disagrees with the dated events (including a previously restricted card
  that is now `legal` on a complete lead list), `merge` records an `inForceBy` row until a dated list catches up, then
  removes the `inForceBy` event once dated events give the same status on its date
  (<!--n:events.in_force_by-->0<!--/n--> undated rows remain). A restriction never goes because a source went silent,
  and an `inForceBy` event the dated events contradict stays visible.

The file holds <!--n:events-->3,897<!--/n--> events: <!--n:events.ocg-->1,572<!--/n--> in `ocg`, <!--n:events.tcg-->1,395<!--/n--> in
`tcg`, <!--n:events.master_duel-->647<!--/n--> in `master_duel`, <!--n:events.edison-->132<!--/n--> in `edison`,
<!--n:events.speed_duel-->78<!--/n--> in `speed_duel` and <!--n:events.goat-->73<!--/n--> in `goat`;
<!--n:events.banned-->699<!--/n--> `banned`, <!--n:events.limited-->1,356<!--/n--> `limited`,
<!--n:events.semi_limited-->917<!--/n--> `semi_limited` and <!--n:events.legal-->925<!--/n--> `legal`.

The history before October 2025 can miss a list. Konami's TCG lists of April 14, 2021 and March 10, 2023 have no events
here, so an event in the weeks after one of those dates reads as the list before it.

`uv run python tools/legality.py --check` replays the events to today and compares each card and format with the live
lead sources: Konami's official F&L lists for `tcg` and `ocg`, Yugipedia's current chains for `speed_duel` and
`master_duel`, and the static Yugipedia pages for `goat` and `edison`. It prints each difference and exits 1 if there
is any. A difference means a ban list changed since the last run: run `tools/legality.py --refresh` and commit
`bans.json`.

## Review files

| File | Lists |
|---|---|
| `review/rarities.json` | rarity strings that mapped to `unknown`, with the number of prints, and the count of duplicate rows YGOPRODeck repeats |
| `review/yugipedia.json` | sets with no page or infobox, infobox types the mapping lacks, pages shared by several sets, ambiguous parents |
| `review/tcgplayer-2.json` | TCGplayer products no rule could tie to a print (`unmatched`), products that would share a print (`conflicts`), groups with no set (`groups`), groups matched through an alias (`groupAliases`), and set editions none of the set's priced products is priced in (`unpricedEditions`) |
| `review/konami.json` | sets matched to Konami packs by normalised name (`setsMatchedByFallback`), Konami EN packs no set claimed (`konamiEnPacksUnclaimed`), non-token/non-skill cards missing `konamiId` (`cardsWithoutKonamiId`), and non-token cards missing both `tcgDate` and `ocgDate` (`cardsWithNoDates`) |
| `review/sealed.json` | sealed products in a group with no set (`noSet`) and products with category `other` |
| `review/languages.json` | non-English TCG printings from Yugipedia's set card lists no rule could place (`yugipedia`), each row with a `reason` (`card-unmatched`, `no-print`, `ambiguous`, `duplicate-row`, `rarity-unknown`, `number-taken`) |
| `review/ocg.json` | OCG set infobox types missing from `mappings/set_types.json` (`unmappedType`), unknown OCG rarities (`unknownRarity`), non-Rush-Duel OCG lists with zero matched cards (`emptySets`), and unmatched card names on OCG lists (`unmatchedCards`) |
| `review/artworks.json` | multi-art prints that could not be matched uniquely to a Konami illustration id (`unresolved`: `no-konami-match` or `ambiguous-konami-ciids`) |
| `review/cardmarket.json` | unmatched Cardmarket expansions (`expansionsUnmatched`), multi-metacard collisions (`metacardCollisions`), and the count of multi-print expansion collisions skipped (`printsMultiCollision`) |
| `review/ids.json` | retired prints and cards whose successors lead to no live id or to several, and the sets and archetypes the last run renamed, for a person to settle in `mappings/ids.json` |

### Hand decisions

A review item that is settled by hand is recorded once and honoured on every rebuild, each with its `why`:

- `mappings/ignore.json` accepts review items as they are:
  `{"tcgplayer-2": {"unmatched": [{"match": {"productId": 23322}, "why": "..."}]}}`. An entry matches every item of
  that list whose fields include all of `match`. On the next run the importer moves the matched items out of the list
  into the file's `ignored` section, so the lists hold only what is still to settle.
- `mappings/print_overrides.json` sets a print fact a source gets wrong:
  `{"prints": {"<print id>": {"editions": ["first"], "why": "..."}}}`. `import_tcgcsv.py` applies it last. Only
  `editions` can be set, since a print's set, number, rarity and variant make its id.
- `mappings/set_overrides.json` sets a set fact a source gets wrong, today the editions TCGplayer prices a set in when
  it was never printed in one of them: `{"sets": {"<set id>": {"editions": ["first"], "why": "..."}}}`.
  `import_tcgcsv.py` gives the set exactly those editions, and no print of it keeps another.

`validate.py` reports an entry with no `why`, an ignore entry that matches nothing (the item is gone: remove the
entry), an item still listed or still ignored after its entry changed (rerun the pipeline), an override whose
print does not exist or does not carry its values, and a set override whose set does not exist, does not carry its
editions, or has a print in an edition it leaves out. `pipeline.py` and `build.py` print how many items the review lists
still hold, and every release records them per list in `meta.reviewCounts`: the number to bring down.

`uv run python tools/coverage_report.py` reports where every TCGplayer product in category 2 ended up: on a print, on a
sealed product, skipped as an accessory, in a group published after today, or in review. `--strict` exits 1 if any
product is unaccounted for.

## Building

```sh
uv sync --group dev
uv run python tools/pipeline.py [--from STAGE] [--refresh SOURCE] [--offline]   # the eleven import stages, in order
uv run python tools/coverage_report.py [--strict] # where every TCGplayer product went
uv run python tools/legality.py            # ban list events
uv run python tools/validate.py [--online]
uv run python tools/build.py --version 0.2.0 [--date 2026-11-28]   # dist/: the data files, Uuids.json, the schemas
uv run python tools/changelog.py --since v0.2.0 --version 0.3.0   # dist/Changes.json, CHANGES.md
uv run python tools/package.py             # dist/*.json.gz, ygjson.sqlite.gz, SHA256SUMS
```

`pipeline.py` runs the import stages in order, each printing its summary:

| Stage | Adds |
|---|---|
| `import_ygoprodeck` | sets, cards, prints and archetypes |
| `import_yugipedia` | set types, series, parents, editions, key art, database ids, and Yugipedia archetype/series enrichment & memberships |
| `import_tcgcsv` | TCGplayer groups and products, and every set's and print's editions |
| `import_konami` | official Konami Card DB names and card text in eight non-English languages (`de`, `fr`, `it`, `es`, `pt`, `ja`, `ko`, `zh-CN`), missing `konamiId` / `konamiDatabaseIds`, missing Spell/Trap `spellTrapSubtype` and monster stats/typeline (via Konami DB or BabelCDB), and missing `tcgDate` / `ocgDate` |
| `import_languages` | non-English TCG printings (`fr`, `de`, `it`, `es`, `pt`) and set `releases` from Yugipedia's set card lists (minting non-EN-only prints where absent in English), plus card text, names and `konamiId` Konami DB lacks from Yugipedia card pages |
| `import_ocg` | OCG sets (`market: "ocg"`, `ja`/`ko`/`en-AE`/`zh-CN`/`zh-TW`) and prints from Yugipedia's set card lists and Konami's OCG pack lists, TCG↔OCG `counterpart` links, and missing `ocgDate` |
| `import_artworks` | per-print `artworkId` and Konami `konamiIllustrationId` (single-art fallback + Konami Card DB detail pages for multi-art candidates) |
| `import_scans` | verified Yugipedia `Set Card Galleries:` scans across TCG EN, TCG non-EN and OCG |
| `import_sealed` | sealed products and rule-based contents (booster box pack counts, cases, displays, pools and single-product decks/tins/special editions) |
| `import_cardmarket` | 1:1 Cardmarket `cardmarketMetacardId` on cards and `cardmarketProductId` on prints and sealed products |
| `ids` | the id ledger including `illustrations` (on a rename it exits 3, and the pipeline runs the stages once more) |

The order matters: each importer keeps what the earlier ones wrote and adds its own fields, so a rerun in order
changes nothing unless a source changed, and a stage run on its own, or out of order, can leave the data wrong without
saying so. The pipeline stops at the first stage that fails. `--from STAGE` starts at a later stage, and is refused
unless the stage before it completed in the last run, the data is still as that run left it (the pipeline keeps a hash
in `.cache/pipeline.json`), and every earlier source's cache holds the snapshot `sources.json` names. `--refresh
ygoprodeck`, `--refresh tcgcsv`, `--refresh konami`, `--refresh babelcdb` (master HEAD), `--refresh ocg` and `--refresh
cardmarket` download a source again before its stage; `--offline` downloads nothing, so a stage whose cache
is incomplete fails. The importers can still be run
one by one (`tools/import_*.py`, `tools/ids.py`), in this order. The downloads are cached under `.cache/`, which is never committed. YGOPRODeck
is fetched on the first run. Yugipedia pages and TCGCSV files are fetched when they are not cached, at one request per
second and one every half second. `--refresh` on
`import_ygoprodeck.py` and `import_tcgcsv.py` downloads into a new directory and puts it in place of the cache only once
every file has come, so a refresh that fails halfway leaves the old cache as it was. To take a newer Yugipedia snapshot,
move that cache aside and rebuild. Every download (`tools/fetch.py`) retries a 429, a 5xx, a network error or a reply
cut short, up to five tries with a doubling wait or what `Retry-After` asks, and Yugipedia is asked with `maxlag`; a
download that still fails stops the run with the URL and the reason. A cache file is written whole or not at all, and
one that is not valid JSON is fetched again. `import_tcgcsv.py` refuses a TCGCSV listing with no groups or
no products, and while a group the data holds is missing from the listing or has no products file, it leaves that
group's products, prints and set as they are.

`validate.py` checks every file against its schema, then every id and reference: print ids follow the rule, a print's
set exists, no parent loops, no TCGplayer product or group sits on two prints or sets, no Cardmarket metacard or
product sits on two records, every `artworkId` belongs to its card's `images`, archetype slugs exist, a
legality event names a card and a format that exist, a set's era holds its release date (or is its parent's when it has
none), an archetype's `name` is its `names.en`, and no name has a leading, trailing or doubled space. The schemas fix
the values of `tcgplayer.match`, `linkArrows`, the language keys of `names` and the sealed categories, the shape of
every id that points at a set, era, print or sealed product, and require `rawRarity` on a print whose rarity is
`unknown`; `schema/formats.schema.json` covers `legality/formats.json`. `--online` also asks TCGCSV whether every TCGplayer product id on
a print or a sealed product still exists in category 2. It downloads the catalogue into a temporary directory, about
660 requests.

`validate.py` also checks `sources.json` against its schema and against each cache under `.cache/` that exists, and
names the importer to rerun when a cache holds another snapshot. `build.py` runs the same checks, except the caches,
and refuses to write anything if one fails. It needs nothing from `.cache/`, so CI builds the release from the committed
data and copies `sources.json` into `meta.sources`. Before it writes, it also checks the four record files against
their release schemas (`tools/release_schema.py`, built from `schema/` so the two cannot drift apart) and
`Uuids.json` against `dataset_uuids.schema.json` and the records (`tools/uuids_file.py`). The schema check of
`AllPrintings.json` takes about a minute, so `validate.py` checks only that every record's `id` is its key, and CI
runs `build.py` as well.

`build.py` and `changelog.py` take `meta.date` from git: the UTC day of the last commit that changed `sets/`, `data/`,
`ids/` or `legality/`. That needs the whole history, so both refuse a shallow clone (`git fetch --unshallow`), unless
`--date` gives the date.

### Source decisions

- **YGOJSON retired.** Upstream YGOJSON stopped updating in October 2025. Every field it previously supplied is now
  sourced directly from actively maintained authorities: official non-English names, card text, set database ids,
  artwork illustration ids and F&L lists from Konami's Official Card Database (`import_konami.py`, `import_artworks.py`,
  `legality.py`); set metadata, editions, key art, archetypes/series, non-English TCG printings, OCG printings, scans
  and fallback card text from Yugipedia (`import_yugipedia.py`, `import_languages.py`, `import_ocg.py`,
  `import_scans.py`); and sealed product rules from TCGCSV (`import_sealed.py`). Only the immutable pre-October 2025
  banlist history in `legality/bans.json` keeps `"source": "ygojson"` for provenance.
- **YGOResources evaluated (link-only, not an importer).** `db.ygoresources.com` mirrors Konami's Official Card
  Database for card names, text and set listings, which `tools/konami_db.py` already fetches directly from Konami's own
  database across all nine locales. Its unique value is English-translated OCG rulings and Q&A, which are structured
  per-question pages rather than card catalog fields; ygjson links directly to each card's YGOResources ruling page via
  `card.rulings.ygoresources` (`https://db.ygoresources.com/card#<konamiId>`) alongside `card.rulings.konami`.

### Rebuilding a release

`sources.json` records, for the data on `main`, the snapshot of each source, written by the importer that read it:

| Source | Recorded | Written by |
|---|---|---|
| `ygoprodeck` | `databaseVersion` and `lastUpdate` from `checkDBVer.php` | `import_ygoprodeck.py` |
| `tcgcsv` | the latest `modifiedOn` among the groups | `import_tcgcsv.py` |
| `yugipedia` | the `pages` cached and the UTC day the newest was fetched (`fetchedThrough`) | `import_yugipedia.py`, `import_languages.py`, `import_ocg.py`, `import_scans.py`, `legality.py` |
| `konami` | the `locales`, per-locale `cards` counts, `pages` cached and `fetchedThrough` day | `import_konami.py`, `import_ocg.py`, `import_artworks.py` |
| `babelcdb` | the `master` `commit` and the row counts of `cards.cdb` and `cards-skills.cdb` | `import_konami.py` |
| `cardmarket` | `createdAt` and the counts of `singles` and `nonsingles` products | `import_cardmarket.py` |

Every release file carries the same object in `meta.sources`. A release's data is the commit it was tagged at, so to
rebuild one, check out its tag and run `uv run python tools/build.py --version <version>`, then `changelog.py` and
`package.py`: they read only committed files. To redo the imports themselves, run the pipeline above on that checkout.
BabelCDB comes back at its pinned commit (`import_konami.py` downloads BabelCDB at the commit `sources.json` pins).
YGOPRODeck, TCGCSV, Konami Card DB, Yugipedia and Cardmarket serve only today's data, so an exact rerun
needs the `.cache/` the release was imported from; `validate.py` says whether a cache is that one.

## Development

```sh
uv sync --group dev
uv run ruff check                          # lint
uv run mypy                                # types (tools/)
uv run pytest
uv run python tools/validate.py            # offline
uv run python tools/stats.py [--write]     # the README's numbers against the data; --write updates them
uv run python tools/validate.py --online   # also checks product ids against TCGCSV
uv run python tools/legality.py --check    # compares with live Konami and Yugipedia lists
```

CI runs only the offline checks (ruff, mypy, pytest, `validate.py`, `build.py`, `stats.py`, and the id ledger check against the previous state)
on every pull request, every push to `main` and every `v*` tag. Every count this README quotes sits between two HTML
comments, `n:<key>` before it and `/n` after it, which do not show once rendered; `tools/stats.py` computes them from the committed data and fails
when one differs, and `--write` rewrites them. The release paragraph names the version in `pyproject.toml` and the counts
of its tag, or of the working tree before the tag exists: to release, bump the version, run `stats.py --write`, commit
and tag. pytest includes `tests/test_pipeline.py`, which runs
`pipeline.py --offline` end to end on a small snapshot of the six sources (one set and three of its cards, in
`tests/fixtures/pipeline`, cut from a full cache by `tests/fixtures/make_pipeline_fixture.py`) and validates the result. The two live checks run weekly and on demand in
`live-checks.yml`; a failure there means the data needs refreshing and does not block anything. A `v*` tag also checks
that it matches the version in `pyproject.toml`, builds the release files and attaches them to a GitHub release.

`refresh.yml` runs every Monday, and on demand, and releases the data on its own. It downloads YGOPRODeck, TCGCSV,
Konami Card DB and Cardmarket again and takes BabelCDB's current commit (`pipeline.py --refresh
ygoprodeck --refresh tcgcsv --refresh konami --refresh babelcdb --refresh ocg --refresh
cardmarket`), updates the ban lists (`legality.py --refresh`), and runs pytest, `validate.py` and the ledger check against `main`.
When they pass and something in `sets/`, `data/`, `ids/` or `legality/` changed, it takes the next version
(`tools/next_version.py`: the next patch number once the version in `pyproject.toml` is tagged, else that version as
it is, so a version bumped by hand is released first), sets it with `uv version` and rewrites the README's numbers. It
commits that to the branch `refresh/sources`, opens a pull request and merges it itself (`main` takes changes only
through a pull request; its ruleset asks for no approval), tags the merge `vX.Y.Z`, and publishes the release with
`release.yml`, the same job a hand-pushed tag runs. The release notes open with the id changes and go on with the
refresh summary (`tools/refresh_summary.py`): the ids added and retired per kind, the ban-list events added and removed,
the review counts and `sources.json` before and after. A failing step merges nothing and leaves the run failed; a
refresh that changes no data releases nothing; only a run on `main` merges. Everything uses `GITHUB_TOKEN`, which
cannot start other workflows, so `ci.yml` does not run on the pull request, the merge or the tag: the same checks have
run before. If `main` moved during the run, the pull request is left open or the merge is not tagged, and the run
fails: run the workflow again (a merged version that was never tagged is released by the next run). If only the
release job fails, use "Re-run failed jobs" on the run's page, or run `release.yml` by hand with the tag: it builds
from the tag. The repository has to allow GitHub Actions to create pull requests (Settings > Actions > General).
`.cache` is kept between runs with `actions/cache`, so Yugipedia pages
are fetched once. Each
action is pinned to a commit SHA, with its release in a comment; Dependabot proposes new pins weekly.

## Licence

The tools and tests are MIT (`LICENSE`). The data and schemas are CC BY 4.0 (`LICENSE-DATA`). See `NOTICE` for what is
and is not copied from the sources. Yu-Gi-Oh! and its marks belong to Kazuki Takahashi/Shueisha and Konami. ygjson is
not affiliated with them, YGOPRODeck, Yugipedia or TCGplayer.
