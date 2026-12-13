import pytest

import fetch
import konami_db

PACK_LIST_HTML = """<!DOCTYPE html><html><body>
<div id="card_list_1">
  <div class="t_row packc1"><div class="main"><p>DUPLICATE IN LIST 1</p>
  <input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=1&sess=1&pid=2000001729000&rp=99999">
  </div></div>
</div>
<div id="card_list_3" class="list_hide">
  <div id="update_list" class="list"><div class="t_body">
    <div class="t_row packc1 packsub125 sff_0">
      <div class="inside">
        <div class="sub">
          <div class="time"> 2026/12/04 </div>
          <div class="catergory">
            <span class="ws_nowrap">【Booster Packs】</span>
            <span class="ws_nowrap">2026</span>
          </div>
        </div>
        <div class="main">
          <p>GLORIOUS  VICTORS</p>
          <input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=1&sess=1&pid=2000001729000&rp=99999">
        </div>
      </div>
    </div>
    <div class="t_row packc2 packsub201 sff_0">
      <div class="inside">
        <div class="sub">
          <div class="time">2026/12/05</div>
          <div class="catergory">
            <span class="ws_nowrap">【構築済みデッキ】</span>
            <span class="ws_nowrap">ストラクチャーデッキ</span>
          </div>
        </div>
        <div class="main">
          <p>THE CHRONICLES DECK DX マギストス</p>
          <input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=1&sess=1&pid=1000009637000&rp=99999">
        </div>
      </div>
    </div>
  </div></div>
</div>
</body></html>"""

SEARCH_PAGE_HTML = """<!DOCTYPE html><html><body>
<header id="broad_title"><div>
  <h1><strong>GLORIOUS VICTORS</strong></h1>
  <p id="previewed">( Release Date : 12/04/2026 )</p>
</div></header>
<div id="icon_sort">
  <div><span>All</span></div>
  <div id="4" class="t_rid_4 r_none"><p><span>UR</span></p><span>Ultra Rare</span></div>
  <div id="47" class="t_rid_47 r_none"><p><span>STAR</span></p><span>STARLIGHT RARE</span></div>
</div>
<div id="card_list" class="list">
  <div class="t_row c_normal open t_rid_4 t_rid_47">
    <dl class="flex_1">
      <dd class="box_card_name"><span class="card_ruby"></span><span class="card_name">Odd-Eyes Arc Pendulum Dragon</span></dd>
      <dd class="remove_btn"><input type="hidden" class="cid" value="13359"></dd>
      <dd class="box_card_spec">
        <span class="box_card_attribute"><img src="external/image/parts/attribute/attribute_icon_dark.png"><span>DARK</span></span>
        <span class="box_card_level_rank level"><img src="external/image/parts/icon_level.png"><span>Level 7</span></span>
        <span class="card_info_species_and_other_item"><span>[ Dragon<!-- -->／Pendulum／Normal ]</span></span>
        <div class="atkdef">
          <span class="atk_power"><span>ATK 2700</span></span>
          <span class="def_power"><span>DEF 2000</span></span>
        </div>
      </dd>
      <dd class="box_card_pen_info">
        <span class="box_card_pen_scale"><img src="external/image/parts/icon_pendulum.png"> P Scale 8 </span>
        <span class="box_card_pen_effect text_linebreak">If a face-up &quot;Odd-Eyes&quot; card is destroyed: Special Summon 1.&lt;br&gt;Once per turn.</span>
      </dd>
      <dd class="box_card_text text_linebreak">Made from miracles.</dd>
    </dl>
    <input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=13359&iid=1">
  </div>
  <div class="t_row c_normal open">
    <dl class="flex_1">
      <dd class="box_card_name"><span class="card_ruby"></span><span class="card_name">Firewall Dragon</span></dd>
      <dd class="remove_btn"><input type="hidden" class="cid" value="13082"></dd>
      <dd class="box_card_spec">
        <span class="box_card_attribute"><img src="external/image/parts/attribute/attribute_icon_light.png"><span>LIGHT</span></span>
        <span class="box_card_linkmarker"><img src="external/image/parts/link_pc/link8462.png"><span>Link 4</span></span>
        <span class="card_info_species_and_other_item"><span>[ Cyberse／Link／Effect ]</span></span>
        <div class="atkdef">
          <span class="atk_power"><span>ATK 2500</span></span>
          <span class="def_power"><span>DEF -</span></span>
        </div>
      </dd>
      <dd class="box_card_text text_linebreak">2+ monsters&lt;br&gt;Once while face-up.</dd>
    </dl>
    <input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=13082&iid=2">
  </div>
  <div class="t_row c_normal open">
    <dl class="flex_1">
      <dd class="box_card_name"><span class="card_ruby"></span><span class="card_name">Number 39: Utopia</span></dd>
      <dd class="remove_btn"><input type="hidden" class="cid" value="9575"></dd>
      <dd class="box_card_spec">
        <span class="box_card_attribute"><img src="external/image/parts/attribute/attribute_icon_light.png"><span>LIGHT</span></span>
        <span class="box_card_level_rank rank"><img src="external/image/parts/icon_rank.png"><span>Rank 4</span></span>
        <span class="card_info_species_and_other_item"><span>[ Warrior／Xyz／Effect ]</span></span>
        <div class="atkdef">
          <span class="atk_power"><span>ATK ?</span></span>
          <span class="def_power"><span>DEF ?</span></span>
        </div>
      </dd>
      <dd class="box_card_text text_linebreak">2 Level 4 monsters</dd>
    </dl>
    <input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=9575&iid=1">
  </div>
  <div class="t_row c_normal open">
    <dl class="flex_1">
      <dd class="box_card_name"><span class="card_ruby"></span><span class="card_name">Mystical Space Typhoon</span></dd>
      <dd class="remove_btn"><input type="hidden" class="cid" value="4909"></dd>
      <dd class="box_card_spec">
        <span class="box_card_attribute"><img src="external/image/parts/attribute/attribute_icon_spell.png"><span>SPELL</span></span>
        <span class="box_card_effect"><img src="external/image/parts/effect/effect_icon_quickplay.png"><span>Quick-Play</span></span>
      </dd>
      <dd class="box_card_text text_linebreak">Target 1 Spell/Trap on the field; destroy that target.</dd>
    </dl>
    <input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=4909&iid=1">
  </div>
  <div class="t_row c_normal open">
    <dl class="flex_1">
      <dd class="box_card_name"><span class="card_ruby">ブラック・マジシャン</span><span class="card_name">ブラック・マジシャン</span></dd>
      <dd class="remove_btn"><input type="hidden" class="cid" value="4041"></dd>
      <dd class="box_card_spec">
        <span class="box_card_attribute"><img src="external/image/parts/attribute/attribute_icon_trap.png"><span>罠</span></span>
        <span class="box_card_effect"><img src="external/image/parts/effect/effect_icon_counter.png"><span>カウンター</span></span>
      </dd>
      <dd class="box_card_text text_linebreak">効果テキスト</dd>
    </dl>
    <input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=4041&iid=1">
  </div>
</div>
<div class="page_num">
  <p class="nowpage">1</p>
  <a href="javascript:ChangePage(2)">2</a>
  <a class="yaji max" href="javascript:ChangePage(142)">&raquo;</a>
</div>
</body></html>"""

CARD_DETAIL_HTML = """<!DOCTYPE html><html><body>
<div id="CardImgSet">
  <img id="thumbnail_card_image_1" class="none iid_1">
  <img id="thumbnail_card_image_4" class="none iid_4">
</div>
<div class="cardname"><div><h1>
  <span class="ruby">ブラック・マジシャン</span>
  ブラック・マジシャン
</h1></div></div>
<div class="CardLanguage CardText">
  <div class="item_box">
    <ul class="item_box_value">
      <li><button onclick="javascript:ChangeLanguage('ja')">日本語</button></li>
      <li><button onclick="javascript:ChangeLanguage('ko')">한글</button></li>
      <li><button onclick="javascript:ChangeLanguage('ae')" disabled>English (Asia)</button></li>
      <li><button onclick="javascript:ChangeLanguage('cn')">簡体字</button></li>
    </ul>
  </div>
  <div class="item_box">
    <ul class="item_box_value">
      <li><button onclick="javascript:ChangeLanguage('en')">English</button></li>
      <li><button onclick="javascript:ChangeLanguage('fr')">Fran&ccedil;ais</button></li>
    </ul>
  </div>
</div>
<div id="update_list" class="list">
  <div class="t_body">
    <div class="t_row pack_iid_4">
      <div class="inside">
        <div class="time"> 2026-09-03 </div>
        <div class="flex_1 contents">
          <div class="card_number"> 26DE-END01 </div>
          <div class="pack_name flex_1"> DEMO PROGRESSION SET 2026 </div>
          <input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=1&sess=1&pid=2000001698000&rp=99999">
        </div>
        <div class="icon rarity">
          <div class="lr_icon rid_1"><p>C</p><span>Common</span></div>
        </div>
      </div>
    </div>
    <div class="t_row pack_iid_1">
      <div class="inside">
        <div class="time"> 2002-03-08 </div>
        <div class="flex_1 contents">
          <div class="card_number"></div>
          <div class="pack_name flex_1"> LEGEND OF BLUE EYES </div>
          <input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=1&sess=1&pid=1111001&rp=99999">
        </div>
      </div>
    </div>
  </div>
</div>
</body></html>"""

FORBIDDEN_LIMITED_HTML = """<!DOCTYPE html><html><body>
<div id="f_update_date">
  <select id="forbiddenLimitedDate" name="forbiddenLimitedDate">
    <option value="2026-10-19">10-19-2026</option>
    <option value="2026-09-21" selected>09-21-2026</option>
  </select>
</div>
<div id="list_forbidden" class="list_set">
  <div class="t_row"><input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=10354"></div>
  <div class="t_row"><input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=10354"></div>
  <div class="t_row"><input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=4041"></div>
</div>
<div id="list_limited" class="list_set">
  <div class="t_row"><input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=4861"></div>
</div>
<div id="list_semi_limited" class="list_set">
  <div class="t_row"><input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=21359"></div>
</div>
<div id="list_release_of_restricted" class="list_set">
  <div class="t_row"><input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=99999"></div>
</div>
</body></html>"""


def test_parse_pack_list_reads_only_card_list_3():
    packs = konami_db.parse_pack_list(PACK_LIST_HTML)
    assert len(packs) == 2
    assert packs[0] == konami_db.PackEntry(
        pid=2000001729000,
        name="GLORIOUS VICTORS",
        release_date="2026-12-04",
        category_class="packc1",
        category="Booster Packs",
        subcategory="2026",
    )
    assert packs[1] == konami_db.PackEntry(
        pid=1000009637000,
        name="THE CHRONICLES DECK DX マギストス",
        release_date="2026-12-05",
        category_class="packc2",
        category="構築済みデッキ",
        subcategory="ストラクチャーデッキ",
    )


def test_parse_search_page_extracts_monsters_spells_traps_rarities_and_pagination():
    page = konami_db.parse_search_page(SEARCH_PAGE_HTML)
    assert page.title == "GLORIOUS VICTORS"
    assert page.release_date == "2026-12-04"
    assert page.page == 1
    assert page.total_pages == 142
    assert page.rarities == {4: ("UR", "Ultra Rare"), 47: ("STAR", "STARLIGHT RARE")}
    assert len(page.cards) == 5

    pend, link, xyz, spell, trap = page.cards
    assert pend.cid == 13359
    assert pend.kind == "monster"
    assert pend.attribute == "dark"
    assert pend.level == 7
    assert pend.scale == 8
    assert pend.atk == 2700 and not pend.atk_unknown
    assert pend.def_ == 2000 and not pend.def_unknown
    assert pend.typeline == ("Dragon", "Pendulum", "Normal")
    assert pend.pendulum_effect == 'If a face-up "Odd-Eyes" card is destroyed: Special Summon 1.\nOnce per turn.'
    assert pend.effect == "Made from miracles."
    assert pend.rarity_ids == (4, 47)
    assert pend.default_iid == 1

    assert link.cid == 13082
    assert link.link_rating == 4
    assert link.link_arrows == ("Top", "Left", "Right", "Bottom")
    assert link.atk == 2500 and link.def_ is None and not link.def_unknown
    assert link.effect == "2+ monsters\nOnce while face-up."
    assert link.default_iid == 2

    assert xyz.cid == 9575
    assert xyz.rank == 4 and xyz.level is None
    assert xyz.atk is None and xyz.atk_unknown
    assert xyz.def_ is None and xyz.def_unknown

    assert spell.cid == 4909
    assert spell.kind == "spell" and spell.attribute is None
    assert spell.spell_trap_property == "Quick-Play"

    assert trap.cid == 4041
    assert trap.kind == "trap" and trap.spell_trap_property == "Counter"
    assert trap.ruby == "ブラック・マジシャン"


def test_parse_card_detail_extracts_locales_illustrations_and_prints():
    detail = konami_db.parse_card_detail(CARD_DETAIL_HTML, cid=4041)
    assert detail.cid == 4041
    assert detail.name == "ブラック・マジシャン"
    assert detail.ruby == "ブラック・マジシャン"
    assert detail.locales == ("ja", "ko", "cn", "en", "fr")  # ae was disabled
    assert detail.illustration_ids == (1, 4)
    assert len(detail.prints) == 2
    assert detail.prints[0] == konami_db.CardPrint(
        pid=2000001698000,
        pack_name="DEMO PROGRESSION SET 2026",
        card_number="26DE-END01",
        release_date="2026-09-03",
        illustration_id=4,
        rarity_id=1,
        rarity_abbr="C",
        rarity_name="Common",
    )
    assert detail.prints[1].card_number is None
    assert detail.prints[1].rarity_id is None


def test_parse_forbidden_limited_reads_selected_date_and_deduplicates_sections():
    fl = konami_db.parse_forbidden_limited(FORBIDDEN_LIMITED_HTML, locale="en")
    assert fl.locale == "en"
    assert fl.effective_date == "2026-09-21"
    assert fl.available_dates == ("2026-10-19", "2026-09-21")
    assert fl.forbidden == (10354, 4041)
    assert fl.limited == (4861,)
    assert fl.semi_limited == (21359,)


def test_fetch_caches_and_respects_offline(tmp_path, monkeypatch):
    asked = []

    def fake_get_bytes(url, *, check=None, **kw):
        asked.append(url)
        body = PACK_LIST_HTML.encode("utf-8")
        if check is not None:
            check(body, {})
        return body

    monkeypatch.setattr(fetch, "get_bytes", fake_get_bytes)
    first = konami_db.fetch_pack_list("en", tmp_path)
    second = konami_db.fetch_pack_list("en", tmp_path)
    assert first == second and len(asked) == 1

    monkeypatch.setenv(fetch.OFFLINE, "1")
    # Cached locale still loads offline; uncached locale raises FetchError via real fetch.get_bytes.
    assert konami_db.fetch_pack_list("en", tmp_path) == first


def test_check_html_retries_truncated_pages():
    with pytest.raises(fetch.Retry, match="cut short"):
        konami_db._check_html(b"<html><body>incomplete", {})


def test_invalid_locale_is_rejected():
    with pytest.raises(ValueError, match="unsupported Konami locale"):
        konami_db.pack_list_url("zz")


def test_parse_search_page_skips_biko_remark_strips_rename_annotation_and_reads_gif_icons():
    sample = """<!DOCTYPE html><html><body><div id="card_list">
    <div class="t_row c_normal">
      <div class="box_card_name"><span class="card_name">Blutsaugendes Knabenkraut (Geändert von: Vampir-Knabenkraut)</span></div>
      <div class="box_card_spec">
        <span class="box_card_attribute"><img src="/yugiohdb/external/image/parts/attribute/attribute_icon_spell.gif"></span>
      </div>
      <dd class="box_card_text c_text flex_1">Real effect text.</dd>
      <dd class="box_card_text c_text flex_1 biko text_linebreak">&lt;hr&gt;Kartenname geändert von Vampir-Knabenkraut.</dd>
      <input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=5555">
    </div>
    </div></body></html>"""
    page = konami_db.parse_search_page(sample)
    assert len(page.cards) == 1
    row = page.cards[0]
    assert row.name == "Blutsaugendes Knabenkraut"
    assert row.kind == "spell"
    assert row.effect == "Real effect text."

    assert konami_db.strip_name_annotation("Amazoness Archer (Updated from: Amazon Archer)") == "Amazoness Archer"
    assert konami_db.strip_name_annotation("Cimetière Silencieux (Actualisé de : Cimetière Interdit)") == "Cimetière Silencieux"
    assert konami_db.strip_name_annotation("B.E.S. Nucleo Potente (Aggiornato da: Grande Nucleo)") == "B.E.S. Nucleo Potente"
    assert konami_db.strip_name_annotation("Alpacaribú (Actualizado de: Viejo)") == "Alpacaribú"
    assert konami_db.strip_name_annotation("Orchis Vampírica (Atualizado de: Vampiro Orchis)") == "Orchis Vampírica"
    assert konami_db.strip_name_annotation("A-Assault Core (A)") == "A-Assault Core (A)"


def test_fetch_all_cards_rejects_truncated_non_final_or_empty_final_pages(tmp_path):
    def _page(cids: list[int], total_pages: int) -> str:
        rows = "".join(
            f'<div class="t_row c_normal"><div class="box_card_name"><span class="card_name">Card {cid}</span></div>'
            f'<input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid={cid}"></div>'
            for cid in cids
        )
        pager = f'<div class="page_num"><a href="javascript:ChangePage({total_pages})">&raquo;</a></div>' if total_pages > 1 else ""
        return f'<!DOCTYPE html><html><body><div id="card_list">{rows}</div>{pager}</body></html>'

    # Complete 2-page locale (rp=2: page 1 has 2 rows, page 2 has 1 row) succeeds.
    (tmp_path / "search_de_rp2_p001.html").write_text(_page([1, 2], 2), encoding="utf-8")
    (tmp_path / "search_de_rp2_p002.html").write_text(_page([3], 2), encoding="utf-8")
    assert [r.cid for r in konami_db.fetch_all_cards("de", tmp_path, rp=2)] == [1, 2, 3]

    # Empty final page fails.
    (tmp_path / "search_de_rp2_p002.html").write_text(_page([], 2), encoding="utf-8")
    with pytest.raises(ValueError, match="parsed 0 rows"):
        konami_db.fetch_all_cards("de", tmp_path, rp=2)

    # Short non-final page (page 2 of 3 has 1 row instead of rp=2) fails.
    (tmp_path / "search_fr_rp2_p001.html").write_text(_page([1, 2], 3), encoding="utf-8")
    (tmp_path / "search_fr_rp2_p002.html").write_text(_page([3], 3), encoding="utf-8")
    (tmp_path / "search_fr_rp2_p003.html").write_text(_page([4], 3), encoding="utf-8")
    with pytest.raises(ValueError, match="expected 2 rows, got 1"):
        konami_db.fetch_all_cards("fr", tmp_path, rp=2)


def test_parse_search_page_detects_biko_cannot_use_in_official_duels_in_en_and_ja():
    sample = """<!DOCTYPE html><html><body><div id="card_list">
    <div class="t_row c_normal">
      <div class="box_card_name"><span class="card_name">Sanctity of Dragon</span></div>
      <dd class="box_card_text c_text flex_1">If this card attacks directly, you win the Match.</dd>
      <dd class="box_card_text c_text flex_1 biko text_linebreak">&lt;hr&gt;*Cannot be used in official Duels.</dd>
      <input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=14000">
    </div>
    <div class="t_row c_normal">
      <div class="box_card_name"><span class="card_name">聖なる龍</span></div>
      <dd class="box_card_text c_text flex_1">マッチに勝利する。</dd>
      <dd class="box_card_text c_text flex_1 biko text_linebreak">&lt;hr&gt;※公式のデュエルでは使用できません。</dd>
      <input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=14001">
    </div>
    <div class="t_row c_normal">
      <div class="box_card_name"><span class="card_name">Victory Dragon</span></div>
      <dd class="box_card_text c_text flex_1">If this card attacks directly, you win the Match.</dd>
      <input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=5860">
    </div>
    </div></body></html>"""
    page = konami_db.parse_search_page(sample)
    by_cid = {r.cid: r for r in page.cards}
    assert by_cid[14000].cannot_use_in_official_duels is True
    assert by_cid[14000].effect == "If this card attacks directly, you win the Match."
    assert by_cid[14001].cannot_use_in_official_duels is True
    assert by_cid[5860].cannot_use_in_official_duels is False


def test_parse_forbidden_limited_validates_declared_span_mai_counts():
    valid = """<!DOCTYPE html><html><body>
    <select id="forbiddenLimitedDate"><option value="2026-10-19" selected>10-19-2026</option></select>
    <div id="list_forbidden"><span class="mai">2 Card(s)</span>
      <div class="t_row"><input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=10354"></div>
      <div class="t_row"><input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=4041"></div>
    </div>
    <div id="list_limited"><span class="mai">1枚</span>
      <div class="t_row"><input type="hidden" class="link_value" value="/yugiohdb/card_search.action?ope=2&cid=4861"></div>
    </div>
    </body></html>"""
    fl = konami_db.parse_forbidden_limited(valid, locale="en")
    assert fl.forbidden == (10354, 4041) and fl.limited == (4861,)

    truncated = valid.replace("2 Card(s)", "5 Card(s)")
    with pytest.raises(ValueError, match="declared 5 cards, parsed 2"):
        konami_db.parse_forbidden_limited(truncated, locale="en")

