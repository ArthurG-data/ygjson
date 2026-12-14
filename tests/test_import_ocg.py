import copy
import sqlite3

import pytest

import ids
import import_ocg as imp
import import_yugipedia
import konami_db
import package
import reconcile
import stats
import ygjson

ERAS = [
    {"code": "dm", "name": "Duel Monsters", "mechanic": "Fusion", "from": "1999-02-04", "to": "2005-05-31"},
    {"code": "sevens", "name": "SEVENS and beyond", "mechanic": "None", "from": "2020-08-07"},
]
MAPPING = import_yugipedia.load_mapping()


def _wiki(pageid: int, title: str, content: str) -> dict:
    return {
        "pageid": pageid,
        "title": title,
        "revisions": [{"slots": {"main": {"content": content}}}],
    }


def _tcg_set(set_id: str, name: str, code: str, yugipedia_id: int | None = None) -> dict:
    s: dict = {
        "id": set_id,
        "code": code,
        "name": name,
        "market": "tcg",
        "type": "booster",
        "era": "sevens",
        "editions": ["first"],
        "source": "ygoprodeck",
        "releases": [{"language": "en", "name": name, "releaseDate": "2024-02-09"}],
    }
    if yugipedia_id is not None:
        s["identifiers"] = {"yugipediaId": yugipedia_id}
    return s


def _card(card_id: str, name: str, kind: str = "monster", **extra) -> dict:
    c: dict = {
        "id": card_id,
        "passcode": int(card_id),
        "name": name,
        "names": {"en": name},
        "kind": kind,
        "frame": "normal" if kind == "monster" else kind,
        "hasEffect": False,
        "isTuner": False,
        "identifiers": {"ygoprodeckId": int(card_id)},
        "prints": [],
    }
    if kind == "monster":
        c.update(monsterType="Dragon", atk=3000, **{"def": 2500}, typeline=["Dragon", "Normal"], subtypes=["Normal"])
    elif kind in ("spell", "trap"):
        c["spellTrapSubtype"] = "Normal"
    c.update(extra)
    return c


# --- Title, header & Rush Duel filtering --------------------------------------------------------------------------


@pytest.mark.parametrize("title, expected", [
    ("Set Card Lists:Phantom Nightmare (OCG-JP)", ("Phantom Nightmare", "OCG-JP")),
    ("Set Card Lists:Vol.1 (OCG-JA)", ("Vol.1", "OCG-JA")),
    ("Set Card Lists:Phantom Nightmare (OCG-KR)", ("Phantom Nightmare", "OCG-KR")),
    ("Set Card Lists:Creation Pack 01 (OCG-AE)", ("Creation Pack 01", "OCG-AE")),
    ("Set Card Lists:Mega Pack 01 (OCG-SC)", ("Mega Pack 01", "OCG-SC")),
    ("Set Card Lists:Duelist Pack (OCG-TC)", ("Duelist Pack", "OCG-TC")),
    ("Set Card Lists:Phantom Nightmare (TCG-EN)", None),
    ("Phantom Nightmare", None),
])
def test_parse_ocg_title(title, expected):
    assert imp.parse_ocg_title(title) == expected


def test_set_page_target_follows_header_or_falls_back():
    w = "{{Set page header|set=Legend of Blue Eyes White Dragon (Japanese)}}\n{{Set list|LB-01; Foo; UR}}"
    assert imp.set_page_target(w, "Legend of Blue Eyes White Dragon") == "Legend of Blue Eyes White Dragon (Japanese)"
    assert imp.set_page_target("{{Set page header}}\n{{Set list|LB-01; Foo; UR}}", "Vol.1") == "Vol.1"


def test_is_rush_duel_set_keeps_mixed_ocg_promo_sets():
    assert imp.is_rush_duel_set("Yu-Gi-Oh! Rush Duel: Deck Modification Pack", {})
    assert imp.is_rush_duel_set("Some Promo", {"medium": "Rush Duel"})
    assert not imp.is_rush_duel_set("Weekly Shōnen Jump promotional cards", {"medium": "OCG, Rush Duel"})
    assert not imp.is_rush_duel_set("Phantom Nightmare", {"medium": "OCG, TCG"})


# --- Set list parsing & rarities ----------------------------------------------------------------------------------


def test_parse_ocg_set_list_handles_noabbr_bidi_placeholders_rush_and_descriptions():
    wikitext = """
{{Set list|region=JP|
PHNI-JP001\u202c; Dark Magician (card); Ultra Rare, Holographic Rare
RD/KP01-JP001; Sevens Road Magician; Rush Rare
PHNI-JP002; Blue-Eyes White Dragon; 20th Secret Rare, Rush Rare
????-JP???; Announced Dragon; Common
PHNI-JP005; Dark Magician; Secret Rare // description::(Alternate Art)
}}
{{Set list|options=noabbr|rarities=KC Common|
Blue-Eyes White Dragon
Dark Magician; Secret Rare (Special Red Version)
}}
"""
    rows = imp.parse_ocg_set_list(wikitext)
    assert [(r.number, r.name, r.rarities, r.description) for r in rows] == [
        ("PHNI-JP001", "Dark Magician", ("Ultra Rare", "Holographic Rare"), None),
        ("PHNI-JP002", "Blue-Eyes White Dragon", ("20th Secret Rare",), None),
        (None, "Announced Dragon", ("Common",), None),
        ("PHNI-JP005", "Dark Magician", ("Secret Rare",), "Alternate Art"),
        (None, "Blue-Eyes White Dragon", ("KC Common",), None),
        (None, "Dark Magician", ("Secret Rare (Special Red Version)",), None),
    ]


@pytest.mark.parametrize("raw, expected", [
    ("Holographic Rare", ("holographic_rare", None)),
    ("HGR", ("holographic_rare", None)),
    ("20th Secret Rare", ("20th_secret_rare", None)),
    ("20ScR", ("20th_secret_rare", None)),
    ("Kaiba Corporation Common", ("kc_common", None)),
    ("KCC", ("kc_common", None)),
    ("Normal Rare", ("short_print", None)),
    ("Secret Rare (Special Red Version)", ("secret_rare", "red")),
    ("ScRBlue", ("secret_rare", "blue")),
    ("Ultra Rare (Special Purple Version)", ("ultra_rare", "purple")),
])
def test_map_ocg_rarity(raw, expected):
    assert imp.map_ocg_rarity(raw) == expected


def test_build_ocg_prints_promotes_description_variant_on_duplicate_keys():
    cards = [_card("46986414", "Dark Magician"), _card("73915052", "Sheep Token", kind="token")]
    names = {"dark magician": ["46986414"], "sheep token": ["73915052"]}
    kinds = {c["id"]: c["kind"] for c in cards}
    rows = [
        imp.SetListRow("QCCU-JP001", "Dark Magician", ("Quarter Century Secret Rare",), "1st artwork"),
        imp.SetListRow("QCCU-JP001", "Dark Magician", ("Quarter Century Secret Rare",), "2nd artwork"),
        imp.SetListRow("QCCU-JP002", "Dark Magician", ("Secret Rare (Special Red Version)",)),
        imp.SetListRow("TK01-JP001", "Sheep Token", ("Normal Rare",)),
        imp.SetListRow("QCCU-JP099", "Unknown Monster", ("Common",)),
    ]
    by_card, unmatched, unk_r = imp.build_ocg_prints("qccu-jp", rows, names, kinds)
    assert unk_r == []
    assert unmatched == [("Unknown Monster", "QCCU-JP099")]
    dm_prints = {p["id"]: p for p in by_card["46986414"]}
    assert set(dm_prints) == {
        "qccu-jp:46986414:QCCU-JP001:qc_secret_rare:1st-art",
        "qccu-jp:46986414:QCCU-JP001:qc_secret_rare:2nd-art",
        "qccu-jp:46986414:QCCU-JP002:secret_rare:red",
    }
    assert dm_prints["qccu-jp:46986414:QCCU-JP002:secret_rare:red"]["variant"] == "red"
    assert dm_prints["qccu-jp:46986414:QCCU-JP002:secret_rare:red"]["region"] == "JP"
    assert by_card["73915052"][0]["rarity"] == "short_print"


@pytest.mark.parametrize("raw, expected", [
    ("Weekly Shōnen Jump 2001, Issue 36–37", "weekly-shonen-jump-2001-issue-36-37"),
    ("Saikyō Jump March 2015", "saikyo-jump-march-2015"),
    ("Jump Ryū Vol.08", "jump-ryu-vol-08"),
    ("Evil★Twin Duel Set", "evil-twin-duel-set"),
])
def test_ocg_slugify_transliterates_diacritics_preserving_symbols(raw, expected):
    assert imp._ocg_slugify(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("alternate artwork", "alternate-art"),
    ("alternate art", "alternate-art"),
    ("new artwork", "new-art"),
    ("2nd artwork", "2nd-art"),
    ("manga-style color version", "manga-color"),
    ("manga-style monochrome version", "manga-monochrome"),
    ("extended art", "extended-art"),
])
def test_normalize_variant_aligns_with_tcg_vocabulary(raw, expected):
    assert imp.normalize_variant(raw) == expected


# --- Konami pack matching & end-to-end build ----------------------------------------------------------------------


def _pack(pid: int, name: str, release_date: str) -> konami_db.PackEntry:
    return konami_db.PackEntry(
        pid=pid,
        name=name,
        release_date=release_date,
        category="Core",
        category_class="packc1",
        subcategory=release_date[:4],
    )


def test_match_konami_packs_prefers_pid_then_exact_name_and_date():
    packs = [
        _pack(2000001, "PHANTOM NIGHTMARE", "2023-10-28"),
        _pack(2000002, "Vol.1", "1999-02-04"),
    ]
    cands = [
        ("phantom-nightmare-jp", "Phantom Nightmare", {"ja_database_id": "2000001"}),
        ("vol-1-jp", "Vol.1", {"ja_name": "Vol.1", "jp_release_date": "February 4, 1999"}),
    ]
    matched = imp.match_konami_packs(cands, imp.REGIONS["OCG-JP"], packs)
    assert matched["phantom-nightmare-jp"].pid == 2000001
    assert matched["vol-1-jp"].pid == 2000002


def test_match_konami_packs_resolves_contested_pids_and_rejects_stale_dates():
    packs = [
        _pack(1010001387000, "인피니트 포비든", "2024-07-24"),
        _pack(73315002, "스트럭처 덱 － 리볼버 －", "2019-06-19"),
        _pack(7141401000, "토너먼트 팩 Vol.1", "2004-08-04"),
    ]
    cands = [
        # Alphabetically earlier bonus pack must NOT beat main set on shared pid.
        ("infinite-forbidden-1-bonus-pack-kr", "Infinite Forbidden +1 Bonus Pack", {
            "ko_database_id": "1010001387000", "ko_name": "인피니트 포비든 스페셜 팩", "kr_release_date": "July 24, 2024",
        }),
        ("the-infinite-forbidden-kr", "The Infinite Forbidden", {
            "ko_database_id": "1010001387000", "ko_name": "인피니트 포비든", "kr_release_date": "July 24, 2024",
        }),
        # Contested pid where Revolver's name matches while Lord of Magician's does not.
        ("structure-deck-r-lord-of-magician-kr", "Structure Deck R: Lord of Magician", {
            "ko_database_id": "73315002", "ko_name": "STRUCTURE DECK R － 로드 오브 매지션 －", "kr_release_date": "June 18, 2019",
        }),
        ("structure-deck-revolver-kr", "Structure Deck: Revolver", {
            "ko_database_id": "73315002", "ko_name": "STRUCTURE DECK － 리볼버", "kr_release_date": "October 11, 2019",
        }),
        # Uncontested pid whose Konami pack date is > 400 days off must be rejected.
        ("tournament-pack-2008-vol-1-kr", "Tournament Pack 2008 Vol.1", {
            "ko_database_id": "7141401000", "ko_name": "토너먼트 팩 2008 Vol.1", "kr_release_date": "March 15, 2008",
        }),
    ]
    matched = imp.match_konami_packs(cands, imp.REGIONS["OCG-KR"], packs)
    assert matched["the-infinite-forbidden-kr"].pid == 1010001387000
    assert "infinite-forbidden-1-bonus-pack-kr" not in matched
    assert matched["structure-deck-revolver-kr"].pid == 73315002
    assert "structure-deck-r-lord-of-magician-kr" not in matched
    assert "tournament-pack-2008-vol-1-kr" not in matched


def test_build_skips_series_aggregate_pages_but_keeps_undated_unique_sets():
    cards = [_card("46986414", "Dark Magician"), _card("89631139", "Blue-Eyes White Dragon")]
    list_pages = {
        "Set Card Lists:V Jump August 2024 promotional card (OCG-JP)": _wiki(
            1, "Set Card Lists:V Jump August 2024 promotional card (OCG-JP)",
            "{{Set list|VJMP-JP255; Dark Magician; Ultra Rare}}",
        ),
        # Undated series-aggregate WITH infobox whose cards are already covered by individual sets -> skipped.
        "Set Card Lists:V Jump promotional cards (OCG-JP)": _wiki(
            2, "Set Card Lists:V Jump promotional cards (OCG-JP)",
            "{{Set list|VJMP-JP255; Dark Magician; Ultra Rare}}",
        ),
        # Base page with NO infobox -> skipped.
        "Set Card Lists:V Jump Edition (series) (OCG-JP)": _wiki(
            3, "Set Card Lists:V Jump Edition (series) (OCG-JP)",
            "{{Set list|VE01-JP001; Blue-Eyes White Dragon; Ultra Rare}}",
        ),
        # Undated real set WITH infobox and unique cards -> kept.
        "Set Card Lists:Half-Deck: DARK (OCG-TC)": _wiki(
            4, "Set Card Lists:Half-Deck: DARK (OCG-TC)",
            "{{Set list|HD13-TC001; Blue-Eyes White Dragon; Common}}",
        ),
    }
    base_pages = {
        "V Jump August 2024 promotional card": _wiki(
            10, "V Jump August 2024 promotional card",
            "{{Infobox set|type=[[Magazine promotional card]]|jp_release_date=June 21, 2024}}",
        ),
        "V Jump promotional cards": _wiki(
            11, "V Jump promotional cards",
            "{{Infobox set|type=[[Magazine promotional card]]}}",
        ),
        "V Jump Edition (series)": _wiki(12, "V Jump Edition (series)", "Just prose, no infobox."),
        "Half-Deck: DARK": _wiki(13, "Half-Deck: DARK", "{{Infobox set|type=[[Starter Deck]]}}"),
    }
    sets, _, run_stats = imp.build([], cards, list_pages, base_pages, {}, ERAS, MAPPING)
    assert {s["id"] for s in sets} == {"v-jump-august-2024-promotional-card-jp", "half-deck-dark-tc"}
    assert run_stats["seriesSkipped"] == 2


def test_select_refresh_targets_reads_cache_independently_of_sets_json(tmp_path):
    import datetime

    import yugipedia

    cache = tmp_path / "yugipedia"
    cache.mkdir()
    pages = {
        "Set Card Lists:Old Booster (OCG-JP)": _wiki(1, "Set Card Lists:Old Booster (OCG-JP)", "{{Set page header}}"),
        "Old Booster": _wiki(2, "Old Booster", "{{Infobox set|jp_release_date=January 1, 2005}}"),
        "Set Card Lists:Recent Booster (OCG-JP)": _wiki(
            3, "Set Card Lists:Recent Booster (OCG-JP)", "{{Set page header|set=Recent Booster (set)}}",
        ),
        "Recent Booster (set)": _wiki(4, "Recent Booster (set)", "{{Infobox set|jp_release_date=November 1, 2026}}"),
        "Set Card Lists:Upcoming Booster (OCG-JP)": _wiki(
            5, "Set Card Lists:Upcoming Booster (OCG-JP)", "{{Set page header}}",
        ),
        "Upcoming Booster": _wiki(6, "Upcoming Booster", "{{Infobox set|type=[[Core Booster]]}}"),
    }
    for title, page in pages.items():
        yugipedia._write(yugipedia.title_path(title, cache), page)

    titles = [t for t in pages if t.startswith("Set Card Lists:")]
    r_lists, r_bases = imp.select_refresh_targets(titles, cache, datetime.date(2026, 12, 13))
    assert r_lists == {
        "Set Card Lists:Recent Booster (OCG-JP)",
        "Set Card Lists:Upcoming Booster (OCG-JP)",
    }
    assert r_bases == {"Recent Booster (set)", "Upcoming Booster"}


def test_check_ocg_count_guard():
    assert imp.check_ocg_count(0, 0, 2400) is not None
    assert imp.check_ocg_count(2500, 1000, 2400) is not None
    assert imp.check_ocg_count(2500, 2350, 2400) is None
    assert imp.check_ocg_count(2, 2, 0) is None


def test_build_end_to_end_validates_is_idempotent_and_integrates_with_ids_package_and_stats(tmp_path):
    tcg_phni = _tcg_set("phantom-nightmare", "Phantom Nightmare", "PHNI", yugipedia_id=9001)
    cards = [
        _card("46986414", "Dark Magician", tcgDate="2002-03-08", ocgDate="1999-03-27"),
        _card("89631139", "Blue-Eyes White Dragon"),  # missing ocgDate: backfilled from Vol.1 (1999-02-04)
    ]

    list_pages = {
        "Set Card Lists:Phantom Nightmare (OCG-JP)": _wiki(
            101,
            "Set Card Lists:Phantom Nightmare (OCG-JP)",
            "{{Set page header}}\n{{Set list|region=JP|\nPHNI-JP001; Dark Magician; Ultra Rare, Holographic Rare\n}}",
        ),
        "Set Card Lists:Phantom Nightmare (OCG-KR)": _wiki(
            102,
            "Set Card Lists:Phantom Nightmare (OCG-KR)",
            "{{Set page header}}\n{{Set list|region=KR|\nPHNI-KR001; Dark Magician; Ultra Rare\n}}",
        ),
        "Set Card Lists:Vol.1 (OCG-JP)": _wiki(
            103,
            "Set Card Lists:Vol.1 (OCG-JP)",
            "{{Set page header|set=Vol.1 (set)}}\n{{Set list|options=noabbr|\nBlue-Eyes White Dragon; Ultra Rare\n}}",
        ),
        "Set Card Lists:Vol.1 (OCG-JA)": _wiki(
            104,
            "Set Card Lists:Vol.1 (OCG-JA)",
            "{{Set page header|set=Vol.1 (set)}}\n{{Set list|options=noabbr|\nBlue-Eyes White Dragon; Ultra Rare\n}}",
        ),
        "Set Card Lists:Empty Token Pack (OCG-JP)": _wiki(
            105,
            "Set Card Lists:Empty Token Pack (OCG-JP)",
            "{{Set list|TK01-JP001; Nonexistent Token; Common}}",
        ),
    }
    base_pages = {
        "Phantom Nightmare": _wiki(
            9001,
            "Phantom Nightmare",
            """{{Infobox set
| type = [[Core Booster]]
| series = Core Booster
| ja_name = ファントム・ナイトメア
| ko_name = 팬텀 나이트메어
| jp_prefix = PHNI-JP
| kr_prefix = PHNI-KR
| jp_release_date = October 28, 2023
| kr_release_date = January 18, 2024
| ja_database_id = 20001342
| ko_database_id = 70001342
}}""",
        ),
        "Vol.1 (set)": _wiki(
            9002,
            "Vol.1 (set)",
            """{{Infobox set
| type = [[Booster Pack]]
| ja_name = Vol.1
| jp_release_date = February 4, 1999
}}""",
        ),
        "Empty Token Pack": _wiki(9003, "Empty Token Pack", "{{Infobox set|type = [[Booster Pack]]}}"),
    }
    konami_packs = {
        "ja": [_pack(20001342, "PHANTOM NIGHTMARE", "2023-10-28")],
        "ko": [_pack(70001342, "팬텀 나이트메어", "2024-01-18")],
    }

    sets, review, run_stats = imp.build(
        [copy.deepcopy(tcg_phni)],
        cards,
        list_pages,
        base_pages,
        konami_packs,
        ERAS,
        MAPPING,
    )
    by_id = {s["id"]: s for s in sets}
    assert set(by_id) == {
        "phantom-nightmare",
        "phantom-nightmare-jp",
        "phantom-nightmare-kr",
        "vol-1-jp",
        "vol-1-ja",
    }

    # Counterparts link OCG -> TCG and TCG -> OCG-JP.
    assert by_id["phantom-nightmare"]["counterpart"] == "phantom-nightmare-jp"
    assert by_id["phantom-nightmare-jp"]["counterpart"] == "phantom-nightmare"
    assert by_id["phantom-nightmare-kr"]["counterpart"] == "phantom-nightmare"
    assert by_id["phantom-nightmare-jp"]["market"] == "ocg"
    assert by_id["phantom-nightmare-jp"]["editions"] == ["standard"]
    assert by_id["phantom-nightmare-jp"]["releases"] == [{
        "language": "ja",
        "name": "PHANTOM NIGHTMARE",
        "releaseDate": "2023-10-28",
        "prefix": "PHNI-JP",
    }]
    assert by_id["vol-1-jp"]["era"] == "dm"

    # Distinct identities for OCG-JP vs OCG-JA even on shared yugipediaId.
    assert reconcile.set_identity(by_id["vol-1-jp"]) != reconcile.set_identity(by_id["vol-1-ja"])
    assert reconcile.set_identity(by_id["phantom-nightmare"]) != reconcile.set_identity(by_id["phantom-nightmare-jp"])

    # ocgDate backfilled for Blue-Eyes (1999-02-04) and preserved for Dark Magician (1999-03-27).
    cards_by_id = {c["id"]: c for c in cards}
    assert cards_by_id["89631139"]["ocgDate"] == "1999-02-04"
    assert cards_by_id["46986414"]["ocgDate"] == "1999-03-27"
    assert run_stats["ocgDatesAdded"] == 1
    assert len(review["emptySets"]) == 1

    # Schema and cross-file validation pass cleanly.
    card_files = {
        "046": {"cards": [cards_by_id["46986414"]]},
        "089": {"cards": [cards_by_id["89631139"]]},
    }
    archetypes = {"archetypes": []}
    assert ygjson.validate(sets, ERAS, card_files, archetypes) == []

    # Idempotency: running build() a second time changes nothing.
    cards_copy = copy.deepcopy(cards)
    sets2, review2, _ = imp.build(copy.deepcopy(sets), cards_copy, list_pages, base_pages, konami_packs, ERAS, MAPPING)
    assert sets2 == sets
    assert cards_copy == cards
    assert review2 == review

    # Ledger, flatten, SQLite packaging (with market & language indexes), and stats integration.
    ledger = ids.run({k: {} for k in ids.KINDS}, sets, card_files, archetypes, {}, ({}, {}), {})[0]
    assert ids.schema_errors(ledger) == []
    flat = ygjson.flatten(sets, card_files, archetypes, ledger=ledger)
    ocg_printings = [p for p in flat["printings"].values() if p["market"] == "ocg"]
    assert len(ocg_printings) == 5
    assert {p["language"] for p in ocg_printings} == {"ja", "ko"}
    assert all(p["edition"] == "standard" and "tcgplayer" not in p for p in ocg_printings)

    docs = {
        "AllSets": {"meta": {"version": "0.6.0", "date": "2026-12-13"}, "data": flat["sets"]},
        "AllCards": {"meta": {"version": "0.6.0", "date": "2026-12-13"}, "data": flat["cards"]},
        "AllPrintings": {"meta": {"version": "0.6.0", "date": "2026-12-13"}, "data": flat["printings"]},
        "AllArchetypes": {"meta": {"version": "0.6.0", "date": "2026-12-13"}, "data": flat["archetypes"]},
        "AllProducts": {"meta": {"version": "0.6.0", "date": "2026-12-13"}, "data": flat["products"]},
        "Legality": {"meta": {"version": "0.6.0", "date": "2026-12-13"}, "data": {"formats": [], "events": []}},
        "Ids": {"meta": {"version": "0.6.0", "date": "2026-12-13"}, "data": ledger},
    }
    db_path = tmp_path / "ygjson.sqlite"
    package.load(docs, db_path)
    db = sqlite3.connect(db_path)
    indexes = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert {"sets_market", "printings_market", "printings_language"} <= indexes
    assert db.execute("SELECT count(*) FROM sets WHERE market = 'ocg'").fetchone() == (4,)
    assert db.execute("SELECT count(*) FROM printings WHERE market = 'ocg' AND language = 'ja'").fetchone() == (4,)
    assert db.execute("SELECT counterpart FROM sets WHERE id = 'phantom-nightmare'").fetchone() == (
        "phantom-nightmare-jp",
    )

    counts = stats.counts(
        {"sets": sets, "cards": card_files, "archetypes": [], "sealed": [], "events": []},
        {},
    )
    assert counts["sets.tcg"] == 1 and counts["sets.ocg"] == 4
    assert counts["prints.ocg"] == 5 and counts["printings.ja"] == 4 and counts["printings.ko"] == 1
    assert counts["printings"] == 0 and counts["prints_no_product"] == 0 and counts["prints_no_english"] == 0


def test_era_from_year_resolves_unambiguous_years_only():
    eras = [
        {"code": "zexal", "from": "2011-08-12", "to": "2014-07-10"},
        {"code": "arc_v", "from": "2014-07-11", "to": "2017-07-20"},
        {"code": "vrains", "from": "2017-07-21"},
    ]
    assert imp._era_from_year({"tc_release_date": "2015"}, ("tc",), eras) == "arc_v"
    assert imp._era_from_year({"tc_release_date": "2014"}, ("tc",), eras) is None  # spans two eras
    assert imp._era_from_year({"tc_release_date": "2015-03-01"}, ("tc",), eras) is None
    assert imp._era_from_year({}, ("tc",), eras) is None


# --- OCG parent resolution ----------------------------------------------------------------------------------------


def _ocg_set_stub(set_id: str, code: str, name: str, kind: str = "booster") -> dict:
    return {
        "id": set_id,
        "code": code,
        "name": name,
        "market": "ocg",
        "type": kind,
        "editions": ["standard"],
        "source": "yugipedia",
        "releases": [{"language": "ja", "name": name}],
    }


def test_find_ocg_parents_resolves_infobox_links_strictly_within_same_region():
    sets = [
        _ocg_set_stub("phantom-nightmare-jp", "PHNI", "Phantom Nightmare (OCG-JP)"),
        _ocg_set_stub("phantom-nightmare-1-bonus-pack-jp", "PHNI", "Phantom Nightmare +1 Bonus Pack (OCG-JP)"),
        _ocg_set_stub("phantom-nightmare-1-bonus-pack-kr", "PHNI", "Phantom Nightmare +1 Bonus Pack (OCG-KR)"),
        _ocg_set_stub("the-infinite-forbidden-jp", "INFO", "The Infinite Forbidden (OCG-JP)"),
        _ocg_set_stub("infinite-forbidden-1-bonus-pack-jp", "INFO", "Infinite Forbidden +1 Bonus Pack (OCG-JP)"),
        _ocg_set_stub("starter-deck-2013-jp", "ST13", "Starter Deck 2013 (OCG-JP)", kind="starter_deck"),
        _ocg_set_stub("starter-deck-2013-enhancement-pack-jp", "ST13", "Starter Deck 2013 Enhancement Pack (OCG-JP)"),
        _ocg_set_stub("sd-dinosaur-kr", "SD09", "Structure Deck: Dinosaur's Rage (OCG-KR)", kind="structure_deck"),
        _ocg_set_stub("sd-dinosaur-se-kr", "SD09", "Structure Deck: Dinosaur's Rage Special Edition (OCG-KR)",
                      kind="special_edition"),
    ]
    meta = {
        "phantom-nightmare-jp": {"region": "OCG-JP", "base_title": "Phantom Nightmare", "ib": {}, "ib_raw": {}},
        "phantom-nightmare-1-bonus-pack-jp": {
            "region": "OCG-JP", "base_title": "Phantom Nightmare +1 Bonus Pack", "ib": {},
            "ib_raw": {"main_set": "Phantom Nightmare"},
        },
        # OCG-KR has no Phantom Nightmare main set here: must NOT cross-link to phantom-nightmare-jp!
        "phantom-nightmare-1-bonus-pack-kr": {
            "region": "OCG-KR", "base_title": "Phantom Nightmare +1 Bonus Pack", "ib": {},
            "ib_raw": {"main_set": "Phantom Nightmare"},
        },
        "the-infinite-forbidden-jp": {
            "region": "OCG-JP", "base_title": "The Infinite Forbidden", "ib": {}, "ib_raw": {},
        },
        # Leading "The " dropped in Yugipedia main_set still resolves cleanly.
        "infinite-forbidden-1-bonus-pack-jp": {
            "region": "OCG-JP", "base_title": "Infinite Forbidden +1 Bonus Pack", "ib": {},
            "ib_raw": {"main_set": "Infinite Forbidden"},
        },
        "starter-deck-2013-jp": {
            "region": "OCG-JP", "base_title": "Starter Deck 2013", "ib": {},
            "ib_raw": {"other_sets": "''Starter Deck 2013 Enhancement Pack''"},
        },
        "starter-deck-2013-enhancement-pack-jp": {
            "region": "OCG-JP", "base_title": "Starter Deck 2013 Enhancement Pack", "ib": {}, "ib_raw": {},
        },
        "sd-dinosaur-kr": {
            "region": "OCG-KR", "base_title": "Structure Deck: Dinosaur's Rage", "ib": {},
            "ib_raw": {"special_edition": "Structure Deck: Dinosaur's Rage Special Edition"},
        },
        "sd-dinosaur-se-kr": {
            "region": "OCG-KR", "base_title": "Structure Deck: Dinosaur's Rage Special Edition",
            "ib": {}, "ib_raw": {},
        },
    }
    found, ambiguous = imp.find_ocg_parents(sets, meta)
    assert ambiguous == {}
    assert found == {
        "phantom-nightmare-1-bonus-pack-jp": ("phantom-nightmare-jp", "main_set"),
        "infinite-forbidden-1-bonus-pack-jp": ("the-infinite-forbidden-jp", "main_set"),
        "starter-deck-2013-enhancement-pack-jp": ("starter-deck-2013-jp", "other_sets"),
        "sd-dinosaur-se-kr": ("sd-dinosaur-kr", "special_edition"),
    }
    assert "phantom-nightmare-1-bonus-pack-kr" not in found


def test_find_ocg_parents_prefix_fallback_links_subsets_and_skips_sequels():
    sets = [
        _ocg_set_stub("cyberdark-impact-jp", "CDIP", "Cyberdark Impact (OCG-JP)"),
        _ocg_set_stub("cyberdark-impact-vendor-edition-jp", "CDIP", "Cyberdark Impact: Vendor Edition (OCG-JP)"),
        _ocg_set_stub("sd-fire-kings-jp", "SR14", "Structure Deck R: Onslaught of the Fire Kings (OCG-JP)",
                      kind="structure_deck"),
        _ocg_set_stub("sd-fire-kings-pack-jp", "UNKNOWN",
                      "Structure Deck R: Onslaught of the Fire Kings Ruler Pack (OCG-JP)"),
        _ocg_set_stub("age-of-overlord-jp", "AGOV", "Age of Overlord (OCG-JP)"),
        _ocg_set_stub("age-of-overlord-1-bonus-pack-jp", "UNKNOWN", "Age of Overlord +1 Bonus Pack (OCG-JP)"),
        _ocg_set_stub("movie-pack-kr", "MOV", "Movie Pack (OCG-KR)"),
        _ocg_set_stub("movie-pack-vol-2-kr", "MOV", "Movie Pack Vol.2 (OCG-KR)"),
        _ocg_set_stub("structure-deck-deluxe-set-jp", "SDX", "Structure Deck: Deluxe Set (OCG-JP)",
                      kind="special_edition"),
        _ocg_set_stub("structure-deck-deluxe-set-volume-2-jp", "SDX",
                      "Structure Deck: Deluxe Set Volume 2 (OCG-JP)", kind="special_edition"),
        _ocg_set_stub("terminal-world-jp", "TW01", "Terminal World (OCG-JP)"),
        _ocg_set_stub("terminal-world-2-jp", "TW02", "Terminal World 2 (OCG-JP)"),
    ]
    meta = {
        "cyberdark-impact-jp": {"region": "OCG-JP", "base_title": "Cyberdark Impact", "ib": {},
                                "ib_raw": {"vendor_edition": "yes"}},
        "cyberdark-impact-vendor-edition-jp": {"region": "OCG-JP", "base_title": "Cyberdark Impact: Vendor Edition",
                                               "ib": {}, "ib_raw": {"main_set": "yes"}},
        "sd-fire-kings-jp": {"region": "OCG-JP", "base_title": "Structure Deck R: Onslaught of the Fire Kings",
                             "ib": {}, "ib_raw": {}},
        "sd-fire-kings-pack-jp": {
            "region": "OCG-JP", "base_title": "Structure Deck R: Onslaught of the Fire Kings Ruler Pack",
            "ib": {}, "ib_raw": {},
        },
        "age-of-overlord-jp": {"region": "OCG-JP", "base_title": "Age of Overlord", "ib": {}, "ib_raw": {}},
        "age-of-overlord-1-bonus-pack-jp": {
            "region": "OCG-JP", "base_title": "Age of Overlord +1 Bonus Pack", "ib": {}, "ib_raw": {},
        },
        "movie-pack-kr": {"region": "OCG-KR", "base_title": "Movie Pack", "ib": {}, "ib_raw": {}},
        "movie-pack-vol-2-kr": {"region": "OCG-KR", "base_title": "Movie Pack Vol.2", "ib": {}, "ib_raw": {}},
        "structure-deck-deluxe-set-jp": {"region": "OCG-JP", "base_title": "Structure Deck: Deluxe Set",
                                         "ib": {}, "ib_raw": {}},
        "structure-deck-deluxe-set-volume-2-jp": {
            "region": "OCG-JP", "base_title": "Structure Deck: Deluxe Set Volume 2", "ib": {}, "ib_raw": {},
        },
        "terminal-world-jp": {"region": "OCG-JP", "base_title": "Terminal World", "ib": {}, "ib_raw": {}},
        "terminal-world-2-jp": {"region": "OCG-JP", "base_title": "Terminal World 2", "ib": {}, "ib_raw": {}},
    }
    found, ambiguous = imp.find_ocg_parents(sets, meta)
    assert ambiguous == {}
    assert found == {
        "cyberdark-impact-vendor-edition-jp": ("cyberdark-impact-jp", "name_prefix"),
        "sd-fire-kings-pack-jp": ("sd-fire-kings-jp", "name_prefix"),
        "age-of-overlord-1-bonus-pack-jp": ("age-of-overlord-jp", "name_prefix"),
    }


def test_find_ocg_parents_drops_cycles_and_records_ambiguity():
    sets = [
        _ocg_set_stub("a-jp", "AAA", "Alpha Set (OCG-JP)"),
        _ocg_set_stub("b-jp", "BBB", "Beta Set (OCG-JP)"),
        _ocg_set_stub("c-jp", "CCC", "Gamma Pack (OCG-JP)"),
    ]
    meta = {
        "a-jp": {"region": "OCG-JP", "base_title": "Alpha Set", "ib": {}, "ib_raw": {"main_set": "Beta Set"}},
        "b-jp": {"region": "OCG-JP", "base_title": "Beta Set", "ib": {}, "ib_raw": {"main_set": "Alpha Set"}},
        "c-jp": {"region": "OCG-JP", "base_title": "Gamma Pack", "ib": {},
                 "ib_raw": {"main_set": "Alpha Set", "parent_set": "Beta Set"}},
    }
    found, ambiguous = imp.find_ocg_parents(sets, meta)
    assert found == {}
    assert ambiguous == {"c-jp": ["a-jp", "b-jp"]}


def test_build_links_ocg_parents_and_inherits_era_on_undated_child():
    cards = [_card("46986414", "Dark Magician")]
    list_pages = {
        "Set Card Lists:Phantom Nightmare (OCG-JP)": _wiki(
            101, "Set Card Lists:Phantom Nightmare (OCG-JP)",
            "{{Set list|region=JP|\nPHNI-JP001; Dark Magician; Ultra Rare\n}}",
        ),
        "Set Card Lists:Phantom Nightmare +1 Bonus Pack (OCG-JP)": _wiki(
            102, "Set Card Lists:Phantom Nightmare +1 Bonus Pack (OCG-JP)",
            "{{Set list|region=JP|\nPHNI-JPS01; Dark Magician; Quarter Century Secret Rare\n}}",
        ),
    }
    base_pages = {
        "Phantom Nightmare": _wiki(
            201, "Phantom Nightmare",
            "{{Infobox set|type=Booster Pack|series=Core Booster|jp_release_date=October 28, 2023}}",
        ),
        # Undated bonus pack: must inherit era="sevens" from parent Phantom Nightmare!
        "Phantom Nightmare +1 Bonus Pack": _wiki(
            202, "Phantom Nightmare +1 Bonus Pack",
            "{{Infobox set|type=Booster Pack|main_set=Phantom Nightmare}}",
        ),
    }
    sets, review, run_stats = imp.build([], cards, list_pages, base_pages, {}, ERAS, MAPPING)
    by_id = {s["id"]: s for s in sets}
    assert by_id["phantom-nightmare-1-bonus-pack-jp"]["parent"] == "phantom-nightmare-jp"
    assert by_id["phantom-nightmare-1-bonus-pack-jp"]["era"] == "sevens"
    assert run_stats["parentsLinked"] == 1
    assert review["parentCandidates"] == []
    assert ygjson.validate(sets, ERAS, {"046": {"cards": cards}}, {"archetypes": []}) == []
