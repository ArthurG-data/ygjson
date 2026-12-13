import pytest

import legality

CARD, OTHER = "46986414", "89631139"


def event(card=CARD, fmt="tcg", status="limited", **kw):
    return {"card": card, "format": fmt, "status": status, "source": "ygojson", **({"effective": "2005-03-01"} | kw)}


def ygojson_card(uuid, **formats):
    return {"id": uuid, "legality": {f: {"current": cur, "history": [{"legality": s, "date": d} for s, d in hist]}
                                     for f, (cur, hist) in formats.items()}}


IDS = {"uuid-1": CARD, "uuid-2": OTHER}


def test_each_dated_history_entry_becomes_an_event():
    cards = [ygojson_card("uuid-1", tcg=("unlimited", [("forbidden", "2005-03-01"), ("limited", "2010-03-01"),
                                                       ("unlimited", "2012-03-01")]),
                          ocg=("semilimited", [("semilimited", "2008-09-01")]),
                          speed=("limit2", [("limit1", "2020-01-01"), ("limit2", "2021-01-01")])),
             ygojson_card("uuid-9", tcg=("forbidden", [("forbidden", "2005-03-01")]))]  # not one of ours
    events = legality.history_events(cards, IDS)
    assert [(e["format"], e["status"], e["effective"]) for e in sorted(events, key=lambda e: (e["format"], e["effective"]))] == [
        ("ocg", "semi_limited", "2008-09-01"), ("speed_duel", "limited", "2020-01-01"),
        ("speed_duel", "semi_limited", "2021-01-01"), ("tcg", "banned", "2005-03-01"), ("tcg", "limited", "2010-03-01"),
        ("tcg", "legal", "2012-03-01")]
    assert {e["card"] for e in events} == {CARD} and {e["source"] for e in events} == {"ygojson"}


def test_statuses_that_are_not_copies_allowed_make_no_event():
    cards = [ygojson_card("uuid-1", tcg=("unreleased", [("unreleased", "2005-03-01")]), speed=("limit3", [("limit3", "2020-01-01")]))]
    assert [(e["format"], e["status"]) for e in legality.history_events(cards, IDS)] == [("speed_duel", "legal")]


def test_konami_statuses_maps_by_konami_id_and_tracks_missing():
    import konami_db
    fl = konami_db.ForbiddenLimited(
        locale="en", effective_date="2026-10-19", available_dates=("2026-10-19",),
        forbidden=(4041, 99999), limited=(4007,), semi_limited=(),
    )
    statuses, missing = legality.konami_statuses(fl, {4041: CARD, 4007: OTHER})
    assert statuses == {CARD: "banned", OTHER: "limited"}
    assert missing == [99999]


def test_list_lead_status_defaults_unlisted_to_legal_only_when_complete():
    assert legality.list_lead_status("tcg", {CARD: "banned"}, {CARD, OTHER}, complete=True) == {
        (CARD, "tcg"): "banned", (OTHER, "tcg"): "legal"
    }
    assert legality.list_lead_status("speed_duel", {CARD: "limited"}, {CARD, OTHER}, complete=False) == {
        (CARD, "speed_duel"): "limited"
    }


def test_current_status_that_differs_from_the_last_event_gets_an_in_force_by_event():
    history = [event(status="banned"), event(status="limited", effective="2010-03-01")]
    lead = {(CARD, "tcg"): "semi_limited", (OTHER, "tcg"): "legal", (CARD, "speed_duel"): "limited"}
    events, new = legality.merge([], history, lead, "2026-10-28")
    added = [e for e in events if "inForceBy" in e]
    assert added == [{"card": CARD, "format": "speed_duel", "status": "limited", "inForceBy": "2026-10-28", "source": "yugipedia"},
                     {"card": CARD, "format": "tcg", "status": "semi_limited", "inForceBy": "2026-10-28", "source": "konami"}]
    assert (OTHER, "tcg") not in {(e["card"], e["format"]) for e in events}  # legal with no events needs none


def test_a_current_status_equal_to_the_last_event_adds_nothing():
    events, new = legality.merge([], [event(status="banned")], {(CARD, "tcg"): "banned"}, "2026-10-28")
    assert len(events) == 1 and len(new) == 1 and "effective" in events[0]


def test_a_card_whose_events_end_legal_is_not_given_a_legal_event_again():
    history = [event(status="banned"), event(status="legal", effective="2012-03-01")]
    events, new = legality.merge([], history, {(CARD, "tcg"): "legal"}, "2026-10-28")
    assert len(new) == 2


def test_existing_events_are_never_rewritten_or_removed():
    kept = event(status="banned", effective="2005-03-01")
    seen = event(fmt="goat", status="limited", effective=None)
    del seen["effective"]
    seen["inForceBy"] = "2026-01-01"
    history = [event(status="limited", effective="2005-03-01"), event(status="legal", effective="2012-03-01")]
    events, new = legality.merge([kept, seen], history, {(CARD, "goat"): "limited"}, "2026-10-28")
    assert kept in events and seen in events
    assert [e["status"] for e in events if e["format"] == "tcg"] == ["banned", "legal"]  # the 2005 history entry was not added
    assert new == [event(status="legal", effective="2012-03-01")]
    assert not [e for e in events if e.get("inForceBy") == "2026-10-28"]  # goat's status was already recorded on 2026-01-01


def test_a_second_run_changes_nothing():
    history = [event(status="banned"), event(status="limited", effective="2010-03-01")]
    lead = {(CARD, "tcg"): "legal"}
    first, _ = legality.merge([], history, lead, "2026-10-28")
    second, new = legality.merge(first, history, lead, "2026-11-30")
    assert second == first and new == []


def test_events_sort_by_numeric_card_id_then_format_then_date():
    events = [event("100", "tcg", effective="2010-01-01"), event("20", "tcg", effective="2012-01-01"),
              event("20", "ocg", effective="2015-01-01"), event("20", "tcg", effective="2011-01-01")]
    assert [(e["card"], e["format"], e["effective"]) for e in legality.sort_events(events)] == [
        ("20", "ocg", "2015-01-01"), ("20", "tcg", "2011-01-01"), ("20", "tcg", "2012-01-01"), ("100", "tcg", "2010-01-01")]


def test_current_replays_events_up_to_a_date():
    events = [event(status="banned", effective="2005-03-01"), event(status="limited", effective="2010-03-01"),
              event(fmt="goat", status="banned", inForceBy="2026-10-28", effective=None)]
    del events[2]["effective"]
    assert legality.current(events, "2004-01-01") == {}
    assert legality.current(events, "2005-03-01") == {(CARD, "tcg"): "banned"}
    assert legality.current(events, "2026-10-27") == {(CARD, "tcg"): "limited"}
    assert legality.current(events, "2026-10-28") == {(CARD, "tcg"): "limited", (CARD, "goat"): "banned"}


def test_check_reports_each_difference_and_nothing_when_they_agree():
    events = [event(status="banned"), event(status="legal", effective="2012-03-01")]
    lead = {(CARD, "tcg"): "legal", (CARD, "ocg"): "legal", (OTHER, "tcg"): "limited"}
    assert legality.check(events, lead, "2026-10-28") == [f"card {OTHER} tcg: events say legal, konami says limited"]
    assert legality.check(events, {(CARD, "tcg"): "banned"}, "2011-01-01") == []
    assert legality.check(events, {(CARD, "speed_duel"): "limited"}, "2026-10-28") == [
        f"card {CARD} speed_duel: events say legal, yugipedia says limited"]


def run_check(monkeypatch, capsys, events, konami_lead):
    cards = {"046": {"cards": [{"id": CARD, "name": "Dark Magician", "identifiers": {"konamiId": 4041}}]}}
    monkeypatch.setattr(legality.ygjson, "load_cards", lambda: cards)
    monkeypatch.setattr(legality.ygjson, "load_legality", lambda: {"formats": [], "events": events})
    monkeypatch.setattr(legality, "_read_konami_lists", lambda *a, **kw: ([], konami_lead, []))
    monkeypatch.setattr(legality, "_read_yugipedia_lists", lambda *a, **kw: ([], {}, []))
    monkeypatch.setattr("sys.argv", ["legality.py", "--check", "--as-of", "2026-10-28"])
    with pytest.raises(SystemExit) as e:
        legality.main()
    return e.value.code, capsys.readouterr().out


def test_check_exits_1_on_a_difference_and_0_without(monkeypatch, capsys):
    events = [event(status="banned")]
    code, out = run_check(monkeypatch, capsys, events, {(CARD, "tcg"): "banned"})
    assert code == 0 and "0 differences" in out
    code, out = run_check(monkeypatch, capsys, events, {(CARD, "tcg"): "limited"})
    assert code == 1 and f"card {CARD} tcg: events say banned, konami says limited" in out


# --- dated lists ------------------------------------------------------------------------------------------------

def dated_list(date, statuses, fmt="tcg", complete=True):
    return {"format": fmt, "date": date, "statuses": statuses, "complete": complete}


def undated(card=CARD, fmt="tcg", status="limited", when="2026-10-28"):
    return {"card": card, "format": fmt, "status": status, "inForceBy": when, "source": "ygoprodeck"}


def test_a_list_makes_an_event_on_its_date_only_for_a_card_it_moves():
    before = [event(CARD, status="banned", effective="2025-10-27"), event(OTHER, status="limited", effective="2025-10-27")]
    got = legality.list_events([dated_list("2026-02-02", {CARD: "banned", OTHER: "semi_limited"})], before, "2026-11-07")
    assert got == [{"card": OTHER, "format": "tcg", "status": "semi_limited", "effective": "2026-02-02", "source": "yugipedia"}]


def test_a_card_that_leaves_a_list_becomes_legal_on_that_date():
    before = [event(CARD, status="banned", effective="2025-10-27")]
    got = legality.list_events([dated_list("2026-02-02", {OTHER: "limited"})], before, "2026-11-07")
    assert {(e["card"], e["status"], e["effective"]) for e in got} == {(CARD, "legal", "2026-02-02"), (OTHER, "limited", "2026-02-02")}


def test_lists_apply_in_date_order_whatever_order_they_arrive_in():
    lists = [dated_list("2026-05-18", {CARD: "limited"}), dated_list("2026-02-02", {CARD: "banned"})]
    assert [(e["status"], e["effective"]) for e in legality.list_events(lists, [], "2026-11-07")] == [
        ("banned", "2026-02-02"), ("limited", "2026-05-18")]


def test_a_list_reads_only_its_own_format():
    before = [event(CARD, fmt="ocg", status="banned", effective="2025-10-01")]
    got = legality.list_events([dated_list("2026-02-02", {OTHER: "limited"})], before, "2026-11-07")
    assert [e["card"] for e in got] == [OTHER]


def test_a_list_that_starts_after_today_makes_no_event_yet():
    assert legality.list_events([dated_list("2026-12-01", {CARD: "banned"})], [], "2026-11-07") == []
    assert len(legality.list_events([dated_list("2026-11-07", {CARD: "banned"})], [], "2026-11-07")) == 1


def test_an_undated_row_a_list_explains_is_replaced_by_the_dated_event():
    lists = [dated_list("2026-09-21", {CARD: "limited"})]
    events, new = legality.merge([undated(status="limited")], [], {(CARD, "tcg"): "limited"}, "2026-11-07", lists)
    assert events == [{"card": CARD, "format": "tcg", "status": "limited", "effective": "2026-09-21", "source": "yugipedia"}]
    assert new == events


def test_an_undated_row_the_lists_contradict_stays():
    row = undated(status="banned")
    lists = [dated_list("2026-09-21", {CARD: "limited"})]
    events, _ = legality.merge([row], [], {(CARD, "tcg"): "banned"}, "2026-11-07", lists)
    assert row in events
    assert legality.current(events, "2026-11-07")[(CARD, "tcg")] == "banned"


def test_a_goat_row_stays_when_lists_cover_other_formats():
    row = undated(fmt="goat", status="limited")
    lists = [dated_list("2026-09-21", {OTHER: "limited"})]
    events, _ = legality.merge([row], [], {(CARD, "goat"): "limited"}, "2026-11-07", lists)
    assert row in events


def test_dated_events_stay_when_a_list_disagrees_on_the_same_date():
    # AutoMana keys a row on card, format and date, so a second event on the date would fail its load.
    kept = event(status="semi_limited", effective="2026-09-21")
    events, new = legality.merge([kept], [], {}, "2026-11-07", [dated_list("2026-09-21", {CARD: "limited"})])
    assert events == [kept] and new == []


def test_a_list_that_arrives_after_the_fallback_row_replaces_it():
    lead = {(CARD, "tcg"): "banned"}
    first, _ = legality.merge([], [], lead, "2026-10-20")
    assert [e.get("inForceBy") for e in first] == ["2026-10-20"]
    second, _ = legality.merge(first, [], lead, "2026-11-07", [dated_list("2026-10-19", {CARD: "banned"})])
    assert second == [{"card": CARD, "format": "tcg", "status": "banned", "effective": "2026-10-19", "source": "yugipedia"}]


def test_a_second_run_with_lists_changes_nothing():
    lists = [dated_list("2026-02-02", {CARD: "banned"}), dated_list("2026-09-21", {OTHER: "limited"})]
    lead = {(CARD, "tcg"): "legal", (OTHER, "tcg"): "limited"}
    first, _ = legality.merge([], [], lead, "2026-11-07", lists)
    second, new = legality.merge(first, [], lead, "2026-11-30", lists)
    assert second == first and new == []


def test_list_names_match_past_punctuation_and_case():
    files = {"a": {"cards": [{"id": "1", "name": "Maliss <P> Dormouse"}, {"id": "2", "name": "Morphing Jar #2"},
                             {"id": "3", "name": "Droll & Lock Bird"}]}}
    statuses, unmatched = legality.list_statuses(
        {"Maliss P Dormouse": "banned", "morphing jar 2": "limited", "Droll & Lock Bird": "limited", "Not Ours": "banned"},
        legality.ids_by_name(files))
    assert statuses == {"1": "banned", "2": "limited", "3": "limited"}
    assert unmatched == ["Not Ours"]


def test_a_name_two_cards_share_matches_neither():
    files = {"a": {"cards": [{"id": "1", "name": "Same-Name"}, {"id": "2", "name": "Same Name"}]}}
    statuses, unmatched = legality.list_statuses({"Same Name": "banned"}, legality.ids_by_name(files))
    assert statuses == {} and unmatched == ["Same Name"]


def test_read_konami_lists_falls_back_to_in_force_date_when_preannounced(monkeypatch):
    import konami_db
    future_en = konami_db.ForbiddenLimited(
        locale="en", effective_date="2027-01-01", available_dates=("2027-01-01", "2026-10-19"),
        forbidden=(9999,), limited=(), semi_limited=(),
    )
    current_en = konami_db.ForbiddenLimited(
        locale="en", effective_date="2026-10-19", available_dates=("2027-01-01", "2026-10-19"),
        forbidden=(4041,), limited=(), semi_limited=(),
    )
    current_ja = konami_db.ForbiddenLimited(
        locale="ja", effective_date="2026-10-01", available_dates=("2026-10-01",),
        forbidden=(), limited=(4041,), semi_limited=(),
    )
    asked = []

    def fake_fetch(loc, *, date=None, refresh=False):
        asked.append((loc, date))
        if loc == "en":
            return current_en if date == "2026-10-19" else future_en
        return current_ja

    monkeypatch.setattr(legality.konami_db, "fetch_forbidden_limited", fake_fetch)
    lists, lead, missing = legality._read_konami_lists({4041: CARD}, {CARD, OTHER}, "2026-12-13", refresh=False)
    assert asked == [("en", None), ("en", "2026-10-19"), ("ja", None)]
    assert [entry["date"] for entry in lists] == ["2026-10-19", "2026-10-01"]
    assert lead[(CARD, "tcg")] == "banned" and lead[(OTHER, "tcg")] == "legal"
    assert lead[(CARD, "ocg")] == "limited" and lead[(OTHER, "ocg")] == "legal"
    assert missing == []


def test_an_undated_legal_row_goes_when_its_source_no_longer_states_the_card():
    dated = event(status="limited", effective="2026-05-18")
    events, _ = legality.merge([dated, undated(status="legal")], [], {}, "2026-11-07")
    assert events == [dated]
    assert legality.current(events, "2026-11-07")[(CARD, "tcg")] == "limited"


def test_a_list_with_an_unmatched_name_cannot_move_a_card_to_legal_by_leaving_it_out():
    # The card it leaves out may be the name that failed to match.
    before = [event(CARD, status="banned", effective="2025-10-27")]
    got = legality.list_events([dated_list("2026-02-02", {OTHER: "limited"}, complete=False)], before, "2026-11-07")
    assert [(e["card"], e["status"]) for e in got] == [(OTHER, "limited")]


def test_a_list_with_an_unmatched_name_still_moves_the_cards_it_names():
    before = [event(CARD, status="banned", effective="2025-10-27")]
    got = legality.list_events([dated_list("2026-02-02", {CARD: "limited"}, complete=False)], before, "2026-11-07")
    assert [(e["card"], e["status"]) for e in got] == [(CARD, "limited")]


def test_an_undated_restriction_stays_when_its_source_goes_silent():
    row = undated(status="banned")
    events, _ = legality.merge([row], [], {}, "2026-11-07")
    assert events == [row]


def test_konami_source_takes_precedence_over_yugipedia_on_same_date():
    lists = [
        {"format": "tcg", "date": "2026-10-19", "statuses": {CARD: "banned"}, "complete": True, "source": "yugipedia"},
        {"format": "tcg", "date": "2026-10-19", "statuses": {CARD: "banned"}, "complete": True, "source": "konami"},
    ]
    got = legality.list_events(lists, [], "2026-12-13")
    assert got == [{"card": CARD, "format": "tcg", "status": "banned", "effective": "2026-10-19", "source": "konami"}]


# --- five-state declarative evaluator ---------------------------------------------------------------------------

def _mk_card(cid, *, kind="monster", tl=True, mw=False, phys=True, games=("paper",),
             tcg_date=None, ocg_date=None, prints=()):
    c = {"id": cid, "kind": kind, "isTournamentLegal": tl, "isMatchWinner": mw, "isPhysical": phys,
         "games": list(games), "prints": list(prints)}
    if tcg_date:
        c["tcgDate"] = tcg_date
    if ocg_date:
        c["ocgDate"] = ocg_date
    return c


def test_evaluate_all_handles_pools_cutoffs_exclusions_traditional_skills_and_digital():
    sets = [
        {"id": "lob", "market": "tcg", "type": "booster", "releases": [{"language": "en", "releaseDate": "2002-03-08"}]},
        {"id": "gbi", "market": "tcg", "type": "promo", "releases": [{"language": "en", "releaseDate": "2003-04-17"}]},
        {"id": "crv", "market": "tcg", "type": "booster", "releases": [{"language": "en", "releaseDate": "2005-08-17"}]},
        {"id": "sbcb", "market": "tcg", "type": "speed_duel", "releases": [{"language": "en", "releaseDate": "2020-11-26"}]},
        {"id": "phni-jp", "market": "ocg", "type": "booster", "releases": [{"language": "ja", "releaseDate": "2023-10-28"}]},
    ]
    formats = [
        {"id": "tcg", "pool": {"market": "tcg", "requireTournamentLegal": True}},
        {"id": "ocg", "pool": {"market": "ocg", "requireTournamentLegal": True}},
        {"id": "traditional", "derivesFrom": "tcg", "statusMap": {"banned": "limited"},
         "pool": {"market": "tcg", "requireTournamentLegal": True}},
        {"id": "goat", "pool": {"market": "tcg", "releaseCutoff": "2005-08-16", "excludePrintSets": ["gbi"],
                                "excludeCards": ["9"], "requireTournamentLegal": True}},
        {"id": "speed_duel", "pool": {"allowKinds": ["monster", "spell", "trap", "skill"],
                                      "requireTournamentLegal": True, "requireTournamentLegalExceptKinds": ["skill"],
                                      "setTypes": ["speed_duel"]}},
        {"id": "master_duel", "pool": {"game": "master_duel", "requireTournamentLegal": True}},
    ]
    cards = [
        # 1: Released in 2002 TCG, banned in TCG, limited in GOAT, printed in Speed Duel, in Master Duel
        _mk_card("1", tcg_date="2002-03-08", ocg_date="1999-05-01", games=("paper", "master_duel"),
                 prints=[{"set": "lob"}, {"set": "sbcb"}]),
        # 2: Only printed in excluded 2003 promo set — tcgDate must NOT bypass excludePrintSets!
        _mk_card("2", tcg_date="2003-04-17", prints=[{"set": "gbi"}]),
        # 3: Future-dated TCG preview (> as_of)
        _mk_card("3", tcg_date="2027-01-28", ocg_date="2026-07-01"),
        # 4: Non-tournament-legal Match Winner
        _mk_card("4", tl=False, mw=True, tcg_date="2005-01-01", ocg_date="2005-01-01"),
        # 5: Speed Duel Skill Card (isTournamentLegal=False, but legal in speed_duel!)
        _mk_card("5", kind="skill", tl=False, tcg_date="2020-11-26", prints=[{"set": "sbcb"}]),
        # 6: OCG-only card
        _mk_card("6", ocg_date="2023-10-28", prints=[{"set": "phni-jp"}]),
        # 7: Token (never legal anywhere)
        _mk_card("7", kind="token", tl=False, tcg_date="2002-03-08", prints=[{"set": "lob"}, {"set": "sbcb"}]),
        # 8: CRV-style sneak peek tcgDate (2005-08-06) before retail release (2005-08-17) -> not_legal in GOAT
        _mk_card("8", tcg_date="2005-08-06", prints=[{"set": "crv"}]),
        # 9: Explicitly excluded by pool.excludeCards despite legal-era print
        _mk_card("9", tcg_date="2002-03-08", prints=[{"set": "lob"}]),
    ]
    events = [
        {"card": "1", "format": "tcg", "status": "banned", "effective": "2005-10-01", "source": "ygojson"},
        {"card": "1", "format": "goat", "status": "limited", "effective": "2005-04-01", "source": "yugipedia"},
        {"card": "5", "format": "speed_duel", "status": "limited", "effective": "2026-07-10", "source": "yugipedia"},
    ]
    got = legality.evaluate_all(cards, sets, formats, events, as_of="2026-12-13")
    assert got["1"] == {"tcg": "banned", "ocg": "legal", "traditional": "limited", "goat": "limited",
                        "speed_duel": "legal", "master_duel": "legal"}
    assert got["2"] == {"tcg": "legal", "ocg": "not_legal", "traditional": "legal", "goat": "not_legal",
                        "speed_duel": "not_legal", "master_duel": "not_legal"}
    assert got["3"]["tcg"] == "not_legal" and got["3"]["traditional"] == "not_legal" and got["3"]["ocg"] == "legal"
    assert set(got["4"].values()) == {"not_legal"}
    assert got["5"] == {"tcg": "not_legal", "ocg": "not_legal", "traditional": "not_legal", "goat": "not_legal",
                        "speed_duel": "limited", "master_duel": "not_legal"}
    assert got["6"] == {"tcg": "not_legal", "ocg": "legal", "traditional": "not_legal", "goat": "not_legal",
                        "speed_duel": "not_legal", "master_duel": "not_legal"}
    assert set(got["7"].values()) == {"not_legal"}
    assert got["8"]["goat"] == "not_legal" and got["8"]["tcg"] == "legal"
    assert got["9"]["goat"] == "not_legal" and got["9"]["tcg"] == "legal"

    # Historical as_of respects Speed Duel set releaseDate
    early = legality.evaluate_all(cards, sets, formats, events, as_of="2019-01-01")
    assert early["1"]["speed_duel"] == "not_legal" and early["5"]["speed_duel"] == "not_legal"


def test_master_duel_check_start_derives_latest_month():
    assert legality._master_duel_check_start([]) is None
    assert legality._master_duel_check_start([
        {"card": "1", "format": "tcg", "status": "banned", "effective": "2027-03-01", "source": "konami"},
        {"card": "2", "format": "master_duel", "status": "limited", "effective": "2026-12-04", "source": "yugipedia"},
        {"card": "3", "format": "master_duel", "status": "banned", "effective": "2027-01-09", "source": "yugipedia"},
    ]) == "January 2027 Lists (Master Duel)"


def test_committed_data_iconic_card_legalities_and_invariants():
    import ygjson
    sets = ygjson.load_sets()
    files = ygjson.load_cards()
    leg = ygjson.load_legality()
    cards = [c for body in files.values() for c in body["cards"]]
    by_name = {c["name"]: c for c in cards}

    # Static historical formats must never carry undated inForceBy rows (live formats may briefly hold one if a lead
    # source updates before Yugipedia publishes the dated list page).
    assert [e for e in leg["events"] if e["format"] in ("goat", "edison") and "inForceBy" in e] == []
    ev = legality.evaluate_all(cards, sets, leg["formats"], leg["events"], "2026-12-13")

    # Every currently restricted card in any format must be eligible in that format (never silently masked as not_legal).
    replay = legality.current(leg["events"], "2026-12-13")
    for (cid, fmt), status in replay.items():
        if status != "legal":
            assert ev[cid][fmt] == status, f"{cid} in {fmt}: replay={status} vs evaluated={ev[cid][fmt]}"
    # Traditional never evaluates any card as banned
    assert all(m["traditional"] != "banned" for m in ev.values())

    # Pot of Greed: banned in Edison, limited in GOAT & Traditional (derived from TCG banned)
    pog = by_name["Pot of Greed"]
    assert ev[pog["id"]]["goat"] == "limited" and ev[pog["id"]]["edison"] == "banned"
    assert ev[pog["id"]]["tcg"] == "banned" and ev[pog["id"]]["traditional"] == "limited"

    # GOAT card pool boundaries: Cybernetic Revolution (2005-08-17) and 2005 tins (Exarion Universe) are excluded,
    # while Embodiment of Apophis (2005-08-06) and DOD legal promos (Mesmeric Control, Widespread Ruin) are legal.
    assert ev[by_name["Cyber Dragon"]["id"]]["goat"] == "not_legal"
    assert ev[by_name["Cyber Dragon"]["id"]]["edison"] == "semi_limited"
    for name in ("Cyber End Dragon", "Exarion Universe"):
        assert ev[by_name[name]["id"]]["goat"] == "not_legal", name
        assert ev[by_name[name]["id"]]["edison"] == "legal", name
    for name in ("Embodiment of Apophis", "Mesmeric Control", "Widespread Ruin"):
        assert ev[by_name[name]["id"]]["goat"] == "legal", name
        assert ev[by_name[name]["id"]]["edison"] == "legal", name

    # Egyptian Gods: Obelisk legal in Edison (not GOAT); Ra & Slifer not_legal in both GOAT and Edison
    assert ev[by_name["Obelisk the Tormentor"]["id"]]["goat"] == "not_legal"
    assert ev[by_name["Obelisk the Tormentor"]["id"]]["edison"] == "legal"
    assert ev[by_name["The Winged Dragon of Ra"]["id"]]["goat"] == "not_legal"
    assert ev[by_name["The Winged Dragon of Ra"]["id"]]["edison"] == "not_legal"
    assert ev[by_name["Slifer the Sky Dragon"]["id"]]["goat"] == "not_legal"
    assert ev[by_name["Slifer the Sky Dragon"]["id"]]["edison"] == "not_legal"
    assert ev[by_name["Doomcaliber Knight"]["id"]]["goat"] == "not_legal"
    assert ev[by_name["Doomcaliber Knight"]["id"]]["edison"] == "legal"

    # Victory Dragon: only tournament-legal Match Winner
    vd = by_name["Victory Dragon"]
    assert vd["isTournamentLegal"] is True and vd["isMatchWinner"] is True
    assert ev[vd["id"]]["goat"] == "not_legal" and ev[vd["id"]]["edison"] == "banned"
    # WCS Match Winners: not tournament legal -> not_legal everywhere
    sd = by_name["Sanctity of Dragon"]
    assert sd["isTournamentLegal"] is False and sd["isMatchWinner"] is True
    assert set(ev[sd["id"]].values()) == {"not_legal"}
    # Illegal promos & 1-of-1 gifts: not_legal everywhere
    for illegal in ("Get Your Game On!", "Tyler the Great Warrior", "Decoy"):
        c = by_name[illegal]
        assert c["isTournamentLegal"] is False and c["isPhysical"] is True
        assert set(ev[c["id"]].values()) == {"not_legal"}
    # All tokens are not_legal in every format
    assert all(set(ev[c["id"]].values()) == {"not_legal"} for c in cards if c["kind"] == "token")
    # Speed Duel Skill card: non-tournament-legal, never legal outside speed_duel
    skill = by_name["Cocoon of Ultra Evolution (Skill Card)"]
    assert skill["kind"] == "skill" and skill["isTournamentLegal"] is False
    assert {k: v for k, v in ev[skill["id"]].items() if k != "speed_duel"} == {
        f: "not_legal" for f in ("tcg", "ocg", "traditional", "goat", "edison", "master_duel")
    }
