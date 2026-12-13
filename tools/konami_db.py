"""Konami's official Yu-Gi-Oh! Card Database (db.yugioh-card.com/yugiohdb): cached HTML fetches and parsers.

Every official TCG and OCG locale is served from one host with language-independent numeric identifiers:
  - `cid` (card ID) identifies a card across all 10 locales.
  - `pid` (pack ID) identifies a set release within a locale.
  - `rid` (rarity ID, in `rid_<N>` / `t_rid_<N>`) identifies a rarity treatment.
  - `iid` (illustration ID, in `pack_iid_<N>`) identifies an artwork across languages.

Four endpoints supply everything the importers read:
  - `card_list.action`                       every set released in a locale (`parse_pack_list`)
  - `card_search.action?ope=1&...`           paginated all-card search or a pack's card list (`parse_search_page`)
  - `card_search.action?ope=2&cid=<cid>`     a card's available locales and per-print history (`parse_card_detail`)
  - `forbidden_limited.action`               official F&L list and historical dates (`parse_forbidden_limited`)

Downloads go through `fetch.get_bytes` with a polite delay, retry on truncated or maintenance pages, honour
YGJSON_OFFLINE, and land atomically under `.cache/konami_db`.
"""
from __future__ import annotations

import datetime
import html
import re
import urllib.parse
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

import fetch
import ygjson

BASE = "https://www.db.yugioh-card.com/yugiohdb"
CACHE = ygjson.ROOT / ".cache" / "konami_db"
DELAY = 0.25  # seconds between requests to db.yugioh-card.com

TCG_LOCALES: tuple[str, ...] = ("en", "de", "fr", "it", "es", "pt")
OCG_LOCALES: tuple[str, ...] = ("ja", "ko", "ae", "cn")
LOCALES: tuple[str, ...] = (*TCG_LOCALES, *OCG_LOCALES)

# Konami request_locale -> BCP-47 language code used in ygjson card names/text.
LOCALE_TO_LANG: dict[str, str] = {
    "en": "en",
    "de": "de",
    "fr": "fr",
    "it": "it",
    "es": "es",
    "pt": "pt",
    "ja": "ja",
    "ko": "ko",
    "ae": "en",
    "cn": "zh-CN",
}

# Konami encodes Link arrows as digits on a numeric keypad in `link<digits>.png` (e.g. `link8462.png`).
LINK_ARROWS: dict[str, str] = {
    "7": "Top-Left",
    "8": "Top",
    "9": "Top-Right",
    "4": "Left",
    "6": "Right",
    "1": "Bottom-Left",
    "2": "Bottom",
    "3": "Bottom-Right",
}

SPELL_TRAP_ICONS: dict[str, str] = {
    "quickplay": "Quick-Play",
    "continuous": "Continuous",
    "equip": "Equip",
    "field": "Field",
    "ritual": "Ritual",
    "counter": "Counter",
}

_PID_RE = re.compile(r"[?&]pid=(\d+)")
_CID_RE = re.compile(r"[?&]cid=(\d+)")
_IID_RE = re.compile(r"[?&]iid=(\d+)")
_PACK_IID_RE = re.compile(r"\bpack_iid_(\d+)\b")
_RID_RE = re.compile(r"\bt?_?rid_(\d+)\b")
_PACKC_RE = re.compile(r"\b(packc\d+)\b")
_CHANGE_PAGE_RE = re.compile(r"ChangePage\((\d+)\)")
_CHANGE_LANG_RE = re.compile(r"ChangeLanguage\('([a-z]{2})'\)")
_ATTR_ICON_RE = re.compile(r"attribute_icon_([a-z]+)\.(?:png|gif)")
_EFFECT_ICON_RE = re.compile(r"effect_icon_([a-z]+)\.(?:png|gif)")
_LINK_ICON_RE = re.compile(r"link([1-9]+)\.png")
_INT_RE = re.compile(r"(\d+)")
_DATE_YMD_RE = re.compile(r"\b(\d{4})[/-](\d{1,2})[/-](\d{1,2})\b")
_DATE_MDY_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_BR_TAG_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_NAME_ANNOTATION_RE = re.compile(
    r"\s*\((?:Updated from|Geändert von|Actualisé de|Aggiornato da|Actualizado de|Atualizado de)\s*:[^)]*\)\s*$"
)
_NON_OFFICIAL_DUEL_RE = re.compile(
    r"cannot be used in official duels|公式のデュエルでは使用できません",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PackEntry:
    """One set listed on Konami's card_list.action page for a locale."""

    pid: int
    name: str
    release_date: str | None
    category_class: str | None
    category: str | None
    subcategory: str | None


@dataclass(frozen=True)
class CardRow:
    """One card row on Konami's ope=1 search or pack page."""

    cid: int
    name: str
    ruby: str | None
    kind: str  # "monster", "spell", or "trap"
    attribute: str | None  # lowercase monster attribute, or None for spell/trap
    level: int | None
    rank: int | None
    link_rating: int | None
    link_arrows: tuple[str, ...]
    scale: int | None
    atk: int | None
    atk_unknown: bool
    def_: int | None
    def_unknown: bool
    typeline: tuple[str, ...]
    spell_trap_property: str | None  # "Quick-Play", "Counter", etc., or None for Normal
    effect: str | None
    pendulum_effect: str | None
    rarity_ids: tuple[int, ...]
    default_iid: int | None
    cannot_use_in_official_duels: bool = False


@dataclass(frozen=True)
class SearchPage:
    """Parsed ope=1 page (either an all-card search page or a pack's card list)."""

    cards: tuple[CardRow, ...]
    page: int
    total_pages: int
    rarities: dict[int, tuple[str, str]]  # rid -> (abbreviation, display name) from pack #icon_sort
    title: str | None
    release_date: str | None


@dataclass(frozen=True)
class CardPrint:
    """One printing row inside a card detail page's #update_list."""

    pid: int
    pack_name: str
    card_number: str | None
    release_date: str | None
    illustration_id: int | None
    rarity_id: int | None
    rarity_abbr: str | None
    rarity_name: str | None


@dataclass(frozen=True)
class CardDetail:
    """Parsed ope=2 card detail page for a single locale."""

    cid: int
    name: str | None
    ruby: str | None
    locales: tuple[str, ...]  # locales enabled in .CardLanguage (not disabled)
    illustration_ids: tuple[int, ...]  # all iid_<N> thumbnails on the page
    prints: tuple[CardPrint, ...]


@dataclass(frozen=True)
class ForbiddenLimited:
    """Parsed forbidden_limited.action page for a locale (and optional historical date)."""

    locale: str
    effective_date: str | None
    available_dates: tuple[str, ...]
    forbidden: tuple[int, ...]
    limited: tuple[int, ...]
    semi_limited: tuple[int, ...]


def _normalise_date(raw: str | None) -> str | None:
    """Convert Konami's YYYY/MM/DD, YYYY-MM-DD, or MM/DD/YYYY dates to ISO YYYY-MM-DD."""
    if not raw:
        return None
    text = raw.strip()
    if m := _DATE_YMD_RE.search(text):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    elif m := _DATE_MDY_RE.search(text):
        mo, d, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        return None
    try:
        return datetime.date(y, mo, d).isoformat()
    except ValueError:
        return None


def _clean_text(raw: str) -> str:
    """Normalise card effect text: decode Konami's escaped `<br>` linebreaks and trim blank edges."""
    text = _BR_TAG_RE.sub("\n", raw.replace("\r\n", "\n").replace("\r", "\n"))
    lines = [re.sub(r"[ \t]+", " ", line).strip(" ") for line in text.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def _clean_inline(raw: str) -> str:
    """Collapse ASCII whitespace inside a single-line label while preserving non-ASCII spaces (U+3000)."""
    return ygjson.clean_name(raw)


def strip_name_annotation(name: str) -> str:
    """Remove Konami's trailing rename note ('(Updated from: ...)', '(Geändert von: ...)', etc.) from a card name."""
    return _NAME_ANNOTATION_RE.sub("", name)


def _classes(attrs: dict[str, str | None]) -> set[str]:
    return set((attrs.get("class") or "").split())


def _parse_stat(raw: str) -> tuple[int | None, bool]:
    """Parse an ATK/DEF label ('ATK 2500', 'ATK ?', 'DEF -', '攻撃力 3000') into (value, is_unknown)."""
    text = _clean_inline(raw)
    if "?" in text or "？" in text:
        return None, True
    if m := _INT_RE.search(text):
        return int(m.group(1)), False
    return None, False


def _parse_typeline(raw: str) -> tuple[str, ...]:
    """Split `[ Cyberse ／ Link ／ Effect ]` or `【 悪魔族 ／ 効果 】` into its tokens."""
    text = _clean_inline(raw).strip("[]【】 ")
    if not text:
        return ()
    parts = re.split(r"\s*[／/]\s*", text)
    return tuple(p for p in (_clean_inline(part) for part in parts) if p)


# --- HTML parsers -----------------------------------------------------------------------------------------------

class _PackListParser(HTMLParser):
    """Parse `#card_list_3` rows on `card_list.action`."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.packs: list[PackEntry] = []
        self._in_list3 = False
        self._list3_depth = 0
        self._row_depth = 0
        self._cat_class: str | None = None
        self._time_buf: list[str] | None = None
        self._time_text: str | None = None
        self._in_category = False
        self._cat_span_buf: list[str] | None = None
        self._cat_spans: list[str] = []
        self._in_main = False
        self._p_buf: list[str] | None = None
        self._name: str | None = None
        self._pid: int | None = None

    def handle_starttag(self, tag: str, attrs_list: list[tuple[str, str | None]]) -> None:
        attrs = dict(attrs_list)
        cls = _classes(attrs)
        if not self._in_list3:
            if tag == "div" and attrs.get("id") == "card_list_3":
                self._in_list3 = True
                self._list3_depth = 1
            return
        if tag == "div":
            self._list3_depth += 1
        if self._row_depth == 0:
            if tag == "div" and "t_row" in cls:
                self._row_depth = 1
                raw_cls = attrs.get("class") or ""
                m = _PACKC_RE.search(raw_cls)
                self._cat_class = m.group(1) if m else None
                self._time_buf = None
                self._in_category = False
                self._cat_spans = []
                self._in_main = False
                self._name = None
                self._pid = None
            return
        if tag == "div":
            self._row_depth += 1
            if "time" in cls:
                self._time_buf = []
            elif "catergory" in cls or "category" in cls:
                self._in_category = True
            elif "main" in cls:
                self._in_main = True
        elif tag == "span" and self._in_category:
            self._cat_span_buf = []
        elif tag == "p" and self._in_main:
            self._p_buf = []
        elif tag == "input" and "link_value" in cls:
            if m := _PID_RE.search(attrs.get("value") or ""):
                self._pid = int(m.group(1))

    def handle_data(self, data: str) -> None:
        if self._time_buf is not None:
            self._time_buf.append(data)
        elif self._cat_span_buf is not None:
            self._cat_span_buf.append(data)
        elif self._p_buf is not None:
            self._p_buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if not self._in_list3:
            return
        if self._row_depth > 0:
            if tag == "span" and self._cat_span_buf is not None:
                text = _clean_inline("".join(self._cat_span_buf))
                if text:
                    self._cat_spans.append(text)
                self._cat_span_buf = None
            elif tag == "p" and self._p_buf is not None:
                self._name = _clean_inline("".join(self._p_buf))
                self._p_buf = None
            elif tag == "div":
                if self._time_buf is not None:
                    self._time_text = _clean_inline("".join(self._time_buf))
                    self._time_buf = None
                elif self._in_category:
                    self._in_category = False
                elif self._in_main:
                    self._in_main = False
                self._row_depth -= 1
                if self._row_depth == 0:
                    self._flush_row()
        if tag == "div":
            self._list3_depth -= 1
            if self._list3_depth == 0:
                self._in_list3 = False

    def _flush_row(self) -> None:
        date = _normalise_date(self._time_text)
        self._time_text = None
        if self._pid is None or not self._name:
            return
        cat = self._cat_spans[0].strip("【】[] ") if self._cat_spans else None
        sub = self._cat_spans[1] if len(self._cat_spans) > 1 else None
        self.packs.append(PackEntry(
            pid=self._pid,
            name=self._name,
            release_date=date,
            category_class=self._cat_class,
            category=cat or None,
            subcategory=sub or None,
        ))


def parse_pack_list(html_text: str) -> list[PackEntry]:
    """Parse every pack listed in `#card_list_3` of `card_list.action`."""
    parser = _PackListParser()
    parser.feed(html_text)
    parser.close()
    return parser.packs


class _SearchPageParser(HTMLParser):
    """Parse an `ope=1` card search or pack card list page."""

    def __init__(self, page: int) -> None:
        super().__init__(convert_charrefs=True)
        self.page = page
        self.total_pages = page
        self.cards: list[CardRow] = []
        self.rarities: dict[int, tuple[str, str]] = {}
        self.title: str | None = None
        self.release_date: str | None = None

        # Header (#broad_title)
        self._in_broad_title = False
        self._title_buf: list[str] | None = None
        self._previewed_buf: list[str] | None = None

        # Pack rarity legend (#icon_sort)
        self._in_icon_sort = False
        self._icon_sort_depth = 0
        self._sort_rid: int | None = None
        self._sort_in_p = False
        self._sort_p_buf: list[str] = []
        self._sort_name_buf: list[str] | None = None

        # Pagination (.page_num)
        self._in_page_num = False
        self._page_num_depth = 0
        self._nowpage_buf: list[str] | None = None

        # Card row (.t_row.c_normal)
        self._row_depth = 0
        self._reset_row()

    def _reset_row(self) -> None:
        self._cid: int | None = None
        self._default_iid: int | None = None
        self._rarity_ids: tuple[int, ...] = ()
        self._name: str | None = None
        self._ruby: str | None = None
        self._kind: str = "monster"
        self._attribute: str | None = None
        self._level: int | None = None
        self._rank: int | None = None
        self._link_rating: int | None = None
        self._link_arrows: tuple[str, ...] = ()
        self._scale: int | None = None
        self._atk: int | None = None
        self._atk_unknown = False
        self._def: int | None = None
        self._def_unknown = False
        self._typeline: tuple[str, ...] = ()
        self._spell_trap_property: str | None = None
        self._effect: str | None = None
        self._pendulum_effect: str | None = None
        self._cannot_use_in_official_duels = False
        # Active capture target inside the current row: (field_name, end_tag, nesting_depth, buffer)
        self._capture: tuple[str, str, int, list[str]] | None = None

    def handle_starttag(self, tag: str, attrs_list: list[tuple[str, str | None]]) -> None:
        attrs = dict(attrs_list)
        cls = _classes(attrs)

        # Header
        if tag == "header" and attrs.get("id") == "broad_title":
            self._in_broad_title = True
            return
        if self._in_broad_title:
            if tag == "strong":
                self._title_buf = []
            elif tag == "p" and attrs.get("id") == "previewed":
                self._previewed_buf = []
            return

        # Pack rarity legend (#icon_sort)
        if not self._in_icon_sort and tag == "div" and attrs.get("id") == "icon_sort":
            self._in_icon_sort = True
            self._icon_sort_depth = 1
            return
        if self._in_icon_sort:
            if tag == "div":
                self._icon_sort_depth += 1
                raw_cls = attrs.get("class") or ""
                if m := _RID_RE.search(raw_cls):
                    self._sort_rid = int(m.group(1))
                    self._sort_p_buf = []
                    self._sort_name_buf = None
            elif self._sort_rid is not None:
                if tag == "p":
                    self._sort_in_p = True
                elif tag == "span" and not self._sort_in_p:
                    self._sort_name_buf = []
            return

        # Pagination
        if not self._in_page_num and tag == "div" and "page_num" in cls:
            self._in_page_num = True
            self._page_num_depth = 1
            return
        if self._in_page_num:
            if tag == "div":
                self._page_num_depth += 1
            elif tag == "a":
                if m := _CHANGE_PAGE_RE.search(attrs.get("href") or ""):
                    self.total_pages = max(self.total_pages, int(m.group(1)))
            elif tag == "p" and "nowpage" in cls:
                self._nowpage_buf = []
            return

        # Card rows
        if self._row_depth == 0:
            if tag == "div" and "t_row" in cls and "c_normal" in cls:
                self._row_depth = 1
                self._reset_row()
                raw_cls = attrs.get("class") or ""
                self._rarity_ids = tuple(int(r) for r in _RID_RE.findall(raw_cls))
            return

        if tag == "div":
            self._row_depth += 1

        if self._capture is not None:
            field, end_tag, depth, buf = self._capture
            if tag == end_tag:
                self._capture = (field, end_tag, depth + 1, buf)
            # Icons can live inside captured spans (level/rank/link/attribute/effect)
            if tag == "img":
                self._inspect_img(attrs.get("src") or "")
            return

        if tag == "span":
            if "card_name" in cls:
                self._capture = ("name", "span", 1, [])
            elif "card_ruby" in cls:
                self._capture = ("ruby", "span", 1, [])
            elif "box_card_level_rank" in cls:
                kind_key = "rank" if "rank" in cls else "level"
                self._capture = (kind_key, "span", 1, [])
            elif "box_card_linkmarker" in cls:
                self._capture = ("link", "span", 1, [])
            elif "card_info_species_and_other_item" in cls:
                self._capture = ("typeline", "span", 1, [])
            elif "atk_power" in cls:
                self._capture = ("atk", "span", 1, [])
            elif "def_power" in cls:
                self._capture = ("def", "span", 1, [])
            elif "box_card_pen_scale" in cls:
                self._capture = ("scale", "span", 1, [])
            elif "box_card_pen_effect" in cls:
                self._capture = ("pendulum_effect", "span", 1, [])
        elif tag == "dd" and "box_card_text" in cls:
            self._capture = ("biko" if "biko" in cls else "effect", "dd", 1, [])
        elif tag == "img":
            self._inspect_img(attrs.get("src") or "")
        elif tag == "input":
            if "cid" in cls and (val := (attrs.get("value") or "").strip()).isdigit():
                self._cid = int(val)
            elif "link_value" in cls:
                href = attrs.get("value") or ""
                if self._cid is None and (m := _CID_RE.search(href)):
                    self._cid = int(m.group(1))
                if m := _IID_RE.search(href):
                    self._default_iid = int(m.group(1))

    def _inspect_img(self, src: str) -> None:
        if m := _ATTR_ICON_RE.search(src):
            attr = m.group(1).lower()
            if attr in ("spell", "trap"):
                self._kind = attr
                self._attribute = None
            else:
                self._kind = "monster"
                self._attribute = attr
        elif m := _EFFECT_ICON_RE.search(src):
            prop = SPELL_TRAP_ICONS.get(m.group(1).lower())
            if prop:
                self._spell_trap_property = prop
        elif m := _LINK_ICON_RE.search(src):
            digits = m.group(1)
            self._link_arrows = tuple(LINK_ARROWS[d] for d in digits if d in LINK_ARROWS)

    def handle_data(self, data: str) -> None:
        if self._title_buf is not None:
            self._title_buf.append(data)
        elif self._previewed_buf is not None:
            self._previewed_buf.append(data)
        elif self._in_icon_sort and self._sort_rid is not None:
            if self._sort_in_p:
                self._sort_p_buf.append(data)
            elif self._sort_name_buf is not None:
                self._sort_name_buf.append(data)
        elif self._nowpage_buf is not None:
            self._nowpage_buf.append(data)
        elif self._capture is not None:
            self._capture[3].append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._in_broad_title:
            if tag == "strong" and self._title_buf is not None:
                self.title = _clean_inline("".join(self._title_buf)) or None
                self._title_buf = None
            elif tag == "p" and self._previewed_buf is not None:
                self.release_date = _normalise_date("".join(self._previewed_buf))
                self._previewed_buf = None
            elif tag == "header":
                self._in_broad_title = False
            return

        if self._in_icon_sort:
            if tag == "p" and self._sort_in_p:
                self._sort_in_p = False
            elif tag == "span" and self._sort_name_buf is not None:
                abbr = _clean_inline("".join(self._sort_p_buf))
                name = _clean_inline("".join(self._sort_name_buf))
                if self._sort_rid is not None and (abbr or name):
                    self.rarities[self._sort_rid] = (abbr, name)
                self._sort_name_buf = None
            elif tag == "div":
                self._icon_sort_depth -= 1
                if self._icon_sort_depth == 1:
                    self._sort_rid = None
                elif self._icon_sort_depth == 0:
                    self._in_icon_sort = False
            return

        if self._in_page_num:
            if tag == "p" and self._nowpage_buf is not None:
                text = _clean_inline("".join(self._nowpage_buf))
                if text.isdigit():
                    self.page = int(text)
                    self.total_pages = max(self.total_pages, self.page)
                self._nowpage_buf = None
            elif tag == "div":
                self._page_num_depth -= 1
                if self._page_num_depth == 0:
                    self._in_page_num = False
            return

        if self._row_depth == 0:
            return

        if self._capture is not None:
            field, end_tag, depth, buf = self._capture
            if tag == end_tag:
                depth -= 1
                if depth == 0:
                    self._finish_capture(field, "".join(buf))
                    self._capture = None
                else:
                    self._capture = (field, end_tag, depth, buf)

        if tag == "div":
            self._row_depth -= 1
            if self._row_depth == 0:
                self._flush_row()

    def _finish_capture(self, field: str, raw: str) -> None:
        if field == "name":
            self._name = strip_name_annotation(_clean_inline(raw)) or None
        elif field == "ruby":
            self._ruby = _clean_inline(raw) or None
        elif field == "level":
            if m := _INT_RE.search(raw):
                self._level = int(m.group(1))
        elif field == "rank":
            if m := _INT_RE.search(raw):
                self._rank = int(m.group(1))
        elif field == "link":
            if m := _INT_RE.search(raw):
                self._link_rating = int(m.group(1))
        elif field == "typeline":
            self._typeline = _parse_typeline(raw)
        elif field == "atk":
            self._atk, self._atk_unknown = _parse_stat(raw)
        elif field == "def":
            self._def, self._def_unknown = _parse_stat(raw)
        elif field == "scale":
            if m := _INT_RE.search(raw):
                self._scale = int(m.group(1))
        elif field == "pendulum_effect":
            text = _clean_text(raw)
            self._pendulum_effect = text or None
        elif field == "effect":
            text = _clean_text(raw)
            self._effect = text or None
        elif field == "biko":
            if _NON_OFFICIAL_DUEL_RE.search(raw):
                self._cannot_use_in_official_duels = True

    def _flush_row(self) -> None:
        if self._cid is None or not self._name:
            return
        self.cards.append(CardRow(
            cid=self._cid,
            name=self._name,
            ruby=self._ruby,
            kind=self._kind,
            attribute=self._attribute,
            level=self._level,
            rank=self._rank,
            link_rating=self._link_rating,
            link_arrows=self._link_arrows,
            scale=self._scale,
            atk=self._atk,
            atk_unknown=self._atk_unknown,
            def_=self._def,
            def_unknown=self._def_unknown,
            typeline=self._typeline,
            spell_trap_property=self._spell_trap_property,
            effect=self._effect,
            pendulum_effect=self._pendulum_effect,
            rarity_ids=self._rarity_ids,
            default_iid=self._default_iid,
            cannot_use_in_official_duels=self._cannot_use_in_official_duels,
        ))


def parse_search_page(html_text: str, page: int = 1) -> SearchPage:
    """Parse an `ope=1` search or pack page into its cards, pagination, and pack rarity legend."""
    parser = _SearchPageParser(page=page)
    parser.feed(html_text)
    parser.close()
    return SearchPage(
        cards=tuple(parser.cards),
        page=parser.page,
        total_pages=parser.total_pages,
        rarities=parser.rarities,
        title=parser.title,
        release_date=parser.release_date,
    )


class _CardDetailParser(HTMLParser):
    """Parse an `ope=2&cid=<cid>` card detail page."""

    def __init__(self, cid: int) -> None:
        super().__init__(convert_charrefs=True)
        self.cid = cid
        self.name: str | None = None
        self.ruby: str | None = None
        self.locales: list[str] = []
        self.illustration_ids: list[int] = []
        self.prints: list[CardPrint] = []

        # .cardname
        self._in_cardname = False
        self._cardname_depth = 0
        self._in_h1 = False
        self._in_ruby = False
        self._ruby_buf: list[str] = []
        self._name_buf: list[str] = []

        # .CardLanguage
        self._in_card_lang = False
        self._card_lang_depth = 0

        # #update_list
        self._in_update = False
        self._update_depth = 0
        self._row_depth = 0
        self._reset_row()

    def _reset_row(self) -> None:
        self._row_iid: int | None = None
        self._row_date: str | None = None
        self._row_number: str | None = None
        self._row_pack: str | None = None
        self._row_pid: int | None = None
        self._row_rid: int | None = None
        self._row_rarity_abbr: str | None = None
        self._row_rarity_name: str | None = None
        self._in_lr_icon = False
        self._capture: tuple[str, str, list[str]] | None = None

    def handle_starttag(self, tag: str, attrs_list: list[tuple[str, str | None]]) -> None:
        attrs = dict(attrs_list)
        cls = _classes(attrs)

        # Thumbnails listing all valid illustration IDs
        if tag == "img":
            for token in cls:
                if token.startswith("iid_") and token[4:].isdigit():
                    iid = int(token[4:])
                    if iid not in self.illustration_ids:
                        self.illustration_ids.append(iid)

        # Card name + ruby
        if not self._in_cardname and tag == "div" and "cardname" in cls:
            self._in_cardname = True
            self._cardname_depth = 1
            return
        if self._in_cardname:
            if tag == "div":
                self._cardname_depth += 1
            elif tag == "h1":
                self._in_h1 = True
                self._name_buf = []
                self._ruby_buf = []
            elif tag == "span" and "ruby" in cls and self._in_h1:
                self._in_ruby = True
            return

        # Available locales
        if not self._in_card_lang and tag == "div" and "CardLanguage" in cls:
            self._in_card_lang = True
            self._card_lang_depth = 1
            return
        if self._in_card_lang:
            if tag == "div":
                self._card_lang_depth += 1
            elif tag == "button" and "disabled" not in attrs:
                if m := _CHANGE_LANG_RE.search(attrs.get("onclick") or ""):
                    loc = m.group(1)
                    if loc not in self.locales:
                        self.locales.append(loc)
            return

        # Printing history (#update_list)
        if not self._in_update and tag == "div" and attrs.get("id") == "update_list":
            self._in_update = True
            self._update_depth = 1
            return
        if not self._in_update:
            return

        if tag == "div":
            self._update_depth += 1

        if self._row_depth == 0:
            if tag == "div" and "t_row" in cls:
                self._row_depth = 1
                self._reset_row()
                if m := _PACK_IID_RE.search(attrs.get("class") or ""):
                    self._row_iid = int(m.group(1))
            return

        if tag == "div":
            self._row_depth += 1
            if "time" in cls:
                self._capture = ("date", "div", [])
            elif "card_number" in cls:
                self._capture = ("number", "div", [])
            elif "pack_name" in cls:
                self._capture = ("pack", "div", [])
            elif "lr_icon" in cls:
                self._in_lr_icon = True
                if m := _RID_RE.search(attrs.get("class") or ""):
                    self._row_rid = int(m.group(1))
        elif tag == "input" and "link_value" in cls:
            if m := _PID_RE.search(attrs.get("value") or ""):
                self._row_pid = int(m.group(1))
        elif self._in_lr_icon:
            if tag == "p":
                self._capture = ("rarity_abbr", "p", [])
            elif tag == "span":
                self._capture = ("rarity_name", "span", [])

    def handle_data(self, data: str) -> None:
        if self._in_cardname and self._in_h1:
            if self._in_ruby:
                self._ruby_buf.append(data)
            else:
                self._name_buf.append(data)
        elif self._capture is not None:
            self._capture[2].append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._in_cardname:
            if tag == "span" and self._in_ruby:
                self._in_ruby = False
            elif tag == "h1" and self._in_h1:
                self._in_h1 = False
                self.name = _clean_inline("".join(self._name_buf)) or None
                self.ruby = _clean_inline("".join(self._ruby_buf)) or None
            elif tag == "div":
                self._cardname_depth -= 1
                if self._cardname_depth == 0:
                    self._in_cardname = False
            return

        if self._in_card_lang:
            if tag == "div":
                self._card_lang_depth -= 1
                if self._card_lang_depth == 0:
                    self._in_card_lang = False
            return

        if not self._in_update:
            return

        if self._capture is not None and tag == self._capture[1]:
            field, _, buf = self._capture
            val = _clean_inline("".join(buf))
            if field == "date":
                self._row_date = _normalise_date(val)
            elif field == "number":
                self._row_number = val or None
            elif field == "pack":
                self._row_pack = val or None
            elif field == "rarity_abbr":
                self._row_rarity_abbr = val or None
            elif field == "rarity_name":
                self._row_rarity_name = val or None
            self._capture = None

        if self._row_depth > 0 and tag == "div":
            if self._in_lr_icon:
                self._in_lr_icon = False
            self._row_depth -= 1
            if self._row_depth == 0:
                if self._row_pid is not None and self._row_pack:
                    self.prints.append(CardPrint(
                        pid=self._row_pid,
                        pack_name=self._row_pack,
                        card_number=self._row_number,
                        release_date=self._row_date,
                        illustration_id=self._row_iid,
                        rarity_id=self._row_rid,
                        rarity_abbr=self._row_rarity_abbr,
                        rarity_name=self._row_rarity_name,
                    ))

        if tag == "div":
            self._update_depth -= 1
            if self._update_depth == 0:
                self._in_update = False


def parse_card_detail(html_text: str, cid: int) -> CardDetail:
    """Parse an `ope=2&cid=<cid>` card detail page."""
    parser = _CardDetailParser(cid=cid)
    parser.feed(html_text)
    parser.close()
    return CardDetail(
        cid=cid,
        name=parser.name,
        ruby=parser.ruby,
        locales=tuple(parser.locales),
        illustration_ids=tuple(parser.illustration_ids),
        prints=tuple(parser.prints),
    )


class _ForbiddenLimitedParser(HTMLParser):
    """Parse `forbidden_limited.action`."""

    _SECTIONS = {
        "list_forbidden": "forbidden",
        "list_limited": "limited",
        "list_semi_limited": "semi_limited",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.available_dates: list[str] = []
        self.selected_date: str | None = None
        self.sections: dict[str, list[int]] = {"forbidden": [], "limited": [], "semi_limited": []}
        self.declared_counts: dict[str, int] = {}
        self._in_select = False
        self._section: str | None = None
        self._section_depth = 0
        self._mai_buf: list[str] | None = None

    def handle_starttag(self, tag: str, attrs_list: list[tuple[str, str | None]]) -> None:
        attrs = dict(attrs_list)
        if tag == "select" and attrs.get("id") == "forbiddenLimitedDate":
            self._in_select = True
            return
        if self._in_select and tag == "option":
            date = _normalise_date(attrs.get("value"))
            if date:
                self.available_dates.append(date)
                if "selected" in attrs:
                    self.selected_date = date
            return

        if self._section is None:
            if tag == "div" and (sec := self._SECTIONS.get(attrs.get("id") or "")):
                self._section = sec
                self._section_depth = 1
            return

        if tag == "div":
            self._section_depth += 1
        elif tag == "span" and "mai" in _classes(attrs) and self._section not in self.declared_counts:
            self._mai_buf = []
        elif tag == "input" and "link_value" in _classes(attrs):
            if m := _CID_RE.search(attrs.get("value") or ""):
                cid = int(m.group(1))
                if cid not in self.sections[self._section]:
                    self.sections[self._section].append(cid)

    def handle_data(self, data: str) -> None:
        if self._mai_buf is not None:
            self._mai_buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._in_select and tag == "select":
            self._in_select = False
            return
        if self._mai_buf is not None and tag == "span":
            if self._section is not None and (m := _INT_RE.search("".join(self._mai_buf))):
                self.declared_counts[self._section] = int(m.group(1))
            self._mai_buf = None
            return
        if self._section is not None and tag == "div":
            self._section_depth -= 1
            if self._section_depth == 0:
                self._section = None
                self._mai_buf = None


def parse_forbidden_limited(html_text: str, locale: str) -> ForbiddenLimited:
    """Parse a `forbidden_limited.action` page, verifying declared section counts when present."""
    parser = _ForbiddenLimitedParser()
    parser.feed(html_text)
    parser.close()
    for sec, expected in parser.declared_counts.items():
        actual = len(parser.sections[sec])
        if actual != expected:
            raise ValueError(
                f"konami_db [{locale}] forbidden_limited {sec}: declared {expected} cards, parsed {actual}"
            )
    effective = parser.selected_date or (parser.available_dates[0] if parser.available_dates else None)
    return ForbiddenLimited(
        locale=locale,
        effective_date=effective,
        available_dates=tuple(parser.available_dates),
        forbidden=tuple(parser.sections["forbidden"]),
        limited=tuple(parser.sections["limited"]),
        semi_limited=tuple(parser.sections["semi_limited"]),
    )


# --- Cached HTTP client -----------------------------------------------------------------------------------------

def _check_html(body: bytes, _headers: object) -> None:
    """Refuse truncated or empty HTML responses so `fetch.get_bytes` retries them."""
    lower = body.lower()
    if b"</html>" not in lower:
        raise fetch.Retry("HTML response was cut short before </html>")
    if b"maintenance" in lower and b"yugiohdb" not in lower:
        raise fetch.Retry("Konami Card Database appears to be under maintenance")


def _validate_locale(locale: str) -> str:
    if locale not in LOCALES:
        raise ValueError(f"unsupported Konami locale {locale!r} (expected one of {', '.join(LOCALES)})")
    return locale


def _cached_html(url: str, path: Path, *, refresh: bool = False) -> str:
    if not refresh and path.exists():
        return path.read_text(encoding="utf-8")
    body = fetch.get_bytes(url, delay=DELAY, check=_check_html)
    text = body.decode("utf-8", errors="replace")
    fetch.write_atomic(path, text)
    return text


def pack_list_url(locale: str) -> str:
    loc = _validate_locale(locale)
    return f"{BASE}/card_list.action?request_locale={loc}"


SEARCH_RP = 2000


def search_page_url(locale: str, page: int, *, rp: int = SEARCH_RP) -> str:
    loc = _validate_locale(locale)
    params = urllib.parse.urlencode({
        "ope": 1,
        "sess": 1,
        "rp": rp,
        "page": page,
        "mode": 1,
        "stype": 1,
        "othercon": 2,
        "request_locale": loc,
    })
    return f"{BASE}/card_search.action?{params}"


def pack_url(pid: int, locale: str) -> str:
    loc = _validate_locale(locale)
    return f"{BASE}/card_search.action?ope=1&sess=1&pid={pid}&rp=99999&request_locale={loc}"


def card_detail_url(cid: int, locale: str) -> str:
    loc = _validate_locale(locale)
    return f"{BASE}/card_search.action?ope=2&cid={cid}&request_locale={loc}"


def forbidden_limited_url(locale: str, *, date: str | None = None) -> str:
    loc = _validate_locale(locale)
    params: dict[str, str] = {"request_locale": loc}
    if date:
        params["forbiddenLimitedDate"] = date
    return f"{BASE}/forbidden_limited.action?{urllib.parse.urlencode(params)}"


def fetch_pack_list(locale: str, cache: Path = CACHE, *, refresh: bool = False) -> list[PackEntry]:
    loc = _validate_locale(locale)
    raw = _cached_html(pack_list_url(loc), cache / f"packs_{loc}.html", refresh=refresh)
    return parse_pack_list(raw)


def fetch_search_page(locale: str, page: int, cache: Path = CACHE, *, rp: int = SEARCH_RP,
                      refresh: bool = False) -> SearchPage:
    loc = _validate_locale(locale)
    raw = _cached_html(search_page_url(loc, page, rp=rp), cache / f"search_{loc}_rp{rp}_p{page:03d}.html",
                       refresh=refresh)
    return parse_search_page(raw, page=page)


def fetch_all_cards(locale: str, cache: Path = CACHE, *, rp: int = SEARCH_RP, refresh: bool = False) -> list[CardRow]:
    """Fetch every card page for `locale` (`rp` cards/page) and return all rows deduplicated by `cid`."""
    first = fetch_search_page(locale, 1, cache, rp=rp, refresh=refresh)
    if first.total_pages > 1 and len(first.cards) != rp:
        raise ValueError(
            f"konami_db [{locale}] page 1/{first.total_pages}: expected {rp} rows, got {len(first.cards)}"
        )
    seen: dict[int, CardRow] = {row.cid: row for row in first.cards}
    for page in range(2, first.total_pages + 1):
        parsed = fetch_search_page(locale, page, cache, rp=rp, refresh=refresh)
        if page < first.total_pages and len(parsed.cards) != rp:
            raise ValueError(
                f"konami_db [{locale}] page {page}/{first.total_pages}: expected {rp} rows, got {len(parsed.cards)}"
            )
        if not parsed.cards:
            raise ValueError(f"konami_db [{locale}] page {page}/{first.total_pages}: parsed 0 rows")
        for row in parsed.cards:
            seen.setdefault(row.cid, row)
    return list(seen.values())


def fetch_pack(pid: int, locale: str, cache: Path = CACHE, *, refresh: bool = False) -> SearchPage:
    loc = _validate_locale(locale)
    raw = _cached_html(pack_url(pid, loc), cache / f"pack_{loc}_{pid}.html", refresh=refresh)
    return parse_search_page(raw, page=1)


def fetch_card_detail(cid: int, locale: str, cache: Path = CACHE, *, refresh: bool = False) -> CardDetail:
    loc = _validate_locale(locale)
    raw = _cached_html(card_detail_url(cid, loc), cache / f"card_{loc}_{cid}.html", refresh=refresh)
    return parse_card_detail(raw, cid=cid)


def fetch_forbidden_limited(locale: str, cache: Path = CACHE, *, date: str | None = None,
                            refresh: bool = False) -> ForbiddenLimited:
    loc = _validate_locale(locale)
    suffix = f"_{date}" if date else ""
    raw = _cached_html(forbidden_limited_url(loc, date=date), cache / f"fl_{loc}{suffix}.html", refresh=refresh)
    return parse_forbidden_limited(raw, locale=loc)


def unescape(text: str) -> str:
    """Public re-export of html.unescape for callers normalizing Konami text."""
    return html.unescape(text)
