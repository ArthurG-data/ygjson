"""Write legality/bans.json from official Konami F&L lists, Yugipedia dated lists and YGOJSON history, or check it,
and evaluate five-state format legality (`legal`, `limited`, `semi_limited`, `banned`, `not_legal`) against
legality/formats.json card-pool rules.

    uv run python tools/legality.py [--check] [--refresh] [--as-of YYYY-MM-DD]

An event says a card's status in a format changed. A status in force on a date is the card's last event on or before
it, and before its first event an eligible card is legal. Stored event statuses are copies allowed: banned 0,
limited 1, semi_limited 2, legal 3. `not_legal` is never stored as an event: it is derived during evaluation from
each format's declarative card pool in legality/formats.json (release market/cutoff, set types, digital games,
playability flags) and each card's metadata.

Build (the default) combines:

  history  dated YGOJSON legality history in tcg, ocg and speed (speed_duel) when .cache/ygojson/cards.json exists
           (source "ygojson"). Existing committed dated events are never rewritten or removed.
  konami   Konami's official TCG (en) and OCG (ja) Forbidden & Limited pages (db.yugioh-card.com), mapped directly by
           identifiers.konamiId (source "konami"), serving as both dated list and authoritative lead source for tcg
           and ocg.
  lists    Yugipedia dated list chains for intermediate tcg/ocg updates (from October 2025 onward), live speed_duel
           updates (from July 2025 onward), the full master_duel chain (from January 2022 onward), and the static
           historical lists for goat (April 2005 Lists) and edison (March 2010 Lists (TCG)) (source "yugipedia").

Events with `effective` already in legality/bans.json are never rewritten or removed. An `inForceBy` event is removed
once dated events give the same status on its date. Events are sorted by numeric card id, format and date.

--check replays committed events to `--as-of` (default today) and compares them with the live lead sources (Konami
official F&L for tcg/ocg, Yugipedia latest lists for speed_duel/master_duel, and static Yugipedia lists for
goat/edison): prints each difference and exits 1 if there is any. Needs no .cache/ygojson.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import json
import re
import sys
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

import konami_db
import pipeline
import sources
import ygjson
import yugipedia

YGOJSON_CARDS = ygjson.ROOT / ".cache" / "ygojson" / "cards.json"
BANS = ygjson.LEGALITY / "bans.json"

EVALUATED_STATUSES: tuple[str, ...] = ("legal", "limited", "semi_limited", "banned", "not_legal")
OCG_REGIONS: frozenset[str] = frozenset({"JP", "KR", "AE", "SC", "TC"})

STATUS = {"forbidden": "banned", "limited": "limited", "semilimited": "semi_limited", "unlimited": "legal",
          "limit1": "limited", "limit2": "semi_limited", "limit3": "legal"}
YGOJSON_FORMATS = {"tcg": "tcg", "ocg": "ocg", "speed": "speed_duel"}
LEAD = {
    "tcg": "konami",
    "ocg": "konami",
    "goat": "yugipedia",
    "edison": "yugipedia",
    "speed_duel": "yugipedia",
    "master_duel": "yugipedia",
}
KONAMI_FORMATS: dict[str, str] = {"tcg": "en", "ocg": "ja"}
FAR_FUTURE = "9999-12-31"

# YGOJSON's exact dates end with these lists; Yugipedia chains fill every list from here onward.
LIST_PAGES: dict[str, tuple[str, str, str]] = {
    "tcg": ("October 2025 Lists (TCG)", "TCG", "Advanced Format"),
    "ocg": ("October 2025 Lists (OCG)", "OCG", "Advanced Format"),
    "speed_duel": ("July 2025 Lists (Speed Duel)", "TCG", "Speed Duel"),
}
# Static historical formats anchored to a single historical list page.
STATIC_LISTS: dict[str, str] = {
    "goat": "April 2005 Lists",
    "edison": "March 2010 Lists (TCG)",
}
MASTER_DUEL_START = "January 2022 Lists (Master Duel)"
_MONTHS = (
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)

Key = tuple[str, str]  # (card id, format id)


# --- event ordering and replay ----------------------------------------------------------------------------------

def event_date(event: Mapping) -> str:
    return event.get("effective") or event["inForceBy"]


def sort_events(events: Iterable[dict]) -> list[dict]:
    """By card id (numeric), format, date. Events of one date keep their order."""
    return sorted(events, key=lambda e: (int(e["card"]), e["format"], event_date(e)))


def current(events: Iterable[dict], as_of: str) -> dict[Key, str]:
    """{(card, format): status} in force on as_of: each card's last event on or before it. A card with no such event
    has no entry (and is legal if eligible for the format's card pool)."""
    out: dict[Key, str] = {}
    for e in sort_events(events):
        if event_date(e) <= as_of:
            out[(e["card"], e["format"])] = e["status"]
    return out


# --- declarative five-state legality evaluator ------------------------------------------------------------------

def earliest_release_date(
    card: Mapping,
    sets_by_id: Mapping[str, Mapping],
    market: str,
    exclude_print_sets: frozenset[str] = frozenset(),
) -> str | None:
    """Earliest release date of `card` in `market` (`tcg` or `ocg`).

    Prefers the minimum `releaseDate` among non-excluded prints in that market so sneak-peek `tcgDate` values (e.g.
    Cybernetic Revolution's 2005-08-06 sneak peek vs 2005-08-17 retail release) and excluded collector promos cannot
    override set release dates. Falls back to `tcgDate`/`ocgDate` only when the card has no non-excluded dated prints
    in that market and is not exclusively printed in `exclude_print_sets`."""
    if market not in ("tcg", "ocg"):
        return None
    dates: list[str] = []
    has_excluded = False
    has_unexcluded = False
    for p in card.get("prints", ()):
        sid = p["set"]
        if market == "tcg" and p.get("region") in OCG_REGIONS:
            continue
        s = sets_by_id.get(sid)
        if s is None or (market == "tcg") == ygjson.is_ocg_set(s):
            continue
        if sid in exclude_print_sets:
            has_excluded = True
            continue
        has_unexcluded = True
        if rd := (s.get("releases") or [{}])[0].get("releaseDate"):
            dates.append(rd)
    if dates:
        return min(dates)
    if has_excluded and not has_unexcluded:
        return None
    return card.get("tcgDate" if market == "tcg" else "ocgDate")


def is_eligible(
    card: Mapping,
    fmt: Mapping,
    sets_by_id: Mapping[str, Mapping],
    as_of: str,
    *,
    has_format_event: bool = False,
) -> bool:
    """Whether `card` belongs to `fmt`'s playable card pool as of `as_of` according to `fmt["pool"]`."""
    pool = fmt.get("pool") or {}
    if card["id"] in (pool.get("excludeCards") or ()):
        return False

    allow_kinds = pool.get("allowKinds") or ("monster", "spell", "trap")
    if card["kind"] not in allow_kinds:
        return False

    if pool.get("requireTournamentLegal", True):
        except_kinds = pool.get("requireTournamentLegalExceptKinds") or ()
        if card["kind"] not in except_kinds and not card.get("isTournamentLegal", False):
            return False

    if set_types := pool.get("setTypes"):
        allowed = set(set_types)
        matching = [
            s for p in card.get("prints", ())
            if (s := sets_by_id.get(p["set"])) is not None and s.get("type") in allowed
        ]
        if not any(
            (rd := (s.get("releases") or [{}])[0].get("releaseDate")) is None or rd <= as_of
            for s in matching
        ):
            return False

    if game := pool.get("game"):
        if game not in (card.get("games") or ()) and not has_format_event:
            return False

    if market := pool.get("market"):
        exclude = frozenset(pool.get("excludePrintSets") or ())
        rel = earliest_release_date(card, sets_by_id, market, exclude)
        if rel is None:
            return False
        cutoff = pool.get("releaseCutoff")
        limit = min(cutoff, as_of) if cutoff else as_of
        if rel > limit:
            return False

    return True


def evaluate_card(
    card: Mapping,
    formats: Sequence[Mapping],
    sets_by_id: Mapping[str, Mapping],
    replay: Mapping[Key, str],
    as_of: str,
) -> dict[str, str]:
    """Evaluated `{format_id: status}` for `card` across every format in `formats` as of `as_of`."""
    cid = card["id"]
    out: dict[str, str] = {}
    for fmt in formats:
        fid = fmt["id"]
        base_fid = fmt.get("derivesFrom", fid)
        if not is_eligible(card, fmt, sets_by_id, as_of, has_format_event=(cid, base_fid) in replay):
            out[fid] = "not_legal"
            continue
        raw = replay.get((cid, base_fid), "legal")
        status_map = fmt.get("statusMap") or {}
        out[fid] = status_map.get(raw, raw)
    return out


def evaluate_all(
    cards: Iterable[Mapping],
    sets: Iterable[Mapping],
    formats: Sequence[Mapping],
    events: Iterable[dict],
    as_of: str = FAR_FUTURE,
) -> dict[str, dict[str, str]]:
    """Evaluated `{card_id: {format_id: status}}` for every card as of `as_of`."""
    sets_by_id = {s["id"]: s for s in sets}
    replay = current(events, as_of)
    return {c["id"]: evaluate_card(c, formats, sets_by_id, replay, as_of) for c in cards}


# --- source adapters --------------------------------------------------------------------------------------------

def ygojson_ids(files: Mapping[str, dict]) -> dict[str, str]:
    """{YGOJSON card uuid: our card id}."""
    return {c["identifiers"]["ygojsonId"]: c["id"] for body in files.values() for c in body["cards"]
            if "ygojsonId" in c.get("identifiers", {})}


def konami_ids(files: Mapping[str, dict]) -> dict[int, str]:
    """{Konami cid: our card id}."""
    return {c["identifiers"]["konamiId"]: c["id"] for body in files.values() for c in body["cards"]
            if "konamiId" in c.get("identifiers", {})}


def history_events(ygojson_cards: list[dict], ids: Mapping[str, str]) -> list[dict]:
    """One event per dated history entry of every YGOJSON card we have, in tcg, ocg and speed."""
    out = []
    for c in ygojson_cards:
        card = ids.get(c["id"])
        if card is None:
            continue
        for fmt, body in (c.get("legality") or {}).items():
            if fmt not in YGOJSON_FORMATS:
                continue
            for h in body.get("history", []):
                if h["legality"] in STATUS:
                    out.append({"card": card, "format": YGOJSON_FORMATS[fmt], "status": STATUS[h["legality"]],
                                "effective": h["date"], "source": "ygojson"})
    return out


def konami_statuses(
    fl: konami_db.ForbiddenLimited, by_konami_id: Mapping[int, str]
) -> tuple[dict[str, str], list[int]]:
    """({card id: status}, unmapped Konami cids) from an official Konami ForbiddenLimited snapshot."""
    statuses: dict[str, str] = {}
    missing: list[int] = []
    for status, cids in (("banned", fl.forbidden), ("limited", fl.limited), ("semi_limited", fl.semi_limited)):
        for cid in cids:
            card = by_konami_id.get(cid)
            if card is None:
                missing.append(cid)
            else:
                statuses[card] = status
    return statuses, missing


def list_lead_status(
    fmt: str, statuses: Mapping[str, str], card_ids: Iterable[str], *, complete: bool
) -> dict[Key, str]:
    """Build lead statuses for `fmt` from a parsed list snapshot. When `complete` is True, every card not in
    `statuses` is explicitly `legal`; when False (unmatched names/cids), only matched cards are emitted."""
    out: dict[Key, str] = {(card, fmt): status for card, status in statuses.items()}
    if complete:
        for card in card_ids:
            out.setdefault((card, fmt), "legal")
    return out


def _name_key(name: str) -> str:
    """A name without case, spaces and punctuation: Yugipedia writes "Maliss P Dormouse" for "Maliss <P> Dormouse"."""
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", name).casefold())


def ids_by_name(files: Mapping[str, dict]) -> dict[str, str | None]:
    """{name key: card id}, with None for a key two cards share."""
    out: dict[str, str | None] = {}
    for body in files.values():
        for c in body["cards"]:
            key = _name_key(c["name"])
            out[key] = None if key in out and out[key] != c["id"] else c["id"]
    return out


def list_statuses(named: Mapping[str, str], ids: Mapping[str, str | None]) -> tuple[dict[str, str], list[str]]:
    """({card id: status}, the names that match no card or more than one) for a list's {card name: status}."""
    statuses, unmatched = {}, []
    for name, status in named.items():
        card = ids.get(_name_key(name))
        if card is None:
            unmatched.append(name)
        else:
            statuses[card] = status
    return statuses, unmatched


# --- merge and check --------------------------------------------------------------------------------------------

def list_events(lists: Sequence[dict], dated: list[dict], today: str) -> list[dict]:
    """One event per card each list moves, oldest list first, comparing with `dated` and the events before it. A list
    is {format, date, statuses: {card id: status}, complete, [source]}. A card it leaves out is legal only when
    `complete`, which says every entry on the list matched a card."""
    out: list[dict] = []
    ordered = sorted(
        lists,
        key=lambda entry: (entry["format"], entry["date"], 0 if entry.get("source") == "konami" else 1),
    )
    for item in ordered:
        if item["date"] > today:
            continue
        fmt = item["format"]
        src = item.get("source", "yugipedia")
        before = {card: s for (card, f), s in current(dated + out, item["date"]).items() if f == fmt}
        cards = before.keys() | item["statuses"].keys() if item["complete"] else item["statuses"].keys()
        for card in sorted(cards, key=int):
            status = item["statuses"].get(card, "legal")
            if before.get(card, "legal") != status:
                out.append({"card": card, "format": fmt, "status": status, "effective": item["date"], "source": src})
    return out


def merge(existing: list[dict], history: list[dict], lead: Mapping[Key, str], today: str,
          lists: Sequence[dict] = ()) -> tuple[list[dict], list[dict]]:
    """(all events sorted, the events added). Existing dated events are kept as they are. A history or list event is
    added unless the card, format and date already have one. An existing inForceBy event is dropped when the dated
    events give the same status on its date, or when it says legal and the lead no longer states the card. A lead status
    that differs from the last event is added with inForceBy today."""
    seen = {(e["card"], e["format"], e["effective"]) for e in existing if "effective" in e}
    new = [e for e in history if (e["card"], e["format"], e["effective"]) not in seen]
    dated = [e for e in existing if "effective" in e] + new
    seen |= {(e["card"], e["format"], e["effective"]) for e in new}
    listed = [e for e in list_events(list(lists), dated, today) if (e["card"], e["format"], e["effective"]) not in seen]
    new += listed
    dated += listed
    unexplained = [e for e in existing if "inForceBy" in e
                   and (e["status"] != "legal" or (e["card"], e["format"]) in lead)
                   and current(dated, e["inForceBy"]).get((e["card"], e["format"]), "legal") != e["status"]]
    existing = [e for e in existing if "effective" in e] + unexplained
    events = sort_events(existing + new)
    last = current(events, FAR_FUTURE)
    for (card, fmt), status in sorted(lead.items(), key=lambda kv: (int(kv[0][0]), kv[0][1])):
        if last.get((card, fmt), "legal") != status:
            new.append({"card": card, "format": fmt, "status": status, "inForceBy": today, "source": LEAD[fmt]})
    return sort_events(existing + new), sort_events(new)


def check(events: list[dict], lead: Mapping[Key, str], as_of: str) -> list[str]:
    """One message per (card, format) whose replayed status is not the lead source's."""
    replay = current(events, as_of)
    return [f"card {card} {fmt}: events say {replay.get((card, fmt), 'legal')}, {LEAD[fmt]} says {status}"
            for (card, fmt), status in sorted(lead.items(), key=lambda kv: (int(kv[0][0]), kv[0][1]))
            if replay.get((card, fmt), "legal") != status]


# --- CLI loaders ------------------------------------------------------------------------------------------------

def _load_ygojson() -> list[dict] | None:
    return json.loads(YGOJSON_CARDS.read_text(encoding="utf-8")) if YGOJSON_CARDS.exists() else None


def _read_konami_lists(
    by_konami_id: Mapping[int, str], card_ids: set[str], as_of: str, *, refresh: bool
) -> tuple[list[dict], dict[Key, str], list[str]]:
    """Fetch official Konami TCG (en) and OCG (ja) F&L lists, returning (dated_lists, lead_statuses, missing_notes)."""
    lists: list[dict] = []
    lead: dict[Key, str] = {}
    missing_notes: list[str] = []
    for fmt, loc in KONAMI_FORMATS.items():
        fl = konami_db.fetch_forbidden_limited(loc, refresh=refresh)
        if fl.effective_date is None:
            raise ValueError(f"konami_db [{loc}]: forbidden_limited page had no effective date")
        if fl.effective_date > as_of:
            in_force = [d for d in fl.available_dates if d <= as_of]
            if not in_force:
                continue
            fl = konami_db.fetch_forbidden_limited(loc, date=max(in_force), refresh=refresh)
            if fl.effective_date is None:
                continue
        statuses, missing = konami_statuses(fl, by_konami_id)
        complete = not missing
        print(f"{fmt} konami official list effective {fl.effective_date} ({len(statuses)} restricted)")
        lists.append({
            "format": fmt,
            "date": fl.effective_date,
            "statuses": statuses,
            "complete": complete,
            "source": "konami",
        })
        lead.update(list_lead_status(fmt, statuses, card_ids, complete=complete))
        for cid in missing:
            missing_notes.append(f"konami:{loc}:{cid}")
    return lists, lead, missing_notes


def _master_duel_check_start(existing: Iterable[dict]) -> str | None:
    """Recent Master Duel list page title derived from the latest committed master_duel event, so --check stays fast
    on a cold cache without hardcoding a month."""
    dates = [event_date(e) for e in existing if e.get("format") == "master_duel"]
    if not dates:
        return None
    latest = datetime.date.fromisoformat(max(dates))
    return f"{_MONTHS[latest.month]} {latest.year} Lists (Master Duel)"


def _read_yugipedia_lists(
    files: Mapping[str, dict],
    card_ids: set[str],
    as_of: str,
    *,
    check_only: bool = False,
    md_check_start: str | None = None,
) -> tuple[list[dict], dict[Key, str], list[str]]:
    """Read Yugipedia list chains and static lists. In `check_only` mode, only fetches live lead lists (speed_duel,
    master_duel from its recent anchor, and static goat/edison) so `--check` stays fast on a cold cache."""
    ids = ids_by_name(files)
    lists: list[dict] = []
    lead: dict[Key, str] = {}
    unmatched: set[str] = set()

    # Static historical formats (GOAT, Edison)
    for fmt, title in STATIC_LISTS.items():
        page = yugipedia.page_by_title(title)
        parsed = yugipedia.limitation_list(yugipedia.wikitext(page)) if page else None
        if parsed is None:
            raise ValueError(f"{title}: could not parse static limitation list for {fmt}")
        statuses, missing = list_statuses(parsed["statuses"], ids)
        complete = not missing
        restricted = sum(1 for s in statuses.values() if s != "legal")
        print(f"{fmt} static list effective {parsed['date']} ({restricted} restricted)")
        lists.append({"format": fmt, "date": parsed["date"], "statuses": statuses, "complete": complete,
                      "source": "yugipedia"})
        if parsed["date"] <= as_of:
            lead.update(list_lead_status(fmt, statuses, card_ids, complete=complete))
        unmatched.update(missing)

    # Dynamic {{Limitation list}} chains (TCG/OCG intermediate history in full mode; Speed Duel always)
    chain_formats = ("speed_duel",) if check_only else tuple(LIST_PAGES)
    for fmt in chain_formats:
        title, medium, format_name = LIST_PAGES[fmt]
        read = yugipedia.limitation_lists(title, medium, format_name=format_name)
        print(f"{fmt} lists read through {read[-1]['date']}")
        last_in_force: tuple[dict[str, str], bool] | None = None
        for item in read:
            statuses, missing = list_statuses(item["statuses"], ids)
            complete = not missing
            lists.append({"format": fmt, "date": item["date"], "statuses": statuses, "complete": complete,
                          "source": "yugipedia"})
            unmatched.update(missing)
            if item["date"] <= as_of:
                last_in_force = (statuses, complete)
        if fmt == "speed_duel" and last_in_force is not None:
            lead.update(list_lead_status(fmt, last_in_force[0], card_ids, complete=last_in_force[1]))

    # Master Duel chain
    md_read: list[dict] | None = None
    if check_only and md_check_start:
        try:
            md_read = yugipedia.master_duel_lists(md_check_start)
        except ValueError:
            md_read = None
    if md_read is None:
        md_read = yugipedia.master_duel_lists(MASTER_DUEL_START)
    print(f"master_duel lists read through {md_read[-1]['date']} ({len(md_read)} lists)")
    md_last: tuple[dict[str, str], bool] | None = None
    for item in md_read:
        statuses, missing = list_statuses(item["statuses"], ids)
        complete = not missing
        lists.append({"format": "master_duel", "date": item["date"], "statuses": statuses, "complete": complete,
                      "source": "yugipedia"})
        unmatched.update(missing)
        if item["date"] <= as_of:
            md_last = (statuses, complete)
    if md_last is not None:
        lead.update(list_lead_status("master_duel", md_last[0], card_ids, complete=md_last[1]))

    return lists, lead, sorted(unmatched)


def _counts(events: list[dict]) -> None:
    print(f"{len(events)} events")
    print("by format: " + ", ".join(f"{k} {v}"
                                    for k, v in sorted(collections.Counter(e["format"] for e in events).items())))
    print("by status: " + ", ".join(f"{k} {v}"
                                    for k, v in sorted(collections.Counter(e["status"] for e in events).items())))


def record_yugipedia_source(pages_read: dict, *, root: Path = ygjson.ROOT, state_path: Path | None = None) -> None:
    """Update sources.json's yugipedia snapshot while keeping a clean pipeline.py --from state valid."""
    state_file = state_path or (root / ".cache" / "pipeline.json")
    state = pipeline.load_state(state_file)
    was_clean = isinstance(state.get("completed"), str) and state.get("outputs") == pipeline.outputs_hash(root)
    sources.record("yugipedia", pages_read, root / "sources.json")
    if was_clean:
        pipeline.save_state(state["completed"], state_file, root)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true",
                    help="compare committed events with the live lead sources; exit 1 on a difference")
    ap.add_argument("--refresh", action="store_true", help="re-download Konami official F&L pages")
    ap.add_argument("--as-of", default=datetime.date.today().isoformat(),
                    help="the date to replay to, and to stamp new events with")
    args = ap.parse_args()

    files = ygjson.load_cards()
    card_ids = {c["id"] for body in files.values() for c in body["cards"]}
    by_konami_id = konami_ids(files)
    existing = ygjson.load_legality()["events"]

    k_lists, k_lead, k_missing = _read_konami_lists(
        by_konami_id, card_ids, args.as_of, refresh=args.refresh or args.check
    )
    y_lists, y_lead, y_missing = _read_yugipedia_lists(
        files, card_ids, args.as_of, check_only=args.check, md_check_start=_master_duel_check_start(existing)
    )
    lead = {**y_lead, **k_lead}
    unmatched = sorted([*k_missing, *y_missing])

    if args.check:
        problems = check(existing, lead, args.as_of)
        for p in problems:
            print(p)
        _counts(existing)
        if unmatched:
            print(f"{len(unmatched)} list entries match no single card: " + ", ".join(unmatched))
        print(f"{len(problems)} differences from the lead sources on {args.as_of}")
        sys.exit(1 if problems else 0)

    ygojson_cards = _load_ygojson()
    history = history_events(ygojson_cards, ygojson_ids(files)) if ygojson_cards else []
    events, new = merge(existing, history, lead, args.as_of, [*k_lists, *y_lists])
    errors = ygjson.validate(ygjson.load_sets(), ygjson.load_eras(), files, ygjson.load_archetypes(),
                             ygjson.load_sealed(), {"formats": ygjson.load_legality()["formats"], "events": events})
    if errors:
        sys.exit("refusing to write:\n" + "\n".join(errors[:20]))
    ygjson.save_json(BANS, {"events": events})
    if (pages_read := sources.yugipedia(yugipedia.DEFAULT_CACHE)) is not None:
        record_yugipedia_source(pages_read)
    _counts(events)
    print(f"{len(new)} new today, {len(existing) + len(new) - len(events)} undated rows replaced")
    if unmatched:
        print(f"{len(unmatched)} list entries match no single card: " + ", ".join(unmatched))
    if new:
        print("new by source: " + ", ".join(f"{k} {v}"
                                            for k, v in sorted(collections.Counter(e["source"] for e in new).items())))


if __name__ == "__main__":
    main()
