"""Load, validate and flatten ygjson sets, eras, cards, archetypes, sealed products and legality events.

Reads sets/sets.json, sets/eras.json, data/cards/<bucket>.json, data/archetypes.json, data/sealed/<set id>.json and
legality/{formats,bans}.json. Writes nothing itself: the import tools call save_json, build.py calls flatten.
"""
from __future__ import annotations

import collections
import functools
import hashlib
import html
import itertools
import json
import re
import uuid
from collections.abc import Container, Iterable, Mapping
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from rarities import is_foil, tier

ROOT = Path(__file__).resolve().parents[1]
SETS = ROOT / "sets" / "sets.json"
ERAS = ROOT / "sets" / "eras.json"
CARDS = ROOT / "data" / "cards"
ARCHETYPES = ROOT / "data" / "archetypes.json"
SEALED = ROOT / "data" / "sealed"
LEGALITY = ROOT / "legality"
SCHEMAS = ROOT / "schema"
# The namespace of every UUID ygjson mints: prints, cards, sets, archetypes, sealed products, printings and oracles.
YGJSON_NAMESPACE = uuid.UUID("7d674373-b170-5fd8-ab33-29bacad29ffa")  # uuid5(NAMESPACE_URL, "https://github.com/ArthurG-data/ygjson")

# TCGplayer prices a single in one subtype per edition, named so in TCGCSV's prices (subTypeName).
PRICE_SUBTYPES = {"first": "1st Edition", "unlimited": "Unlimited", "limited": "Limited"}
# The languages a print's `languages` holds, in the order that picks the number of a print with no English printing.
LANGUAGES = ("de", "es", "fr", "it", "pt")
# The primary languages of OCG sets, each carrying its own set record (`market: "ocg"`).
OCG_LANGUAGES = ("ja", "ko", "en-AE", "zh-CN", "zh-TW")
ALL_LANGUAGES = ("en", *LANGUAGES, *OCG_LANGUAGES)
EDITIONS = ("first", "unlimited", "limited", "standard")
# The games a card can belong to, in canonical output order.
GAMES = ("paper", "master_duel", "duel_links")
# Physical 1-of-1 gift/trophy cards lacking Konami DB `biko` remarks that are not tournament legal:
# 68811206 = Tyler the Great Warrior (Make-A-Wish), 20240828 = Decoy (Shohei Ohtani gift card).
NON_TOURNAMENT_LEGAL_IDS = frozenset({"68811206", "20240828"})
# Victory Dragon (44910027) is the only tournament-legal Match Winner ever printed.
TOURNAMENT_LEGAL_MATCH_WINNER_IDS = frozenset({"44910027"})
# The sources of a TCG print that has no English printing: it was printed only in its `languages`.
NO_ENGLISH = frozenset({"ygojson", "yugipedia"})
# Monster frames whose main text box holds lore (flavorText) rather than rules/effect text.
NORMAL_FRAMES = frozenset({"normal", "normal_pendulum"})
# Official Yu-Gi-Oh! Monster Types, Spell/Trap subtypes, Monster subtypes, and Monster abilities.
MONSTER_TYPES = frozenset({
    "Aqua", "Beast", "Beast-Warrior", "Creator God", "Cyberse", "Dinosaur", "Divine-Beast",
    "Dragon", "Fairy", "Fiend", "Fish", "Illusion", "Insect", "Machine", "Plant", "Psychic",
    "Pyro", "Reptile", "Rock", "Sea Serpent", "Spellcaster", "Thunder", "Warrior",
    "Winged Beast", "Wyrm", "Zombie",
})
SPELL_SUBTYPES = frozenset({"Continuous", "Equip", "Field", "Normal", "Quick-Play", "Ritual"})
TRAP_SUBTYPES = frozenset({"Continuous", "Counter", "Normal"})
MONSTER_SUBTYPES = frozenset({"Effect", "Fusion", "Link", "Normal", "Pendulum", "Ritual", "Synchro", "Xyz"})
MONSTER_ABILITIES = frozenset({"Flip", "Gemini", "Spirit", "Toon", "Tuner", "Union"})
KONAMI_FAQ_URL = "https://www.db.yugioh-card.com/yugiohdb/faq_search.action?ope=4&cid={cid}&request_locale=ja"
YGORESOURCES_CARD_URL = "https://db.ygoresources.com/card#{cid}"

_REGION = re.compile(r"^[^-]+-([A-Z]+)\d")
_COLOUR_OR_ART_VARIANT = re.compile(r"^(blue|green|purple|red|silver|bronze|[a-g]|version-\d+)$")
_MATCH_WINNER_RE = re.compile(r"\bwins?\s+the\s+match\b", re.IGNORECASE)
_ILLEGAL_TEXT_RE = re.compile(
    r"cannot be used in a duel|cannot be used in official duels|only play this card if you were present at",
    re.IGNORECASE,
)
_WIKITEXT_LEAK_RE = re.compile(r"''|\[\[|\]\]|\{\{|\}\}|<br\b|<ref\b|<!--", re.IGNORECASE)
_WIKI_TEMPLATE_RE = re.compile(r"\{\{[^{}]*\}\}")
_QUOTED_RE = re.compile(r'"([^"]+)"')
_TREATED_AS_ARCH_RE = re.compile(
    r"This card is (?:also )?always treated as an? "
    r'(?:((?:"[^"]+"(?:,\s*|\s+and\s+|,\s*and\s+)?)+)\s+card|card\s+("[^"]+"))\.',
    re.IGNORECASE,
)
_TREATED_AS_NAME_RE = re.compile(
    r'This card(?:\'s name)? is (?:also )?always treated as "([^"]+)"\.',
    re.IGNORECASE,
)


def text_field_for(frame: str) -> str:
    """The card text field holding a card's main text box: `flavorText` on Normal / Normal Pendulum monsters."""
    return "flavorText" if frame in NORMAL_FRAMES else "effect"


def clean_card_text(value: str) -> str:
    """Clean raw card text: normalize CRLF to LF, strip MediaWiki italic/bold quotes and stray template braces."""
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    text = _WIKI_TEMPLATE_RE.sub("", text)
    text = text.replace("'''", "").replace("''", "")
    text = text.replace("{{", "").replace("}}", "")
    return text.strip()


def wikitext_errors(where: str, text: str) -> list[str]:
    """One error message if `text` contains raw MediaWiki / HTML markup leaks (e.g. `''`, `[[`, `{{`, `}}`, `<br>`)."""
    if m := _WIKITEXT_LEAK_RE.search(text):
        return [f"{where}: raw wikitext markup {m.group(0)!r} in text"]
    return []


def parse_always_treated_as(text: str) -> tuple[str | None, list[str]]:
    """Extract `(treatedAsName, treatedAsArchetypes)` from English rules text ('always treated as')."""
    if "always treated as" not in text.lower():
        return None, []
    name_m = _TREATED_AS_NAME_RE.search(text)
    treated_name = name_m.group(1) if name_m else None
    treated_archetypes: list[str] = []
    for m in _TREATED_AS_ARCH_RE.finditer(text):
        for arch in _QUOTED_RE.findall(m.group(1) or m.group(2)):
            if arch not in treated_archetypes:
                treated_archetypes.append(arch)
    return treated_name, treated_archetypes


def rulings_for(konami_id: int) -> dict[str, str]:
    """Official ruling and Q&A URLs derived from a card's Konami Card Database `cid`."""
    return {
        "konami": KONAMI_FAQ_URL.format(cid=konami_id),
        "ygoresources": YGORESOURCES_CARD_URL.format(cid=konami_id),
    }


def sync_card_mechanics(card: dict) -> dict:
    """Recompute structured mechanics fields on `card` in place from its `typeline`, English text, and `konamiId`:
    `subtypes`, `abilities`, `isTuner`, `hasEffect` (on monsters), `treatedAsName`, `treatedAsArchetypes`,
    and `rulings`.
    """
    if card.get("kind") == "monster":
        typeline = card.get("typeline") or []
        subtypes = [t for t in typeline if t in MONSTER_SUBTYPES]
        abilities = [t for t in typeline if t in MONSTER_ABILITIES]
        if subtypes:
            card["subtypes"] = subtypes
        else:
            card.pop("subtypes", None)
        if abilities:
            card["abilities"] = abilities
        else:
            card.pop("abilities", None)
        if typeline:
            card["isTuner"] = "Tuner" in abilities
            card["hasEffect"] = False if card.get("frame") in NORMAL_FRAMES else ("Effect" in subtypes)
        elif card.get("frame") in NORMAL_FRAMES:
            card["hasEffect"] = False
    else:
        card.pop("subtypes", None)
        card.pop("abilities", None)

    en = (card.get("text") or {}).get("en") or {}
    blob = "\n".join(v for k in ("effect", "flavorText", "pendulumEffect") if (v := en.get(k)))
    treated_name, treated_archetypes = parse_always_treated_as(blob)
    if treated_name:
        card["treatedAsName"] = treated_name
    else:
        card.pop("treatedAsName", None)
    if treated_archetypes:
        card["treatedAsArchetypes"] = treated_archetypes
    else:
        card.pop("treatedAsArchetypes", None)

    konami_id = (card.get("identifiers") or {}).get("konamiId")
    if isinstance(konami_id, int):
        card["rulings"] = rulings_for(konami_id)
    else:
        card.pop("rulings", None)
    return card


def _en_main_text(card: Mapping) -> str:
    en = (card.get("text") or {}).get("en") or {}
    return en.get("effect") or en.get("flavorText") or ""


def is_match_winner_text(card: Mapping) -> bool:
    """True when the card's English text carries a Match-winning condition."""
    return bool(_MATCH_WINNER_RE.search(_en_main_text(card)))


def has_illegal_text(card: Mapping) -> bool:
    """True when the card's English text states it cannot be played in official Duels."""
    return bool(_ILLEGAL_TEXT_RE.search(_en_main_text(card)))


def sync_playability(
    card: dict,
    *,
    digital_games: Iterable[str] | None = None,
    cannot_use_in_official_duels: bool = False,
    keep_illegal: bool = False,
) -> dict:
    """Recompute `isPhysical`, `isMatchWinner`, `isTournamentLegal`, and `games` on `card` in place.

    When `digital_games` is None, existing non-paper entries in `card["games"]` (`master_duel`, `duel_links`) are
    preserved while `"paper"` is synced to `isPhysical`. When `keep_illegal` is True (used by later stages that do not
    load Konami DB `biko` remarks, such as `import_ocg`), a card that was already physical and marked not tournament
    legal stays `isTournamentLegal: False`.
    """
    was_physical = card.get("isPhysical")
    was_legal = card.get("isTournamentLegal")
    is_physical = bool(card.get("prints") or card.get("tcgDate") or card.get("ocgDate"))
    is_match_winner = is_match_winner_text(card)
    base_legal = (
        card.get("kind") in ("monster", "spell", "trap")
        and is_physical
        and card.get("id") not in NON_TOURNAMENT_LEGAL_IDS
        and (not is_match_winner or card.get("id") in TOURNAMENT_LEGAL_MATCH_WINNER_IDS)
        and not has_illegal_text(card)
        and not cannot_use_in_official_duels
    )
    if keep_illegal and was_physical is True and was_legal is False:
        is_tournament_legal = False
    else:
        is_tournament_legal = base_legal

    if digital_games is None:
        digital = {g for g in card.get("games", ()) if g != "paper"}
    else:
        digital = {g for g in digital_games if g != "paper"}
    games = [g for g in GAMES if (g == "paper" and is_physical) or g in digital]

    card["isPhysical"] = is_physical
    card["isMatchWinner"] = is_match_winner
    card["isTournamentLegal"] = is_tournament_legal
    card["games"] = games
    return card


@functools.cache
def _schema(name: str) -> Draft202012Validator:
    return Draft202012Validator(json.loads((SCHEMAS / name).read_text(encoding="utf-8")),
                                format_checker=FormatChecker())


def slugify(name: str) -> str:
    """Lower case, every run of characters outside a-z0-9 becomes one hyphen. A name with nothing left (a Japanese
    one) gets x- and the first 12 hex digits of its sha1, so it is still stable and unique."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "x-" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:12]


def dedupe_slugs(names: Iterable[str], held: Mapping[str, str] | None = None,
                 reserved: Container[str] = frozenset()) -> dict[str, str]:
    """{name: slug}. A name in `held` (the ledger's {name: slug}) keeps its slug. The other names, in sorted order,
    take their slug, else the next free -2, -3, never a slug held for another name or in `reserved`. Two current names
    held at one slug cannot both have it: the first in sorted order does, the other is treated as unheld."""
    held = held or {}
    ordered = sorted(set(names))
    out: dict[str, str] = {}
    kept: set[str] = set()
    for name in ordered:
        if name in held and held[name] not in kept:
            out[name] = held[name]
            kept.add(held[name])
    taken = kept | set(held.values())
    for name in ordered:
        if name in out:
            continue
        slug = base = slugify(name)
        n = 1
        while slug in taken or slug in reserved:
            n += 1
            slug = f"{base}-{n}"
        taken.add(slug)
        out[name] = slug
    return dict(sorted(out.items()))


def card_bucket(card_id: str) -> str:
    """The data/cards file stem for a card id: its millions, three digits."""
    return f"{int(card_id) // 1_000_000:03d}"


def print_id(set_id: str, card_id: str, number: str | None, rarity: str, variant: str | None = None) -> str:
    """A version of a print (the Blue foil, art B) adds its variant, so ids without one never change."""
    base = f"{set_id}:{card_id}:{number or ''}:{rarity}"
    return f"{base}:{variant}" if variant else base


def is_colour_or_art(slug: str) -> bool:
    """True for a foil colour (blue), an art letter (b) or a numbered art (version-2), the slugs always kept apart."""
    return bool(_COLOUR_OR_ART_VARIANT.match(slug))


def is_treatment(p: dict) -> bool:
    """True for a print that is a stamp, misprint or similar treatment of a card, not a colour or art letter it comes
    in."""
    return bool(p.get("variant")) and not is_colour_or_art(p["variant"])


def printing_id(print_id: str, language: str, edition: str) -> str:
    return f"{print_id}:{language}:{edition}"


def printing_uuid(printing: str) -> str:
    """A printing's UUID, derived from its id; flatten and build.py both use it."""
    return str(uuid.uuid5(YGJSON_NAMESPACE, f"printing:{printing}"))


def illustration_key(card_id: str, artwork_id: int | None = None,
                     konami_ciid: int | None = None) -> str | None:
    """Canonical readable key of a card illustration: `<card>:<artworkId>` when linked to a YGOPRODeck image,
    else `<card>:konami:<ciid>` when known only by Konami's illustration id, else None."""
    if artwork_id is not None:
        return f"{card_id}:{artwork_id}"
    if konami_ciid is not None:
        return f"{card_id}:konami:{konami_ciid}"
    return None


# Region letters printed after the hyphen in set numbers, grouped by the language they belong to.
LANGUAGE_REGIONS: dict[str, frozenset[str]] = {
    "en": frozenset({"EN", "E", "A", "AU"}),
    "de": frozenset({"DE", "G"}),
    "es": frozenset({"SP", "S"}),
    "fr": frozenset({"FR", "F", "C"}),
    "it": frozenset({"IT", "I"}),
    "pt": frozenset({"PT", "P"}),
    "ja": frozenset({"JP", "JA", "J"}),
    "ko": frozenset({"KR", "K"}),
    "en-AE": frozenset({"AE"}),
    "zh-CN": frozenset({"SC"}),
    "zh-TW": frozenset({"TC"}),
}
REGION_LANGUAGE: dict[str, str] = {region: lang for lang, regions in LANGUAGE_REGIONS.items() for region in regions}
_TWO_LETTER_REGIONS = frozenset(r for r in REGION_LANGUAGE if len(r) == 2)
_ONE_LETTER_REGIONS = frozenset(r for r in REGION_LANGUAGE if len(r) == 1)
# Documented real-world Konami exceptions where a card's printed region letters disagree with its language:
# - ("power-of-the-duelist", "es", "EN"): Spanish Power of the Duelist prints were physically misprinted with POTD-EN*.
# - ("yu-gi-oh-world-championship-2015-attendance-cards-ae", "en-AE", "JP"): WCS 2015 Kyoto Asian-English attendance
#   promos carry 2015-JPP01 / 2015-JPP02 numbers.
REGION_LANGUAGE_ALLOWLIST: frozenset[tuple[str, str, str]] = frozenset({
    ("power-of-the-duelist", "es", "EN"),
    ("yu-gi-oh-world-championship-2015-attendance-cards-ae", "en-AE", "JP"),
})


def region_of(number: str | None) -> str | None:
    """The region letters of a set number: LOB-EN001 -> EN, LOB-001 -> None, IOC-SE1 -> None, EXPP-SEKR1 -> KR.
    Speed Duel numbers carry a slot letter after the region (LAVD-ENS05), and special editions and promos add two
    (TDIL-ENSE3, CYHO-ENSP1, RGBT-ENPP5), so a run of letters starting with a two-letter region code returns that code.
    A leading 'SE' (Special Edition slot prefix) is stripped when followed by a two-letter region (EXPP-SEKR1 -> KR)
    and otherwise has no region (IOC-SE1 -> None). Non-region slot letters (such as 'B' on Japanese book promos like
    G4-B2) return None."""
    m = _REGION.match(number or "")
    if not m:
        return None
    letters = m.group(1)
    if len(letters) >= 2 and letters[:2] in _TWO_LETTER_REGIONS:
        return letters[:2]
    if len(letters) >= 4 and letters.startswith("SE") and letters[2:4] in _TWO_LETTER_REGIONS:
        return letters[2:4]
    if len(letters) == 1 and letters in _ONE_LETTER_REGIONS:
        return letters
    return None


def load_sets(path: Path = SETS) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_eras(path: Path = ERAS) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_cards(cards_dir: Path = CARDS) -> dict[str, dict]:
    """{bucket: file body}, sorted by bucket."""
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(cards_dir.glob("*.json"))}


def load_archetypes(path: Path = ARCHETYPES) -> dict:
    """The file body, {"archetypes": [...]}."""
    return json.loads(path.read_text(encoding="utf-8"))


def load_sealed(sealed_dir: Path = SEALED) -> dict[str, dict]:
    """{set id: file body}, sorted by set id."""
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(sealed_dir.glob("*.json"))}


def load_legality(legality_dir: Path = LEGALITY) -> dict:
    """{"formats": [...], "events": [...]}; no events until bans.json exists."""
    formats = json.loads((legality_dir / "formats.json").read_text(encoding="utf-8"))["formats"]
    bans = legality_dir / "bans.json"
    events = json.loads(bans.read_text(encoding="utf-8"))["events"] if bans.exists() else []
    return {"formats": formats, "events": events}


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


def _schema_errors(name: str, label: str, doc) -> list[str]:
    return [f"{label}: {e.json_path}: {e.message}" for e in _schema(name).iter_errors(doc)]


def era_of(release_date: str | None, eras: Iterable[Mapping]) -> str | None:
    """The era whose window holds the date. Dates are ISO strings, so they compare as text."""
    if not release_date:
        return None
    return next((e["code"] for e in eras if e["from"] <= release_date <= e.get("to", "9999-12-31")), None)


_NON_ALNUM = re.compile(r"[\W_]+")


def normalise(name: str) -> str:
    """A name for loose comparison: HTML entities decoded, lower case, apostrophes unified, every run of
    non-alphanumerics one space, trimmed. "Yu-Gi-Oh! 5D's" and "yu gi oh 5d s" are equal."""
    text = html.unescape(name).lower().replace("’", "'")
    return _NON_ALNUM.sub(" ", text).strip()


def fold_name(name: str) -> str:
    """A name for stricter comparison than normalise: case-folded, apostrophes unified and spaces collapsed, with its
    punctuation kept, so "Yu-Gi-Oh! 5D's" and "Yu Gi Oh 5D's" stay apart."""
    return " ".join(name.replace("’", "'").casefold().split())


_ASCII_SPACE = re.compile(r"[ \t\r\n]+")
_TEMPLATE_KEY = re.compile(r"^\|\s*[a-z_]+\s+")  # "| supports_archetypes    Power Patron": a wiki field leaked


def clean_name(name: str) -> str:
    """A name with each run of ASCII spaces, tabs and newlines made one space, and none at either end. Other spaces
    stay: a Japanese name spells some with the ideographic space U+3000."""
    return _ASCII_SPACE.sub(" ", name).strip(" ")


# YGOPRODeck duplicate archetype spellings merged into their canonical archetype via ids.cleaned_archetype_merges.
_ARCHETYPE_ALIASES: dict[str, str] = {
    "Assault Mode": "/Assault Mode",
    "roid": "Roid",
    "sphinx": "Sphinx",
    "tellarknight": "Tellarknight",
}


def clean_archetype_name(raw: str) -> str:
    """An archetype name without a leaked wiki template key (YGOPRODeck lists one), cleaned as clean_name and
    normalised for known YGOPRODeck duplicate spellings."""
    cleaned = clean_name(_TEMPLATE_KEY.sub("", raw))
    return _ARCHETYPE_ALIASES.get(cleaned, cleaned)


def spacing_errors(label: str, name: str) -> list[str]:
    """A message when a name has a leading, trailing or doubled space (or a tab or newline): clean_name changes it."""
    if clean_name(name) != name:
        return [f"{label}: name {name!r} has a leading, trailing or doubled space"]
    return []


def _check_eras(eras: list[dict]) -> list[str]:
    errors = [f"eras.json: era {c} is listed {n} times"
              for c, n in collections.Counter(e["code"] for e in eras).items() if n > 1]
    ordered = sorted(eras, key=lambda e: e["from"])
    for e, nxt in itertools.pairwise(ordered):
        if "to" not in e:
            errors.append(f"eras.json: era {e['code']} is open-ended but {nxt['code']} starts after it")
        elif e["to"] >= nxt["from"]:
            errors.append(f"eras.json: eras {e['code']} and {nxt['code']} overlap")
    errors += [f"eras.json: era {e['code']} ends before it starts" for e in eras if "to" in e and e["to"] < e["from"]]
    return errors


def _check_sets(sets: list[dict], eras: list[dict]) -> list[str]:
    errors = []
    set_ids = collections.Counter(s["id"] for s in sets)
    errors += [f"sets.json: set {s} is listed {n} times" for s, n in set_ids.items() if n > 1]
    era_codes = {e["code"] for e in eras}
    parent_of = {s["id"]: s.get("parent") for s in sets}
    era_of_set = {s["id"]: s.get("era") for s in sets}
    market_of = {s["id"]: s.get("market") for s in sets}
    lang_of = {s["id"]: primary_language(s) for s in sets if s.get("releases")}
    group_owner: dict[int, str] = {}
    for s in sets:
        if "parent" in s:
            if s["parent"] not in set_ids:
                errors.append(f"sets.json: set {s['id']} has parent {s['parent']}, which is not a set")
            elif market_of.get(s["parent"]) != s.get("market"):
                errors.append(
                    f"sets.json: set {s['id']} ({s.get('market')}) has cross-market parent "
                    f"{s['parent']} ({market_of.get(s['parent'])})"
                )
            elif is_ocg_set(s) and lang_of.get(s["parent"]) != lang_of.get(s["id"]):
                errors.append(
                    f"sets.json: OCG set {s['id']} ({lang_of.get(s['id'])}) has cross-language parent "
                    f"{s['parent']} ({lang_of.get(s['parent'])})"
                )
        if "counterpart" in s:
            if s["counterpart"] not in set_ids:
                errors.append(f"sets.json: set {s['id']} has counterpart {s['counterpart']}, which is not a set")
            elif s["counterpart"] == s["id"]:
                errors.append(f"sets.json: set {s['id']} cannot be its own counterpart")
            elif market_of.get(s["counterpart"]) == s.get("market"):
                errors.append(f"sets.json: set {s['id']} ({s.get('market')}) has same-market counterpart "
                              f"{s['counterpart']}")
        seen, cur = {s["id"]}, s.get("parent")
        while cur:
            if cur in seen:
                errors.append(f"sets.json: set {s['id']} is its own ancestor")
                break
            seen.add(cur)
            cur = parent_of.get(cur)
        if "era" in s and s["era"] not in era_codes:
            errors.append(f"sets.json: set {s['id']} has era {s['era']}, which is not in eras.json")
        date = (s.get("releases") or [{}])[0].get("releaseDate")
        expected = era_of(date, eras) if date else era_of_set.get(s.get("parent") or "")
        if expected and s.get("era") != expected:
            errors.append(f"sets.json: set {s['id']} has era {s.get('era')}, but "
                          + (f"its release date {date} is in {expected}" if date else f"its parent's is {expected}"))
        langs = collections.Counter(r["language"] for r in s["releases"])
        if is_ocg_set(s):
            if s["releases"][0]["language"] not in OCG_LANGUAGES:
                errors.append(f"sets.json: OCG set {s['id']} must list an OCG language first")
            if s.get("editions") != ["standard"]:
                errors.append(f"sets.json: OCG set {s['id']} must use editions ['standard']")
        else:
            if s["releases"][0]["language"] != "en":
                errors.append(f"sets.json: set {s['id']} must list its English release first")
            if "standard" in s.get("editions", ()):
                errors.append(f"sets.json: TCG set {s['id']} cannot use OCG edition 'standard'")
        errors += [f"sets.json: set {s['id']} has two {lang} releases" for lang, n in sorted(langs.items()) if n > 1]
        errors += spacing_errors(f"sets.json: set {s['id']}", s["name"])
        for gid in s.get("tcgplayerGroupIds", []):
            if gid in group_owner:
                errors.append(f"sets.json: TCGplayer group {gid} is on {group_owner[gid]} and {s['id']}")
            group_owner[gid] = s["id"]
    return errors


def _region_language_error(set_id: str, pid: str, lang: str, region: str | None) -> str | None:
    """Error message when a printing's region letters disagree with its language outside REGION_LANGUAGE_ALLOWLIST."""
    if region is None:
        return None
    if region in LANGUAGE_REGIONS.get(lang, ()) or (set_id, lang, region) in REGION_LANGUAGE_ALLOWLIST:
        return None
    return f"print {pid}: region {region!r} disagrees with language {lang!r}"


def _check_card_hygiene(card: dict) -> list[str]:
    """Check text hygiene, typed subtype fields, unknown ATK/DEF, typeline/subtypes/abilities, and rulings."""
    errors: list[str] = []
    cid, kind, frame = card["id"], card["kind"], card["frame"]
    is_normal = frame in NORMAL_FRAMES
    for lang, entry in sorted((card.get("text") or {}).items()):
        for field in ("effect", "flavorText", "pendulumEffect"):
            if val := entry.get(field):
                errors += wikitext_errors(f"card {cid} ({lang}.{field})", val)
        if is_normal and "effect" in entry:
            errors.append(f"card {cid} ({lang}): Normal monster must store lore in flavorText, not effect")
        if not is_normal and "flavorText" in entry:
            errors.append(f"card {cid} ({lang}): non-Normal card must not carry flavorText")
    if is_normal and card["hasEffect"]:
        errors.append(f"card {cid}: Normal monster cannot have hasEffect=True")

    if kind in ("monster", "token"):
        if "monsterType" not in card:
            errors.append(f"card {cid}: {kind} must declare monsterType")
        if "spellTrapSubtype" in card or "skillCharacter" in card:
            errors.append(f"card {cid}: {kind} must not carry spellTrapSubtype or skillCharacter")
    elif kind == "spell":
        if card.get("spellTrapSubtype") not in SPELL_SUBTYPES:
            errors.append(f"card {cid}: spell must have spellTrapSubtype in {sorted(SPELL_SUBTYPES)}")
        if "monsterType" in card or "skillCharacter" in card:
            errors.append(f"card {cid}: spell must not carry monsterType or skillCharacter")
    elif kind == "trap":
        if card.get("spellTrapSubtype") not in TRAP_SUBTYPES:
            errors.append(f"card {cid}: trap must have spellTrapSubtype in {sorted(TRAP_SUBTYPES)}")
        if "monsterType" in card or "skillCharacter" in card:
            errors.append(f"card {cid}: trap must not carry monsterType or skillCharacter")
    elif kind == "skill":
        if "skillCharacter" not in card:
            errors.append(f"card {cid}: skill must declare skillCharacter")
        if "monsterType" in card or "spellTrapSubtype" in card:
            errors.append(f"card {cid}: skill must not carry monsterType or spellTrapSubtype")

    if "atk" in card and card.get("atkUnknown"):
        errors.append(f"card {cid}: cannot have both atk and atkUnknown")
    if "def" in card and card.get("defUnknown"):
        errors.append(f"card {cid}: cannot have both def and defUnknown")
    if kind == "monster":
        if "atk" not in card and not card.get("atkUnknown"):
            errors.append(f"card {cid}: monster must declare atk or atkUnknown")
        if frame == "link":
            if "def" in card or card.get("defUnknown"):
                errors.append(f"card {cid}: link monster cannot have def or defUnknown")
        elif "def" not in card and not card.get("defUnknown"):
            errors.append(f"card {cid}: non-link monster must declare def or defUnknown")
        typeline = card.get("typeline")
        if not typeline:
            errors.append(f"card {cid}: monster must declare typeline")
        else:
            if "monsterType" in card and typeline[0] != card["monsterType"]:
                errors.append(
                    f"card {cid}: typeline[0] {typeline[0]!r} does not match monsterType {card['monsterType']!r}"
                )
            rest = typeline[1:]
            subtypes = [t for t in rest if t in MONSTER_SUBTYPES]
            abilities = [t for t in rest if t in MONSTER_ABILITIES]
            if len(subtypes) + len(abilities) != len(rest):
                errors.append(f"card {cid}: typeline {typeline!r} has unexpected token after monsterType")
            if card.get("subtypes") != subtypes:
                errors.append(f"card {cid}: subtypes {card.get('subtypes')!r} does not match typeline {subtypes!r}")
            expected_abilities = abilities or None
            if card.get("abilities") != expected_abilities:
                errors.append(
                    f"card {cid}: abilities {card.get('abilities')!r} does not match typeline {expected_abilities!r}"
                )
            if card["isTuner"] != ("Tuner" in abilities):
                errors.append(f"card {cid}: isTuner={card['isTuner']} disagrees with typeline {typeline!r}")
            expected_effect = False if is_normal else ("Effect" in subtypes)
            if card["hasEffect"] != expected_effect:
                errors.append(f"card {cid}: hasEffect={card['hasEffect']} disagrees with typeline {typeline!r}")
    else:
        if card.get("atkUnknown") or card.get("defUnknown"):
            errors.append(f"card {cid}: {kind} cannot have atkUnknown or defUnknown")
        if "typeline" in card or "subtypes" in card or "abilities" in card:
            errors.append(f"card {cid}: {kind} must not carry typeline, subtypes, or abilities")

    kid = (card.get("identifiers") or {}).get("konamiId")
    if isinstance(kid, int):
        if card.get("rulings") != rulings_for(kid):
            errors.append(f"card {cid}: rulings {card.get('rulings')!r} does not match konamiId {kid}")
    elif "rulings" in card:
        errors.append(f"card {cid}: rulings present without identifiers.konamiId")
    return errors


def _check_cards(sets: list[dict], files: dict[str, dict], archetype_slugs: set[str],
                 product_owner: dict[int, str],
                 cm_owner: dict[int, str] | None = None) -> tuple[list[str], set[str], set[str]]:
    """Returns the errors, the card ids and the print ids."""
    errors = []
    set_ids = {s["id"] for s in sets}
    set_editions = {s["id"]: s["editions"] for s in sets}
    set_dates = {s["id"]: (s.get("releases") or [{}])[0].get("releaseDate") for s in sets}
    set_primary_lang = {s["id"]: primary_language(s) for s in sets}
    ocg_sets = {s["id"] for s in sets if is_ocg_set(s)}
    ocg_regions = {"JP", "KR", "AE", "SC", "TC"}
    card_ids: collections.Counter = collections.Counter()
    print_ids: dict[str, str] = {}
    metacard_owner: dict[int, str] = {}
    if cm_owner is None:
        cm_owner = {}
    for stem, body in files.items():
        for card in body["cards"]:
            cid = card["id"]
            card_ids[cid] += 1
            if card_bucket(cid) != stem:
                errors.append(f"cards/{stem}.json: card {cid} belongs in cards/{card_bucket(cid)}.json")
            if card["name"] != card["names"]["en"]:
                errors.append(f"card {cid}: name must equal names.en")
            for lang, name in sorted(card["names"].items()):
                errors += spacing_errors(f"card {cid} ({lang})", name)
            errors += _check_card_hygiene(card)
            errors += [f"card {cid}: archetype {a} is not in archetypes.json" for a in card.get("archetypes", [])
                       if a not in archetype_slugs]
            if (cm_meta := (card.get("identifiers") or {}).get("cardmarketMetacardId")) is not None:
                if cm_meta in metacard_owner:
                    errors.append(f"Cardmarket metacard {cm_meta} is on {metacard_owner[cm_meta]} and {cid}")
                metacard_owner[cm_meta] = cid
            image_ids = {img["id"] for img in card.get("images", [])}
            image_ciids: dict[int, int] = {}
            ciid_images: dict[int, int] = {}
            for img in card.get("images", []):
                if (ciid := img.get("konamiIllustrationId")) is not None:
                    if ciid in ciid_images:
                        errors.append(f"card {cid}: konamiIllustrationId {ciid} is on images {ciid_images[ciid]} "
                                      f"and {img['id']}")
                    ciid_images[ciid] = img["id"]
                    image_ciids[img["id"]] = ciid
            if card["kind"] in ("monster", "spell", "trap") and not card.get("tcgDate"):
                if any(p["set"] not in ocg_sets and p.get("region") not in ocg_regions and set_dates.get(p["set"])
                       for p in card["prints"]):
                    errors.append(f"card {cid}: has a dated TCG print but no tcgDate")
            expected_physical = bool(card["prints"] or card.get("tcgDate") or card.get("ocgDate"))
            if card["isPhysical"] != expected_physical:
                errors.append(f"card {cid}: isPhysical is {card['isPhysical']}, expected {expected_physical}")
            if ("paper" in card["games"]) != card["isPhysical"]:
                errors.append(f"card {cid}: games {card['games']} disagrees with isPhysical={card['isPhysical']}")
            if card["kind"] in ("token", "skill") and card["isTournamentLegal"]:
                errors.append(f"card {cid}: {card['kind']} cannot be tournament legal")
            if not card["isPhysical"] and card["isTournamentLegal"]:
                errors.append(f"card {cid}: non-physical card cannot be tournament legal")
            if card["isMatchWinner"] and card["isTournamentLegal"] and cid not in TOURNAMENT_LEGAL_MATCH_WINNER_IDS:
                errors.append(f"card {cid}: match winner cannot be tournament legal")
            for p in card["prints"]:
                pid = p["id"]
                if pid in print_ids:
                    errors.append(f"print {pid} is listed twice ({print_ids[pid]} and {cid})")
                print_ids[pid] = cid
                expected = print_id(p["set"], cid, p.get("number"), p["rarity"], p.get("variant"))
                if pid != expected:
                    errors.append(f"print {pid}: id must be {expected}")
                if p["set"] not in set_ids:
                    errors.append(f"print {pid}: set {p['set']} is not in sets.json")
                expected_region = region_of(p.get("number"))
                if p.get("region") != expected_region:
                    errors.append(f"print {pid}: region is {p.get('region')!r}, expected {expected_region!r}")
                if (art_id := p.get("artworkId")) is not None:
                    if art_id not in image_ids:
                        errors.append(f"print {pid}: artworkId {art_id} is not in card {cid} images")
                    elif (p_ciid := p.get("konamiIllustrationId")) is not None:
                        img_ciid = image_ciids.get(art_id)
                        if img_ciid is not None and img_ciid != p_ciid:
                            errors.append(f"print {pid}: artworkId {art_id} links to ciid {img_ciid}, not {p_ciid}")
                held = p.get("identifiers", {}).get("tcgplayerProductIds", [])
                if (cm_pid := p.get("identifiers", {}).get("cardmarketProductId")) is not None:
                    if cm_pid in cm_owner:
                        errors.append(f"Cardmarket product {cm_pid} is on {cm_owner[cm_pid]} and {pid}")
                    cm_owner[cm_pid] = pid
                if p["set"] in ocg_sets:
                    if p.get("languages"):
                        errors.append(f"print {pid}: OCG print must not carry Western languages")
                    if held or "tcgplayer" in p:
                        errors.append(f"print {pid}: OCG print must not carry TCGplayer data")
                    if err := _region_language_error(p["set"], pid, set_primary_lang[p["set"]], p.get("region")):
                        errors.append(err)
                else:
                    if has_english(p):
                        if err := _region_language_error(p["set"], pid, "en", p.get("region")):
                            errors.append(err)
                    else:
                        errors += _no_english_errors(p, held)
                    for lang, entry in sorted(p.get("languages", {}).items()):
                        if err := _region_language_error(p["set"], pid, lang, region_of(entry["number"])):
                            errors.append(err)
                        l_eds = set(language_editions(entry, set_editions.get(p["set"], [])))
                        for ed, url in sorted((entry.get("scans") or {}).items()):
                            if ed not in l_eds:
                                errors.append(f"print {pid} ({lang}): scan edition {ed!r} is not in its editions")
                            if url.lower().endswith(".gif"):
                                errors.append(f"print {pid} ({lang}): scan URL {url!r} must not be a .gif")
                p_eds = set(print_editions(p, set_editions.get(p["set"], [])))
                for ed, url in sorted((p.get("scans") or {}).items()):
                    if ed not in p_eds:
                        errors.append(f"print {pid}: scan edition {ed!r} is not in its editions")
                    if url.lower().endswith(".gif"):
                        errors.append(f"print {pid}: scan URL {url!r} must not be a .gif")
                for edition, product_id in p.get("tcgplayer", {}).get("editionProducts", {}).items():
                    if product_id not in held or edition not in print_editions(p, set_editions.get(p["set"], [])):
                        errors.append(f"print {pid}: editionProducts names {edition} {product_id}, which is not one "
                                      f"of its products and editions")
                for product_id in held:
                    if product_id in product_owner:
                        errors.append(f"TCGplayer product {product_id} is on {product_owner[product_id]} and {pid}")
                    product_owner[product_id] = pid
    errors += [f"card {c} is listed {n} times" for c, n in card_ids.items() if n > 1]
    return errors, set(card_ids), set(print_ids)


def _no_english_errors(p: dict, held: list[int]) -> list[str]:
    """What is wrong with a print that has no English printing: it needs a language, its number is the first
    language's of those its own source gave it (first_language), and TCGplayer, which sells English singles, holds
    none of it. The schema already refuses a language outside LANGUAGES and an empty number."""
    if not p.get("languages"):
        return [f"print {p['id']}: has no English printing, so it needs a language"]
    first = first_language(p)
    if first is None:
        return [f"print {p['id']}: has no English printing, so it needs a language from {p.get('source')}"]
    errors = []
    number = p["languages"][first]["number"]
    if p.get("number") != number:
        errors.append(f"print {p['id']}: its number must be {number}, the number of its first language")
    if held or "tcgplayer" in p:
        errors.append(f"print {p['id']}: has no English printing, so TCGplayer sells none of it")
    return errors


def _check_sealed(sets: list[dict], sealed: dict[str, dict], print_ids: set[str],
                  product_owner: dict[int, str], cm_owner: dict[int, str] | None = None) -> list[str]:
    errors = []
    set_ids = {s["id"] for s in sets}
    if cm_owner is None:
        cm_owner = {}
    products = collections.Counter(p["id"] for body in sealed.values() for p in body["products"])
    errors += [f"sealed product id {i} is used {n} times" for i, n in products.items() if n > 1]
    for stem, body in sealed.items():
        for p in body["products"]:
            where = f"sealed/{stem}.json: {p['id']}"
            if p["set"] != stem:
                errors.append(f"{where}: filed under {stem} but its set is {p['set']}")
            if p["set"] not in set_ids:
                errors.append(f"{where}: set {p['set']} is not in sets.json")
            for product_id in p.get("identifiers", {}).get("tcgplayerProductIds", []):
                if product_id in product_owner:
                    errors.append(f"TCGplayer product {product_id} is on {product_owner[product_id]} and {p['id']}")
                product_owner[product_id] = p["id"]
            if (cm_pid := p.get("identifiers", {}).get("cardmarketProductId")) is not None:
                if cm_pid in cm_owner:
                    errors.append(f"Cardmarket product {cm_pid} is on {cm_owner[cm_pid]} and {p['id']}")
                cm_owner[cm_pid] = p["id"]
            errors += spacing_errors(where, p["name"])
            contents = p["contents"]
            for item in contents.get("sealed", []):
                if item["product"] not in products or item["product"] == p["id"]:
                    errors.append(f"{where}: holds {item['product']}, which is not another sealed product")
            for item in contents.get("cards", []):
                if item["print"] not in print_ids:
                    errors.append(f"{where}: holds print {item['print']}, which does not exist")
            for item in contents.get("pool", []):
                if item["set"] not in set_ids:
                    errors.append(f"{where}: pool set {item['set']} is not in sets.json")
            if p["contentsStatus"] == "unknown" and any(contents.values()):
                errors.append(f"{where}: lists contents but says contentsStatus unknown")
            if p["contentsStatus"] == "complete" and any("count" not in i for k in ("sealed", "cards")
                                                       for i in contents.get(k, [])):
                errors.append(f"{where}: complete contents need a count on every item")
    return errors


def validate(sets: list[dict], eras: list[dict], files: dict[str, dict], archetypes: dict,
             sealed: dict[str, dict] | None = None, legality: dict | None = None) -> list[str]:
    """Every problem found offline, one message each. Empty when the data is valid.

    archetypes is the file body, legality is load_legality's {"formats", "events"}."""
    sealed = sealed or {}
    errors = (_schema_errors("sets.schema.json", "sets.json", sets)
              + _schema_errors("eras.schema.json", "eras.json", eras))
    errors += _schema_errors("archetypes.schema.json", "archetypes.json", archetypes)
    for stem, body in files.items():
        errors += _schema_errors("cards.schema.json", f"cards/{stem}.json", body)
    for stem, body in sealed.items():
        errors += _schema_errors("sealed.schema.json", f"sealed/{stem}.json", body)
    if legality is not None:
        errors += _schema_errors("legality.schema.json", "legality", {"events": legality["events"]})
        errors += _schema_errors("formats.schema.json", "formats.json", {"formats": legality["formats"]})
    if errors:
        return errors  # the checks below assume the documents have the right shape

    slugs = collections.Counter(a["slug"] for a in archetypes["archetypes"])
    errors = _check_eras(eras) + _check_sets(sets, eras)
    errors += [f"archetypes.json: archetype {s} is listed {n} times" for s, n in slugs.items() if n > 1]
    for a in archetypes["archetypes"]:
        where = f"archetypes.json: archetype {a['slug']}"
        if "en" in a.get("names", {}) and a["names"]["en"] != a["name"]:
            errors.append(f"{where}: name {a['name']!r} is not names.en {a['names']['en']!r}")
        for name in [a["name"], *a.get("names", {}).values()]:
            errors += spacing_errors(where, name)
    product_owner: dict[int, str] = {}
    cm_owner: dict[int, str] = {}
    card_errors, card_ids, print_ids = _check_cards(sets, files, set(slugs), product_owner, cm_owner)
    errors += card_errors + _check_sealed(sets, sealed, print_ids, product_owner, cm_owner)
    if legality is not None:
        set_ids = {s["id"] for s in sets}
        format_counts = collections.Counter(f["id"] for f in legality["formats"])
        errors += [f"formats.json: format {fid} is listed {n} times" for fid, n in format_counts.items() if n > 1]
        format_ids = set(format_counts)
        derived_formats = {f["id"] for f in legality["formats"] if f.get("derivesFrom") is not None}
        for fmt in legality["formats"]:
            base = fmt.get("derivesFrom")
            if base is not None:
                if base == fmt["id"]:
                    errors.append(f"formats.json: format {fmt['id']} cannot derive from itself")
                elif base not in format_ids:
                    errors.append(f"formats.json: format {fmt['id']} derivesFrom {base}, which is not in formats.json")
            for sid in fmt.get("pool", {}).get("excludePrintSets", ()):
                if sid not in set_ids:
                    errors.append(f"formats.json: format {fmt['id']} excludePrintSets names unknown set {sid}")
            for cid in fmt.get("pool", {}).get("excludeCards", ()):
                if cid not in card_ids:
                    errors.append(f"formats.json: format {fmt['id']} excludeCards names unknown card {cid}")
        for e in legality["events"]:
            if e["card"] not in card_ids:
                errors.append(f"legality: event for card {e['card']}, which does not exist")
            if e["format"] not in format_ids:
                errors.append(f"legality: event for format {e['format']}, which is not in formats.json")
            elif e["format"] in derived_formats:
                errors.append(f"legality: event for derived format {e['format']}, which inherits events from its base")
    return errors


def is_ocg_set(s: Mapping) -> bool:
    """Whether a set record belongs to the OCG market."""
    return s.get("market") == "ocg"


def primary_language(s: Mapping) -> str:
    """A set's primary language (`releases[0].language`): 'en' for TCG sets, OCG language for OCG sets."""
    releases = s.get("releases") or []
    return releases[0]["language"] if releases else "en"


def print_editions(p: dict, set_editions: list[str]) -> list[str]:
    """The editions a print is sold in: its own `editions` when it has them, else its set's."""
    return p.get("editions", set_editions)


def has_english(p: dict) -> bool:
    """Whether the print has English printings: every print but one minted for its other languages (NO_ENGLISH)."""
    return p.get("source") not in NO_ENGLISH


def language_editions(entry: dict, set_editions: list[str]) -> list[str]:
    """The editions of a print in one of its `languages`: the entry's own, else its set's."""
    return entry.get("editions", set_editions)


def first_language(p: dict) -> str | None:
    """The first, in LANGUAGES order, of the print's `languages` that its own source gave it: a print with no English
    printing has that language's number. A language another source adds later (Yugipedia's German beside YGOJSON's
    Portuguese) never renumbers the print, so its key and printing ids stay."""
    entries = p.get("languages", {})
    return next((lang for lang in LANGUAGES if lang in entries and entries[lang]["source"] == p.get("source")), None)


def price_of(p: dict, edition: str) -> dict | None:
    """Where TCGplayer prices the print in `edition`: {"productId", "subTypeName"}, the pair a TCGCSV price row is
    keyed by. The print's one product, else the one its `tcgplayer.editionProducts` names for the edition. None when
    the print has no product, or none of its products prices the edition."""
    if edition not in PRICE_SUBTYPES:
        return None
    ids = p.get("identifiers", {}).get("tcgplayerProductIds", [])
    product = ids[0] if len(ids) == 1 else p.get("tcgplayer", {}).get("editionProducts", {}).get(edition)
    return None if product is None else {"productId": product, "subTypeName": PRICE_SUBTYPES[edition]}


def flatten(sets: list[dict], files: dict[str, dict], archetypes: dict,
            sealed: dict[str, dict] | None = None, ledger: dict[str, dict[str, dict]] | None = None,
            legality: dict | None = None, as_of: str | None = None) -> dict[str, dict]:
    """The release shape: {"sets": {id: set}, "cards": {id: card with prints as print ids}, "printings": {id: printing},
    "archetypes": {slug: archetype + members}, "products": {id: sealed product}}.

    With a ledger, prints and printings carry their permanent ids: a card lists print UUIDs, a printing is keyed
    `<print uuid>:<language>:<edition>` and keeps the readable id as `key` and the print's key as `printKey`, and a
    sealed product's cards point at print UUIDs. Without one the readable ids are used throughout.

    When `legality` ({"formats", "events"}) is supplied, every card also carries an evaluated `legalities` map
    ({format: status}) computed as of `as_of` (or far-future if omitted).

    A printing is a print in one language and edition. For TCG sets, in English (every print but one with no English
    printing, see has_english) it is the print's editions when it has them, else its set's; it carries the print's
    product ids, `tcgplayerPrice` (see price_of) names the product and price subtype of its edition, and `scan` links
    the print's scan in its edition, when the print has one. In each of the print's `languages` it is that language's
    editions, else the set's; its number, region and scan are the language's, and it has no TCGplayer data, which is
    English. For OCG sets, each print emits printings in the set's primary language (`releases[0].language`) and the
    print's/set's editions (`standard`), carrying `market: "ocg"`. archetype members are card ids in numeric order."""
    by_set = {s["id"]: s for s in sets}
    uuids = {e["key"]: e["id"] for e in ledger["prints"].values() if e["status"] == "live"} if ledger else None
    products = {p["id"]: p for body in (sealed or {}).values() for p in body["products"]}
    if uuids is not None:
        for pid, p in products.items():
            if p["contents"].get("cards"):
                products[pid] = {**p, "contents": {**p["contents"], "cards": [
                    {**item, "print": uuids[item["print"]]} for item in p["contents"]["cards"]]}}
    oracle_of: dict[str, str] = {}
    illus_by_key: dict[str, str] = {}
    if ledger:
        for oid, o in ledger.get("oracles", {}).items():
            if o["status"] == "live":
                oracle_of.update({cid: oid for cid in o["cards"]})
        for iid, entry in ledger.get("illustrations", {}).items():
            if entry["status"] == "live":
                illus_by_key[entry["key"]] = iid

    evaluated: dict[str, dict[str, str]] | None = None
    if legality is not None:
        import legality as legality_mod
        all_cards = [card for body in files.values() for card in body["cards"]]
        evaluated = legality_mod.evaluate_all(
            all_cards, sets, legality["formats"], legality["events"], as_of or legality_mod.FAR_FUTURE
        )

    def stamped(kind: str, key: str, record: dict) -> dict:
        return {"uuid": ledger[kind][key]["uuid"], **record} if ledger else record

    out: dict[str, dict] = {"sets": {i: stamped("sets", i, s) for i, s in by_set.items()}, "cards": {},
                            "printings": {}, "archetypes": {},
                            "products": {i: stamped("sealed", i, p) for i, p in products.items()}}
    members: dict[str, list[str]] = collections.defaultdict(list)
    for body in files.values():
        for card in body["cards"]:
            cid = card["id"]
            stamped_card = stamped("cards", cid, card)
            if ledger and "images" in stamped_card:
                stamped_card = {
                    **stamped_card,
                    "images": [
                        {**img, **({"illustrationId": img_iid}
                                   if (img_iid := illus_by_key.get(illustration_key(cid, img["id"]) or "")) else {})}
                        for img in stamped_card["images"]
                    ],
                }
            out["cards"][cid] = {
                **stamped_card,
                **({"oracleId": oracle_of[cid]} if ledger else {}),
                **({"legalities": evaluated[cid]} if evaluated is not None else {}),
                "prints": [p["id"] if uuids is None else uuids[p["id"]] for p in card["prints"]],
            }
            for slug in card.get("archetypes", []):
                members[slug].append(cid)
            for p in card["prints"]:
                rarity_tier = tier(p["rarity"])
                finish = is_foil(p["rarity"])
                set_record = by_set[p["set"]]
                market = set_record.get("market", "tcg")
                set_editions = set_record["editions"]
                ikey = illustration_key(cid, p.get("artworkId"), p.get("konamiIllustrationId"))
                print_illus = illus_by_key.get(ikey) if (ledger and ikey) else None
                if market == "ocg":
                    lang0 = primary_language(set_record)
                    each: list[tuple[str, str, dict | None]] = [
                        (lang0, edition, None) for edition in print_editions(p, set_editions)
                    ]
                else:
                    # (language, edition, the language's entry): English from the print's own fields, the others from
                    # `languages`, which hold their number, editions, ygojsonId and scans and no TCGplayer data.
                    each = [("en", edition, None) for edition in print_editions(p, set_editions) if has_english(p)]
                    each += [(lang, edition, lang_entry) for lang, lang_entry in sorted(p.get("languages", {}).items())
                             for edition in language_editions(lang_entry, set_editions)]
                for language, edition, lang_entry in each:
                    key = printing_id(p["id"], language, edition)
                    pid = key if uuids is None else printing_id(uuids[p["id"]], language, edition)
                    sold: dict[str, object]
                    if lang_entry is None:
                        where = {k: p[k] for k in ("number", "region") if k in p}
                        sold = {**({"tcgplayer": {k: v for k, v in p["tcgplayer"].items() if k != "editionProducts"}}
                                   if "tcgplayer" in p else {}),
                                **({"tcgplayerPrice": price} if (price := price_of(p, edition)) else {})}
                        identifiers = p.get("identifiers", {})
                        scan = p.get("scans", {}).get(edition)
                    else:
                        region = region_of(lang_entry["number"])
                        where = {"number": lang_entry["number"], **({"region": region} if region else {})}
                        sold = {}
                        identifiers = {
                            **{k: v for k, v in p.get("identifiers", {}).items() if k != "tcgplayerProductIds"},
                            **({"ygojsonId": lang_entry["ygojsonId"]} if "ygojsonId" in lang_entry else {}),
                        }
                        scan = lang_entry.get("scans", {}).get(edition)
                    out["printings"][pid] = {
                        "id": pid, **({} if uuids is None else {"key": key}),
                        **({} if uuids is None else {"uuid": printing_uuid(pid),
                                                     "oracleId": oracle_of[cid]}),
                        "print": p["id"] if uuids is None else uuids[p["id"]],
                        **({} if uuids is None else {"printKey": p["id"]}), "card": cid, "set": p["set"],
                        "market": market,
                        **where, **{k: p[k] for k in ("variant", "source") if k in p},
                        "rarity": p["rarity"],
                        **({"rarityTier": rarity_tier} if rarity_tier is not None else {}),
                        "language": language, "edition": edition,
                        "finish": None if finish is None else "foil" if finish else "nonfoil",
                        **({"illustrationId": print_illus} if print_illus else {}),
                        **({"artworkId": p["artworkId"]} if "artworkId" in p else {}),
                        **({"konamiIllustrationId": p["konamiIllustrationId"]} if "konamiIllustrationId" in p else {}),
                        "identifiers": identifiers, **sold,
                        **({"scan": scan} if scan else {}),
                    }
    for a in archetypes["archetypes"]:
        out["archetypes"][a["slug"]] = {
            **stamped("archetypes", a["slug"], a), "members": sorted(members.get(a["slug"], []), key=int)}
    return out
