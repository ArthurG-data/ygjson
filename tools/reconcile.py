"""Facts about prints and the rules that carry permanent ids across a rebuild. Pure functions: no file IO.

Used by the build; see tools/ids.py for the ledger itself.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

import ids
import ygjson


@dataclass(frozen=True)
class PrintFacts:
    key: str
    set: str
    card: str
    number: str
    rarity: str
    variant: str | None
    products: frozenset[int]
    language_numbers: tuple[str, ...] = ()


def parse_key(key: str, products: Iterable[int] = (), language_numbers: Iterable[str] = ()) -> PrintFacts:
    """Split a readable key (set:card:number:rarity[:variant]) into its parts; the number may be empty."""
    parts = key.split(":", 4)
    if len(parts) < 4:
        raise ValueError(f"not a print key: {key!r}")
    set_id, card, number, rarity = parts[:4]
    variant = parts[4] if len(parts) == 5 else None
    return PrintFacts(key, set_id, card, number, rarity, variant, frozenset(products), tuple(language_numbers))


def current_prints(files: dict[str, dict]) -> list[PrintFacts]:
    """The facts of every print in the data/cards bodies, sorted by key."""
    found = [
        parse_key(
            p["id"],
            (p.get("identifiers") or {}).get("tcgplayerProductIds", []),
            sorted({e["number"] for e in (p.get("languages") or {}).values() if e.get("number")}),
        )
        for body in files.values() for card in body.get("cards", []) for p in card.get("prints", [])
    ]
    return sorted(found, key=lambda f: f.key)


def rekey_card(key: str, card_successor: Mapping[str, str]) -> str:
    """The key with its card part replaced when that card is retired with one successor."""
    parts = key.split(":", 2)
    if len(parts) < 3 or parts[1] not in card_successor:
        return key
    parts[1] = card_successor[parts[1]]
    return ":".join(parts)


def reconcile_prints(entries: dict[str, dict], current: list[PrintFacts], card_successor: Mapping[str, str] = {},
                     hand: Mapping[str, str] = {}) -> tuple[dict[str, dict], dict[str, str]]:
    """Decide the ledger id each current print carries: (new print entries, {current key: id}).

    A newcomer (a print no live entry has) takes, by the first rule that settles it: 1 the id of a retired entry that
    had its key (the smallest when several had it), 2 the id of the one orphan (a live entry whose print is gone) that
    held a TCGplayer product no other current print holds, when that orphan is of the newcomer's card, 3 the one
    orphan at its (set, card, number), 4 the one orphan at its (card, number, rarity, variant) in another set, when the
    number is not empty, 5 the retired id `hand` gives it (one that is not a retired id is ignored), 6 a new id. Each
    rule is a pass over what is still unmatched. Orphans left are retired with the successors `_successor_places`
    finds. A retired entry that had a current key (as its key or a former key) gains that key's id as a successor, so
    a reader holding it reaches the print now at its key. `entries` is not modified.
    """
    out = {i: {k: list(v) if isinstance(v, list) else v for k, v in e.items()} for i, e in sorted(entries.items())}
    facts = {p.key: p for p in current}
    carried, orphans = _carry_live(out, facts, card_successor)
    newcomers = {k: facts[k] for k in sorted(facts) if k not in carried}

    revivable = {i for i, e in out.items() if e["status"] == "retired"}
    _revive(out, newcomers, revivable, carried)
    _settle(_by_product(facts, newcomers, orphans), newcomers, orphans, carried)
    _settle(_by_place(newcomers, orphans, lambda f: (f.set, f.card, f.number)), newcomers, orphans, carried)
    _settle([(k, i) for k, i in _by_place(newcomers, orphans, lambda f: (f.card, f.number, f.rarity, f.variant))
             if newcomers[k].number and newcomers[k].set != orphans[i].set], newcomers, orphans, carried)
    _hand(hand, newcomers, revivable, carried)
    taken = set(out)
    for key in newcomers:
        carried[key] = ids.mint(key, taken)
        taken.add(carried[key])
        out[carried[key]] = {"id": carried[key], "key": key, "formerKeys": [], "status": "live", "successors": [],
                             "products": []}

    for key, i in carried.items():
        e = out[i]
        if e["key"] != key:
            if e["key"] not in e["formerKeys"]:
                e["formerKeys"].append(e["key"])
            e["key"] = key
        e.update(status="live", successors=[], products=sorted(facts[key].products))

    successors = _successor_index(current, carried)
    for i, f in sorted(orphans.items()):
        found = next((hit for n, at in enumerate(_successor_places(f))
                      if at is not None and (hit := successors[n].get(at))), [])
        out[i].update(status="retired", successors=sorted(set(found)))
    for e in out.values():
        if e["status"] == "retired":
            back = {carried[k] for k in [e["key"], *e["formerKeys"]] if k in carried}
            if not back <= set(e["successors"]):
                e["successors"] = sorted(set(e["successors"]) | back)
    return dict(sorted(out.items())), dict(sorted(carried.items()))


def printings_of(sets: list[dict], files: dict[str, dict]) -> list[tuple[str, str, str]]:
    """(print key, language, edition) of every printing `ygjson.flatten` emits, sorted: for TCG sets, each print in
    English unless it has none (ygjson.has_english), and in each of its `languages`; for OCG sets, each print in its
    set's primary language (`releases[0].language`). The key stays the print's whatever the language's number."""
    by_set = {s["id"]: s for s in sets}
    out = []
    for body in files.values():
        for card in body.get("cards", []):
            for p in card.get("prints", []):
                s = by_set[p["set"]]
                editions = s["editions"]
                if ygjson.is_ocg_set(s):
                    lang = ygjson.primary_language(s)
                    out += [(p["id"], lang, edition) for edition in ygjson.print_editions(p, editions)]
                    continue
                if ygjson.has_english(p):
                    out += [(p["id"], "en", edition) for edition in ygjson.print_editions(p, editions)]
                out += [(p["id"], lang, edition) for lang, entry in p.get("languages", {}).items()
                        for edition in ygjson.language_editions(entry, editions)]
    return sorted(out)


def _reclassified_language(key: str, language: str) -> str | None:
    """When a retired English printing's key carried a non-English region (PT, SP, JP, ...), return the language that
    region belongs to so `reconcile_printings` can point its successor at the reclassified printing."""
    if language != "en":
        return None
    parts = key.rsplit(":", 2)
    if len(parts) != 3:
        return None
    try:
        number = parse_key(parts[0]).number
    except ValueError:
        return None
    region = ygjson.region_of(number)
    target = ygjson.REGION_LANGUAGE.get(region) if region else None
    return target if target and target != language else None


def reconcile_printings(entries: dict[str, dict], printings: list[tuple[str, str, str]], print_ids: Mapping[str, str],
                        print_entries: Mapping[str, dict]) -> dict[str, dict]:
    """Update the printing ledger, keyed by printing id (`<print id>:<language>:<edition>`).

    A printing in `printings` is live: it keeps its entry's id, its `key` is refreshed and a changed key goes to
    `formerIds`. A live entry not in `printings` is retired. Its successors stay in its language, as a reader holding
    a French printing wants a French one: when its print is retired, the same language and edition on each successor
    print if that printing is live, else that print's live printings in the language; when its print is live (the
    edition, or the language, was dropped), the print's other live printings in the language. When an `en` printing
    whose print number carried a non-English region (such as `PT`, `SP`, or `JP`) is retired, the reclassified
    language is tried first on the successor prints (or the live owner print), falling back to `en`. None when there
    are none. An entry already retired and not emitted is left as it is. `entries` is not modified.
    """
    out: dict[str, dict] = {
        i: {k: list(v) if isinstance(v, list) else v for k, v in e.items()} for i, e in sorted(entries.items())
    }
    live_ids: dict[str, str] = {}
    for key, language, edition in printings:
        pid = f"{print_ids[key]}:{language}:{edition}"
        readable = ygjson.printing_id(key, language, edition)
        live_ids[pid] = readable
        entry = out.setdefault(pid, {"id": pid, "key": readable, "formerIds": [], "status": "live", "successors": []})
        if entry["key"] != readable:
            if entry["key"] not in entry["formerIds"]:
                entry["formerIds"].append(entry["key"])
            entry["key"] = readable
        entry["status"], entry["successors"] = "live", []
    in_language: dict[tuple[str, str], list[str]] = defaultdict(list)  # (print id, language): its live printings
    for pid in live_ids:
        print_id, language, _ = pid.split(":", 2)
        in_language[(print_id, language)].append(pid)

    def targets_for(candidates: Iterable[str], lang: str, ed: str) -> list[str]:
        tail = f":{lang}:{ed}"
        return sorted({i for s in candidates for i in
                       ([s + tail] if s + tail in live_ids else in_language.get((s, lang), []))})

    for pid, entry in out.items():
        if pid in live_ids or entry["status"] == "retired":
            continue
        print_id, language, edition = pid.split(":", 2)
        owner = print_entries.get(print_id)
        entry["status"] = "retired"
        if owner is None:
            entry["successors"] = []
            continue
        search_prints = owner["successors"] if owner["status"] == "retired" else [print_id]
        reclassified = _reclassified_language(entry["key"], language)
        found = targets_for(search_prints, reclassified, edition) if reclassified is not None else []
        if not found:
            if owner["status"] == "retired":
                found = targets_for(search_prints, language, edition)
            else:
                found = sorted(in_language.get((print_id, language), []))
        entry["successors"] = found
    return dict(sorted(out.items()))


def reconcile_cards(entries: dict[str, dict], cards: list[dict]) -> tuple[dict[str, dict], dict[str, str]]:
    """Update the card ledger: (new card entries, {retired card id: its one successor}).

    A card in `cards` is live: its `name` and `konamiId` (kept from the entry when the card has none) are refreshed,
    and its `uuid` is kept. A live entry whose card is gone is retired; its successor is the one current card with
    its name, else the one with its konamiId. With none or several it has no successor. An entry already retired is
    left as it is. `entries` is not modified.
    """
    out = {i: {k: list(v) if isinstance(v, list) else v for k, v in e.items()} for i, e in sorted(entries.items())}
    current = {c["id"]: c for c in cards}
    for cid in sorted(current):
        card = current[cid]
        entry = {"id": cid, "name": card["name"], "status": "live", "successors": []}
        konami = (card.get("identifiers") or {}).get("konamiId", out.get(cid, {}).get("konamiId"))
        if konami is not None:
            entry["konamiId"] = konami
        if "uuid" in out.get(cid, {}):
            entry["uuid"] = out[cid]["uuid"]
        out[cid] = entry
    by_name: dict[str, list[str]] = defaultdict(list)
    by_konami: dict[int, list[str]] = defaultdict(list)
    for cid, card in sorted(current.items()):
        by_name[card["name"]].append(cid)
        if (card.get("identifiers") or {}).get("konamiId") is not None:
            by_konami[card["identifiers"]["konamiId"]].append(cid)

    successor: dict[str, str] = {}
    for cid, entry in out.items():
        if cid in current or entry["status"] == "retired":
            continue
        named = by_name.get(entry["name"], [])
        konami = by_konami.get(entry["konamiId"], []) if entry.get("konamiId") is not None else []
        found = named if len(named) == 1 else konami if len(konami) == 1 else named if len(named) > 1 else konami
        entry["status"] = "retired"
        if len(found) == 1:
            entry["successors"] = [found[0]]
            successor[cid] = found[0]
        else:
            entry["successors"] = []
    return dict(sorted(out.items())), dict(sorted(successor.items()))


def set_identity(s: dict) -> set[str]:
    """The ids a set carries that survive a rename: its YGOJSON id, Yugipedia page id, Konami database ids and
    TCGplayer group ids. A group is on one set only (validate.py refuses one on two), so a set import_tcgcsv minted
    for a group and a later set holding that group are the same set. OCG sets prefix their ids with their OCG region
    (from the trailing "(OCG-XX)" tag or primary language) so a shared Yugipedia page never merges sets across markets
    or regional editions (including OCG-JP vs OCG-JA)."""
    ident = s.get("identifiers") or {}
    if ygjson.is_ocg_set(s):
        name = s.get("name", "")
        tag = name.rsplit("(OCG-", 1)[1].rstrip(")") if "(OCG-" in name else ""
        prefix = f"ocg-{tag.lower()}:" if tag else f"{ygjson.primary_language(s)}:"
    else:
        prefix = ""
    found = {f"{prefix}konami:{i}" for i in ident.get("konamiDatabaseIds", [])}
    found |= {f"{prefix}tcgplayer:{g}" for g in s.get("tcgplayerGroupIds", [])}
    if "ygojsonId" in ident:
        found.add(f"{prefix}ygojson:{ident['ygojsonId']}")
    if "yugipediaId" in ident:
        found.add(f"{prefix}yugipedia:{ident['yugipediaId']}")
    return found


def set_evidence(s: dict) -> dict:
    """What a set's ledger entry keeps to name a successor once the set is gone: its code and first release date."""
    found = {"code": s["code"]} if "code" in s else {}
    releases = s.get("releases") or []
    if releases and releases[0].get("releaseDate"):
        found["releaseDate"] = releases[0]["releaseDate"]
    return found


def archetype_identity(a: dict) -> set[str]:
    """The id an archetype carries that survives a rename: its YGOJSON id."""
    ident = a.get("identifiers") or {}
    return {f"ygojson:{ident['ygojsonId']}"} if "ygojsonId" in ident else set()


def reconcile_slugs(entries: dict[str, dict], current: list[dict], name_field: str,
                    identity: Callable[[dict], set[str]], merges: Mapping[str, str] = {}, *, id_field: str = "id",
                    evidence: Callable[[dict], dict] = lambda r: {}) -> tuple[dict[str, dict], list[dict]]:
    """Update a slug ledger (sets, archetypes): (new entries, rename rows sorted by "from").

    A record in `current` (its slug at `id_field`) is live: its name joins `names`, its identity (sorted) and
    `evidence` fields are refreshed, keeping a stored value the record lacks. A slug new to the ledger gets an entry,
    unless it is a rename: it shares an identity with exactly one live slug gone in this call, and that slug shares
    one with no other new slug. Then the old entry stays live and gains the new name, the new slug gets no entry, and
    a row {"from", "to", "name"} asks for the import to run again. A live slug gone otherwise is retired: a key of
    `merges` with the merge target as successor, else with the one remaining new slug whose `code` and `releaseDate`
    equal the entry's, if exactly one. An entry already retired and not current is left as it is. `entries` is not
    modified.
    """
    out = {i: {k: list(v) if isinstance(v, list) else v for k, v in e.items()} for i, e in sorted(entries.items())}
    records = {r[id_field]: r for r in current}
    new = [i for i in sorted(records) if i not in out]
    gone = [i for i, e in out.items() if e["status"] == "live" and i not in records and i not in merges]
    found = {i: set(identity(records[i])) for i in new}
    stored = {i: set(out[i].get("identity", [])) for i in gone}
    hits_of_gone = {g: [n for n in new if stored[g] & found[n]] for g in gone}
    hits_of_new = {n: [g for g in gone if stored[g] & found[n]] for n in new}
    renamed = {g: hits[0] for g, hits in hits_of_gone.items() if len(hits) == 1 and hits_of_new[hits[0]] == [g]}
    renamed_to = set(renamed.values())

    def refresh(entry: dict, record: dict) -> None:
        if record[name_field] not in entry["names"]:
            entry["names"].append(record[name_field])
        entry["status"], entry["successors"] = "live", []
        ident = sorted(identity(record))
        if ident:
            entry["identity"] = ident
        entry.update({k: v for k, v in evidence(record).items() if v is not None})

    for i, record in sorted(records.items()):
        if i in renamed_to:
            continue
        refresh(out.setdefault(i, {"id": i, "names": [], "status": "live", "successors": []}), record)
    for g, n in renamed.items():
        refresh(out[g], records[n])
    remaining = [n for n in new if n not in renamed_to]
    for g in [i for i, e in out.items() if e["status"] == "live" and i not in records and i not in renamed]:
        e = out[g]
        if g in merges:
            successors = [merges[g]]
        elif "code" in e and "releaseDate" in e:
            same = [n for n in remaining if {k: evidence(records[n]).get(k) for k in ("code", "releaseDate")}
                    == {"code": e["code"], "releaseDate": e["releaseDate"]}]
            successors = same if len(same) == 1 else []
        else:
            successors = []
        e["status"], e["successors"] = "retired", successors
    renames = [{"from": g, "to": n, "name": records[n][name_field]} for g, n in renamed.items()]
    return dict(sorted(out.items())), sorted(renames, key=lambda r: r["from"])


def reconcile_sealed(entries: dict[str, dict], products: list[dict]) -> dict[str, dict]:
    """Update the sealed ledger, keyed by slug: a product in `products` is live with its first TCGplayer product id,
    keeping its `uuid`; a live entry whose product is gone is retired with no successor. `entries` is not modified."""
    out = {i: {k: list(v) if isinstance(v, list) else v for k, v in e.items()} for i, e in sorted(entries.items())}
    current = {p["id"]: p for p in products}
    for i, p in sorted(current.items()):
        kept = {"uuid": out[i]["uuid"]} if "uuid" in out.get(i, {}) else {}
        out[i] = {"id": i, "tcgplayerProductId": p["identifiers"]["tcgplayerProductIds"][0], "status": "live",
                  "successors": [], **kept}
    for i, e in out.items():
        if i not in current and e["status"] == "live":
            e["status"], e["successors"] = "retired", []
    return dict(sorted(out.items()))


UUID_KINDS = ("card", "set", "archetype", "sealed")


def stamp_uuids(kind: str, entries: dict[str, dict]) -> dict[str, dict]:
    """The ledger entries of a kind in UUID_KINDS, each without a `uuid` given uuid5(YGJSON_NAMESPACE,
    "<kind>:<id>"). A `uuid` an entry holds is never changed, so a set or archetype renamed under its old slug keeps
    it. `entries` is not modified."""
    if kind not in UUID_KINDS:
        raise ValueError(f"no uuid is minted for kind {kind!r}")
    return {i: e if "uuid" in e else {**e, "uuid": str(uuid.uuid5(ygjson.YGJSON_NAMESPACE, f"{kind}:{e['id']}"))}
            for i, e in entries.items()}


def reconcile_oracles(entries: dict[str, dict], card_entries: Mapping[str, dict]) -> dict[str, dict]:
    """Update the oracle ledger, keyed by oracle UUID. An oracle is one gameplay card; its `cards` lists the card ids
    that are it, oldest first, and only grows.

    A card stays in the oracle it is in. A live card in none joins the oracle of a retired card whose one successor
    it is (the smallest such card's, when several are), else gets an oracle of its own, minted as
    uuid5(YGJSON_NAMESPACE, "oracle:<card id>"). A card with several successors hands its oracle to none of them. An
    oracle holding a live card is live. One whose cards are all retired is retired, its successors what it held and
    the live oracles holding its cards' successors, sorted. `card_entries` is the card ledger after the hand
    decisions; `entries` is not modified.
    """
    out = {i: {k: list(v) if isinstance(v, list) else v for k, v in e.items()} for i, e in sorted(entries.items())}
    home = {c: i for i, e in out.items() for c in e["cards"]}
    joins: dict[str, str] = {}
    for cid, card in sorted(card_entries.items()):
        if card["status"] == "retired" and len(card["successors"]) == 1 and cid in home:
            joins.setdefault(card["successors"][0], home[cid])
    for cid, card in sorted(card_entries.items()):
        if card["status"] != "live" or cid in home:
            continue
        oid = joins.get(cid) or ids.mint(f"oracle:{cid}", out)
        out.setdefault(oid, {"id": oid, "cards": [], "status": "live", "successors": []})["cards"].append(cid)
        home[cid] = oid
    live = {i for i, e in out.items() if any(card_entries.get(c, {}).get("status") == "live" for c in e["cards"])}
    for i, e in out.items():
        if i in live:
            e["status"], e["successors"] = "live", []
            continue
        found = {home[s] for c in e["cards"] for s in card_entries.get(c, {}).get("successors", [])
                 if home.get(s) in live}
        e["status"], e["successors"] = "retired", sorted(set(e["successors"]) | found)
    return dict(sorted(out.items()))


@dataclass(frozen=True)
class IllustrationFacts:
    key: str
    card: str
    artwork_id: int | None = None
    konami_ciid: int | None = None


def current_illustrations(files: dict[str, dict]) -> list[IllustrationFacts]:
    """Every distinct illustration in data/cards, sorted by canonical key: every card.images[] entry
    (`<card>:<artworkId>`) plus any print resolved only to a Konami illustration id (`<card>:konami:<ciid>`)."""
    found: dict[str, IllustrationFacts] = {}
    for body in files.values():
        for card in body.get("cards", []):
            cid = card["id"]
            for img in card.get("images", []):
                art_id = img["id"]
                ciid = img.get("konamiIllustrationId")
                key = ygjson.illustration_key(cid, art_id)
                assert key is not None
                found[key] = IllustrationFacts(key, cid, art_id, ciid)
            for p in card.get("prints", []):
                art_id = p.get("artworkId")
                ciid = p.get("konamiIllustrationId")
                key = ygjson.illustration_key(cid, art_id, ciid)
                if key is None:
                    continue
                if key not in found:
                    found[key] = IllustrationFacts(key, cid, art_id, ciid)
                elif ciid is not None and found[key].konami_ciid is None:
                    found[key] = IllustrationFacts(key, cid, found[key].artwork_id, ciid)
    return [found[k] for k in sorted(found)]


def reconcile_illustrations(entries: dict[str, dict], current: list[IllustrationFacts],
                            card_successor: Mapping[str, str] = {}) -> dict[str, dict]:
    """Update the illustration ledger, keyed by illustration UUID.

    A live illustration stays with its exact key first, then with its card rekeyed through `card_successor`, then
    with a newcomer on the same (rekeyed) card holding the same artworkId or konamiIllustrationId (so an illustration
    born as `<card>:konami:<ciid>` keeps its UUID if YGOPRODeck later adds an image for it, moving its old key to
    `formerKeys`). A newcomer matching a retired entry's key or formerKeys revives it; otherwise a new UUID is minted
    from `"illustration:<key>"`. Orphans are retired with successors pointing at any live illustration on the same or
    successor card sharing its artworkId/konamiIllustrationId, or now holding one of its keys. `entries` is not
    modified.
    """
    out: dict[str, dict] = {
        i: {k: list(v) if isinstance(v, list) else v for k, v in e.items()} for i, e in sorted(entries.items())
    }
    facts = {f.key: f for f in current}
    carried: dict[str, str] = {}
    live_ids = [i for i, e in sorted(out.items()) if e["status"] == "live"]

    # Pass 1: exact key match on live entries.
    for i in live_ids:
        key = out[i]["key"]
        if key in facts and key not in carried:
            carried[key] = i
    claimed = set(carried.values())

    # Pass 2: card successor rekey match on remaining live entries.
    orphans: list[str] = []
    for i in live_ids:
        if i in claimed:
            continue
        e = out[i]
        target_card = card_successor.get(e["card"], e["card"])
        rekeyed = ygjson.illustration_key(target_card, e.get("artworkId"), e.get("konamiIllustrationId"))
        if rekeyed and rekeyed in facts and rekeyed not in carried:
            carried[rekeyed] = i
            claimed.add(i)
        else:
            orphans.append(i)

    newcomers = {k: facts[k] for k in sorted(facts) if k not in carried}

    # Pass 3: match remaining orphans to newcomers by unique (target_card, artworkId) or (target_card, konamiCiid).
    def _match_orphan_field(field_entry: str, field_fact: str) -> None:
        nonlocal orphans
        by_new: dict[tuple[str, int], list[str]] = defaultdict(list)
        for k, f in newcomers.items():
            val = getattr(f, field_fact)
            if val is not None:
                by_new[(f.card, val)].append(k)
        by_old: dict[tuple[str, int], list[str]] = defaultdict(list)
        for i in orphans:
            val = out[i].get(field_entry)
            if val is not None:
                c = card_successor.get(out[i]["card"], out[i]["card"])
                by_old[(c, val)].append(i)
        matched_orphans: set[str] = set()
        for pair, new_keys in sorted(by_new.items()):
            old_ids = by_old.get(pair, [])
            if len(new_keys) == 1 and len(old_ids) == 1:
                k, i = new_keys[0], old_ids[0]
                carried[k] = i
                del newcomers[k]
                matched_orphans.add(i)
        orphans = [i for i in orphans if i not in matched_orphans]

    _match_orphan_field("artworkId", "artwork_id")
    _match_orphan_field("konamiIllustrationId", "konami_ciid")

    # Pass 4: revive retired entries that held the newcomer's key.
    revivable = {i for i, e in out.items() if e["status"] == "retired"}
    had: dict[str, list[str]] = defaultdict(list)
    for i in sorted(revivable):
        for k in dict.fromkeys([out[i]["key"], *out[i]["formerKeys"]]):
            had[k].append(i)
    for k in list(newcomers):
        cands = [i for i in had.get(k, []) if i in revivable]
        if cands:
            carried[k] = cands[0]
            revivable.discard(cands[0])
            del newcomers[k]

    # Pass 5: mint new UUIDs for remaining newcomers.
    taken = set(out)
    for k, f in newcomers.items():
        iid = ids.mint(f"illustration:{k}", taken)
        taken.add(iid)
        carried[k] = iid
        out[iid] = {"id": iid, "card": f.card, "key": k, "formerKeys": [], "status": "live", "successors": []}

    # Update live entries.
    for k, i in carried.items():
        e = out[i]
        f = facts[k]
        if e["key"] != k:
            if e["key"] not in e["formerKeys"]:
                e["formerKeys"].append(e["key"])
            e["key"] = k
        e["card"] = f.card
        e["status"] = "live"
        e["successors"] = []
        if f.artwork_id is not None:
            e["artworkId"] = f.artwork_id
        else:
            e.pop("artworkId", None)
        if f.konami_ciid is not None:
            e["konamiIllustrationId"] = f.konami_ciid
        else:
            e.pop("konamiIllustrationId", None)

    # Index live illustrations for successor lookup on orphans.
    live_by_art: dict[tuple[str, int], list[str]] = defaultdict(list)
    live_by_ciid: dict[tuple[str, int], list[str]] = defaultdict(list)
    for k, i in carried.items():
        f = facts[k]
        if f.artwork_id is not None:
            live_by_art[(f.card, f.artwork_id)].append(i)
        if f.konami_ciid is not None:
            live_by_ciid[(f.card, f.konami_ciid)].append(i)

    for i in sorted(orphans):
        e = out[i]
        target_card = card_successor.get(e["card"], e["card"])
        found: list[str] = []
        if e.get("artworkId") is not None:
            found = live_by_art.get((target_card, e["artworkId"]), [])
        if not found and e.get("konamiIllustrationId") is not None:
            found = live_by_ciid.get((target_card, e["konamiIllustrationId"]), [])
        e["status"] = "retired"
        e["successors"] = sorted(set(found))

    for e in out.values():
        if e["status"] == "retired":
            back = {carried[k] for k in [e["key"], *e["formerKeys"]] if k in carried}
            if not back <= set(e["successors"]):
                e["successors"] = sorted(set(e["successors"]) | back)
    return dict(sorted(out.items()))


def _carry_live(out: dict[str, dict], facts: Mapping[str, PrintFacts],
                card_successor: Mapping[str, str]) -> tuple[dict[str, str], dict[str, PrintFacts]]:
    """({current key: id} for live entries still at a current key, {id: facts} of the live entries left: the orphans).

    An entry at the key itself claims the print before one that reaches it through `rekey_card`.
    """
    live = [(i, e["key"], rekey_card(e["key"], card_successor)) for i, e in out.items() if e["status"] == "live"]
    carried: dict[str, str] = {}
    for i, key, _ in live:
        if key in facts:
            carried[key] = i
    claimed = set(carried.values())
    orphans: dict[str, PrintFacts] = {}
    for i, _, rekeyed in live:
        if i in claimed:
            continue
        if rekeyed in facts and rekeyed not in carried:
            carried[rekeyed] = i
        else:
            orphans[i] = parse_key(rekeyed, out[i]["products"])
    return carried, orphans


def _revive(out: dict[str, dict], newcomers: dict[str, PrintFacts], revivable: set[str],
            carried: dict[str, str]) -> None:
    """Rule 1: a newcomer whose key a retired entry had takes that id back; the smallest when several had it."""
    had: dict[str, list[str]] = defaultdict(list)
    for i in sorted(revivable):
        for key in dict.fromkeys([out[i]["key"], *out[i]["formerKeys"]]):
            had[key].append(i)
    for key in list(newcomers):
        candidates = [i for i in had.get(key, []) if i in revivable]
        if not candidates:
            continue
        carried[key] = candidates[0]
        revivable.discard(candidates[0])
        del newcomers[key]


def _by_product(facts: Mapping[str, PrintFacts], newcomers: Mapping[str, PrintFacts],
                orphans: Mapping[str, PrintFacts]) -> list[tuple[str, str]]:
    """Rule 2: (newcomer key, orphan id) where only that orphan held one of the products that, of every current print,
    only that newcomer holds, and the orphan is of the newcomer's card (its facts already rekeyed through a retired
    card's successor). A product shared across cards carries nothing."""
    holders: dict[int, list[str]] = defaultdict(list)
    for key, f in facts.items():
        for product in f.products:
            holders[product].append(key)
    held_by: dict[int, list[str]] = defaultdict(list)
    for i, f in orphans.items():
        for product in f.products:
            held_by[product].append(i)
    pairs = []
    for key, f in newcomers.items():
        held = {i for product in f.products if holders[product] == [key] for i in held_by.get(product, [])}
        if len(held) == 1 and orphans[next(iter(held))].card == f.card:
            pairs.append((key, held.pop()))
    return pairs


def _by_place(newcomers: Mapping[str, PrintFacts], orphans: Mapping[str, PrintFacts],
              place: Callable[[PrintFacts], tuple]) -> list[tuple[str, str]]:
    """Rules 3 and 4: (newcomer key, orphan id) where they are the only newcomer and the only orphan at a place."""
    new_at: dict[tuple, list[str]] = defaultdict(list)
    old_at: dict[tuple, list[str]] = defaultdict(list)
    for key, f in newcomers.items():
        new_at[place(f)].append(key)
    for i, f in orphans.items():
        old_at[place(f)].append(i)
    return [(keys[0], old_at[at][0]) for at, keys in new_at.items() if len(keys) == 1 and len(old_at.get(at, [])) == 1]


def _settle(pairs: list[tuple[str, str]], newcomers: dict[str, PrintFacts], orphans: dict[str, PrintFacts],
            carried: dict[str, str]) -> None:
    """Give each newcomer its orphan's id, unless another newcomer of the same pass points at that orphan too."""
    claims: dict[str, list[str]] = defaultdict(list)
    for key, i in pairs:
        claims[i].append(key)
    for i, keys in sorted(claims.items()):
        if len(keys) == 1:
            carried[keys[0]] = i
            del newcomers[keys[0]], orphans[i]


def _hand(hand: Mapping[str, str], newcomers: dict[str, PrintFacts], revivable: set[str],
          carried: dict[str, str]) -> None:
    """Rule 5: the retired id a person gave the newcomer's key; one that is not a retired id is ignored (check reports
    it)."""
    for key in [k for k in newcomers if k in hand]:
        if hand[key] in revivable:
            carried[key] = hand[key]
            revivable.discard(hand[key])
            del newcomers[key]


def _successor_places(f: PrintFacts) -> tuple[tuple | None, ...]:
    """Where a retired print looks for its successors, in order, the first non-empty place winning: (set, card,
    number, rarity), (set, card, number), (card, number, rarity, variant) and (card, number) when the number is not
    empty, then (set, card, rarity, variant) for a corrected number. None marks a place the print does not have."""
    numbered = f.number != ""
    return ((f.set, f.card, f.number, f.rarity), (f.set, f.card, f.number),
            (f.card, f.number, f.rarity, f.variant) if numbered else None, (f.card, f.number) if numbered else None,
            (f.set, f.card, f.rarity, f.variant))


def _successor_index(current: list[PrintFacts], carried: Mapping[str, str]) -> tuple[dict[tuple, list[str]], ...]:
    """Ids of the current prints at each place of `_successor_places`, in its order. A live print's non-English
    `languages` numbers are also indexed at places 2 and 3 (`(card, number, rarity, variant)` and `(card, number)`) so
    a retired print folded into a canonical print's `languages` resolves to it automatically."""
    index: tuple[dict[tuple, list[str]], ...] = tuple(defaultdict(list) for _ in range(5))
    for f in current:
        cid = carried[f.key]
        for by_place, at in zip(index, _successor_places(f), strict=True):
            if at is not None:
                by_place[at].append(cid)
        for num in f.language_numbers:
            if num and num != f.number:
                index[2][(f.card, num, f.rarity, f.variant)].append(cid)
                index[3][(f.card, num)].append(cid)
    return index
