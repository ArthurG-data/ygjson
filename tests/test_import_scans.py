from __future__ import annotations

import json

import import_scans
import yugipedia


def test_yugipedia_img_url_uses_md5_and_rfc3986_encoding():
    url = yugipedia.img_url("File:Dark Magician's Knight.png")
    assert url.startswith("https://img.yugipedia.com/")
    assert url.endswith("/Dark_Magician%27s_Knight.png")
    # Matches known hash path for `"A_Case_for_K9"-Mate's_Base-Master_Duel.png`.
    assert yugipedia.img_url('"A Case for K9"-Mate\'s Base-Master Duel.png') == (
        "https://img.yugipedia.com/4/48/%22A_Case_for_K9%22-Mate%27s_Base-Master_Duel.png"
    )


def test_parse_gallery_title_tcg_and_ocg():
    assert import_scans.parse_gallery_title("Set Card Galleries:Duelist Nexus (TCG-EN-1E)") == (
        "Duelist Nexus", "tcg", "EN", "en", "first",
    )
    assert import_scans.parse_gallery_title("Set Card Galleries:Duelist Nexus (TCG-FR-1E)") == (
        "Duelist Nexus", "tcg", "FR", "fr", "first",
    )
    assert import_scans.parse_gallery_title("Set Card Galleries:20th Anniversary Duelist Box (OCG-JP)") == (
        "20th Anniversary Duelist Box", "ocg", "JP", "jp", "standard",
    )
    assert import_scans.parse_gallery_title("Set Card Galleries:Invalid") is None


def test_parse_scan_filename_variants_and_skip_tokens():
    assert import_scans.parse_scan_filename("BlueEyesWhiteDragon-LOB-EN-UR-1E.png") == (
        "blueeyeswhitedragon", "LOB", "EN", "ultra_rare", ("1e",),
    )
    assert import_scans.parse_scan_filename("DarkMagician-20TH-JP-20ScR.png") == (
        "darkmagician", "20TH", "JP", "20th_secret_rare", (),
    )
    assert import_scans.parse_scan_filename("AshBlossomJoyousSpring-MAGO-EN-PGR-1E-AA.png") == (
        "ashblossomjoyousspring", "MAGO", "EN", "premium_gold_rare", ("1e", "aa"),
    )
    assert import_scans.parse_scan_filename("DarkMagician-LOB-EN-UR-OP.png") is None


def test_backfill_from_ygojson_covers_tcgplayer_minted_and_colour_variants(tmp_path):
    ygo_sets = [{
        "id": "ygo-set-1",
        "locales": {
            "en": {
                "prefix": "LDS1-EN",
                "cardImages": {
                    "1st": {
                        "p-plain": "https://img.yugipedia.com/plain.png",
                        "p-blue": "https://img.yugipedia.com/blue.png",
                    },
                },
            },
        },
        "contents": [{
            "locales": ["en"],
            "cards": [
                {"id": "p-plain", "card": "ygo-card-1", "suffix": "001", "rarity": "ultra"},
                {"id": "p-blue", "card": "ygo-card-1", "suffix": "001", "rarity": "ultra-blue"},
            ],
        }],
    }]
    (tmp_path / "sets.json").write_text(json.dumps(ygo_sets), encoding="utf-8")

    sets = [{"id": "lds1", "name": "Legendary Duelists: Season 1", "editions": ["first"],
             "identifiers": {"ygojsonId": "ygo-set-1"}}]
    cards = [{
        "id": "89631139",
        "name": "Blue-Eyes White Dragon",
        "identifiers": {"ygojsonId": "ygo-card-1"},
        "prints": [
            {"id": "lds1:89631139:LDS1-EN001:ultra_rare", "set": "lds1", "number": "LDS1-EN001",
             "rarity": "ultra_rare", "source": "tcgplayer"},
            {"id": "lds1:89631139:LDS1-EN001:ultra_rare:blue", "set": "lds1", "number": "LDS1-EN001",
             "rarity": "ultra_rare", "variant": "blue", "source": "tcgplayer"},
        ],
    }]

    added = import_scans.backfill_from_ygojson(sets, cards, ygojson_cache=tmp_path)
    assert added == 2
    assert cards[0]["prints"][0]["scans"] == {"first": "https://img.yugipedia.com/plain.png"}
    assert cards[0]["prints"][1]["scans"] == {"first": "https://img.yugipedia.com/blue.png"}


def test_backfill_from_galleries_populates_en_non_en_and_ocg_without_overwriting(tmp_path):
    titles = [
        "Set Card Galleries:Duelist Nexus (TCG-EN-1E)",
        "Set Card Galleries:Duelist Nexus (TCG-FR-1E)",
        "Set Card Galleries:Duelist Nexus (OCG-JP)",
    ]
    (tmp_path / "allpages_3024.json").write_text(json.dumps({"namespace": 3024, "titles": titles}), encoding="utf-8")
    for title, imgs in [
        (titles[0], ["AltergeistAdminia-DUNE-EN-UR-1E.png"]),
        (titles[1], ["AltergeistAdminia-DUNE-FR-UR-1E.png"]),
        (titles[2], ["AltergeistAdminia-DUNE-JP-UR.png"]),
    ]:
        yugipedia._write(
            yugipedia.gallery_path(title, tmp_path),
            {"title": title, "images": imgs, "verified": yugipedia.GALLERY_VERIFY_VERSION},
        )

    sets = [
        {"id": "dune", "name": "Duelist Nexus", "market": "tcg", "editions": ["first"]},
        {"id": "dune-jp", "name": "Duelist Nexus (OCG-JP)", "market": "ocg", "editions": ["standard"]},
    ]
    cards = [{
        "id": "100",
        "name": "Altergeist Adminia",
        "prints": [
            {
                "id": "dune:100:DUNE-EN048:ultra_rare", "set": "dune", "number": "DUNE-EN048",
                "rarity": "ultra_rare", "source": "ygoprodeck",
                "languages": {"fr": {"number": "DUNE-FR048", "editions": ["first"], "source": "yugipedia"}},
            },
            {
                "id": "dune-jp:100:DUNE-JP048:ultra_rare", "set": "dune-jp", "number": "DUNE-JP048",
                "rarity": "ultra_rare", "source": "yugipedia",
            },
        ],
    }]

    galleries, primary, non_en = import_scans.backfill_from_galleries(sets, cards, yugipedia_cache=tmp_path)
    assert galleries == 3
    assert primary == 2
    assert non_en == 1
    assert cards[0]["prints"][0]["scans"]["first"] == yugipedia.img_url("AltergeistAdminia-DUNE-EN-UR-1E.png")
    assert cards[0]["prints"][0]["languages"]["fr"]["scans"]["first"] == yugipedia.img_url(
        "AltergeistAdminia-DUNE-FR-UR-1E.png"
    )
    assert cards[0]["prints"][1]["scans"]["standard"] == yugipedia.img_url("AltergeistAdminia-DUNE-JP-UR.png")


def test_gallery_images_filters_out_redlinks(tmp_path, monkeypatch):
    title = "Set Card Galleries:Test Set (TCG-FR-1E)"
    monkeypatch.setattr(yugipedia, "_images_query", lambda params: {
        "query": {"pages": [{"pageid": 1, "title": title, "images": [
            {"title": "File:Exists-TST-FR-UR-1E.png"},
            {"title": "File:StubNoBinary-TST-FR-UR-1E.png"},
            {"title": "File:Redlink-TST-FR-UR-1E.png"},
        ]}]},
    })
    monkeypatch.setattr(yugipedia, "_existing_images_query", lambda params: {
        "query": {"pages": [
            {"pageid": 10, "title": "File:Exists-TST-FR-UR-1E.png",
             "imagerepository": "local", "imageinfo": [{}]},
            {"pageid": 11, "title": "File:StubNoBinary-TST-FR-UR-1E.png",
             "imagerepository": ""},
            {"missing": True, "title": "File:Redlink-TST-FR-UR-1E.png",
             "imagerepository": ""},
        ]},
    })
    got = yugipedia.gallery_images([title], cache=tmp_path)
    assert got == {title: ["Exists-TST-FR-UR-1E.png"]}


def test_check_optional_pages_allows_empty_batchcomplete():
    import pytest

    import fetch

    yugipedia._check_optional_pages({"batchcomplete": True}, {})
    with pytest.raises(fetch.Refuse):
        yugipedia._check_optional_pages({}, {})
    with pytest.raises(fetch.Retry):
        yugipedia._check_optional_pages({"error": {"code": "maxlag", "info": "lag"}}, {"Retry-After": "5"})


def test_pick_print_rejects_rarity_mismatch_and_unknown_rarity():
    sole = [{"id": "s:1:S-JP001:ultra_rare", "rarity": "ultra_rare"}]
    assert import_scans._pick_print_for_file(sole, "secret_rare", ()) is None
    assert import_scans._pick_print_for_file(sole, None, ()) is None
    assert import_scans._pick_print_for_file(sole, "ultra_rare", ()) is sole[0]

    parsed = import_scans.parse_scan_filename("ChaosRuler-SUB1-JP-ScRBlue.png")
    assert parsed == ("chaosruler", "SUB1", "JP", "secret_rare", ("blue",))
    parsed_ml = import_scans.parse_scan_filename("MagiciansCircle-MB01-JP-MLR.png")
    assert parsed_ml == ("magicianscircle", "MB01", "JP", "millennium_rare", ())


def test_backfill_from_galleries_skips_editions_not_on_print(tmp_path):
    titles = [
        "Set Card Galleries:Pharaoh's Servant (TCG-EN-1E)",
        "Set Card Galleries:Pharaoh's Servant (TCG-FR-1E)",
    ]
    (tmp_path / "allpages_3024.json").write_text(json.dumps({"namespace": 3024, "titles": titles}), encoding="utf-8")
    for title, fname in [
        (titles[0], "ThousandEyesIdol-PSV-NA-C-1E.jpg"),
        (titles[1], "ThousandEyesIdol-PSV-FR-C-1E.jpg"),
    ]:
        yugipedia._write(
            yugipedia.gallery_path(title, tmp_path),
            {"title": title, "images": [fname], "verified": yugipedia.GALLERY_VERIFY_VERSION},
        )

    sets = [{"id": "psv", "name": "Pharaoh's Servant", "market": "tcg", "editions": ["first", "unlimited"]}]
    cards = [{
        "id": "27125110",
        "name": "Thousand-Eyes Idol",
        "prints": [{
            "id": "psv:27125110:PSV-083:common", "set": "psv", "number": "PSV-083",
            "rarity": "common", "editions": ["unlimited"], "source": "ygoprodeck",
            "languages": {"fr": {"number": "PSV-F083", "editions": ["unlimited"], "source": "yugipedia"}},
        }],
    }]
    galleries, primary, non_en = import_scans.backfill_from_galleries(sets, cards, yugipedia_cache=tmp_path)
    assert (galleries, primary, non_en) == (0, 0, 0)
    assert "scans" not in cards[0]["prints"][0]
    assert "scans" not in cards[0]["prints"][0]["languages"]["fr"]


def test_pick_print_blc1_cyber_dragon_colour_and_alt_art():
    en020 = {"id": "blc1:70095154:BLC1-EN020:ultra_rare", "rarity": "ultra_rare"}
    en020_silver = {"id": "blc1:70095154:BLC1-EN020:ultra_rare:silver", "rarity": "ultra_rare", "variant": "silver"}
    en021 = {"id": "blc1:70095154:BLC1-EN021:ultra_rare", "rarity": "ultra_rare"}
    en021_silver_aa = {
        "id": "blc1:70095154:BLC1-EN021:ultra_rare:alternate-art-silver",
        "rarity": "ultra_rare",
        "variant": "alternate-art-silver",
    }
    cands = [en020, en020_silver, en021, en021_silver_aa]

    def pick(fname: str, pool: list[dict] = cands) -> dict | None:
        parsed = import_scans.parse_scan_filename(fname)
        assert parsed is not None
        return import_scans._pick_print_for_file(pool, parsed[3], parsed[4])

    # Plain and plain-AA must never land on the silver prints, and are ambiguous across the two plain prints.
    assert pick("CyberDragon-BLC1-EN-UR-1E.png") is None
    assert pick("CyberDragon-BLC1-EN-UR-1E-AA.png") is None
    # Silver matches the non-alt silver print; Silver-AA matches the alternate-art-silver print.
    assert pick("CyberDragon-BLC1-EN-UR-1E-Silver.png") is en020_silver
    assert pick("CyberDragon-BLC1-EN-UR-1E-Silver-AA.png") is en021_silver_aa
    # Even when a colour print is the sole candidate, plain or non-colour AA scans never attach to it.
    assert pick("CyberDragon-BLC1-EN-UR-1E.png", [en020_silver]) is None
    assert pick("CyberDragon-BLC1-EN-UR-1E-AA.png", [en021_silver_aa]) is None
    assert pick("CyberDragon-BLC1-EN-UR-1E-Silver.png", [en021_silver_aa]) is None
    assert pick("CyberDragon-BLC1-EN-UR-1E-Silver-AA.png", [en020_silver]) is None


def test_parse_scan_filename_supports_pharaohs_rare_codes():
    assert import_scans.parse_scan_filename("SlifertheSkyDragon-KICO-EN-URPR-1E.png") == (
        "slifertheskydragon", "KICO", "EN", "pharaohs_rare", ("1e",))
    assert import_scans.parse_scan_filename("SlifertheSkyDragon-KICO-EN-ScRPR-1E.png") == (
        "slifertheskydragon", "KICO", "EN", "secret_pharaohs_rare", ("1e",))


def test_prune_invalid_scans_drops_bad_editions_gifs_and_sibling_rarity_mismatches():
    sets = [{"id": "genf", "editions": ["first", "unlimited"], "market": "tcg"}]
    cards = [{
        "id": "1",
        "name": "Number 17: Leviathan Dragon",
        "prints": [
            {
                "id": "genf:1:GENF-EN039:ultra_rare", "set": "genf", "number": "GENF-EN039",
                "rarity": "ultra_rare", "editions": ["first"],
                "scans": {
                    "first": "https://ms.yugipedia.com/Number17LeviathanDragon-GENF-EN-UR-1E.png",
                    "unlimited": "https://ms.yugipedia.com/Number17LeviathanDragon-GENF-EN-UR-UE.png",
                },
                "languages": {
                    "fr": {
                        "number": "GENF-FR039", "editions": ["first"], "source": "ygojson",
                        "scans": {"first": "https://ms.yugipedia.com/Number17LeviathanDragon-GENF-FR-GR-1E.png"},
                    },
                    "es": {
                        "number": "GENF-SP039", "editions": ["first"], "source": "ygojson",
                        "scans": {"first": "https://ms.yugipedia.com/Number17LeviathanDragon-GENF-SP-UR-1E.gif"},
                    },
                },
            },
            {
                "id": "genf:1:GENF-EN039:ghost_rare", "set": "genf", "number": "GENF-EN039",
                "rarity": "ghost_rare", "editions": ["first"],
            },
        ],
    }]
    pruned = import_scans.prune_invalid_scans(sets, cards)
    assert pruned == 3
    ur = cards[0]["prints"][0]
    assert ur["scans"] == {"first": "https://ms.yugipedia.com/Number17LeviathanDragon-GENF-EN-UR-1E.png"}
    assert "scans" not in ur["languages"]["fr"]
    assert "scans" not in ur["languages"]["es"]


