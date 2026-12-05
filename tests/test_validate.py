import pytest

import decisions
import sources
import validate
import ygjson


def test_a_print_naming_a_missing_set_is_reported_without_a_traceback(monkeypatch, capsys):
    card = {"id": "1", "name": "A", "prints": [{"id": "nope:1:X-001:common", "set": "nope", "number": "X-001",
                                               "rarity": "common"}]}
    monkeypatch.setattr(ygjson, "load_sets", lambda: [])
    monkeypatch.setattr(ygjson, "load_eras", lambda: [])
    monkeypatch.setattr(ygjson, "load_cards", lambda: {"000": {"cards": [card]}})
    monkeypatch.setattr(ygjson, "load_archetypes", lambda: {"archetypes": []})
    monkeypatch.setattr(ygjson, "load_sealed", lambda: {})
    monkeypatch.setattr(ygjson, "load_legality", lambda: {"formats": [], "events": []})
    monkeypatch.setattr(ygjson, "validate", lambda *a: ["print nope:1:X-001:common: set nope does not exist"])
    monkeypatch.setattr(sources, "problems", lambda *a: [])
    # The hand decisions under mappings/ name real sets and prints, which this data lacks.
    monkeypatch.setattr(decisions, "load_print_overrides", lambda: {})
    monkeypatch.setattr(decisions, "load_set_overrides", lambda: {})
    monkeypatch.setattr("sys.argv", ["validate.py"])
    with pytest.raises(SystemExit) as stop:
        validate.main()
    assert stop.value.code == 1
    assert capsys.readouterr().out.splitlines() == ["print nope:1:X-001:common: set nope does not exist", "1 problems"]


def test_a_record_whose_id_is_not_its_key_is_reported(monkeypatch, capsys):
    from test_ygjson import ARCHETYPES, CARDS, ERAS, LEGALITY, SEALED, SETS

    import decisions
    import ids
    led = ids.run({k: {} for k in ids.KINDS}, SETS, CARDS, ARCHETYPES, SEALED, ({}, {}), {})[0]
    flatten = ygjson.flatten

    def bad_flatten(*args):
        flat = flatten(*args)
        key = next(iter(flat["sets"]))
        flat["sets"][key] = {**flat["sets"][key], "id": "other"}
        return flat

    for name, value in (("load_sets", SETS), ("load_eras", ERAS), ("load_cards", CARDS),
                        ("load_archetypes", ARCHETYPES), ("load_sealed", SEALED), ("load_legality", LEGALITY)):
        monkeypatch.setattr(ygjson, name, lambda value=value: value)
    monkeypatch.setattr(ygjson, "flatten", bad_flatten)
    monkeypatch.setattr(ids, "load_ledger", lambda: led)
    monkeypatch.setattr(ids, "check", lambda *a: [])
    monkeypatch.setattr(sources, "problems", lambda *a: [])
    monkeypatch.setattr(decisions, "problems", lambda *a: [])
    monkeypatch.setattr("sys.argv", ["validate.py"])
    with pytest.raises(SystemExit) as stop:
        validate.main()
    assert stop.value.code == 1
    assert capsys.readouterr().out.splitlines() == [
        f"AllSets.json: {SETS[0]['id']}: id is other, not its key", "1 problems"]
