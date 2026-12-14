"""Tie TCGplayer's Yu-Gi-Oh! groups and products (TCGCSV category 2) to our sets and prints, and write
review/tcgplayer-2.json.

    uv run python tools/import_tcgcsv.py [--refresh]

Reads sets/sets.json and data/cards/*.json (written by import_ygoprodeck and refined by import_ygojson and
import_yugipedia), .cache/tcgcsv, mappings/tcgplayer_groups.json ({groupId: {"set": id, "why": evidence}}) and
mappings/tcgplayer_products.json (see rule 4 below), and rewrites the first two in place, adding only:

  sets    tcgplayerGroupIds (each group on the one set this run matched or minted for it, and taken off any other an
          earlier run gave it, unless the input lacks its products or the listing lacks it), editions (the ones
          import_ygojson or import_yugipedia stated, united with the price subtypes of the set's singles: 1st Edition
          is first, Unlimited unlimited, Limited limited; a guess when nothing states any; exactly the ones a set
          decision in mappings/set_overrides.json gives, see Importer.merge_editions), and one
          new set for each "(2020 Date Reprint)" or "(2020 Reprint)" group (id "<parent id>-2020-reprint", source
          tcgplayer, the parent's code, type and era, and the editions its own group's singles are priced in, else the
          parent's as this run leaves them). A set this tool mints takes the slug the set ledger (ids/sets.json) holds
          for its name, else a free one that the ledger does not hold. A reprint set left with no group goes, with its
          prints.
  prints  identifiers.tcgplayerProductIds, tcgplayer {name, match}, editions (when a print's own products are priced
          in other editions than its set; for a print whose products are priced in none, the ones it has a scan in;
          for a print with no priced product in a set mixing Limited with others, the editions most of the set's
          priced prints have), and the prints of a reprint set (copies of the parent's prints
          that the group's singles name). A print whose YGOPRODeck rarity was unknown takes TCGplayer's; one that no
          product takes goes when its card has a print of a known rarity at its set and number (drop_unknown_duplicates,
          unless a group of its set is undecided). A print
          with no English printing (one import_languages made for another language) is not one TCGplayer sells: no
          product lands on it and it gets no editions here.

A group is matched to a set by five rules, each over the groups and sets still free: exact name; normalised name;
normalised name after dropping " (Worldwide English)"; the hand-kept mapping; the abbreviation before its hyphen
equal to the code of one set of a compatible type (an "-SE" or "-ENSE" abbreviation only matches a special edition,
and nothing else does). Groups that match no set go to review `groups`.

A single is tied to a print in three passes, so a fuzzy match never takes a print an exact one wants:
  1. (Number, canonical Rarity) in the group's set                     -> number+rarity
  2. the group's set has the number, and either exactly one print of that number has an unknown rarity (it takes
     TCGplayer's rarity and a new id, and keeps YGOPRODeck's rarity string as rawRarity, so a later exact match of
     it says the same)                                                 -> number+rarity-from-tcgplayer
     or exactly one print has that number at all                       -> number
     (number+rarity when that print has the product's rarity, because a product re-keyed it earlier in the run)
  3. no set, or the number is not in the group's set: the number is in exactly one other set (the set is named
     differently on TCGplayer), tried with the same rules there        -> number-other-set
  4. no print anywhere has the number: the product's name is exactly one card (its name, or an alias: its betaName,
     or a name a product tied to it by number earlier in this run sells it under, never one an earlier run wrote), or
     mappings/tcgplayer_products.json ({productId: {"card": id, "why": evidence}}) names the card, and its rarity is
     known. The print is minted (source tcgplayer), in the group's set, or in a set minted for a group that matched
     none                                                              -> minted
Whatever remains goes to review `unmatched` with the reason. Each run decides every product afresh, whatever an earlier
run left on the prints, and a product TCGCSV no longer lists leaves its print, unless the input is not complete: a
listed group's products are missing, or the listing lacks a group a set holds or the mapping pins. Then that group's
products, prints and set stay as they are. An empty listing, or one with no products at all, is refused. A product lands
on one print only. A print holds several products only when they are the same card at the same rarity and price
different editions; a product that would share a print with another card, another rarity, or an edition another product
already prices goes to review `conflicts`.

A product whose name carries a version tag (variant_of) has a price of its own: Zaborg the Thunder Monarch is 129.99
in Blue and 4.49 in Green under one number and rarity, and Cyberse Code Magician is 0.29 plain and 8.80 in Extended Art.
It lands on its own print, a copy of the base print with `variant` set, and the base print keeps only the unmarked
product, if there is one. A treatment (a stamp, an art) does this only beside another product of its number and rarity
that would stay on the base print; alone under its number it is the print. A colour with a treatment is one version.
"""
from __future__ import annotations

import argparse
import collections
import enum
import json
import re
from collections.abc import Callable, Container, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import decisions
import fetch
import ids
import rarities
import sources
import tcgcsv
import ygjson
from import_ygoprodeck import era_of, set_editions, set_type
from ygjson import normalise

CACHE = ygjson.ROOT / ".cache" / "tcgcsv"
REVIEW = ygjson.ROOT / "review" / "tcgplayer-2.json"
MAPPING = ygjson.ROOT / "mappings" / "tcgplayer_groups.json"
PRODUCT_MAPPING = ygjson.ROOT / "mappings" / "tcgplayer_products.json"
SOURCE = "tcgplayer"

# A group named "<base> (<suffix>)" is a later printing of the set called <base>.
CHILD = re.compile(r"^(?P<base>.*?)\s*\((?P<suffix>2020 Date Reprint|2020 Reprint|25th Anniversary Edition)\)$")
SUFFIX_SLUGS = {"2020 Date Reprint": "2020-reprint", "2020 Reprint": "2020-reprint",
                "25th Anniversary Edition": "25th-anniversary-edition"}
WORLDWIDE = " (Worldwide English)"
SUBTYPES = {name: edition for edition, name in ygjson.PRICE_SUBTYPES.items()}
EDITION_ORDER = ("first", "unlimited", "limited")
MINTED = "minted"
_SKILL_CARD = " (Skill Card)"

_REISSUE_TAG = "25th Anniversary Edition"
# A foil colour, an art letter or a numbered art is always a version of its own print (ygjson.is_colour_or_art). A
# treatment is a version only beside another product of the same number and rarity that would stay on the base print.
# Alone under its number it is the print: Ghost Reaper (Alternate Art) is RA03-EN014, and no plain card has that number.
# One of each joins into one version: (Alternate Art) (Silver) is alternate-art-silver. "HERO Art" is not here, because
# it only describes art B of Polymerization. Rarity tags, set names and card numbers are not versions at all.
_TREATMENT_TAG = re.compile(
    r"^(White|Black|Arkana|(?!HERO Art$).*\bArt(work)?"
    r"|.*\bStamp|.*\bMisprint|Emblazoned.*|Oversized"
    r"|Sample Promo|World Championship Qualifier|2020 Date Reprint|" + _REISSUE_TAG + r")$")
# Duelist League promos add the league to the colour, and the print's number already says it: "(Blue - DL18)".
_LEAGUE_SUFFIX = re.compile(r" - DL\d+$")
# Emblazoned is the version; the Ultra or Secret Rare in its name is the rarity (rarities.ALIASES), so the variant
# never repeats it.
_SPELLED_OUT = {"EUR": "Emblazoned", "ESR": "Emblazoned", "Emblazoned Ultra Rare": "Emblazoned",
                "Emblazoned Secret Rare": "Emblazoned"}
_TOKEN_PREFIX = "Token: "
_NON_ENGLISH_EXCLUSIVE = re.compile(
    r"\((?:japanese|korean|chinese|french|german|italian|spanish|portuguese)\s+exclusive\)", re.IGNORECASE
)


def _version_tags(prod: tcgcsv.Product) -> list[str]:
    """The version tags in a product's name, in reading order and with their shorthand spelled out."""
    tags = (_LEAGUE_SUFFIX.sub("", t) for t in prod.base_name_and_tags()[1])
    spelled = (_SPELLED_OUT.get(t, t) for t in tags)
    return [t for t in spelled if ygjson.is_colour_or_art(ygjson.slugify(t)) or _TREATMENT_TAG.match(t)]


def _names_colour_or_art(prod: tcgcsv.Product) -> bool:
    return any(ygjson.is_colour_or_art(ygjson.slugify(t)) for t in _version_tags(prod))


def unplaceable_tags(prod: tcgcsv.Product) -> bool:
    """True when the tags name versions no one print can hold: two colours or arts, or two treatments. One of each is
    one version, such as (Alternate Art) (Silver)."""
    tags = _version_tags(prod)
    colours = sum(ygjson.is_colour_or_art(ygjson.slugify(t)) for t in tags)
    return colours > 1 or len(tags) - colours > 1


def has_rarity_tag(prod: tcgcsv.Product) -> bool:
    """True when the name itself says which rarity this is, beyond the Rarity field: "(PCR)", "(Secret Rare)". A reissue
    is sold at a rarity of its own, so its tag vouches for the Rarity field too."""
    tags = prod.base_name_and_tags()[1]
    return _REISSUE_TAG in tags or len(tags) > len(_version_tags(prod))


def variant_of(prod: tcgcsv.Product) -> str | None:
    """The variant slug in a product's name tags, or None when it has none or no one print can hold them."""
    found = _version_tags(prod)
    return ygjson.slugify(" ".join(found)) if found and not unplaceable_tags(prod) else None


def split_child(name: str) -> tuple[str, str] | None:
    """(base name, suffix) of a "<base> (2020 Date Reprint)" style group name, else None."""
    m = CHILD.match(name)
    return (m["base"], m["suffix"]) if m else None


def _is_se(abbreviation: str) -> bool:
    """A special-edition abbreviation: the part after the hyphen ends in SE (MVP1-SE, CBLZ-ENSE)."""
    parts = abbreviation.split("-")
    return len(parts) > 1 and parts[1].endswith("SE")


def _code(abbreviation: str) -> str:
    return abbreviation.split("-")[0].upper()


def match_groups(groups: list[dict], sets: list[dict], mapping: dict) -> dict:
    """{"matches": {groupId: (set id, rule)}, "reprints": {groupId: [parent set ids]}, "children": {groupId: [parent
    set ids]}, "unmatched": [group]}.

    Only sets that came from YGOPRODeck are candidates. A group named "<base> (<suffix>)" (see CHILD) hangs off the
    set called <base>. When no set has the group's exact name it is a "reprint" and the Importer mints its set;
    when one has, the group matches that set by name as any other and is listed under "children" instead, so its
    prints can still be copied from the parent. The possible parents are the set matched to the group of the base
    name, the set of that name, and the sets with the group's code, in that order (the Importer keeps the one that
    holds most of the group's numbers)."""
    ordered = sorted(groups, key=lambda g: g["groupId"])
    ours = sorted((s for s in sets if s["source"] != SOURCE and not ygjson.is_ocg_set(s)), key=lambda s: s["id"])
    matches: dict[int, tuple[str, str]] = {}
    claimed: set[str] = set()
    names = {s["name"] for s in ours}
    child_of = {g["groupId"]: child for g in ordered if (child := split_child(g["name"]))}
    reprint_ids = {gid for gid in child_of if next(g["name"] for g in ordered if g["groupId"] == gid) not in names}

    def free_groups():
        return [g for g in ordered if g["groupId"] not in matches and g["groupId"] not in reprint_ids]

    def free_sets():
        return [s for s in ours if s["id"] not in claimed]

    def take(g, set_id, rule):
        matches[g["groupId"]] = (set_id, rule)
        claimed.add(set_id)

    def unique_pairs(group_key, set_key, rule, any_set=False):
        """Match the free groups and sets whose key is shared by exactly one of each. With any_set a set that
        another group already took stays a candidate."""
        gs, ss = collections.defaultdict(list), collections.defaultdict(list)
        for g in free_groups():
            key = group_key(g)
            if key is not None:
                gs[key].append(g)
        for s in (ours if any_set else free_sets()):
            ss[set_key(s)].append(s)
        for key, found in gs.items():
            if len(found) == 1 and len(ss.get(key, [])) == 1:
                take(found[0], ss[key][0]["id"], rule)

    unique_pairs(lambda g: g["name"], lambda s: s["name"], "exact_name")
    unique_pairs(lambda g: normalise(g["name"]), lambda s: normalise(s["name"]), "normalised_name")
    unique_pairs(lambda g: normalise(g["name"].removesuffix(WORLDWIDE)) if g["name"].endswith(WORLDWIDE) else None,
                 lambda s: normalise(s["name"]), "worldwide_english", any_set=True)
    known = {s["id"] for s in ours}
    for g in free_groups():
        entry = mapping.get(str(g["groupId"]))
        if entry and entry["set"] in known:
            take(g, entry["set"], "mapping")
    unique_pairs(lambda g: (_code(g["abbreviation"]), _is_se(g["abbreviation"])) if g["abbreviation"] else None,
                 lambda s: (s["code"].upper(), s["type"] == "special_edition"), "abbreviation")

    by_group_name = {g["name"]: matches[g["groupId"]][0] for g in ordered if g["groupId"] in matches}
    by_name = {s["name"]: s["id"] for s in ours}
    by_code = collections.defaultdict(list)
    for s in ours:
        by_code[s["code"].upper()].append(s["id"])
    parents: dict[int, list[str]] = {}
    for g in ordered:
        if g["groupId"] not in child_of or (g["groupId"] not in reprint_ids and g["groupId"] not in matches):
            continue
        base = child_of[g["groupId"]][0]
        own = matches[g["groupId"]][0] if g["groupId"] in matches else None
        candidates = [by_group_name.get(base), by_name.get(base), *by_code.get(_code(g["abbreviation"] or ""), [])]
        candidates = list(dict.fromkeys(c for c in candidates if c and c != own))
        if candidates:
            parents[g["groupId"]] = candidates
    reprints = {gid: c for gid, c in parents.items() if gid in reprint_ids}
    children = {gid: c for gid, c in parents.items() if gid not in reprint_ids}
    done = set(matches) | set(reprints)
    return {"matches": matches, "reprints": reprints, "children": children,
            "unmatched": [g for g in ordered if g["groupId"] not in done]}


def mint_reprint_set(group: dict, parent: dict, taken: set[str], old: dict | None, held: Mapping[str, str] = {},
                     reserved: Container[str] = frozenset(), eras: Sequence[dict] = ()) -> dict:
    """The set for a reprint or anniversary group, carrying the parent's code, type and editions (until
    Importer.merge_editions settles its own), and the era of its own release date (the parent's when it has no date or
    no era holds it). An existing
    one (an earlier run) keeps its id and identifiers; a new one takes the slug the set ledger holds for its name
    (``held``), else a free one that is not ``reserved``."""
    child = split_child(group["name"])
    if child is None:
        raise ValueError(f"{group['name']!r} is not a reprint or anniversary group")
    base, suffix = child
    name = group["name"] if suffix.startswith("25th") else f"{base} (2020 Date Reprint)"
    set_id = old["id"] if old else _ledger_id(name, f"{parent['id']}-{SUFFIX_SLUGS[suffix]}", taken, held, reserved)
    release: dict = {"language": "en", "name": name}
    if group.get("publishedOn"):
        release["releaseDate"] = group["publishedOn"][:10]
    if parent_art := (parent.get("releases") or [{}])[0].get("keyArt"):
        release["keyArt"] = dict(parent_art)
    s = {"id": set_id, "code": parent["code"], "name": name, "market": "tcg", "type": parent["type"],
         "editions": list(parent["editions"]), "parent": parent["id"], "source": SOURCE,
         "tcgplayerGroupIds": [group["groupId"]], "releases": [release]}
    if era := era_of(release.get("releaseDate"), eras) or parent.get("era"):
        s["era"] = era
    if old and "identifiers" in old:
        s["identifiers"] = old["identifiers"]
    return s


def _free_id(base: str, taken: set[str], reserved: Container[str] = frozenset()) -> str:
    set_id, n = base, 1
    while set_id in taken or set_id in reserved:
        n += 1
        set_id = f"{base}-{n}"
    return set_id


def _ledger_id(name: str, base: str, taken: set[str], held: Mapping[str, str], reserved: Container[str]) -> str:
    """The slug the set ledger holds for the name, unless a current set has it; else a free one from ``base``."""
    slug = held.get(name)
    return slug if slug is not None and slug not in taken else _free_id(base, taken, reserved)


class Catalog:
    """The cards in memory, indexed by (set, number) and by number, over the prints that have a number."""

    def __init__(self, files: dict[str, dict], exclude_sets: Container[str] = frozenset()):
        self.files = files
        self.by_set_number: dict[tuple[str | None, str | None], list[tuple[dict, dict]]] = collections.defaultdict(list)
        self.by_number: dict[str, set[str]] = collections.defaultdict(set)
        self.by_name: dict[str, list[dict]] = collections.defaultdict(list)
        self.by_alias: dict[str, list[dict]] = collections.defaultdict(list)
        self.by_id: dict[str, dict] = {}
        self.cards: dict[str, dict] = {}
        for body in files.values():
            for card in body["cards"]:
                self.cards[card["id"]] = card
                self.by_name[normalise(card["name"].removesuffix(_SKILL_CARD))].append(card)
                for p in card["prints"]:
                    # TCGplayer sells English TCG singles: OCG prints and non-English-only prints are out of reach, so
                    # a run that meets them (--from import_tcgcsv) ties every product as a whole run does.
                    if p["set"] not in exclude_sets and ygjson.has_english(p):
                        self.add(card, p)
        for body in files.values():
            for card in body["cards"]:
                for alias in card.get("aliases", []):
                    self.add_alias(card, alias)

    def add_alias(self, card: dict, alias: str) -> None:
        """Read the name as this card's, unless a card has that name (an alias is a weaker claim than a name) or it is
        a bare passcode, the names merge_aliases leaves out."""
        key = normalise(alias)
        if key not in self.by_name and not alias.isdigit() and not any(c is card for c in self.by_alias[key]):
            self.by_alias[key].append(card)

    def add(self, card: dict, p: dict) -> None:
        self.by_id[p["id"]] = p
        # A variant is reached through its base print, so a number lookup never sees it as a second candidate.
        if p.get("number") and not p.get("variant"):
            self.by_set_number[(p["set"], p["number"])].append((card, p))
            self.by_number[p["number"]].add(p["set"])

    def find(self, set_id: str | None, number: str | None) -> list[tuple[dict, dict]]:
        return self.by_set_number.get((set_id, number), [])

    def card_named(self, base_name: str) -> dict | None:
        """The one card with this name. "Token: Sheep" reads as a token card, "Sheep Token" or "Sheep", and never as
        the monster or spell a token shows: "Token: Grinder Golem" is not the card Grinder Golem."""
        is_token = base_name.startswith(_TOKEN_PREFIX)
        short = base_name.removeprefix(_TOKEN_PREFIX)
        for name in ([f"{short} Token", short] if is_token else [base_name]):
            found = self.by_name.get(normalise(name)) or self.by_alias.get(normalise(name), [])
            if is_token:
                found = [c for c in found if c.get("kind") == "token"]
            if found:
                return found[0] if len(found) == 1 else None
        return None

    def attach(self, card: dict, fields: dict) -> dict:
        """The print with this id on the card, adding it if it is new."""
        found = self.by_id.get(fields["id"])
        if found is not None:
            return found
        card["prints"].append(fields)
        self.add(card, fields)
        return fields

    def sort_prints(self) -> None:
        for body in self.files.values():
            for card in body["cards"]:
                card["prints"].sort(key=lambda p: p["id"])


def _product_ids(p: dict) -> list[int]:
    return p.get("identifiers", {}).get("tcgplayerProductIds", [])


def _complete(groups: list[dict], products: dict[int, list[tcgcsv.Product]], sets: list[dict], mapping: dict) -> bool:
    """Whether the input holds the products of every listed group, and the listing holds every group a set holds or the
    mapping pins. A group the listing lacks is undecided, like a listed group whose products are missing, and not gone:
    a short listing is far likelier a failed download than TCGplayer deleting a group."""
    listed = {g["groupId"] for g in groups}
    known = {gid for s in sets for gid in s.get("tcgplayerGroupIds", [])} | {int(k) for k in mapping if k.isdigit()}
    return all(gid in products for gid in listed) and known <= listed


def _undecided(products: dict[int, list[tcgcsv.Product]], complete: bool) -> Callable[[int], bool]:
    """Whether this run cannot decide a product an earlier run put on a print. One it lists it decides; one it does not
    is gone from TCGCSV, unless the input is not complete (see _complete), which leaves no telling whose it was."""
    listed = {prod.product_id for ps in products.values() for prod in ps}
    return lambda product_id: product_id not in listed and not complete


def _undecided_group(products: dict[int, list[tcgcsv.Product]], complete: bool) -> Callable[[int], bool]:
    """Whether this run cannot decide the set of a group an earlier run put on a set, by the rule of _undecided: its
    products are missing from the input (or the listing lacks it), and the input is not complete."""
    return lambda group_id: group_id not in products and not complete


def _remove_minted(files: dict[str, dict], undecided: Callable[[int], bool]) -> None:
    """Drop what an earlier run minted, so each run decides again and a rule fixed today leaves nothing behind. A
    product on a removed print goes back through the rules; a print holding a product this run cannot decide stays.
    Reprint sets (they have a parent) are not minted this way."""
    for body in files.values():
        for card in body["cards"]:
            card["prints"] = [p for p in card["prints"]
                              if p.get("source") != SOURCE or any(undecided(i) for i in _product_ids(p))]


def _start_aliases(files: dict[str, dict]) -> None:
    """Start each card's aliases from YGOPRODeck's beta name (``betaName``) alone, so no alias an earlier run of this
    tool wrote is read back from its own output, whatever its spelling. merge_aliases adds TCGplayer's names again for
    the products that tie to the card in this run."""
    for body in files.values():
        for card in body["cards"]:
            card.pop("aliases", None)
            if card.get("betaName"):
                card["aliases"] = [card["betaName"]]


def _drop_empty_minted_prints(files: dict[str, dict]) -> None:
    """A minted print exists to hold a product. One whose product was refused, or moved to a variant, is dropped, or a
    shop listing could price a print no source vouches for."""
    for body in files.values():
        for card in body["cards"]:
            card["prints"] = [p for p in card["prints"] if p.get("source") != SOURCE or _product_ids(p)]


def _drop_empty_minted_sets(sets: list[dict], files: dict[str, dict]) -> list[dict]:
    used = {p["set"] for body in files.values() for card in body["cards"] for p in card["prints"]}
    return [s for s in sets if s["source"] != SOURCE or "parent" in s or s["id"] in used]


def _drop_reprint_sets_without_a_group(sets: list[dict], files: dict[str, dict]) -> list[dict]:
    """A reprint set exists for its group. One left with none (a set now has its name, or TCGCSV no longer lists it
    while the input is complete) goes with the prints copied into it, unless one of them holds a product."""
    priced = {p["set"] for body in files.values() for card in body["cards"] for p in card["prints"] if _product_ids(p)}
    gone = {s["id"] for s in sets
            if s["source"] == SOURCE and "parent" in s and not s.get("tcgplayerGroupIds") and s["id"] not in priced}
    for body in files.values():
        for card in body["cards"]:
            card["prints"] = [p for p in card["prints"] if p["set"] not in gone]
    return [s for s in sets if s["id"] not in gone]


def _edition_list(editions) -> list[str]:
    return [e for e in EDITION_ORDER if e in editions]


def _identity(prod: tcgcsv.Product) -> tuple[str, str]:
    """The card name and rarity a product sells, as two products of one print must agree on them."""
    return normalise(prod.base_name_and_tags()[0]), rarities.canonical(prod.rarity)


def _family(card: dict, p: dict) -> list[dict]:
    """The print and its versions: the card's prints of its set, number and rarity."""
    key = (p["set"], p.get("number"), p["rarity"])
    return [q for q in card["prints"] if (q["set"], q.get("number"), q["rarity"]) == key]


class How(enum.Enum):
    """How a single found its print in a set."""
    EXACT = "number and rarity"
    REKEY = "number, on the one print still of unknown rarity, which takes the single's rarity"
    NUMBER = "number alone, on its one print"


@dataclass(frozen=True)
class Hit:
    """The one print a single names, and how it was found."""
    card: dict
    print: dict
    how: How


@dataclass(frozen=True)
class Ambiguous:
    """More than one print could be the one a single names."""
    count: int


class Importer:
    def __init__(self, sets, files, groups, products, prices, mapping, eras=None, held: Mapping[str, str] = {},
                 reserved: Container[str] = frozenset(), product_mapping: Mapping[str, dict] = {},
                 set_overrides: Mapping[str, dict] = {}):
        self.sets = {s["id"]: s for s in sets}
        self.ocg_sets = {s["id"] for s in sets if ygjson.is_ocg_set(s)}
        for s in self.sets.values():
            if not ygjson.is_ocg_set(s):
                s.setdefault("editions", [])  # no source stated any: merge_editions settles them
        # set id -> the editions a hand decision gives it (mappings/set_overrides.json, see decisions.py)
        self.set_overrides = {sid: list(e["editions"]) for sid, e in set_overrides.items() if "editions" in e}
        self.held = held  # the set ledger's {name: slug}: a minted set takes the slug held for its name
        self.reserved = reserved  # every slug in the set ledger: a minted set never takes one
        self.groups = {g["groupId"]: g for g in groups}
        self.products = products  # {groupId: [Product]}
        self.by_id = {p.product_id: p for ps in products.values() for p in ps}
        self.priced_groups = set(prices)  # the groups whose prices are in the input
        self.subtypes: dict[int, set[str]] = collections.defaultdict(set)
        for rows in prices.values():
            for row in rows:
                if row["subTypeName"] in SUBTYPES:
                    self.subtypes[row["productId"]].add(SUBTYPES[row["subTypeName"]])
        self.catalog = Catalog(files, exclude_sets=self.ocg_sets)
        self.stats = collections.Counter[str]()
        self.group_rules = collections.Counter[str]()
        self.unmatched: list[dict] = []
        self.conflicts: list[dict] = []
        self.aliases: dict[int, collections.Counter] = collections.defaultdict(collections.Counter)
        self.landed_in: dict[str, set[int]] = collections.defaultdict(set)  # set id -> product ids
        # reprint set id -> (its group, its parent, the editions it came in with)
        self.reprint_of: dict[str, tuple[int, str, list[str] | None]] = {}
        complete = _complete(groups, products, sets, mapping)
        self.undecided = _undecided(products, complete)
        self.undecided_group = _undecided_group(products, complete)
        # Only the products that would stay on the base print: a refused product, or one naming a colour or art, shares
        # nothing with a treatment there.
        # {(number, rarity): [(product id, group id)]}; whether one is a neighbour depends on the set, see
        # `_shares_number`.
        # A single with a rarity and no number is keyed under None.
        self.number_rarity: dict[tuple[str | None, str], list[tuple[int, int]]] = collections.defaultdict(list)
        for prod in self.by_id.values():
            if prod.is_single and not unplaceable_tags(prod) and not _names_colour_or_art(prod):
                self.number_rarity[(prod.number, rarities.canonical(prod.rarity))].append(
                    (prod.product_id, prod.group_id))
        self.sold_as: dict[str, set[str]] = collections.defaultdict(set)  # card id -> TCGplayer's base names for it
        # print id -> the editionProducts an earlier run wrote, kept for a print whose prices this run lacks
        self.earlier_edition_products: dict[str, dict[str, int]] = {}
        for body in files.values():
            for card in body["cards"]:
                for p in card["prints"]:
                    if p["set"] in self.ocg_sets:
                        continue
                    if "editionProducts" in p.get("tcgplayer", {}):
                        self.earlier_edition_products[p["id"]] = p["tcgplayer"]["editionProducts"]
                    self._forget_products(p)
                    if "tcgplayer" in p:
                        # It holds a product this run cannot decide, which stays as it was, and so does the name
                        # TCGplayer sells the card under: an alias, and a name a product of a complete group mints from.
                        name = tcgcsv.base_name_and_tags(p["tcgplayer"]["name"])[0]
                        self.sold_as[card["id"]].add(name)
                        self.catalog.add_alias(card, name)
        self.mapping = mapping
        self.product_mapping = product_mapping
        self.set_of_group: dict[int, str] = {}
        self.rekeyed = 0
        self.minted = 0
        self.minted_prints = 0
        self.minted_variants = 0
        self.eras = eras or []

    def _forget_products(self, p: dict) -> None:
        """Take off the print the products an earlier run left there, so every product is decided again, a product that
        now belongs elsewhere never keeps the right one off, and one TCGCSV no longer lists leaves. Only a product of a
        group whose products are missing from the input stays (see _undecided)."""
        kept = [i for i in _product_ids(p) if self.undecided(i)]
        if kept:
            p["identifiers"]["tcgplayerProductIds"] = kept
        else:
            p.pop("identifiers", None)
            p.pop("tcgplayer", None)

    # --- groups -----------------------------------------------------------------------------------------------

    def match_groups(self) -> list[dict]:
        found = match_groups(list(self.groups.values()), list(self.sets.values()), self.mapping)
        for gid, (set_id, rule) in found["matches"].items():
            self.set_of_group[gid] = set_id
            self.group_rules[rule] += 1
        # A set an earlier run minted for a group is that group's set; the name rules never consider it.
        for s in self.sets.values():
            if s["source"] == SOURCE and s["id"] not in self.set_of_group.values():
                for gid in s.get("tcgplayerGroupIds", []):
                    if gid in self.groups and gid not in found["reprints"]:
                        self.set_of_group.setdefault(gid, s["id"])
                        if not self._editions_unknown(gid):  # else its editions stay as they were
                            s["editions"] = self._group_editions(gid, s["type"])
        taken = set(self.sets)
        for gid, candidates in found["reprints"].items():
            parent_id = self.best_parent(gid, candidates)
            parent = self.sets[parent_id]
            old = next((s for s in self.sets.values() if gid in s.get("tcgplayerGroupIds", [])
                        and s["source"] == SOURCE), None)
            minted = mint_reprint_set(self.groups[gid], parent, taken, old, self.held, self.reserved, self.eras)
            taken.add(minted["id"])
            self.reprint_of[minted["id"]] = (gid, parent_id, old["editions"] if old else None)
            self.sets[minted["id"]] = minted
            self.set_of_group[gid] = minted["id"]
            self.group_rules["reprint"] += 1
            self.mint_prints(gid, parent_id, minted["id"])
        for gid, candidates in found["children"].items():
            self.mint_prints(gid, self.best_parent(gid, candidates), self.set_of_group[gid])
        self._place_groups()
        return found["unmatched"]

    def _place_groups(self) -> None:
        """Put each group on the one set this run matched it to, and take it off every other set an earlier run gave it.
        A group this run cannot decide (see _undecided_group) stays where it is."""
        held = {gid for s in self.sets.values() for gid in s.get("tcgplayerGroupIds", [])}
        for s in self.sets.values():
            kept = [gid for gid in s.get("tcgplayerGroupIds", []) if self.undecided_group(gid)]
            s.pop("tcgplayerGroupIds", None)
            if kept:
                s["tcgplayerGroupIds"] = kept
        for gid, set_id in self.set_of_group.items():
            if not (self.undecided_group(gid) and gid in held):
                s = self.sets[set_id]
                s["tcgplayerGroupIds"] = sorted(set(s.get("tcgplayerGroupIds", [])) | {gid})

    def best_parent(self, gid: int, candidates: list[str]) -> str:
        """The candidate set that holds the most of the group's numbers; the first on a tie."""
        numbers = {p.number for p in self.products.get(gid, []) if p.is_single and p.number}
        return max(candidates, key=lambda c: sum(bool(self.catalog.find(c, n)) for n in numbers))

    def mint_prints(self, gid: int, parent_id: str, target_id: str) -> None:
        """Copy into the target set the parent prints the group's singles name. A single names a print by its number
        and rarity; when the parent has the number only at other rarities and just one card holds it, the print is
        minted at TCGplayer's rarity (an anniversary edition reprints a card in a new rarity). A rarity TCGplayer
        spells in a way we cannot read, or a number whose print here is still of unknown rarity, is left to the
        singles rules."""
        singles = sorted((p for p in self.products.get(gid, []) if p.is_single and p.number),
                         key=lambda p: p.product_id)
        for prod in singles:
            rarity = rarities.canonical(prod.rarity)
            parents = self.catalog.find(parent_id, prod.number)
            if rarity == rarities.UNKNOWN or not parents:
                continue
            exact = [(c, p) for c, p in parents if p["rarity"] == rarity]
            if exact:
                hit = self._pick(exact, prod)
            else:
                hit = parents[0] if len({c["id"] for c, _ in parents}) == 1 else None
            if hit is None:
                continue
            card, p = hit
            pid = ygjson.print_id(target_id, card["id"], p["number"], rarity)
            if any(q["id"] == pid or (q["set"] == target_id and q.get("number") == p["number"]
                                      and q["rarity"] == rarities.UNKNOWN) for q in card["prints"]):
                continue
            copy = {k: v for k, v in p.items()
                    if k in ("number", "region")} | {"id": pid, "set": target_id, "rarity": rarity}
            card["prints"].append(copy)
            self.catalog.add(card, copy)
            self.minted += 1

    # --- singles ----------------------------------------------------------------------------------------------

    def _pick(self, found: list[tuple[dict, dict]], prod: tcgcsv.Product) -> tuple[dict, dict] | None:
        """The one print among `found`, using the product's name to tell two cards apart; None when still two."""
        if len(found) == 1:
            return found[0]
        base = normalise(prod.base_name_and_tags()[0])
        named = [c for c in found if normalise(c[0]["name"]) == base]
        return named[0] if len(named) == 1 else None

    def _found(self, found: list[tuple[dict, dict]], prod: tcgcsv.Product, how: How) -> Hit | Ambiguous:
        hit = self._pick(found, prod)
        return Hit(*hit, how) if hit else Ambiguous(len(found))

    def _exact(self, set_id: str, prod: tcgcsv.Product, rarity: str) -> Hit | Ambiguous | None:
        """Rule 1 in `set_id`: the print of the single's number and rarity. None when there is none."""
        found = [(c, p) for c, p in self.catalog.find(set_id, prod.number) if p["rarity"] == rarity]
        return self._found(found, prod, How.EXACT) if found else None

    def _fallback(self, set_id: str, prod: tcgcsv.Product, rarity: str) -> Hit | Ambiguous | None:
        """Rules 2 and 3 in `set_id`: the print of the number still of unknown rarity, else the number's one print.
        None when no print has the number."""
        here = self.catalog.find(set_id, prod.number)
        if not here:
            return None
        if rarity != rarities.UNKNOWN:
            unknown = [(c, p) for c, p in here if p["rarity"] == rarities.UNKNOWN]
            if unknown:
                return self._found(unknown, prod, How.REKEY)
        return self._found(here, prod, How.NUMBER) if len(here) == 1 else Ambiguous(len(here))

    def _rekey(self, card: dict, p: dict, set_id: str, rarity: str) -> bool:
        new_id = ygjson.print_id(set_id, card["id"], p.get("number"), rarity)
        if any(q["id"] == new_id for q in card["prints"]):
            return False
        # YGOPRODeck's rarity string stays, so a run alone over this output still reads the rarity as TCGplayer's.
        p["id"], p["rarity"] = new_id, rarity
        self.rekeyed += 1
        return True

    def _review(self, prod: tcgcsv.Product, reason: str) -> None:
        self.unmatched.append({"productId": prod.product_id, "name": prod.name, "groupId": prod.group_id,
                               "number": prod.number, "rarity": prod.rarity, "reason": reason})

    def _conflict(self, prod: tcgcsv.Product, p: dict, held: list[int], reason: str) -> None:
        self.conflicts.append({"productId": prod.product_id, "name": prod.name, "groupId": prod.group_id,
                               "print": p["id"], "heldBy": held, "reason": reason})

    def _land(self, card: dict, p: dict, prod: tcgcsv.Product, match: str) -> bool:
        """Put the product on the print, or on the print's version when the product names one. False (and a review
        entry) when the print holds another card or rarity. A version print is created only after those checks, so a
        refused product leaves no empty print behind."""
        if unplaceable_tags(prod):
            self._review(prod, "its tags name two versions, and no print can hold both")
            return False
        mine = _identity(prod)
        target = self._admit(card, p, prod, mine)
        if target is None:
            return False
        if target is not p:  # the same card at another rarity: it is checked as its own print
            p, match = target, MINTED
            if self._admit(card, p, prod, mine) is None:
                return False
        self._hold(card, self._version_print(card, p, prod, mine[1]), prod, match)
        return True

    def _admit(self, card: dict, p: dict, prod: tcgcsv.Product, mine: tuple[str, str]) -> dict | None:
        """The print the product may land on: `p`, unless a product of another name or rarity holds it or one of its
        versions (a base print and its versions are one card at one rarity, so a stranger is refused whichever of them
        it hits). When the stranger is the same card at another rarity, as the product's name says, the answer is the
        print at the product's rarity, minted beside `p`. None, with a conflict entry, otherwise."""
        family = _family(card, p)
        # A product of a group whose products are missing stays as it was, unseen: the name and rarity its print
        # records stand for it, so a product of another name or rarity is refused as it was when both were in the input.
        unseen = sorted(i for q in family for i in _product_ids(q) if i != prod.product_id and i not in self.by_id
                        if (normalise(tcgcsv.base_name_and_tags(q["tcgplayer"]["name"])[0]), q["rarity"]) != mine)
        if unseen:
            self._conflict(prod, p, unseen, "the print holds a product of another name or rarity")
            return None
        held = sorted(i for q in family for i in _product_ids(q) if i != prod.product_id and i in self.by_id)
        stranger = next((theirs for theirs in (_identity(self.by_id[i]) for i in held) if theirs != mine), None)
        if stranger is None:
            return p
        sibling_id = ygjson.print_id(p["set"], card["id"], p.get("number"), mine[1])
        if stranger[0] == mine[0] and mine[1] != rarities.UNKNOWN and sibling_id != p["id"] and has_rarity_tag(prod):
            # The same card at another rarity under one number, as its name says: "Number 107 (PCR)" in RA04. A
            # rarity only the Rarity field states stays a conflict, because a mislabel would become a real print.
            sibling = {k: p[k] for k in ("number", "region", "set") if k in p}
            return self.catalog.attach(card, {"id": sibling_id, **sibling, "rarity": mine[1], "source": SOURCE})
        self._conflict(prod, p, held, "the print holds a product of another name or rarity")
        return None

    def _version_print(self, card: dict, p: dict, prod: tcgcsv.Product, rarity: str) -> dict:
        """The print's version the product names, created on first sight, else the print itself. A colour or an art is
        always a version; a treatment only when another product of the set has the number and rarity."""
        variant = variant_of(prod)
        if variant and not p.get("variant") and (_names_colour_or_art(prod)
                                                 or self._shares_number(prod, rarity, p["set"])):
            return self._variant_print(card, p, variant)
        return p

    def _hold(self, card: dict, p: dict, prod: tcgcsv.Product, match: str) -> None:
        """Record the product on the print, with how it matched, and the name it sells the card under."""
        ids = p.setdefault("identifiers", {}).setdefault("tcgplayerProductIds", [])
        if prod.product_id not in ids:
            ids.append(prod.product_id)
            ids.sort()
        if p.get("source") == SOURCE and not p.get("variant"):
            match = MINTED
        if match == "number+rarity" and p.get("rawRarity"):
            # The print's rarity is TCGplayer's: YGOPRODeck's own string mapped to unknown (see _rekey).
            match = "number+rarity-from-tcgplayer"
        kept = p.get("tcgplayer")
        if kept is None:
            p["tcgplayer"] = {"name": prod.name, "match": match}
        elif kept["match"] != MINTED:
            kept["match"] = match  # a minted print matches exactly on the next run, but keeps its label
        self.landed_in[p["set"]].add(prod.product_id)
        # A name TCGplayer sells the card under by number names it for a later product of this run, so a print minted
        # from it never waits for merge_aliases to write it and a later run to read it.
        self.sold_as[card["id"]].add(prod.base_name_and_tags()[0])
        self.catalog.add_alias(card, prod.base_name_and_tags()[0])
        self.stats[p["tcgplayer"]["match"]] += 1

    def _release(self, p: dict, prod: tcgcsv.Product) -> None:
        """Take the product off the print, which keeps the name of a product it still holds."""
        remaining = p["identifiers"]["tcgplayerProductIds"]
        remaining.remove(prod.product_id)
        if not remaining:
            del p["identifiers"], p["tcgplayer"]
        elif p["tcgplayer"]["name"] == prod.name and remaining[0] in self.by_id:
            p["tcgplayer"]["name"] = self.by_id[remaining[0]].name

    def drop_unknown_duplicates(self) -> int:
        """Drop each print still of unknown rarity that holds no product, when its card has a print of a known rarity
        at its set and number, and return how many went. YGOPRODeck lists such a row with a note for a rarity: "New"
        beside the Ultra, Starlight and Grand Master Rare of each new card of Magnificent Monsters, "Reprint" beside
        the Rare of WCPP-EN009. The note names the card, not another print of it, and one left in ships a printing
        nobody sells. A print whose set holds a group this run cannot decide stays: its products may yet re-key it."""
        undecided = {sid for sid, s in self.sets.items()
                     if any(self.undecided_group(gid) for gid in s.get("tcgplayerGroupIds", []))}
        dropped = 0
        for body in self.catalog.files.values():
            for card in body["cards"]:
                known = {(p["set"], p.get("number")) for p in card["prints"]
                         if p["set"] not in self.ocg_sets and p["rarity"] != rarities.UNKNOWN}
                gone = {p["id"] for p in card["prints"]
                        if p["set"] not in self.ocg_sets and p["rarity"] == rarities.UNKNOWN
                        and not _product_ids(p) and ygjson.has_english(p)
                        and p["set"] not in undecided and p.get("number") and (p["set"], p["number"]) in known}
                for pid in gone:
                    del self.catalog.by_id[pid]
                card["prints"] = [p for p in card["prints"] if p["id"] not in gone]
                dropped += len(gone)
        return dropped

    def settle_shared_editions(self) -> None:
        """Leave each print one product per edition, because a print has one price per edition. The product pricing the
        most editions goes first, then the oldest; a product refused here goes to review `conflicts`."""
        for p in self.catalog.by_id.values():
            self._settle_print(p)

    def _settle_print(self, p: dict) -> None:
        kept: list[int] = []
        priced: set[str] = set()
        ids = [i for i in _product_ids(p) if i in self.by_id]
        for product_id in sorted(ids, key=lambda i: (-len(self.subtypes.get(i, set())), i)):
            editions = self.subtypes.get(product_id, set())
            if not editions & priced:
                kept.append(product_id)
                priced |= editions
                continue
            prod = self.by_id[product_id]
            self._conflict(prod, p, list(kept), "the print holds a product priced in the same edition")
            self.stats[p["tcgplayer"]["match"]] -= 1
            self._release(p, prod)
            self.landed_in[p["set"]].discard(product_id)

    def _variant_print(self, card: dict, base: dict, variant: str) -> dict:
        """The base print's copy for this variant, created on first sight."""
        pid = ygjson.print_id(base["set"], card["id"], base.get("number"), base["rarity"], variant)
        before = len(card["prints"])
        copy = {k: base[k] for k in ("number", "region", "set", "rarity") if k in base}
        found = self.catalog.attach(card, {"id": pid, **copy, "variant": variant, "source": SOURCE})
        self.minted_variants += len(card["prints"]) - before
        return found

    def _group_set(self, prod: tcgcsv.Product) -> str:
        """The set of the product's group, minting one for a group that matched none. A rerun finds its earlier set
        by the group id, because a minted set is never a candidate for the name rules."""
        gid = prod.group_id
        if gid in self.set_of_group:
            return self.set_of_group[gid]
        group = self.groups[gid]
        old = next((s for s in self.sets.values() if gid in s.get("tcgplayerGroupIds", [])
                    and s["source"] == SOURCE), None)
        if old is None:
            released = (group.get("publishedOn") or "")[:10] or None
            release: dict = {"language": "en", "name": group["name"]}
            if released:
                release["releaseDate"] = released
            kind = set_type(group["name"])
            old = {"id": _ledger_id(group["name"], ygjson.slugify(group["name"]), set(self.sets), self.held,
                                    self.reserved),
                   "code": _code(group.get("abbreviation") or "") or (prod.number or "").split("-")[0],
                   "name": group["name"], "market": "tcg", "type": kind, "editions": self._group_editions(gid, kind),
                   "source": SOURCE, "tcgplayerGroupIds": [gid], "releases": [release]}
            era = era_of(released, self.eras)
            if era:
                old["era"] = era
            self.sets[old["id"]] = old
            self.group_rules[MINTED] += 1
        else:
            old.setdefault("market", "tcg")
        self.set_of_group[gid] = old["id"]
        return old["id"]

    def _shares_number(self, prod: tcgcsv.Product, rarity: str, set_id: str) -> bool:
        """Whether another plain product of `set_id`, the set the product is landing in, has its number and rarity,
        which makes it a treatment. A product counts for the set its group matched, and any product of its own group
        counts whatever that is. Another group with no set yet counts for none: nothing says where it lands."""
        return any(pid != prod.product_id and (gid == prod.group_id or self.set_of_group.get(gid) == set_id)
                   for pid, gid in self.number_rarity[(prod.number, rarity)])

    def _editions_unknown(self, gid: int) -> bool:
        """Whether the input leaves the editions of a group's products unknown: its products or its prices are
        missing."""
        return self.undecided_group(gid) or gid not in self.priced_groups

    def _priced_editions(self, gid: int) -> list[str]:
        """The editions TCGplayer prices a group's singles in, in order; none when it prices none."""
        singles = (p.product_id for p in self.products.get(gid, []) if p.is_single)
        return _edition_list(set().union(*(self.subtypes.get(i, set()) for i in singles)))

    def _group_editions(self, gid: int, kind: str) -> list[str]:
        """The editions TCGplayer prices a group's singles in. With no prices they are a guess: a promo is limited."""
        return self._priced_editions(gid) or (["limited"] if kind == "promo" else ["unlimited"])

    def _mint_print(self, prod: tcgcsv.Product) -> str | None:
        """Mint a print for a product whose number no print has. None on success, else why it was not minted."""
        rarity = rarities.canonical(prod.rarity)
        if rarity == rarities.UNKNOWN:
            return "no print has this number, and its rarity is unknown"
        if prod.number == "N/A":
            return "no print has this number, and TCGplayer's number is N/A"
        region = ygjson.region_of(prod.number)
        if region is not None and region not in ygjson.LANGUAGE_REGIONS["en"]:
            return f"no print has this number, and its region {region} is not English"
        if _NON_ENGLISH_EXCLUSIVE.search(prod.name):
            return "no print has this number, and TCGplayer lists it as a non-English exclusive"
        pinned = self.product_mapping.get(str(prod.product_id))
        if pinned is not None:
            card = self.catalog.cards.get(pinned["card"])
            if card is None:
                return f"the product mapping names card {pinned['card']}, which the data lacks"
        else:
            card = self.catalog.card_named(prod.base_name_and_tags()[0])
        if card is None:
            return "no print has this number, and its name is not one card"
        set_id = self._group_set(prod)
        fields = {"id": ygjson.print_id(set_id, card["id"], prod.number, rarity), "set": set_id, "number": prod.number,
                  "rarity": rarity, "source": SOURCE}
        if region:
            fields["region"] = region
        before = len(card["prints"])
        p = self.catalog.attach(card, fields)
        self.minted_prints += len(card["prints"]) - before
        return None if self._land(card, p, prod, MINTED) else "the minted print holds another product"

    def _apply(self, hit: Hit, set_id: str, prod: tcgcsv.Product, rarity: str, label: str | None) -> bool:
        card, p = hit.card, hit.print
        if hit.how is How.REKEY:
            if not self._rekey(card, p, set_id, rarity):
                self._review(prod, "re-keying the unknown-rarity print would duplicate an existing print")
                return False
            label = label or "number+rarity-from-tcgplayer"
        # The one print of the number has the product's rarity only because a product re-keyed it earlier in this run:
        # that is a number+rarity match, as on a rerun, where pass 1 finds it.
        same_rarity = rarity != rarities.UNKNOWN and p["rarity"] == rarity
        return self._land(card, p, prod,
                          label or ("number" if hit.how is How.NUMBER and not same_rarity else "number+rarity"))

    def _mint_sibling(self, set_id: str, prod: tcgcsv.Product, rarity: str) -> bool:
        """Mint a sibling print at `rarity` when `set_id` holds multiple prints of one card at `prod.number`, none at
        `rarity`, and a parenthetical tag in the product's name explicitly canonicalizes to `rarity` (e.g.
        `(Secret Pharaoh's Rare)` or `(Starlight Rare)`). Requiring `rarities.canonical(tag) == rarity` rejects
        TCGplayer rarity-field typos such as a `(Starlight Rare)` product filed under `Starfoil Rare`."""
        if rarity == rarities.UNKNOWN:
            return False
        base, tags = prod.base_name_and_tags()
        if not any(rarities.canonical(tag) == rarity for tag in tags):
            return False
        here = self.catalog.find(set_id, prod.number)
        if not here:
            return False
        cards_here = {c["id"]: c for c, _ in here}
        if len(cards_here) != 1:
            return False
        card = next(iter(cards_here.values()))
        norm_base = normalise(base)
        known_names = {normalise(card["name"]), *(normalise(a) for a in card.get("aliases", ())),
                       *(normalise(a) for a in self.sold_as.get(card["id"], ()))}
        if norm_base not in known_names:
            return False
        sample = here[0][1]
        sibling_id = ygjson.print_id(set_id, card["id"], sample.get("number"), rarity)
        sibling = {k: sample[k] for k in ("number", "region", "set") if k in sample}
        before = len(card["prints"])
        p = self.catalog.attach(card, {"id": sibling_id, **sibling, "rarity": rarity, "source": SOURCE})
        self.minted_prints += len(card["prints"]) - before
        self._land(card, p, prod, MINTED)
        return True

    def match_singles(self) -> None:
        singles = sorted((p for ps in self.products.values() for p in ps if p.is_single), key=lambda p: p.product_id)
        pending: list[tcgcsv.Product] = []
        for prod in singles:
            set_id = self.set_of_group.get(prod.group_id)
            rarity = rarities.canonical(prod.rarity)
            if not prod.number:
                self._review(prod, "TCGplayer gives it no card number")
                continue
            res = self._exact(set_id, prod, rarity) if set_id and rarity != rarities.UNKNOWN else None
            if res is None or not set_id:
                pending.append(prod)
            elif isinstance(res, Ambiguous):
                self._review(prod, f"ambiguous: {res.count} prints of {prod.number} at {rarity}")
            else:
                self._apply(res, set_id, prod, rarity, "number+rarity")
        pending3: list[tcgcsv.Product] = []
        for prod in pending:
            set_id = self.set_of_group.get(prod.group_id)
            rarity = rarities.canonical(prod.rarity)
            res = self._fallback(set_id, prod, rarity) if set_id else None
            if res is None or not set_id:
                pending3.append(prod)
            elif isinstance(res, Ambiguous):
                if not self._mint_sibling(set_id, prod, rarity):
                    self._review(prod, f"ambiguous: {res.count} prints of {prod.number} in the set, none at {rarity}")
            else:
                self._apply(res, set_id, prod, rarity, None)
        for prod in pending3:
            self._other_set(prod)

    def _other_set(self, prod: tcgcsv.Product) -> None:
        own = self.set_of_group.get(prod.group_id)
        others = sorted(self.catalog.by_number.get(prod.number or "", set()) - {own})
        # A reprint set holds copies of its parent's prints, so it does not make the number ambiguous.
        others = [s for s in others if self.sets[s]["source"] != SOURCE] or others
        if not others:
            reason = self._mint_print(prod)
            if reason:
                self._review(prod, reason)
            return
        if len(others) > 1:
            self._review(prod, f"the number is in {len(others)} other sets: {', '.join(others[:5])}")
            return
        target, rarity = others[0], rarities.canonical(prod.rarity)
        res = (self._exact(target, prod, rarity) if rarity != rarities.UNKNOWN else None) \
            or self._fallback(target, prod, rarity)
        if not isinstance(res, Hit):
            self._review(prod, f"ambiguous in {target}" if res else f"no print of {target} has this number")
            return
        if self._apply(res, target, prod, rarity, "number-other-set"):
            self.aliases[prod.group_id][target] += 1

    # --- editions ---------------------------------------------------------------------------------------------

    def merge_aliases(self) -> int:
        """Add to each card the names TCGplayer sells it under. A name another card has is left out, or a listing for
        that card could price this one. Returns how many cards have aliases."""
        with_aliases = 0
        for body in self.catalog.files.values():
            for card in body["cards"]:
                own = normalise(card["name"])
                aliases = [*card.get("aliases", []), *sorted(self.sold_as.get(card["id"], ()))]
                # A name another card has, or a bare passcode, could price the wrong card.
                kept = sorted({a for a in aliases if normalise(a) != own and normalise(a) not in self.catalog.by_name
                               and not a.isdigit()})
                card.pop("aliases", None)
                if kept:
                    card["aliases"] = kept
                    with_aliases += 1
        return with_aliases

    def merge_editions(self) -> int:
        """Settle every set's editions, then its prints'. Nothing else writes a print's editions, so this is the one
        owner. A set's editions are the ones a source stated (import_ygojson, else import_yugipedia; none when neither
        did) united with the subtypes priced on the products that landed in it, and with the editions of its prints
        kept as they were (below). A set left with none takes the guess of import_ygoprodeck.set_editions, so a guess
        never stands beside an edition a source or a price states. A set decision (mappings/set_overrides.json) gives
        the set its editions outright, and no print of it keeps an edition the decision leaves out. A reprint set's
        editions are the ones its own group's singles are priced in, else its parent's once merged: never its own
        earlier editions, so a run alone gives what the pipeline gives, and never another group's product that landed
        in it by number-other-set, whose print says its own editions instead.

        A print has its own editions when its products are priced in other editions than its set, and none when they
        are not. A print with no product priced in an edition has its set's, or the ones it has a scan in when it holds
        a product TCGplayer prices in nothing (see _productless_editions). A print holding a product, or a reprint set
        of a group, whose products or prices are missing from the input keeps the editions it had (import_ygoprodeck
        spells a print's out), and a print's editions equal to its set's are left off it. Returns the number of sets
        whose editions changed."""
        by_set: dict[str, list[dict]] = collections.defaultdict(list)
        for body in self.catalog.files.values():
            for card in body["cards"]:
                for p in card["prints"]:
                    if p["set"] not in self.ocg_sets:
                        by_set[p["set"]].append(p)
        changed = 0
        for set_id, s in sorted(self.sets.items()):
            if ygjson.is_ocg_set(s) or ("parent" in s and s["source"] == SOURCE):
                continue  # an OCG set, or a reprint set set below / left as it was while its group is undecided
            seen = set().union(*(self.subtypes.get(i, set()) for i in self.landed_in.get(set_id, ())))
            merged = (self.set_overrides.get(set_id)
                      or _edition_list(set(s["editions"]) | seen | self._kept_editions(by_set.get(set_id, [])))
                      or set_editions(s["name"]))
            if merged != s["editions"]:
                s["editions"] = merged
                changed += 1
        for set_id, (gid, parent_id, before) in sorted(self.reprint_of.items()):
            if set_id in self.set_overrides:
                self.sets[set_id]["editions"] = list(self.set_overrides[set_id])
            elif self._editions_unknown(gid) and before is not None:
                self.sets[set_id]["editions"] = before
                continue
            else:
                self.sets[set_id]["editions"] = self._priced_editions(gid) or list(self.sets[parent_id]["editions"])
            changed += self.sets[set_id]["editions"] != before
        for p in (p for prints in by_set.values() for p in prints):
            if not _product_ids(p) or self._print_editions_unknown(p):
                continue  # no product (below), or its products' prices are not all in the input: it stays
            own = self._priced(p)
            if not own:
                continue  # its products are priced in no edition: like a print with no product (below)
            if own != set(self.sets[p["set"]]["editions"]):
                p["editions"] = _edition_list(own)
            else:
                p.pop("editions", None)  # an earlier run's editions, which no product backs any more
        for set_id, prints in sorted(by_set.items()):
            self._productless_editions(self.sets[set_id]["editions"], prints)
            allowed = self.set_overrides.get(set_id)
            for p in prints:
                if "editions" in p and allowed is not None:
                    p["editions"] = [e for e in p["editions"] if e in allowed]
                if "editions" in p and p["editions"] in ([], self.sets[set_id]["editions"]):
                    del p["editions"]
        return changed

    def _priced(self, p: dict) -> set[str]:
        """The editions the print's products are priced in, less any its set's decision leaves out."""
        own = set().union(*(self.subtypes.get(i, set()) for i in _product_ids(p)))
        allowed = self.set_overrides.get(p["set"])
        return own if allowed is None else own & set(allowed)

    def _kept_editions(self, prints: list[dict]) -> set[str]:
        """The editions of a set's prints that keep what they had while their products or prices are missing: a print
        holding such a product, and while one is, the set's prints with no priced product (see _productless_editions).
        """
        unknown = [self._print_editions_unknown(p) for p in prints]
        return set().union(*(p.get("editions", []) for p, u in zip(prints, unknown, strict=True)
                             if u or (any(unknown) and not self._priced(p))))

    def unpriced_editions(self) -> list[dict]:
        """For review: each edition of a set that no product landing in it is priced in, while some product is priced
        and every one is decided. A set decision settles its set, so it has none."""
        out = []
        for set_id, s in sorted(self.sets.items()):
            if ygjson.is_ocg_set(s):
                continue
            product_ids = self.landed_in.get(set_id, set())
            seen = set().union(*(self.subtypes.get(i, set()) for i in product_ids))
            if not seen or set_id in self.set_overrides or any(
                    self._editions_unknown(self.by_id[i].group_id) for i in product_ids if i in self.by_id):
                continue
            out += [{"set": set_id, "edition": e, "pricedIn": _edition_list(seen)}
                    for e in s["editions"] if e not in seen]
        return out

    def record_edition_products(self) -> None:
        """Name, on a print holding several products, the product that prices each of its editions
        (`tcgplayer.editionProducts`), so a price joins a printing without guessing. settle_shared_editions left one
        product per edition. A print with one product needs no such map: that product prices all its editions. A print
        whose products or prices are missing from the input keeps what it had of the map for the products it holds."""
        for p in self.catalog.by_id.values():
            if "tcgplayer" not in p:
                continue
            p["tcgplayer"].pop("editionProducts", None)
            ids = _product_ids(p)
            if len(ids) < 2:
                continue
            editions = p.get("editions", self.sets[p["set"]]["editions"])
            if self._print_editions_unknown(p):
                earlier = self.earlier_edition_products.get(p["id"], {})
                priced = {e: i for e, i in earlier.items() if i in ids and e in editions}
            else:
                priced = {e: i for i in ids for e in self.subtypes.get(i, set()) if e in editions}
            if priced:
                p["tcgplayer"]["editionProducts"] = {e: priced[e] for e in EDITION_ORDER if e in priced}

    def _print_editions_unknown(self, p: dict) -> bool:
        """Whether the input lacks the products or prices of a product the print holds."""
        return any(self._editions_unknown(self.by_id[i].group_id) if i in self.by_id else self.undecided(i)
                   for i in _product_ids(p))

    def _productless_editions(self, set_editions: list[str], prints: list[dict]) -> None:
        """Give the prints of one set that hold no product priced in an edition (none at all, or ones with no price)
        their editions. A print holding a product that TCGplayer prices in nothing has the editions of the set it has
        a scan in (YGOJSON's card images, by edition): The Sacred Cards' Graceful Dice has an Unlimited scan only. A
        print with no product is not judged by its scans, because a scan nobody uploaded proves nothing (most European
        prints of the early sets have a 1st Edition scan alone). Otherwise such a print has its set's editions, except
        in a set that mixes Limited with other editions, where Limited is usually a few special prints (the God cards
        of Yugi's Legendary Decks) or every print (a Duel Terminal set): there it has the editions most of the set's
        priced prints have, unless that is a tie. While a product of the set is undecided, they keep the editions they
        had."""
        if any(self._print_editions_unknown(p) for p in prints):
            return
        priced = [p for p in prints if self._priced(p)]
        common = None
        if "limited" in set_editions and len(set_editions) > 1:
            counts = collections.Counter(tuple(p.get("editions", set_editions)) for p in priced).most_common(2)
            if counts and (len(counts) == 1 or counts[0][1] > counts[1][1]):
                common = list(counts[0][0])
        for p in prints:
            if self._priced(p) or not ygjson.has_english(p):  # editions of English printings only
                continue
            scanned = [e for e in set_editions if e in p.get("scans", {})] if _product_ids(p) else []
            editions = scanned or common or set_editions
            if editions != set_editions:
                p["editions"] = editions
            else:
                p.pop("editions", None)


def run(groups, products, prices, sets, files, mapping, eras=None, held: Mapping[str, str] = {},
        reserved: Container[str] = frozenset(), product_mapping: Mapping[str, dict] = {},
        set_overrides: Mapping[str, dict] = {}) -> dict:
    """Everything the tool does, on in-memory data: {"sets", "files", "review", "stats"}. ``held`` and ``reserved`` are
    the set ledger's {name: slug} and slugs, for the sets this tool mints. ``set_overrides`` are the set decisions of
    mappings/set_overrides.json ({set id: {"editions": [...], "why": ...}})."""
    _start_aliases(files)
    _remove_minted(files, _undecided(products, _complete(groups, products, sets, mapping)))
    imp = Importer(sets, files, groups, products, prices, mapping, eras, held, reserved, product_mapping,
                   set_overrides)
    unmatched_groups = imp.match_groups()
    imp.match_singles()
    imp.settle_shared_editions()
    _drop_empty_minted_prints(imp.catalog.files)
    unknown_dropped = imp.drop_unknown_duplicates()
    editions_changed = imp.merge_editions()
    imp.record_edition_products()
    cards_with_aliases = imp.merge_aliases()
    imp.catalog.sort_prints()
    group_review = []
    for g in unmatched_groups:
        code = _code(g["abbreviation"] or "")
        group_review.append({"groupId": g["groupId"], "name": g["name"], "abbreviation": g["abbreviation"],
                             "candidates": sorted(s["id"] for s in imp.sets.values()
                                                  if not ygjson.is_ocg_set(s) and code and s["code"].upper() == code)})
    aliases = [{"groupId": gid, "name": imp.groups[gid]["name"], "setsHit": dict(sorted(hits.items()))}
               for gid, hits in sorted(imp.aliases.items())]
    review = {"groups": group_review, "unmatched": sorted(imp.unmatched, key=lambda r: r["productId"]),
              "groupAliases": aliases, "conflicts": sorted(imp.conflicts, key=lambda r: r["productId"]),
              "unpricedEditions": imp.unpriced_editions()}
    stats = {"matches": dict(sorted(imp.stats.items())), "groupRules": dict(imp.group_rules),
             "groupsUnmatched": len(unmatched_groups), "setsEditionsChanged": editions_changed,
             "rekeyed": imp.rekeyed, "unknownDropped": unknown_dropped, "minted": imp.minted,
             "mintedPrints": imp.minted_prints, "mintedVariants": imp.minted_variants,
             "cardsWithAliases": cards_with_aliases,
             **{k: len(v) for k, v in review.items()}}
    kept_sets = _drop_empty_minted_sets(_drop_reprint_sets_without_a_group(list(imp.sets.values()), imp.catalog.files),
                                        imp.catalog.files)
    return {"sets": sorted(kept_sets, key=lambda s: s["id"]), "files": imp.catalog.files, "review": review,
            "stats": stats}


def load_mapping(path: Path = MAPPING) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def check_input(groups: list[dict], products: dict[int, list[tcgcsv.Product]]) -> None:
    """Refuse a listing with no groups, or whose groups hold no products: that is TCGCSV failing, and writing it would
    take every product off the data."""
    if not groups:
        raise SystemExit("TCGCSV lists no groups: nothing written")
    if not any(products.values()):
        raise SystemExit(f"TCGCSV lists {len(groups)} groups but no products in any of them: nothing written")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--refresh", action="store_true", help="download TCGCSV again (about 1,300 requests)")
    refresh = parser.parse_args().refresh
    with fetch.cache_dir(CACHE, refresh) as cache:  # a refresh replaces the cache only once every file has come
        groups = tcgcsv.groups(cache)
        products = {g["groupId"]: tcgcsv.products(g["groupId"], cache) for g in groups}
        check_input(groups, products)
        prices = {g["groupId"]: tcgcsv.prices(g["groupId"], cache) for g in groups}
    ledger = ids.load_ledger()
    out = run(groups, products, prices, ygjson.load_sets(), ygjson.load_cards(), load_mapping(), ygjson.load_eras(),
              ids.held_names(ledger, "sets"), ids.reserved(ledger, "sets"), load_mapping(PRODUCT_MAPPING),
              decisions.load_set_overrides())
    set_editions = {s["id"]: s.get("editions", []) for s in out["sets"]}
    overridden, stale = decisions.apply_print_overrides(out["files"], set_editions, decisions.load_print_overrides())
    ygjson.save_json(ygjson.SETS, out["sets"])
    for bucket, body in out["files"].items():
        ygjson.save_json(ygjson.CARDS / f"{bucket}.json", body)
    decisions.save_review(REVIEW, out["review"])
    sources.record("tcgcsv", sources.tcgcsv(groups))
    s = out["stats"]
    print(f"{len(groups)} groups: " + ", ".join(f"{n} by {rule}" for rule, n in s["groupRules"].items())
          + f", {s['groupsUnmatched']} unmatched")
    singles = sum(1 for ps in products.values() for p in ps if p.is_single)
    print(f"{singles} singles: " + ", ".join(f"{n} {kind}" for kind, n in s["matches"].items()))
    print(f"{s['rekeyed']} prints re-keyed to TCGplayer's rarity, {s['unknownDropped']} of unknown rarity dropped "
          f"beside one of known rarity, {s['setsEditionsChanged']} sets' editions changed, "
          f"{s['minted']} reprint prints, {s['mintedPrints']} prints and {s['mintedVariants']} variants minted, "
          f"{s['cardsWithAliases']} cards with aliases")
    print(f"print overrides: {overridden} prints changed" + (f", {len(stale)} name no print: {', '.join(stale)}"
                                                             if stale else ""))
    print(f"review: {s['groups']} groups, {s['unmatched']} unmatched singles, {s['groupAliases']} aliased groups, "
          f"{s['conflicts']} conflicts, {s['unpricedEditions']} set editions no product is priced in")


if __name__ == "__main__":
    main()
