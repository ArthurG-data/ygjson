"""Write data/sealed/<set id>.json and review/sealed.json from TCGplayer's sealed Yu-Gi-Oh! products.

    uv run python tools/import_sealed.py

A sealed product is a TCGCSV category 2 product with neither a card number nor a rarity, in a group that
import_tcgcsv matched to a set (sets.json lists the group in tcgplayerGroupIds). A product in any other group goes
to review `noSet`. Its category comes from its name (ordered rules, first match wins, see CATEGORY_RULES); an
`accessory` (a binder, a card box for a field center) is skipped, so it is in no file and no review list. The id is
the slug of the product name without its edition tag ([1st Edition], [Unlimited], - 1st Edition), so the 1st
Edition and Unlimited products of one box share a slug: the first edition keeps it and the rest get -2, -3. A product
the sealed ledger (ids/sealed.json) already holds keeps its slug, and no other product takes a slug the ledger holds.

Contents are written only where a rule states them:
- booster_box: 24 (or the product/series pack count, e.g. Star Pack 50, Battle Pack/Hidden Arsenal 1-7/Millennium Pack
  36, Duelist Pack GX/Kaiba 30, Duelist Pack 5D's/Yugi/Battle City/Rivals/Dimensional 36, Gold Series 3 5) of the
  group's one booster pack with the same edition tag (complete); a mini box or tuck box lists the pack without a count
  (partial);
- case: 12 of the group's one booster box with the same tag (complete);
- display: the group's one booster pack, structure deck or starter deck with the same tag, without a count (partial);
- booster_pack: a `pool` of its set, with the edition from its tag (partial);
- structure_deck, starter_deck, deck, tin, mega_tin, special_edition: the prints of its set, without counts
  (partial), when the set is a kind of set that holds just that product's cards; for a `special_edition` inside a
  `booster` set, the set's booster pack without a count (partial); else unknown;
- anything else: unknown.
"""
from __future__ import annotations

import collections
import re
from collections.abc import Container, Mapping

import decisions
import ids
import tcgcsv
import ygjson

CACHE = ygjson.ROOT / ".cache" / "tcgcsv"
REVIEW = ygjson.ROOT / "review" / "sealed.json"

# (category, regex on the lower-cased name). First match wins, so containers come before what they contain, and
# accessories come first so "Deck Box" is not a deck. Words are anchored where a substring misleads: "tin" is in
# "Haunting", "ots" in "lots", "case" in "briefcase".
CATEGORY_RULES: tuple[tuple[str, str], ...] = (
    ("accessory",
     r"\bsleeves?\b|playmat|\bbinder\b|deck box|card case|field center|token$|\bdice\b|\bcoins?\b|\bcounters?\b"),
    ("case", r"\bcase\b"),
    ("display", r"display|\[set of"),
    ("booster_box", r"booster box|mini booster box|tuck box"),
    ("booster_pack", r"booster pack|sleeved booster|blister"),
    ("structure_deck", r"structure deck"),
    ("starter_deck", r"starter deck|starter"),
    ("deck", r"deck"),
    ("mega_tin", r"mega.?tin"),
    ("tin", r"\btins?\b"),
    ("special_edition",
     r"special edition|deluxe edition|advanced? edition|secret edition|gold edition|super edition|\bse\b"),
    ("collectors_set", r"collector|collection|legendary|box set|mega pack|set$"),
    ("promo_pack", r"promo|participation|tournament pack|\bots\b"),
    ("bundle", r"bundle|value box|advent|\bkit\b"),
    ("collectors_set", r"briefcase|\bbox\b"),
    ("booster_pack", r"\bpack\b"),
)
_RULES = tuple((category, re.compile(rx)) for category, rx in CATEGORY_RULES)

# Which kinds of set a deck, tin or special edition may list the prints of.
CONTENT_SETS = {
    "structure_deck": {"structure_deck", "starter_deck", "speed_duel", "box_set"},
    "starter_deck": {"structure_deck", "starter_deck", "speed_duel", "box_set"},
    "deck": {"structure_deck", "starter_deck", "speed_duel", "box_set"},
    "tin": {"tin", "box_set", "promo"},
    "mega_tin": {"tin", "box_set", "promo"},
    "special_edition": {"special_edition", "box_set"},
}
BOX_PACKS = 24  # a booster box holds this many packs unless its name or series says otherwise
CASE_BOXES = 12
_SERIES_BOX_PACKS: tuple[tuple[re.Pattern[str], int], ...] = (
    (re.compile(r"^star pack\b", re.IGNORECASE), 50),
    (re.compile(r"^battle pack\b", re.IGNORECASE), 36),
    (re.compile(r"^hidden arsenal(?!.*chapter)\b", re.IGNORECASE), 36),
    (re.compile(r"^millennium pack\b", re.IGNORECASE), 36),
    (re.compile(r"^duelist pack:?\s*(?:aster phoenix|chazz princeton|jaden yuki|jesse anderson|kaiba|zane truesdale)\b",
                re.IGNORECASE), 30),
    (re.compile(r"^duelist pack:?\s*(?:battle city|crow|dimensional guardians|rivals of the pharaoh|yugi|yusei)\b",
                re.IGNORECASE), 36),
    (re.compile(r"^gold series 3\b", re.IGNORECASE), 5),
)
_EDITION_BRACKET = re.compile(r"\s*\[[^\]]*(?:1st|unlimited|limited edition)[^\]]*\]", re.IGNORECASE)
_EDITION_DASH = re.compile(r"\s+-\s+(?:1st|unlimited) edition\s*$", re.IGNORECASE)
_PACK_COUNT = re.compile(r"\((\d+) (?:count|packs?)\)", re.IGNORECASE)
_EDITION_RANK = {"first": 0, None: 1, "unlimited": 2, "limited": 3}


def category(name: str) -> str:
    lower = name.lower()
    return next((c for c, rx in _RULES if rx.search(lower)), "other")


def edition_tag(name: str) -> str | None:
    """The edition a product name states: first, unlimited or limited, else None."""
    lower = name.lower()
    if "1st edition" in lower:
        return "first"
    if "unlimited" in lower:
        return "unlimited"
    if "limited edition" in lower:
        return "limited"
    return None


def strip_edition(name: str) -> str:
    return _EDITION_DASH.sub("", _EDITION_BRACKET.sub("", name)).strip()


def box_packs(name: str) -> int:
    m = _PACK_COUNT.search(name)
    if m:
        return int(m.group(1))
    for rx, count in _SERIES_BOX_PACKS:
        if rx.search(name):
            return count
    return BOX_PACKS


def _is_mini(name: str) -> bool:
    return bool(re.search(r"\bmini\b|tuck box", name.lower()))


def assign_ids(records: list[dict], held: Mapping[int, str] = {}, reserved: Container[str] = frozenset()) -> None:
    """Give each record its slug id. A record whose TCGplayer product id is in ``held`` (the sealed ledger's
    {product id: slug}) keeps that slug, so a renamed product keeps its id. For the rest, names that slug alike (once
    the edition tag is gone) are ordered 1st Edition, untagged, Unlimited, Limited, then by product id; the first
    takes the slug and the rest get -2, -3, never a held or ``reserved`` slug."""
    by_slug: dict[str, list[dict]] = collections.defaultdict(list)
    taken: set[str] = set(held.values())
    for r in records:
        if r["productId"] in held:
            r["id"] = held[r["productId"]]
        else:
            by_slug[ygjson.slugify(strip_edition(r["name"]))].append(r)
    for slug, group in sorted(by_slug.items()):
        group.sort(key=lambda r: (_EDITION_RANK[r["tag"]], r["productId"]))
        n = 0
        for r in group:
            n += 1
            cand = slug if n == 1 else f"{slug}-{n}"
            while cand in taken or cand in reserved:
                n += 1
                cand = f"{slug}-{n}"
            taken.add(cand)
            r["id"] = cand


class Context:
    """What the content rules look at: the records by group, the sets, and each set's prints."""

    def __init__(self, records: list[dict], sets: list[dict], files: dict[str, dict]):
        self.by_group: dict[int, list[dict]] = collections.defaultdict(list)
        self.by_set: dict[str, list[dict]] = collections.defaultdict(list)
        for r in records:
            self.by_group[r["groupId"]].append(r)
            self.by_set[r["set"]].append(r)
        self.sets = {s["id"]: s for s in sets}
        self.prints: dict[str, list[str]] = collections.defaultdict(list)
        for body in files.values():
            for card in body["cards"]:
                for p in card["prints"]:
                    # A deck holds the plain card, not its stamp or misprint; and TCGplayer's products are English,
                    # so none holds a print with no English printing.
                    if ygjson.is_treatment(p) or not ygjson.has_english(p):
                        continue
                    self.prints[p["set"]].append(p["id"])
        for print_ids in self.prints.values():
            print_ids.sort()

    def one(self, rec: dict, wanted: tuple[str, ...]) -> dict | None:
        """The one record of the group, in the first of the wanted categories that has any, with rec's edition tag."""
        for cat in wanted:
            found = [r for r in self.by_group[rec["groupId"]] if r["category"] == cat and r["tag"] == rec["tag"]
                     and r is not rec and not _is_mini(r["name"])]
            if found:
                return found[0] if len(found) == 1 else None
        return None


def rule_contents(rec: dict, ctx: Context) -> tuple[dict, str]:
    """(contents, status) from the product's category and its neighbours in the group."""
    cat = rec["category"]
    if cat == "booster_box":
        pack = ctx.one(rec, ("booster_pack",))
        if pack is None:
            return {}, "unknown"
        if _is_mini(rec["name"]):
            return {"sealed": [{"product": pack["id"]}]}, "partial"
        return {"sealed": [{"product": pack["id"], "count": box_packs(rec["name"])}]}, "complete"
    if cat == "case":
        box = ctx.one(rec, ("booster_box",))
        return ({"sealed": [{"product": box["id"], "count": CASE_BOXES}]}, "complete") if box else ({}, "unknown")
    if cat == "display":
        unit = ctx.one(rec, ("booster_pack", "structure_deck", "starter_deck"))
        return ({"sealed": [{"product": unit["id"]}]}, "partial") if unit else ({}, "unknown")
    if cat == "booster_pack":
        pool = {"set": rec["set"]}
        if rec["tag"]:
            pool["editions"] = [rec["tag"]]
        return {"pool": [pool]}, "partial"
    if cat == "special_edition" and ctx.sets[rec["set"]]["type"] == "booster":
        packs = [r for r in ctx.by_set[rec["set"]] if r["category"] == "booster_pack" and r is not rec]
        same = [r for r in packs if r["tag"] == rec["tag"]] or packs
        if len(same) == 1:
            return {"sealed": [{"product": same[0]["id"]}]}, "partial"
    if cat in CONTENT_SETS and ctx.sets[rec["set"]]["type"] in CONTENT_SETS[cat] and ctx.prints.get(rec["set"]):
        return {"cards": [{"print": p} for p in ctx.prints[rec["set"]]]}, "partial"
    return {}, "unknown"


def build(groups: list[dict], products: dict[int, list[tcgcsv.Product]], sets: list[dict], files: dict[str, dict],
          held: Mapping[int, str] = {}, reserved: Container[str] = frozenset()) -> dict:
    """{"files": {set id: file body}, "review": {...}, "stats": {...}} from in-memory data. ``held`` and ``reserved``
    come from the sealed ledger (see assign_ids)."""
    set_of_group = {gid: s["id"] for s in sets for gid in s.get("tcgplayerGroupIds", [])}
    group_names = {g["groupId"]: g["name"] for g in groups}
    records, no_set, accessories = [], [], 0
    for gid in sorted(products):
        for prod in sorted(products[gid], key=lambda p: p.product_id):
            if prod.is_single:
                continue
            cat = category(prod.name)
            if cat == "accessory":
                accessories += 1
            elif gid not in set_of_group:
                no_set.append({"productId": prod.product_id, "name": prod.name, "groupId": gid,
                               "group": group_names.get(gid, "")})
            else:
                records.append({"productId": prod.product_id, "groupId": gid, "set": set_of_group[gid], "category": cat,
                                "name": prod.name, "tag": edition_tag(prod.name), "url": prod.url,
                                "releasedOn": prod.released_on})
    assign_ids(records, held, reserved)
    ctx = Context(records, sets, files)
    for r in records:
        r["contents"], r["status"] = rule_contents(r, ctx)
    bodies: dict[str, list[dict]] = collections.defaultdict(list)
    for r in records:
        bodies[r["set"]].append(product_body(r))
    out = {sid: {"products": sorted(ps, key=lambda p: p["id"])} for sid, ps in sorted(bodies.items())}
    review = {"noSet": no_set,
              "other": [{"productId": r["productId"], "name": r["name"], "set": r["set"]} for r in records
                        if r["category"] == "other"]}
    stats = {"products": len(records), "accessories": accessories, "noSet": len(no_set),
             "categories": dict(sorted(collections.Counter(r["category"] for r in records).items())),
             "status": dict(sorted(collections.Counter(r["status"] for r in records).items()))}
    return {"files": out, "review": review, "stats": stats}


def product_body(r: dict) -> dict:
    identifiers: dict = {"tcgplayerProductIds": [r["productId"]]}
    sources = [r["url"] or f"https://www.tcgplayer.com/product/{r['productId']}"]
    body = {"id": r["id"], "set": r["set"], "category": r["category"], "name": ygjson.clean_name(r["name"]),
            "identifiers": identifiers,
            "contentsStatus": r["status"], "contents": r["contents"], "sources": sources}
    if r["releasedOn"]:
        body["releaseDate"] = r["releasedOn"]
    return body


def main() -> None:
    groups = tcgcsv.groups(CACHE)
    products = {g["groupId"]: tcgcsv.products(g["groupId"], CACHE) for g in groups}
    ledger = ids.load_ledger()
    held: dict[int, str] = {}
    for slug, entry in sorted(ledger["sealed"].items()):
        held.setdefault(entry["tcgplayerProductId"], slug)
    out = build(groups, products, ygjson.load_sets(), ygjson.load_cards(), held, ids.reserved(ledger, "sealed"))
    ygjson.SEALED.mkdir(parents=True, exist_ok=True)
    for stale in ygjson.SEALED.glob("*.json"):
        stale.unlink()
    for set_id, body in out["files"].items():
        ygjson.save_json(ygjson.SEALED / f"{set_id}.json", body)
    decisions.save_review(REVIEW, out["review"])
    s = out["stats"]
    print(f"{s['products']} sealed products in {len(out['files'])} sets; {s['accessories']} accessories skipped, "
          f"{s['noSet']} in groups with no set")
    print("categories: " + ", ".join(f"{n} {c}" for c, n in s["categories"].items()))
    print("contents: " + ", ".join(f"{n} {c}" for c, n in s["status"].items()))
    print(f"review: {len(out['review']['other'])} other")


if __name__ == "__main__":
    main()
