from __future__ import annotations

import babelcdb
import ids
import import_artworks
import konami_db
import reconcile
import ygjson


def _card(cid: str, name: str, images: list[int], prints: list[dict], *, passcode: int | None = None,
          konami_id: int | None = None) -> dict:
    c: dict = {
        "id": cid,
        "name": name,
        "images": [{"id": i, "full": f"https://example.com/{i}.jpg"} for i in images],
        "prints": prints,
        "identifiers": {},
    }
    if passcode is not None:
        c["passcode"] = passcode
    if konami_id is not None:
        c["identifiers"]["konamiId"] = konami_id
    return c


def _kp(pid: int, number: str | None, ciid: int | None, rarity_name: str | None = "Ultra Rare",
        rarity_abbr: str | None = "UR") -> konami_db.CardPrint:
    return konami_db.CardPrint(
        pid=pid, pack_name="Pack", card_number=number, release_date="2020-01-01",
        illustration_id=ciid, rarity_id=1, rarity_abbr=rarity_abbr, rarity_name=rarity_name,
    )


def test_single_art_card_gets_sole_artwork_id_on_every_print():
    card = _card("123", "Plain Monster", [123], [
        {"id": "s1:123:S1-EN001:common", "set": "s1", "number": "S1-EN001", "rarity": "common"},
        {"id": "s2:123:S2-JP001:rare", "set": "s2", "number": "S2-JP001", "rarity": "rare"},
    ], passcode=123)
    review = import_artworks.resolve_card(card, [], {}, None, candidate=False)
    assert review == []
    assert [p["artworkId"] for p in card["prints"]] == [123, 123]
    assert all("konamiIllustrationId" not in p for p in card["prints"])


def test_multi_art_card_matches_konami_by_number_rarity_and_variant():
    card = _card("14558127", "Ash Blossom & Joyous Spring", [14558127, 14558128], [
        {"id": "macr:14558127:MACR-EN036:secret_rare", "set": "macr", "number": "MACR-EN036", "rarity": "secret_rare"},
        {"id": "dude:14558127:DUDE-EN003:ultra_rare", "set": "dude", "number": "DUDE-EN003", "rarity": "ultra_rare"},
        {"id": "ra04:14558127:RA04-EN001:secret_rare", "set": "ra04", "number": "RA04-EN001", "rarity": "secret_rare"},
        {"id": "ra04:14558127:RA04-EN001:secret_rare:alternate-art", "set": "ra04", "number": "RA04-EN001",
         "rarity": "secret_rare", "variant": "alternate-art"},
    ], passcode=14558127, konami_id=12950)
    detail_en = konami_db.CardDetail(
        cid=12950, name="Ash Blossom", ruby=None, locales=("en", "ja"), illustration_ids=(1, 2),
        prints=(
            _kp(100, "MACR-EN036", 1, "Secret Rare", "ScR"),
            _kp(200, "DUDE-EN003", 2, "Ultra Rare", "UR"),
            _kp(300, "RA04-EN001", 1, "Secret Rare", "ScR"),
            _kp(300, "RA04-EN001", 2, "Secret Rare", "ScR"),
        ),
    )
    review = import_artworks.resolve_card(card, [detail_en], {}, None, candidate=True)
    assert review == []
    assert card["images"][0]["konamiIllustrationId"] == 1
    assert card["images"][1]["konamiIllustrationId"] == 2
    by_id = {p["id"]: p for p in card["prints"]}
    assert by_id["macr:14558127:MACR-EN036:secret_rare"]["artworkId"] == 14558127
    assert by_id["dude:14558127:DUDE-EN003:ultra_rare"]["artworkId"] == 14558128
    assert by_id["ra04:14558127:RA04-EN001:secret_rare"]["artworkId"] == 14558127
    assert by_id["ra04:14558127:RA04-EN001:secret_rare:alternate-art"]["artworkId"] == 14558128


def test_two_images_with_three_konami_ciids_does_not_guess_second_image():
    card = _card("14558127", "Ash Blossom & Joyous Spring", [14558127, 14558128], [
        {"id": "macr:14558127:MACR-EN036:secret_rare", "set": "macr", "number": "MACR-EN036", "rarity": "secret_rare"},
        {"id": "dude:14558127:DUDE-EN003:ultra_rare", "set": "dude", "number": "DUDE-EN003", "rarity": "ultra_rare"},
        {"id": "qcac-jp:14558127:QCAC-JP050:qc_secret_rare", "set": "qcac-jp", "number": "QCAC-JP050",
         "rarity": "qc_secret_rare"},
    ], passcode=14558127, konami_id=12950)
    detail_en = konami_db.CardDetail(
        cid=12950, name="Ash Blossom", ruby=None, locales=("en", "ja"), illustration_ids=(1, 2, 3),
        prints=(
            _kp(100, "MACR-EN036", 1, "Secret Rare", "ScR"),
            _kp(200, "DUDE-EN003", 2, "Ultra Rare", "UR"),
        ),
    )
    detail_ja = konami_db.CardDetail(
        cid=12950, name="灰流うらら", ruby=None, locales=("en", "ja"), illustration_ids=(1, 2, 3),
        prints=(_kp(400, "QCAC-JP050", 3, "クォーターセンチュリーシークレットレア", "QCSE"),),
    )
    review = import_artworks.resolve_card(card, [detail_en, detail_ja], {}, None, candidate=True)
    assert review == []
    assert card["images"][0]["konamiIllustrationId"] == 1
    assert "konamiIllustrationId" not in card["images"][1]
    by_id = {p["id"]: p for p in card["prints"]}
    assert by_id["macr:14558127:MACR-EN036:secret_rare"]["artworkId"] == 14558127
    # Neither ciid=2 nor ciid=3 is guessed onto images[1] when Konami has >2 artworks.
    for pid, ciid in [
        ("dude:14558127:DUDE-EN003:ultra_rare", 2),
        ("qcac-jp:14558127:QCAC-JP050:qc_secret_rare", 3),
    ]:
        assert by_id[pid]["konamiIllustrationId"] == ciid
        assert "artworkId" not in by_id[pid]


def test_ambiguous_multi_art_print_goes_to_review_without_guessing():
    card = _card("46986420", "Dark Magician", [46986420, 46986414, 46986415], [
        {"id": "ra04:46986420:RA04-EN001:ultra_rare", "set": "ra04", "number": "RA04-EN001", "rarity": "ultra_rare"},
    ], passcode=46986414, konami_id=4041)
    detail = konami_db.CardDetail(
        cid=4041, name="Dark Magician", ruby=None, locales=("en",), illustration_ids=(1, 2, 3),
        prints=(
            _kp(300, "RA04-EN001", 1, "Ultra Rare"),
            _kp(300, "RA04-EN001", 2, "Ultra Rare"),
            _kp(300, "RA04-EN001", 3, "Ultra Rare"),
        ),
    )
    review = import_artworks.resolve_card(card, [detail], {}, None, candidate=True)
    assert len(review) == 1
    assert review[0]["reason"] == "ambiguous-konami-ciids"
    assert review[0]["candidateCiids"] == [1, 2, 3]
    assert "artworkId" not in card["prints"][0]
    assert "konamiIllustrationId" not in card["prints"][0]


def test_babelcdb_alt_passcodes_excludes_different_name_aliases():
    cdb = {
        22702055: babelcdb.CdbCard(22702055, 3, 0, 0, 0, 0, 0, 0, 0, 0, "Umi", ""),
        295517: babelcdb.CdbCard(295517, 3, 22702055, 0, 0, 0, 0, 0, 0, 0, "A Legendary Ocean", ""),
        46986414: babelcdb.CdbCard(46986414, 3, 0, 0, 0, 0, 0, 0, 0, 0, "Dark Magician", ""),
        46986415: babelcdb.CdbCard(46986415, 3, 46986414, 0, 0, 0, 0, 0, 0, 0, "Dark Magician", ""),
    }
    alts = import_artworks.babelcdb_alt_passcodes(cdb)
    assert alts == {46986414, 46986415}


def test_reconcile_illustrations_preserves_uuid_when_konami_art_gains_artwork_id():
    f1 = [reconcile.IllustrationFacts("14558127:konami:3", "14558127", None, 3)]
    led1 = reconcile.reconcile_illustrations({}, f1)
    assert len(led1) == 1
    iid, entry1 = next(iter(led1.items()))
    assert entry1["key"] == "14558127:konami:3"
    assert entry1["formerKeys"] == []

    # YGOPRODeck later publishes an artworkId 14558129 for konamiIllustrationId 3.
    f2 = [reconcile.IllustrationFacts("14558127:14558129", "14558127", 14558129, 3)]
    led2 = reconcile.reconcile_illustrations(led1, f2)
    assert list(led2) == [iid]
    assert led2[iid]["key"] == "14558127:14558129"
    assert led2[iid]["formerKeys"] == ["14558127:konami:3"]
    assert led2[iid]["artworkId"] == 14558129
    assert led2[iid]["konamiIllustrationId"] == 3
    assert ids.diff_errors({"illustrations": led1}, {"illustrations": led2}) == []


def test_two_images_with_one_konami_ciid_does_not_guess_artwork_id():
    card = _card("84257639", "Dian Keto the Cure Master", [84257639, 84257640], [
        {"id": "lob:84257639:LOB-EN021:common", "set": "lob", "number": "LOB-EN021", "rarity": "common"},
        {"id": "vol1-jp:84257639:VOL1-JP021:common", "set": "vol1-jp", "number": "VOL1-JP021", "rarity": "common"},
    ], passcode=84257639, konami_id=4324)
    detail_en = konami_db.CardDetail(
        cid=4324, name="Dian Keto", ruby=None, locales=("en", "ja"), illustration_ids=(1,),
        prints=(_kp(10, "LOB-EN021", 1, "Common", "C"),),
    )
    review = import_artworks.resolve_card(card, [detail_en], {}, None, candidate=True)
    assert review == []
    assert all("konamiIllustrationId" not in img for img in card["images"])
    for p in card["prints"]:
        assert p["konamiIllustrationId"] == 1
        assert "artworkId" not in p


def test_reconcile_illustrations_retire_revive_and_successor():
    f1 = [reconcile.IllustrationFacts("100:100", "100", 100, 1)]
    led1 = reconcile.reconcile_illustrations({}, f1)
    iid = next(iter(led1))
    assert led1[iid]["status"] == "live"

    # Disappearing illustration retires without removing the row.
    led2 = reconcile.reconcile_illustrations(led1, [])
    assert led2[iid]["status"] == "retired"
    assert ids.diff_errors({"illustrations": led1}, {"illustrations": led2}) == []

    # Reappearing illustration revives under the same UUID.
    led3 = reconcile.reconcile_illustrations(led2, f1)
    assert led3[iid]["status"] == "live"
    assert ids.diff_errors({"illustrations": led2}, {"illustrations": led3}) == []

    # Konami-only illustration replaced when its artworkId already existed as a separate UUID sets successor.
    f_both = [
        reconcile.IllustrationFacts("100:100", "100", 100, None),
        reconcile.IllustrationFacts("100:konami:1", "100", None, 1),
    ]
    led_both = reconcile.reconcile_illustrations({}, f_both)
    by_key = {e["key"]: k for k, e in led_both.items()}
    led_merged = reconcile.reconcile_illustrations(
        led_both, [reconcile.IllustrationFacts("100:100", "100", 100, 1)]
    )
    assert led_merged[by_key["100:100"]]["status"] == "live"
    assert led_merged[by_key["100:konami:1"]]["status"] == "retired"
    assert led_merged[by_key["100:konami:1"]]["successors"] == [by_key["100:100"]]
    assert ids.diff_errors({"illustrations": led_both}, {"illustrations": led_merged}) == []


def test_illustration_key_helper():
    assert ygjson.illustration_key("46986420", 46986414, 1) == "46986420:46986414"
    assert ygjson.illustration_key("46986420", None, 9) == "46986420:konami:9"
    assert ygjson.illustration_key("46986420", None, None) is None
