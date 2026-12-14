import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import pipeline

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "pipeline" / "cache"


@pytest.fixture
def repo(tmp_path):
    """A copy of the repository's tools and schemas with no data, and the small snapshot of
    tests/fixtures/pipeline (see make_pipeline_fixture.py) as its .cache."""
    for name in ("tools", "schema", "legality"):
        shutil.copytree(ROOT / name, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "mappings").mkdir()  # the real mappings name sets the snapshot lacks; set types name none
    shutil.copy(ROOT / "mappings" / "set_types.json", tmp_path / "mappings" / "set_types.json")
    for name in (
        "tcgplayer_groups.json", "tcgplayer_products.json", "ygoprodeck_set_aliases.json",
        "cardmarket_expansions.json",
    ):
        (tmp_path / "mappings" / name).write_text("{}\n")
    (tmp_path / "legality" / "bans.json").write_text('{"events": []}\n')
    formats = json.loads((tmp_path / "legality" / "formats.json").read_text())
    for fmt in formats["formats"]:
        fmt.get("pool", {}).pop("excludePrintSets", None)
        fmt.get("pool", {}).pop("excludeCards", None)
    (tmp_path / "legality" / "formats.json").write_text(json.dumps(formats, indent=1) + "\n")
    (tmp_path / "sets").mkdir()
    shutil.copy(ROOT / "sets" / "eras.json", tmp_path / "sets" / "eras.json")
    shutil.copytree(FIXTURE, tmp_path / ".cache")
    commit = json.loads((FIXTURE / "ygojson" / "commit.json").read_text())["commit"]
    (tmp_path / "sources.json").write_text(json.dumps({"ygojson": {"commit": commit, "increment": 0}}))
    return tmp_path


def run(repo, *args, tool="pipeline.py"):
    return subprocess.run([sys.executable, str(repo / "tools" / tool), *args], cwd=repo, capture_output=True,
                          text=True)


def stages_run(out: str) -> list[str]:
    return [line.split()[1] for line in out.splitlines() if line.startswith("== ")]


def read(repo, path):
    return json.loads((repo / path).read_text())


# --- end to end -------------------------------------------------------------------------------------------------

def test_the_whole_pipeline_turns_the_snapshot_into_valid_data(repo):
    done = run(repo, "--offline")
    assert done.returncode == 0, done.stdout + done.stderr
    assert stages_run(done.stdout) == list(pipeline.STAGES)

    sets = {s["id"]: s for s in read(repo, "sets/sets.json")}
    lob = sets["legend-of-blue-eyes-white-dragon"]
    assert lob["identifiers"]["yugipediaId"] == 2484  # YGOJSON gave the page, Yugipedia the infobox
    assert lob["type"] == "booster" and lob["market"] == "tcg"
    assert lob["tcgplayerGroupIds"] == [330]
    lob_jp = sets["legend-of-blue-eyes-white-dragon-jp"]
    assert lob_jp["market"] == "ocg" and lob_jp["releases"][0]["language"] == "ja"
    assert lob_jp["releases"][0]["releaseDate"] == "2000-05-18"
    assert lob_jp["identifiers"]["konamiDatabaseIds"] == [3302000]
    lob_ae = sets["legend-of-blue-eyes-white-dragon-ae"]
    assert lob_ae["market"] == "ocg" and lob_ae["releases"][0]["language"] == "en-AE"
    assert lob_ae["counterpart"] == "legend-of-blue-eyes-white-dragon"
    cards = {c["name"]: c for body in (repo / "data" / "cards").glob("*.json") for c in json.loads(body.read_text())["cards"]}
    assert set(cards) == {"Blue-Eyes White Dragon", "Dark Magician", "Exodia the Forbidden One"}
    assert "ygojsonId" in cards["Blue-Eyes White Dragon"]["identifiers"]  # YGOJSON matched the card by password
    assert "cardmarketMetacardId" in cards["Blue-Eyes White Dragon"]["identifiers"]
    assert any(p.get("artworkId") for p in cards["Blue-Eyes White Dragon"]["prints"])
    assert any(p.get("identifiers", {}).get("tcgplayerProductIds") for p in cards["Dark Magician"]["prints"])
    assert any("fr" in p.get("languages", {}) for c in cards.values() for p in c["prints"])  # import_languages
    assert any(p["set"] == "legend-of-blue-eyes-white-dragon-jp" for p in cards["Dark Magician"]["prints"])
    assert {"ygojson", "yugipedia"} <= set(read(repo, "review/languages.json"))
    assert "unmatchedCards" in read(repo, "review/ocg.json")
    assert list((repo / "data" / "sealed").glob("*.json"))
    assert read(repo, "ids/prints.json")["prints"]
    assert read(repo, "ids/illustrations.json")["illustrations"]
    assert read(repo, "ids/printings/ja.json")["printings"]
    assert read(repo, "ids/printings/en-AE.json")["printings"]

    manifest = read(repo, "sources.json")
    assert set(manifest) == {"ygoprodeck", "ygojson", "tcgcsv", "yugipedia", "konami", "babelcdb", "cardmarket"}
    checked = run(repo, tool="validate.py")
    assert checked.returncode == 0, checked.stdout + checked.stderr  # sources.json matches the cache too


def test_a_second_run_changes_nothing_and_from_runs_only_the_later_stages(repo):
    assert run(repo, "--offline").returncode == 0
    before = pipeline.outputs_hash(repo)
    again = run(repo, "--offline", "--from", "import_tcgcsv")
    assert again.returncode == 0, again.stdout + again.stderr
    assert stages_run(again.stdout) == [
        "import_tcgcsv", "import_konami", "import_languages", "import_ocg",
        "import_artworks", "import_scans", "import_sealed", "import_cardmarket", "ids",
    ]
    assert pipeline.outputs_hash(repo) == before  # the languages and OCG prints land as in the whole run
    assert run(repo, "--offline").returncode == 0
    assert pipeline.outputs_hash(repo) == before


def test_a_failing_stage_stops_the_run(repo):
    (repo / ".cache" / "tcgcsv" / "2_330_prices.json").unlink()  # offline, it cannot be fetched
    done = run(repo, "--offline")
    assert done.returncode == 1
    assert stages_run(done.stdout) == ["import_ygoprodeck", "import_ygojson", "import_yugipedia", "import_tcgcsv"]
    assert "not downloaded, YGJSON_OFFLINE is set" in done.stderr
    assert (
        "stopped: import_tcgcsv failed; not run: import_konami, import_languages, import_ocg, "
        "import_artworks, import_scans, import_sealed, import_cardmarket, ids"
        in done.stdout
    )
    assert not (repo / "ids").exists()
    refused = run(repo, "--offline", "--from", "import_sealed")
    assert refused.returncode == 1
    assert "the last run completed only import_yugipedia" in refused.stderr
    assert "run --from import_tcgcsv" in refused.stderr


def test_from_is_refused_after_the_data_changed_outside_the_pipeline(repo):
    assert run(repo, "--offline").returncode == 0
    sets = read(repo, "sets/sets.json")
    sets[0]["name"] += " (edited)"
    (repo / "sets" / "sets.json").write_text(json.dumps(sets))
    refused = run(repo, "--offline", "--from", "import_tcgcsv")
    assert refused.returncode == 1
    assert "the data changed since the pipeline last ran" in refused.stderr
    assert stages_run(refused.stdout) == []


def test_from_is_refused_when_an_earlier_source_s_cache_moved_on(repo):
    assert run(repo, "--offline").returncode == 0
    dbver = repo / ".cache" / "ygoprodeck" / "dbver.json"
    dbver.write_text(json.dumps([{**json.loads(dbver.read_text())[0], "database_version": "999.1"}]))
    refused = run(repo, "--offline", "--from", "import_ygojson")
    assert refused.returncode == 1
    assert ".cache/ygoprodeck holds" in refused.stderr and "run --from import_ygoprodeck" in refused.stderr


# --- the run itself ---------------------------------------------------------------------------------------------

@pytest.fixture
def stages(monkeypatch):
    """Stages that only record their name and args; `stages.status` gives the exit status of each, in turn."""
    class Stages:
        ran: list = []
        status: dict = {}

    def run_stage(stage, args, env):
        Stages.ran.append((stage, list(args)))
        queue = Stages.status.get(stage, [])
        return queue.pop(0) if queue else 0

    monkeypatch.setattr(pipeline, "run_stage", run_stage)
    monkeypatch.setattr(pipeline, "save_state", lambda stage: None)
    return Stages


def test_a_rename_runs_the_stages_once_more(stages):
    stages.status = {"ids": [pipeline.RENAMED]}
    assert pipeline.run("import_tcgcsv", ["tcgcsv"], offline=True) == 0
    assert [s for s, _ in stages.ran] == [
        "import_tcgcsv", "import_konami", "import_languages", "import_ocg",
        "import_artworks", "import_scans", "import_sealed", "import_cardmarket", "ids",
        *pipeline.STAGES,
    ]
    assert stages.ran[0] == ("import_tcgcsv", ["--refresh"])
    assert all(args == [] for _, args in stages.ran[1:])  # the refresh is not repeated


def test_a_second_rename_stops_the_run(stages):
    stages.status = {"ids": [pipeline.RENAMED, pipeline.RENAMED]}
    assert pipeline.run("import_ygoprodeck", [], offline=True) == pipeline.RENAMED
    assert len(stages.ran) == 2 * len(pipeline.STAGES)


def test_refresh_passes_each_source_s_flag_to_its_stage(stages):
    assert pipeline.run("import_ygoprodeck", ["ygojson", "ygoprodeck", "konami", "babelcdb", "cardmarket"], offline=False) == 0
    assert dict(stages.ran) == {
        "import_ygoprodeck": ["--refresh"], "import_ygojson": ["--update"],
        "import_yugipedia": [], "import_tcgcsv": [],
        "import_konami": ["--refresh", "--update-babelcdb"],
        "import_languages": [], "import_ocg": [],
        "import_artworks": [], "import_scans": [], "import_sealed": [],
        "import_cardmarket": ["--refresh"], "ids": [],
    }


MANIFEST = {"ygoprodeck": {"databaseVersion": "1"}}


@pytest.mark.parametrize("start, refresh, state, problem", [
    ("import_ygoprodeck", ["tcgcsv"], {}, None),
    ("import_sealed", ["tcgcsv"], {"completed": "ids", "outputs": "h"}, "--refresh tcgcsv: its stage import_tcgcsv"),
    ("import_tcgcsv", [], {}, "no record of an earlier pipeline run"),
    ("import_tcgcsv", [], {"completed": "import_ygojson", "outputs": "h"}, "run --from import_yugipedia"),
    ("import_tcgcsv", [], {"completed": "import_yugipedia", "outputs": "h"}, None),
    ("import_konami", [], {"completed": "import_tcgcsv", "outputs": "h"}, None),
    ("import_tcgcsv", [], {"completed": "ids", "outputs": "h"}, None),
    ("import_tcgcsv", [], {"completed": "ids", "outputs": "other"}, "the data changed"),
])
def test_refusals(tmp_path, start, refresh, state, problem):
    found = pipeline.refusals(start, refresh, state, "h", MANIFEST, tmp_path)
    assert (found == []) if problem is None else (len(found) == 1 and problem in found[0])


def test_refusals_reports_konami_db_cache_dir(tmp_path):
    kdb = tmp_path / "konami_db"
    kdb.mkdir()
    (kdb / "packs_en.html").write_text("<html></html>", encoding="utf-8")
    manifest = {**MANIFEST, "konami": {"locales": ["en"], "cards": {}, "pages": 99, "fetchedThrough": "2026-01-01"}}
    found = pipeline.refusals("import_languages", [], {"completed": "import_konami", "outputs": "h"},
                              "h", manifest, tmp_path)
    assert len(found) == 1 and ".cache/konami_db holds" in found[0]


def test_yugipedia_card_text_step_runs_end_to_end_and_legality_source_keeps_from_valid(repo):
    # Remove FR from Konami DB cache and YGOJSON card cache for Blue-Eyes White Dragon (89631139) so
    # import_languages reads its cached Yugipedia card page end-to-end and populates flavorText + zh-TW name.
    ygo_path = repo / ".cache" / "ygojson" / "cards.json"
    ygo_cards = json.loads(ygo_path.read_text(encoding="utf-8"))
    for g in ygo_cards:
        if (g.get("text") or {}).get("en", {}).get("name") == "Blue-Eyes White Dragon":
            g["text"].pop("fr", None)
            g["text"].pop("zh-TW", None)
    ygo_path.write_text(json.dumps(ygo_cards), encoding="utf-8")
    for fr_konami in (repo / ".cache" / "konami_db").glob("search_fr_*.html"):
        fr_konami.write_text(fr_konami.read_text(encoding="utf-8").replace("4007", "999999"), encoding="utf-8")

    # Populate Blue-Eyes's cached Yugipedia page (page_30.json / title_blue-eyes-white-dragon-*.json) with CardTable2.
    be_wt = (
        "{{CardTable2\n"
        "| fr_name = Dragon Blanc aux Yeux Bleus\n"
        "| tc_name = 青眼白龍\n"
        "| fr_text = Ce dragon légendaire.\nDeuxième ligne.\n"
        "}}\n"
    )
    be_page = {"pageid": 30, "title": "Blue-Eyes White Dragon", "revisions": [{"slots": {"main": {"content": be_wt}}}]}
    for p in (repo / ".cache" / "yugipedia").glob("*"):
        if p.name == "page_30.json" or p.name.startswith("title_blue-eyes-white-dragon-"):
            p.write_text(json.dumps(be_page), encoding="utf-8")

    done = run(repo, "--offline")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "text from Yugipedia (fr 1" in done.stdout, done.stdout

    cards = {c["name"]: c for body in (repo / "data" / "cards").glob("*.json")
             for c in json.loads(body.read_text())["cards"]}
    be = cards["Blue-Eyes White Dragon"]
    assert be["text"]["fr"] == {"flavorText": "Ce dragon légendaire.\nDeuxième ligne.", "source": "yugipedia"}
    assert be["names"]["zh-TW"] == "青眼白龍"
    assert run(repo, tool="validate.py").returncode == 0

    # Simulating legality.py caching a new Yugipedia page and updating sources.json keeps a clean --from state valid...
    import legality
    import sources as src_mod
    yugi_cache = repo / ".cache" / "yugipedia"
    (yugi_cache / "title_banlist-test-0000000000.json").write_text("{}", encoding="utf-8")
    snap = src_mod.yugipedia(yugi_cache)
    assert snap is not None
    legality.record_yugipedia_source(snap, root=repo)
    assert read(repo, "sources.json")["yugipedia"] == snap
    from_ok = run(repo, "--offline", "--from", "ids")
    assert from_ok.returncode == 0, from_ok.stdout + from_ok.stderr

    # ...while an out-of-band edit to data/sets still causes --from to be refused even if record_yugipedia_source runs.
    sets = read(repo, "sets/sets.json")
    sets[0]["name"] += " (dirty)"
    (repo / "sets" / "sets.json").write_text(json.dumps(sets), encoding="utf-8")
    (yugi_cache / "title_banlist-test-2-0000000000.json").write_text("{}", encoding="utf-8")
    snap2 = src_mod.yugipedia(yugi_cache)
    assert snap2 is not None
    legality.record_yugipedia_source(snap2, root=repo)
    refused = run(repo, "--offline", "--from", "ids")
    assert refused.returncode == 1 and "the data changed since the pipeline last ran" in refused.stderr

