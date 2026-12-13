"""Attach Cardmarket product and metacard IDs from Cardmarket's public Yu-Gi-Oh! (`idGame=3`) S3 catalogs.

    uv run python tools/import_cardmarket.py [--offline] [--refresh]

Reads `.cache/cardmarket/products_singles_3.json` and `products_nonsingles_3.json` (downloading when absent unless
`--offline` / `YGJSON_OFFLINE` is set) and updates:
  - `data/cards/*.json`   `card.identifiers.cardmarketMetacardId` (1:1 unique metacard -> card) and
                          `print.identifiers.cardmarketProductId` (1:1 unique `(expansion, card)` -> print)
  - `data/sealed/*.json`  `product.identifiers.cardmarketProductId` (1:1 unique nonsingle -> sealed product)
  - `review/cardmarket.json`  unmatched expansions, metacard collisions, and multi-print collision counts
  - `sources.json`        `cardmarket` snapshot (`createdAt`, `singles`, `nonsingles`)

Curated expansion overrides live in `mappings/cardmarket_expansions.json` (`{"expansions": {"<id>": {"set": "<id>"|null,
"why": "..."}}}`). Zero guesses: multi-rarity/multi-print collisions inside a set are routed to review rather than
assigned arbitrarily.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
from collections.abc import Mapping
from pathlib import Path

import cardmarket
import decisions
import fetch
import sources
import ygjson

MAPPINGS = ygjson.ROOT / "mappings" / "cardmarket_expansions.json"
REVIEW = ygjson.ROOT / "review" / "cardmarket.json"

_SKILL_TAG_RE = re.compile(r"\(Skills?\)\s*$", re.IGNORECASE)
_STRIP_CARD_TAG_RE = re.compile(r"\s*\((?:Skills?|OCG(?:\s+Token)?)\)\s*$", re.IGNORECASE)

# Legacy European split-code expansions on Cardmarket that must never collide with the main TCG English set.
_LEGACY_CODE_RE = re.compile(
    r"\((?:LDB|LDD|PMT|MRL|SRL|SDM|MDM|SDH|MRD|MRF|PSV|PSF|SDF|LON|LOF|LOI|LDI|LDC|"
    r"LOD|PGD|MFC|DCR|IOC|AST|SDK|SDY|SDJ|SDP|BPT|BIP|TP[1-8]|DB[12]|DR[1-4]|DLG1|LCYW|LCJW)\)",
    re.IGNORECASE,
)
_OCG_REGION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("KR", re.compile(r"\bKorean\b|\(KR\)|\(OCG-KR\)", re.IGNORECASE)),
    ("AE", re.compile(r"\bAsian[- ]English\b|\(AE\)|\(OCG-AE\)", re.IGNORECASE)),
    ("CN", re.compile(r"\b(?:Simplified |Traditional )?Chinese\b|\(SC\)|\(TC\)|\(CN\)", re.IGNORECASE)),
    ("JP", re.compile(r"\bJapanese\b|\(OCG\)|\(JP\)|\(OCG-JP\)", re.IGNORECASE)),
)
_NON_EN_SEALED_RE = re.compile(
    r"\((?:Japanese|Korean|Chinese|Asian[- ]English|OCG|German|French|Italian|"
    r"Spanish|Portuguese|Deutsch|Français|Italiano|Español|Português)\)",
    re.IGNORECASE,
)
_STRIP_EXP_LANG_RE = re.compile(
    r"\s*\((?:Japanese|Korean|Chinese|Asian[- ]English|OCG|English|German|French|Italian|Spanish|Portuguese)\)\s*",
    re.IGNORECASE,
)
_STRIP_EXP_SUFFIX_RE = re.compile(
    r"\s+(?:Booster(?:\s+Pack)?|Display(?:\s+Box)?|Booster\s+Box|Box|Case(?:\s*\([^)]*\))?|Tin|Collector\s+Tin|"
    r"Special\s+Edition(?:\s+Display)?|Deluxe\s+Edition|Mini\s+Box|Blister|Value\s+Box|Deck\s+Box|Card\s+Pack|"
    r"2-Pack\s+Set|\+1\s+Bonus\s+Pack.*|Set\s+of\s+\d+|Pack$).*$",
    re.IGNORECASE,
)
_OCG_SET_NAME_RE = re.compile(r"^(.+?)\s+\(OCG-([A-Z]{2})\)$")
_SEALED_DISQUALIFY_RE = re.compile(
    r"\b(?:case|blister|2-pack|3-pack|bonus\s+pack|mini\s+box|card\s+pack|1st\s+edition|unlimited)\b",
    re.IGNORECASE,
)

# Within a matched (idExpansion, set_id), unique category pairing for sealed products.
_SEALED_CAT_MAP: dict[str, tuple[int, re.Pattern[str]]] = {
    "booster_pack": (6, re.compile(r"\b(?:case|blister|2-pack|3-pack|bonus\s+pack|display|box|bundle|lot)\b", re.I)),
    "booster_box": (42, re.compile(r"\b(?:case|mini\s+box|special\s+edition|structure|starter|tin|bundle)\b", re.I)),
    "structure_deck": (36, re.compile(r"\b(?:case|display|card\s+pack|box)\b", re.I)),
    "starter_deck": (28, re.compile(r"\b(?:case|display|card\s+pack|box)\b", re.I)),
    "special_edition": (31, re.compile(r"\b(?:case|display|box)\b", re.I)),
}


def load_expansion_mappings(path: Path = MAPPINGS) -> dict[int, str | None]:
    """Load `mappings/cardmarket_expansions.json` into `{idExpansion: set_id_or_None}`."""
    if not path.exists():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    exps = doc.get("expansions", {})
    if not isinstance(exps, dict):
        raise ValueError(f"{path.name}: 'expansions' must be an object")
    out: dict[int, str | None] = {}
    for k, entry in exps.items():
        if not str(entry.get("why", "")).strip():
            raise ValueError(f"{path.name}: expansion {k!r} has no why")
        out[int(k)] = entry.get("set")
    return out


def clean_cardmarket_name(name: str) -> tuple[str, bool]:
    """Unescape doubled quotes, strip trailing `(Skill)`/`(OCG)` tags, and return `(cleaned, is_skill)`."""
    text = name.replace('""', '"').strip()
    is_skill = bool(_SKILL_TAG_RE.search(text))
    cleaned = _STRIP_CARD_TAG_RE.sub("", text).strip()
    return cleaned, is_skill


def norm_card_name(name: str) -> str:
    """Normalise a card name for Cardmarket matching (stripping stars `★`/`☆` that Cardmarket omits)."""
    return ygjson.normalise(name.replace("★", "").replace("☆", ""))


def build_card_index(cards: list[dict]) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    by_exact: dict[str, list[dict]] = collections.defaultdict(list)
    by_norm: dict[str, list[dict]] = collections.defaultdict(list)
    for c in cards:
        by_exact[c["name"]].append(c)
        by_norm[norm_card_name(c["name"])].append(c)
    return by_exact, by_norm


def match_single_card(
    cm_name: str,
    by_exact: Mapping[str, list[dict]],
    by_norm: Mapping[str, list[dict]],
) -> str | None:
    """Match one Cardmarket single name to a unique ygjson card ID, enforcing Skill-card parity."""
    cleaned, is_skill = clean_cardmarket_name(cm_name)
    cands = by_exact.get(cleaned) or by_norm.get(norm_card_name(cleaned), [])
    uniq = {c["id"]: c for c in cands}
    filtered = [c for c in uniq.values() if (c.get("kind") == "skill") == is_skill]
    return filtered[0]["id"] if len(filtered) == 1 else None


def match_metacards(
    singles: list[dict],
    by_exact: Mapping[str, list[dict]],
    by_norm: Mapping[str, list[dict]],
) -> tuple[dict[str, int], list[dict]]:
    """Return `({card_id: cardmarketMetacardId}, review_collisions)` where every assignment is strictly 1:1."""
    by_meta: dict[int, list[dict]] = collections.defaultdict(list)
    for row in singles:
        mid = row.get("idMetacard")
        if isinstance(mid, int) and mid > 0:
            by_meta[mid].append(row)

    card_to_metas: dict[str, list[tuple[int, str, int]]] = collections.defaultdict(list)
    for mid, rows in sorted(by_meta.items()):
        top_name = collections.Counter(r["name"] for r in rows).most_common(1)[0][0]
        cid = match_single_card(top_name, by_exact, by_norm)
        if cid is not None:
            card_to_metas[cid].append((mid, top_name, len(rows)))

    assigned: dict[str, int] = {}
    collisions: list[dict] = []
    for cid, metas in sorted(card_to_metas.items()):
        if len(metas) == 1:
            assigned[cid] = metas[0][0]
        else:
            collisions.append({
                "card": cid,
                "metacards": [{"idMetacard": m, "name": n, "singles": cnt} for m, n, cnt in metas],
            })
    return assigned, collisions


def infer_expansion_names(nonsingles_for_exp: list[dict]) -> list[str]:
    names: list[str] = []
    for p in nonsingles_for_exp:
        n = p["name"].replace('""', '"')
        n = _STRIP_EXP_LANG_RE.sub(" ", n)
        n = _STRIP_EXP_SUFFIX_RE.sub("", n).strip(" :-")
        if n:
            names.append(n)
    return list(dict.fromkeys(names))


def classify_expansion(
    exp_singles: list[dict],
    exp_nonsingles: list[dict],
    tcg_by_norm: Mapping[str, list[str]],
    ocg_by_norm: Mapping[tuple[str, str], list[str]],
    ec: set[str] | None = None,
    set_cards: Mapping[str, set[str]] | None = None,
    tcg_set_ids: list[str] | None = None,
) -> tuple[str, str | None]:
    """Classify a Cardmarket expansion as `("tcg", None)`, `("ocg", region)`, or `("skip-legacy", None)`."""
    ns_names = [p["name"] for p in exp_nonsingles]
    joined = " | ".join(ns_names)
    if _LEGACY_CODE_RE.search(joined):
        return "skip-legacy", None
    for reg, pat in _OCG_REGION_PATTERNS:
        if pat.search(joined):
            return "ocg", reg
    if exp_singles and sum(1 for r in exp_singles if "(OCG)" in r["name"]) > len(exp_singles) * 0.5:
        return "ocg", "JP"
    inferred = infer_expansion_names(exp_nonsingles)
    has_tcg = any(tcg_by_norm.get(ygjson.normalise(nm)) for nm in inferred)
    jp_sids = [sid for nm in inferred for sid in ocg_by_norm.get((ygjson.normalise(nm), "JP"), [])]
    if jp_sids and not has_tcg:
        if ec and set_cards:
            jp_best_j = max(
                (len(ec & set_cards.get(sid, set())) / len(ec | set_cards.get(sid, set()))
                 for sid in jp_sids if (ec | set_cards.get(sid, set()))),
                default=0.0,
            )
            jp_best_prec = max(
                (len(ec & set_cards.get(sid, set())) / len(ec) for sid in jp_sids),
                default=0.0,
            )
            if jp_best_prec < 0.65:
                return "tcg", None
            if tcg_set_ids:
                tcg_best_j = max(
                    (len(ec & set_cards[sid]) / len(ec | set_cards[sid])
                     for sid in tcg_set_ids if set_cards.get(sid)),
                    default=0.0,
                )
                if tcg_best_j > jp_best_j:
                    return "tcg", None
        return "ocg", "JP"
    return "tcg", None


def match_expansions(
    sets: list[dict],
    exp_singles: Mapping[int, list[dict]],
    exp_nonsingles: Mapping[int, list[dict]],
    exp_cards: Mapping[int, set[str]],
    set_cards: Mapping[str, set[str]],
    overrides: Mapping[int, str | None],
) -> tuple[dict[int, tuple[str, str]], list[dict]]:
    """Return `({idExpansion: (set_id, rule)}, unmatched_expansions)`."""
    set_by_id = {s["id"]: s for s in sets}
    tcg_by_norm: dict[str, list[str]] = collections.defaultdict(list)
    ocg_by_norm: dict[tuple[str, str], list[str]] = collections.defaultdict(list)
    tcg_set_ids: list[str] = []
    for s in sets:
        if s.get("market") == "ocg":
            if m := _OCG_SET_NAME_RE.match(s["name"]):
                ocg_by_norm[(ygjson.normalise(m.group(1)), m.group(2))].append(s["id"])
        else:
            tcg_by_norm[ygjson.normalise(s["name"])].append(s["id"])
            tcg_set_ids.append(s["id"])

    all_eids = sorted(set(exp_singles) | set(exp_nonsingles))
    matched: dict[int, tuple[str, str]] = {}
    claimed_sets: set[str] = set()
    skipped: set[int] = set()

    # Pass 0: curated overrides.
    for eid, target in sorted(overrides.items()):
        if target is None:
            skipped.add(eid)
        else:
            if target not in set_by_id:
                raise ValueError(
                    f"mappings/cardmarket_expansions.json: expansion {eid} points to unknown set {target!r}"
                )
            matched[eid] = (target, "override")
            claimed_sets.add(target)

    # Pass 1: exact normalized inferred expansion name (market-aware, verified against card overlap when available).
    for eid in all_eids:
        if eid in matched or eid in skipped:
            continue
        ec = exp_cards.get(eid, set())
        market, reg = classify_expansion(
            exp_singles.get(eid, []), exp_nonsingles.get(eid, []), tcg_by_norm, ocg_by_norm,
            ec=ec, set_cards=set_cards, tcg_set_ids=tcg_set_ids,
        )
        if market == "skip-legacy":
            skipped.add(eid)
            continue
        cands: set[str] = set()
        for nm in infer_expansion_names(exp_nonsingles.get(eid, [])):
            kn = ygjson.normalise(nm)
            if market == "tcg":
                cands.update(tcg_by_norm.get(kn, []))
            elif reg:
                cands.update(ocg_by_norm.get((kn, reg), []))
        cands = {sid for sid in cands if sid not in claimed_sets}
        if len(cands) == 1:
            sid = next(iter(cands))
            sc = set_cards.get(sid, set())
            if ec and sc and len(ec & sc) / len(ec) < 0.65:
                continue
            matched[eid] = (sid, f"name:{market}")
            claimed_sets.add(sid)

    # Pass 2: two-sided unique Jaccard card-set similarity (>= 0.70, >= 5 shared cards, market & 25th parity).
    edges_by_eid: dict[int, list[tuple[float, str]]] = collections.defaultdict(list)
    edges_by_sid: dict[str, list[tuple[float, int]]] = collections.defaultdict(list)
    for eid in all_eids:
        if eid in matched or eid in skipped:
            continue
        ec = exp_cards.get(eid, set())
        market, reg = classify_expansion(
            exp_singles.get(eid, []), exp_nonsingles.get(eid, []), tcg_by_norm, ocg_by_norm,
            ec=ec, set_cards=set_cards, tcg_set_ids=tcg_set_ids,
        )
        if market == "skip-legacy":
            skipped.add(eid)
            continue
        if len(ec) < 5:
            continue
        ns_joined = " ".join(p["name"] for p in exp_nonsingles.get(eid, [])).lower()
        is_25th = "25th" in ns_joined
        for s in sets:
            sid = s["id"]
            if sid in claimed_sets:
                continue
            if (s.get("market") or "tcg") != market:
                continue
            if market == "ocg" and reg and not s["name"].endswith(f"(OCG-{reg})"):
                continue
            if is_25th != ("25th" in s["name"].lower()):
                continue
            sc = set_cards.get(sid, set())
            if not sc:
                continue
            inter = len(ec & sc)
            if inter < 5:
                continue
            jacc = inter / len(ec | sc)
            if jacc >= 0.70:
                edges_by_eid[eid].append((jacc, sid))
                edges_by_sid[sid].append((jacc, eid))

    for eid, es in sorted(edges_by_eid.items()):
        es.sort(reverse=True)
        if len(es) >= 2 and es[0][0] - es[1][0] < 0.15:
            continue
        jacc, sid = es[0]
        ss = sorted(edges_by_sid[sid], reverse=True)
        if ss[0][1] != eid:
            continue
        if len(ss) >= 2 and ss[0][0] - ss[1][0] < 0.10:
            continue
        matched[eid] = (sid, f"jaccard:{jacc:.2f}")
        claimed_sets.add(sid)

    unmatched: list[dict] = []
    for eid in all_eids:
        if eid in matched or eid in skipped:
            continue
        unmatched.append({
            "idExpansion": eid,
            "singles": len(exp_singles.get(eid, [])),
            "nonsingles": len(exp_nonsingles.get(eid, [])),
            "sampleNonsingles": [p["name"] for p in exp_nonsingles.get(eid, [])[:3]],
        })
    return matched, unmatched


def norm_sealed_name(name: str) -> str:
    """Normalise a sealed product name across Cardmarket and TCGplayer phrasing."""
    n = name.replace('""', '"')
    n = re.sub(r"\bBooster\s+Pack\b", "Booster", n, flags=re.IGNORECASE)
    n = re.sub(r"\bBooster\s+Box\b", "Display", n, flags=re.IGNORECASE)
    n = re.sub(r"\bDisplay\s+Box\b", "Display", n, flags=re.IGNORECASE)
    n = re.sub(r"\bBooster\s+Case\b", "Case", n, flags=re.IGNORECASE)
    n = re.sub(r"\bCase\s*\(\d+\s*(?:Booster\s*Boxes|Displays?)\)", "Case", n, flags=re.IGNORECASE)
    return ygjson.normalise(n)


def match_sealed(
    sealed_products: list[dict],
    nonsingles: list[dict],
    exp_matched: Mapping[int, tuple[str, str]],
) -> dict[str, int]:
    """Return `{sealed_product_id: cardmarketProductId}` via 1:1 exact normalised name and per-expansion category."""
    assigned: dict[str, int] = {}
    used_cm: set[int] = set()

    # Pass 1: global 1:1 exact normalized name (English/untagged Cardmarket nonsingles only).
    cm_by_norm: dict[str, list[dict]] = collections.defaultdict(list)
    for p in nonsingles:
        if _NON_EN_SEALED_RE.search(p["name"]):
            continue
        cm_by_norm[norm_sealed_name(p["name"])].append(p)
    yg_by_norm: dict[str, list[dict]] = collections.defaultdict(list)
    for p in sealed_products:
        yg_by_norm[norm_sealed_name(p["name"])].append(p)

    for key, yg_list in sorted(yg_by_norm.items()):
        cm_list = cm_by_norm.get(key, [])
        if len(yg_list) == 1 and len(cm_list) == 1:
            pid = cm_list[0]["idProduct"]
            if pid not in used_cm:
                assigned[yg_list[0]["id"]] = pid
                used_cm.add(pid)

    # Pass 2: within each matched TCG expansion, 1:1 category match for unambiguous single-product categories.
    set_to_eids: dict[str, list[int]] = collections.defaultdict(list)
    for eid, (sid, _) in exp_matched.items():
        set_to_eids[sid].append(eid)
    ns_by_eid: dict[int, list[dict]] = collections.defaultdict(list)
    for p in nonsingles:
        if p.get("idExpansion") and not _NON_EN_SEALED_RE.search(p["name"]):
            ns_by_eid[p["idExpansion"]].append(p)
    yg_by_set: dict[str, list[dict]] = collections.defaultdict(list)
    for p in sealed_products:
        if p.get("set"):
            yg_by_set[p["set"]].append(p)

    for sid, eids in sorted(set_to_eids.items()):
        if len(eids) != 1:
            continue
        yg_list = yg_by_set.get(sid, [])
        cm_list = ns_by_eid.get(eids[0], [])
        if not yg_list or not cm_list:
            continue
        for cat, (cm_cat_id, disallow_re) in _SEALED_CAT_MAP.items():
            yg_cat = [p for p in yg_list if p.get("category") == cat and not _SEALED_DISQUALIFY_RE.search(p["name"])]
            cm_cat = [
                p for p in cm_list
                if p.get("idCategory") == cm_cat_id and not disallow_re.search(p["name"])
            ]
            if len(yg_cat) == 1 and len(cm_cat) == 1:
                yid = yg_cat[0]["id"]
                cid = cm_cat[0]["idProduct"]
                if yid not in assigned and cid not in used_cm:
                    assigned[yid] = cid
                    used_cm.add(cid)

    return assigned


def run(
    *,
    cm_cache: Path = cardmarket.CACHE,
    mappings_path: Path = MAPPINGS,
    review_path: Path = REVIEW,
    refresh: bool = False,
) -> dict[str, int]:
    """Import Cardmarket IDs onto cards, prints, and sealed products, writing review/cardmarket.json & sources.json."""
    singles_doc = cardmarket.load_singles(cm_cache, refresh=refresh)
    nonsingles_doc = cardmarket.load_nonsingles(cm_cache, refresh=refresh)
    singles: list[dict] = singles_doc["products"]
    nonsingles: list[dict] = nonsingles_doc["products"]

    sets = ygjson.load_sets()
    card_files = ygjson.load_cards()
    cards = [c for body in card_files.values() for c in body.get("cards", [])]
    sealed_files = ygjson.load_sealed()
    sealed_products = [p for body in sealed_files.values() for p in body.get("products", [])]

    by_exact, by_norm = build_card_index(cards)
    overrides = load_expansion_mappings(mappings_path)

    # Clear prior Cardmarket IDs so reruns are idempotent.
    for c in cards:
        c.get("identifiers", {}).pop("cardmarketMetacardId", None)
        for p in c.get("prints", []):
            ids = p.get("identifiers")
            if isinstance(ids, dict):
                ids.pop("cardmarketProductId", None)
                if not ids:
                    p.pop("identifiers", None)
    for p in sealed_products:
        ids = p.get("identifiers")
        if isinstance(ids, dict):
            ids.pop("cardmarketProductId", None)
            if not ids:
                p.pop("identifiers", None)

    # 1. Card-level metacard IDs.
    meta_by_card, meta_collisions = match_metacards(singles, by_exact, by_norm)
    for c in cards:
        if (mid := meta_by_card.get(c["id"])) is not None:
            c.setdefault("identifiers", {})["cardmarketMetacardId"] = mid

    # 2. Expansion matching.
    exp_nonsingles: dict[int, list[dict]] = collections.defaultdict(list)
    for p in nonsingles:
        if p.get("idExpansion"):
            exp_nonsingles[p["idExpansion"]].append(p)
    exp_singles: dict[int, list[dict]] = collections.defaultdict(list)
    exp_cards: dict[int, set[str]] = collections.defaultdict(set)
    for p in singles:
        eid = p.get("idExpansion")
        if not eid:
            continue
        exp_singles[eid].append(p)
        if cid := match_single_card(p["name"], by_exact, by_norm):
            exp_cards[eid].add(cid)

    set_cards: dict[str, set[str]] = collections.defaultdict(set)
    prints_by_set_card: dict[tuple[str, str], list[dict]] = collections.defaultdict(list)
    for c in cards:
        for p in c.get("prints", []):
            set_cards[p["set"]].add(c["id"])
            prints_by_set_card[(p["set"], c["id"])].append(p)

    exp_matched, unmatched_exps = match_expansions(
        sets, exp_singles, exp_nonsingles, exp_cards, set_cards, overrides
    )

    # 3. 1:1 print matching inside matched expansions.
    prints_matched = 0
    multi_collisions = 0
    used_product_ids: set[int] = set()
    for eid, (sid, _rule) in sorted(exp_matched.items()):
        cm_by_card: dict[str, list[dict]] = collections.defaultdict(list)
        for row in exp_singles.get(eid, []):
            cid = match_single_card(row["name"], by_exact, by_norm)
            if cid is not None:
                cm_by_card[cid].append(row)
        for cid, rows in sorted(cm_by_card.items()):
            yg_ps = prints_by_set_card.get((sid, cid), [])
            if len(rows) == 1 and len(yg_ps) == 1:
                pid = int(rows[0]["idProduct"])
                if pid not in used_product_ids:
                    yg_ps[0].setdefault("identifiers", {})["cardmarketProductId"] = pid
                    used_product_ids.add(pid)
                    prints_matched += 1
            elif yg_ps:
                multi_collisions += 1

    # 4. 1:1 sealed product matching.
    sealed_matched = match_sealed(sealed_products, nonsingles, exp_matched)
    sealed_count = 0
    for p in sealed_products:
        if (cm_pid := sealed_matched.get(p["id"])) is not None and cm_pid not in used_product_ids:
            p.setdefault("identifiers", {})["cardmarketProductId"] = cm_pid
            used_product_ids.add(cm_pid)
            sealed_count += 1

    # Save updated card and sealed files.
    for letter, body in sorted(card_files.items()):
        ygjson.save_json(ygjson.CARDS / f"{letter}.json", body)
    for letter, body in sorted(sealed_files.items()):
        ygjson.save_json(ygjson.SEALED / f"{letter}.json", body)

    review = {
        "expansionsUnmatched": unmatched_exps,
        "metacardCollisions": meta_collisions,
        "printsMultiCollision": multi_collisions,
    }
    decisions.save_review(review_path, review)

    if (snap := sources.cardmarket(cm_cache)) is not None:
        sources.record("cardmarket", snap)

    return {
        "expansionsMatched": len(exp_matched),
        "expansionsUnmatched": len(unmatched_exps),
        "cardsWithMetacardId": len(meta_by_card),
        "printsWithProductId": prints_matched,
        "multiCollisions": multi_collisions,
        "sealedWithProductId": sealed_count,
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--offline", action="store_true", help="read cached files only; fail if a fetch is needed")
    ap.add_argument("--refresh", action="store_true", help="re-download Cardmarket S3 catalogs even when cached")
    ap.add_argument("--cache", type=Path, default=cardmarket.CACHE, help="Cardmarket cache directory")
    args = ap.parse_args(argv)

    prev = os.environ.get(fetch.OFFLINE)
    if args.offline:
        os.environ[fetch.OFFLINE] = "1"
    try:
        offline = bool(os.environ.get(fetch.OFFLINE))
        stats = run(cm_cache=args.cache, refresh=args.refresh and not offline)
    finally:
        if args.offline:
            if prev is None:
                os.environ.pop(fetch.OFFLINE, None)
            else:
                os.environ[fetch.OFFLINE] = prev
    print(
        f"cardmarket: {stats['expansionsMatched']} expansions matched ({stats['expansionsUnmatched']} unmatched), "
        f"{stats['cardsWithMetacardId']} cards with metacardId, "
        f"{stats['printsWithProductId']} prints & {stats['sealedWithProductId']} sealed products with productId "
        f"({stats['multiCollisions']} multi-print collisions skipped)"
    )


if __name__ == "__main__":
    main()
