"""Transfer an offline Wild checkpoint through the export CLI and Windows advisor API."""
import hashlib
import io
import json
import os
import re
import shutil
import time
import subprocess
import sys
import threading
import zipfile
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from pathlib import Path
from types import SimpleNamespace

import pytest

import config
import web_ui

ROOT = Path(__file__).resolve().parents[1]
MODEL = Path(os.getenv("HELM_WILD_PT", ROOT / "hearthpilot/data/wild/model.pt"))


def export(model, target, *extra):
    return subprocess.run([sys.executable, ROOT / "scripts/wild_export.py", "--model", model,
                           "--out", target, *extra], capture_output=True, encoding="utf8", timeout=120)


@pytest.fixture(scope="module")
def package(tmp_path_factory):
    if not MODEL.is_file():
        pytest.skip("Set HELM_WILD_PT to the CPU training output")
    import torch
    info = torch.load(MODEL, map_location="cpu", weights_only=True)["wild"]
    folder = tmp_path_factory.mktemp("transfer")
    report = {"candidate": info["version"], "baseline": "first", "games": 2}
    if info["training"].get("method") == "exit":
        report["candidate_sha256"] = hashlib.sha256(MODEL.read_bytes()).hexdigest()
    evaluation = folder / "eval.json"
    evaluation.write_text(json.dumps(report))
    if supplied := os.getenv("HELM_WILD_REPORT"):
        evaluation = Path(supplied)
        report = json.loads(evaluation.read_bytes())
    target = folder / "transfer.hsm"
    result = export(MODEL, target, "--report", evaluation)
    assert result.returncode == 0, result.stderr
    if delivered := os.getenv("HELM_WILD_HSM"):
        # Test the actual delivery. ZIP timestamps can differ on re-export.
        with zipfile.ZipFile(target) as fresh, zipfile.ZipFile(delivered) as original:
            for name in ("manifest.json", "model.pt"):
                assert fresh.read(name) == original.read(name)
        target = Path(delivered)
    return target, info, report


def test_export_transfers_validated_checkpoint_and_report(package):
    target, info, report = package
    with zipfile.ZipFile(target) as archive:
        assert archive.read("model.pt") == MODEL.read_bytes()
        manifest = json.loads(archive.read("manifest.json"))
    assert manifest["version"] == info["version"]
    assert manifest["card_build"] == "260747"
    assert manifest["training"] == info["training"]
    assert manifest["evaluation"] == report
    assert manifest["sha256"] == hashlib.sha256(MODEL.read_bytes()).hexdigest()


@pytest.fixture
def windows(tmp_path, monkeypatch):
    path = tmp_path / "ui_config.json"
    monkeypatch.setattr(config, "CONFIG_PATH", path)
    monkeypatch.setattr(web_ui, "CONFIG_PATH", path)
    monkeypatch.setattr(web_ui, "WILD_MODELS_DIR", tmp_path / "models")
    monkeypatch.setattr(web_ui, "sys", SimpleNamespace(**vars(sys)))
    web_ui.sys.platform = "win32"
    assert web_ui.api_advisor({"match_mode": "wild"})["ok"]
    return web_ui.api_wild_models


def test_user_can_review_before_enabling_offline(package, windows):
    target, info, report = package
    with ThreadingHTTPServer(("127.0.0.1", 0), web_ui.Handler) as server:
        endpoint = f"http://127.0.0.1:{server.server_port}/api/advisor/models"
        threading.Thread(target=server.handle_request, daemon=True).start()
        request = Request(endpoint, data=target.read_bytes(), headers={"Content-Type": "application/octet-stream"})
        with urlopen(request, timeout=30) as response:
            result = json.load(response)
    assert result["ok"] and result["selected_id"] is None
    model, = result["models"]
    assert model["training"] == info["training"] and model["evaluation"] == report
    assert model["kind"] == info["kind"] and model["vocab_size"] > 0
    assert model["version"] == info["version"]
    selected = windows({"action": "select", "id": model["id"]})
    assert selected["ok"] and selected["selected_id"] == model["id"]
    assert windows({"action": "list"}) == selected
    assert web_ui.api_advisor({"match_mode": "standard"})["ok"]
    assert not windows({"action": "select", "id": model["id"]})["ok"]


def test_broken_imports_preserve_the_active_model(package, windows):
    import torch
    target, _, _ = package
    model, = windows({"action": "import", "package": target.read_bytes()})["models"]
    current = windows({"action": "select", "id": model["id"]})
    with zipfile.ZipFile(target) as archive:
        manifest = archive.read("manifest.json")

    def reject(data, reason):
        result = windows({"action": "import", "package": data})
        assert not result["ok"] and reason in result["error"], result
        assert windows({"action": "list"}) == current

    reject(b"invalid", "损坏")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("manifest.json", manifest)
    reject(buf.getvalue(), "model.pt")
    for field, value in [("card_build", "old"), ("match_mode", "standard"),
                         ("candidate", "different"), ("candidate_sha256", "0" * 64)]:
        modified = json.loads(manifest)
        report = modified["evaluation"]
        report.update(native=report.get("native", {}), card_build="260747", match_mode="wild",
                      candidate_sha256=modified["sha256"])
        report[field] = value
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("manifest.json", json.dumps(modified))
            archive.write(MODEL, "model.pt")
        reject(buf.getvalue(), field)
    for field, reason in [("vocab", "词表"), ("schema", "260747"), ("card_build", "260747")]:
        data = torch.load(MODEL, map_location="cpu", weights_only=True)
        if field == "vocab":
            data["vocab"].popitem()
        else:
            data["wild"][field] = "old"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("manifest.json", manifest)
            with archive.open("model.pt", "w") as stream:
                torch.save(data, stream)
        reject(buf.getvalue(), reason)


def test_export_never_replaces_an_existing_file(tmp_path):
    target = tmp_path / "standard.pt"
    target.write_bytes(b"original")
    result = export(tmp_path / "wild.pt", target)
    assert result.returncode == 2 and "already exists" in result.stderr
    assert target.read_bytes() == b"original"


def test_remote_websites_cannot_access_local_models(windows):
    with ThreadingHTTPServer(("127.0.0.1", 0), web_ui.Handler) as server:
        endpoint = f"http://127.0.0.1:{server.server_port}/api/advisor/models"
        threading.Thread(target=server.handle_request, daemon=True).start()
        request = Request(endpoint, data=b'{"action":"list"}', headers={"Origin": "https://example.org"})
        with urlopen(request, timeout=10) as response:
            assert not json.load(response)["ok"]


@pytest.fixture(scope="module")
def specialist(tmp_path_factory):
    path = Path(os.getenv("HELM_SPECIALIST_PT", ROOT / "hearthpilot/data/wild/specialist.pt"))
    if not path.is_file():
        pytest.skip("Set HELM_SPECIALIST_PT to the CPU specialist training output")
    target = tmp_path_factory.mktemp("specialist") / "transfer.hsm"
    result = export(path, target)
    assert result.returncode == 0, result.stderr
    return target


def test_switch_restart_and_roll_back_with_offline_models(windows, package, specialist):
    target, _, report = package
    previous, = windows({"action": "import", "package": specialist.read_bytes()})["models"]
    assert previous["deck_code"] in previous["training"]["decks"]
    assert windows({"action": "select", "id": previous["id"]})["ok"]
    library = windows({"action": "import", "package": target.read_bytes()})
    assert library["selected_id"] == previous["id"]
    general, = [model for model in library["models"] if model["kind"] == "general"]
    assert general["evaluation"] == report
    assert windows({"action": "select", "id": general["id"]})["ok"]

    # A fresh process has only the Windows client configuration and installed packages.
    result = subprocess.run([sys.executable, "-c", """
import json, sys
from pathlib import Path
from types import SimpleNamespace
sys.path[:0] = ["arriver", "arriver/src"]
import config, web_ui
config.CONFIG_PATH = web_ui.CONFIG_PATH = Path(sys.argv[1])
web_ui.WILD_MODELS_DIR = Path(sys.argv[2])
web_ui.sys = SimpleNamespace(**vars(sys))
web_ui.sys.platform = "win32"
before = web_ui.api_wild_models({"action": "list"})
after = web_ui.api_wild_models({"action": "rollback", "id": sys.argv[3]})
print(json.dumps([before, after]))
""", config.CONFIG_PATH, web_ui.WILD_MODELS_DIR, previous["id"]],
                            cwd=ROOT, capture_output=True, timeout=120)
    assert result.returncode == 0, result.stderr
    before, after = json.loads(result.stdout.splitlines()[-1])
    assert before["selected_id"] == general["id"]
    assert after["ok"], after
    assert after["selected_id"] == previous["id"] and after["previous_id"] == general["id"]
    assert windows({"action": "list"}) == after
    assert next(m for m in after["models"] if m["id"] == general["id"])["evaluation"] == report


def test_rollback_rechecks_files_and_keeps_the_working_version(windows, package, specialist):
    target, _, _ = package
    previous, = windows({"action": "import", "package": specialist.read_bytes()})["models"]
    assert windows({"action": "select", "id": previous["id"]})["ok"]
    general, = [m for m in windows({"action": "import", "package": target.read_bytes()})["models"]
                if m["kind"] == "general"]
    assert windows({"action": "select", "id": general["id"]})["ok"]
    action = {"action": "rollback", "id": previous["id"]}
    damaged = web_ui.WILD_MODELS_DIR / previous["id"]
    (damaged / "model.pt").write_bytes(b"corrupt")
    for reason in ("损坏", "缺失"):
        failure = windows(action)
        assert not failure["ok"] and reason in failure["error"], failure
        listed = windows({"action": "list"})
        assert listed["selected_id"] == general["id"]
        broken, = [m for m in listed["models"] if m["id"] == previous["id"]]
        assert reason in broken["error"]
        if damaged.exists():
            damaged.rename(damaged.with_suffix(".backup"))
    restored = windows({"action": "import", "package": specialist.read_bytes()})
    assert restored["selected_id"] == general["id"]
    assert windows(action)["selected_id"] == previous["id"]
    assert not windows(action)["ok"]  # A stale button cannot roll back to a different model.


def test_reimport_can_repair_a_broken_copy_without_changing_selection(windows, package):
    target, _, _ = package
    action = {"action": "import", "package": target.read_bytes()}
    original = windows(action)
    model, = original["models"]
    (web_ui.WILD_MODELS_DIR / model["id"] / "model.pt").unlink()
    assert windows(action) == original
    assert windows({"action": "select", "id": model["id"]})["ok"]


@pytest.mark.skipif(not shutil.which("dotnet"), reason="requires .NET 10 SDK")
def test_mismatched_specialist_cannot_replace_general_model(windows, package, specialist):
    general, = windows({"action": "import", "package": package[0].read_bytes()})["models"]
    assert windows({"action": "select", "id": general["id"]})["ok"]
    library = windows({"action": "import", "package": specialist.read_bytes()})
    other, = [m for m in library["models"] if m["kind"] == "specialist"]
    decks = json.loads(Path("hearthpilot/exp/standard-decks-v3722.json").read_bytes())
    code = next(code for code in decks.values() if code != other["deck_code"])
    saved = web_ui.api_wild_decks({"action": "save", "name": "对照组", "code": code})
    assert saved["ok"], saved
    assert web_ui.api_wild_decks({"action": "select", "id": saved["decks"][0]["id"]})["ok"]
    listed = windows({"action": "list"})
    assert next(m for m in listed["models"] if m["id"] == other["id"])["deck_mismatch"]
    result = windows({"action": "select", "id": other["id"]})
    assert not result["ok"] and "不匹配" in result["error"]
    assert windows({"action": "list"})["selected_id"] == general["id"]


def test_export_refuses_report_for_different_weights_with_same_version(tmp_path, package):
    _, _, report = package
    evaluation = tmp_path / "eval.json"
    evaluation.write_text(json.dumps(dict(report, candidate_sha256="0" * 64)))
    target = tmp_path / "transfer.hsm"
    result = export(MODEL, target, "--report", evaluation)
    assert result.returncode == 2 and "candidate_sha256" in result.stderr
    assert not target.exists()


@pytest.mark.skipif(not shutil.which("dotnet"), reason="requires .NET 10 SDK")
def test_wild_advisor_replay(package, windows, tmp_path):
    target, info, _ = package
    if info["kind"] != "general":
        pytest.skip("Requires a general checkpoint")
    session = tmp_path / "Hearthstone_2026_12_16_14_00_00"
    session.mkdir()
    log = session / "Power.log"
    assert web_ui.save_config(dict(web_ui.load_config(), log_root=str(tmp_path), strategy="hearthpilot:防战"))
    code = "AAECAeP5AwzRngap9QbDgwe2lAfUlweEnQfQsgey2Afd8QeP9web9wfDiwgJj7EHjtQEx4cH/K8HsMEHnMIHxdcHlvcHh/wHAAA="
    if code in info["training"]["decks"]:
        pytest.skip("Replay requires a checkpoint trained without the held-out warrior deck")
    subprocess.run(["dotnet", "build", ROOT / "hearthpilot/exp", "-c", "Release"], check=True)
    decks = web_ui.api_wild_decks
    deck, = decks({"action": "save", "name": "自组战", "code": code})["decks"]
    assert deck["format"] == 2
    assert decks({"action": "select", "id": deck["id"]})["ok"]
    other = json.loads(Path("hearthpilot/exp/standard-decks-v3722.json").read_bytes())["防战"]
    (session / "Decks.log").write_text(f"Finding game with deck\n### 冲突\n{other}\n", encoding="utf8")
    assert not web_ui.api_advisor({"enabled": True})["ok"]
    model, = windows({"action": "import", "package": target.read_bytes()})["models"]
    assert windows({"action": "select", "id": model["id"]})["ok"]
    lines = (ROOT / "tests/fixtures/wild_warrior.power.log").read_bytes().splitlines(True)
    log.write_bytes(b"".join(lines[:57]))

    def wait_for(check):
        for _ in range(400):
            status = web_ui.status_snapshot()
            assert status["advising"] and not status["running"], status["last_error"]
            if check(status["match"]):
                return status["match"]
            time.sleep(.1)
        pytest.fail(str(status["match"]))

    def timed_hint(started, check):
        match = wait_for(check)
        elapsed_ms = (time.perf_counter() - started) * 1000
        print(f"回放 {match['deck']} {elapsed_ms:.0f}ms {match['recommendation']}")
        assert match["model"] == info["version"]
        return match

    def advance(chunk, expected, previous=None):
        started = time.perf_counter()
        with log.open("ab") as stream:
            stream.writelines(chunk)
        match = timed_hint(started, lambda m: m and expected in (m["recommendation"] or "")
                           and m["recommendation"] != previous)
        return match["recommendation"]

    def turn_three(chunk):
        normal = advance(chunk, "T3")
        assert "胜率" in normal and "1. " in normal
        assert normal.split("当前推荐：")[-1].startswith((
            "打出1号位", "打出2号位", "打出3号位", "使用英雄技能", "结束回合"))

    def mulligan(started, name):
        match = timed_hint(started, lambda m: m and m["recommendation"])
        assert match["deck"] == name
        assert "换牌决策" in match["recommendation"]
        assert sorted(re.findall(r"(\d+)号位", match["recommendation"])) == ["1", "2", "3"]
        return match

    try:
        started = time.perf_counter()
        result = web_ui.api_advisor({"enabled": True, "strategy": "hearthpilot:防战"})
        assert result["ok"], result
        start = mulligan(started, "自组战")
        assert not web_ui.api_start({})["ok"]
        assert not decks({"action": "delete", "id": deck["id"]})["ok"]
        assert not windows({"action": "select", "id": model["id"]})["ok"]

        turn_three(lines[57:90])
        lethal = advance(lines[90:-12], "T7")
        choice = advance(lines[-12:-6], "发现/技能选择")
        assert any(slot in choice.split("｜")[0] for slot in (
            "1号位「冰风雪人」", "2号位「森金持盾卫士」", "3号位「激活」"))
        branch = advance(lines[-6:], "发现/技能选择", choice)
        assert any(slot in branch.split("｜")[0] for slot in ("1号位「召唤猎豹」", "2号位「兽群领袖」"))
        assert "斩杀" in lethal and lethal.count("攻击 → 对方英雄") == 2
        # A previously unseen enemy minion retains the logged stats and
        # targets, but the unknown effect invalidates any precise odds.
        unknown = b"".join(lines[:90]).replace(b"CS2_182", b"UNSEEN_41")
        with log.open("ab") as stream:
            stream.write(unknown)
        affected = wait_for(lambda m: m and m["id"] != start["id"] and m["recommendation"])
        assert "UNSEEN_41" in affected["warning"] and "近似推演" in affected["warning"]
        assert "胜率" in affected["warning"] and "%" not in affected["recommendation"]
        with log.open("ab") as stream:
            stream.write(b"D 23:00:14.0000000 GameState.DebugPrintPower() - TAG_CHANGE Entity=41 tag=ZONE value=GRAVEYARD\n")
        recovered = wait_for(lambda m: m and not m.get("warning") and m["recommendation"])
        assert "胜率" in recovered["recommendation"]
        with log.open("ab") as stream:
            stream.write(b"D 23:00:40.0000000 GameState.DebugPrintPower() - TAG_CHANGE Entity=GameEntity tag=STATE value=COMPLETE\n")
        wait_for(lambda m: m is None)
        with log.open("ab") as stream:
            stream.writelines(lines[:53])
        next_match = wait_for(lambda m: m and m["id"] != recovered["id"])
        assert next_match["mulligan"] and next_match["recommendation"] is None
    finally:
        web_ui.api_advisor({"enabled": False})

    # A different archetype and class use the same selected model under Wild rules.
    druid = json.loads((ROOT / "hearthpilot/exp/standard-decks-v3722.json").read_bytes())["克苏恩德"]
    library = decks({"action": "save", "name": "克苏恩德", "code": druid})
    assert library["ok"], library
    second = next(item for item in library["decks"] if item["code"] == druid)
    assert decks({"action": "select", "id": second["id"]})["ok"]
    replay = (ROOT / "tests/fixtures/standard_cthun_druid_match.power.log").read_bytes().splitlines(True)
    log.write_bytes(b"".join(replay[:57]))
    try:
        started = time.perf_counter()
        assert web_ui.api_advisor({"enabled": True})["ok"]
        mulligan(started, "克苏恩德")
        turn_three(replay[57:90])
        turn_seven = advance(replay[90:-6], "T7")
        assert "胜率" in turn_seven and "1. " in turn_seven
        assert turn_seven.split("当前推荐：")[-1].startswith((
            "发动古神技能克苏恩的愤怒", "发动古神技能克苏恩的领域", "发动古神技能克苏恩的凝视",
            "发动古神技能克苏恩的仆从", "2号位随从攻击", "结束回合"))
        discover = advance(replay[-6:], "发现/技能选择")
        assert any(slot in discover.split("｜")[0] for slot in (
            "1号位「冰风雪人」", "2号位「森金持盾卫士」", "3号位「激活」"))
    finally:
        web_ui.api_advisor({"enabled": False})
    assert web_ui.api_advisor({"match_mode": "standard"})["ok"]
    assert web_ui.status_snapshot()["strategy"]["key"] == "hearthpilot:防战"


def test_activation_rejects_invalid_training_opponents(package, tmp_path, windows):
    import torch

    checkpoint = torch.load(MODEL, map_location="cpu", weights_only=True)
    checkpoint["wild"]["training"]["decks"].append("broken")
    path = tmp_path / "invalid.pt"
    torch.save(checkpoint, path)
    target = tmp_path / "invalid.hsm"
    result = export(path, target)
    assert result.returncode == 0, result.stderr
    model, = windows({"action": "import", "package": target.read_bytes()})["models"]
    result = windows({"action": "select", "id": model["id"]})
    assert not result["ok"] and "broken" in result["error"]
    assert windows({"action": "list"})["selected_id"] is None


def test_native_report_requires_weight_digest(tmp_path, package):
    _, info, report = package
    evaluation = tmp_path / "eval.json"
    native = dict(report, candidate=info["version"], native=report.get("native", {}),
                  card_build="260747", match_mode="wild")
    native.pop("candidate_sha256", None)
    evaluation.write_text(json.dumps(native))
    target = tmp_path / "transfer.hsm"
    result = export(MODEL, target, "--report", evaluation)
    assert result.returncode == 2 and "candidate_sha256" in result.stderr
    assert not target.exists()


@pytest.mark.parametrize(("field", "wrong"), [("card_build", "old"), ("match_mode", "standard")])
def test_legacy_report_cannot_contradict_checkpoint(tmp_path, package, field, wrong):
    _, info, _ = package
    report = dict(candidate=info["version"], candidate_sha256=hashlib.sha256(MODEL.read_bytes()).hexdigest())
    evaluation = tmp_path / "eval.json"
    evaluation.write_text(json.dumps({**report, field: wrong}))
    target = tmp_path / "transfer.hsm"
    result = export(MODEL, target, "--report", evaluation)
    assert result.returncode == 2 and field in result.stderr
    assert not target.exists()


def test_cross_report_must_match_vocabulary_before_import(windows, package):
    target, _, _ = package
    model, = windows({"action": "import", "package": target.read_bytes()})["models"]
    current = windows({"action": "select", "id": model["id"]})
    with zipfile.ZipFile(target) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    manifest["evaluation"].update(cross=True, candidate_vocab_sha256="0" * 64)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.write(MODEL, "model.pt")
    response = windows({"action": "import", "package": buf.getvalue()})
    assert not response["ok"] and "candidate_vocab_sha256" in response["error"]
    assert windows({"action": "list"}) == current


def test_decision_import_rechecks_embedded_report_without_switching(package, windows, tmp_path):
    target, info, _ = package
    prior, = windows({"action": "import", "package": target.read_bytes()})["models"]
    current = windows({"action": "select", "id": prior["id"]})
    results = dict(main=dict(games=1000, wins=515, draws=1, ci95=[.49, .54], complete=True),
                   beam_ev=dict(games=200, wins=120, draws=0, ci95=[.54, .66], complete=True),
                   holdout=dict(games=100, wins=51, baseline_wins=49),
                   triggers=[], rechecks={}, complete=True, status="passed")
    example = tmp_path / "example.json"
    example.write_text(json.dumps(dict(versions={
        info["version"]: dict(results, candidate_sha256=prior["sha256"]),
        "newer": dict(results, candidate_sha256="1" * 64)})))
    out = tmp_path / "decision"
    subprocess.run([sys.executable, ROOT / "scripts/wild_decision.py", "--example", example,
                    "--out", out], check=True, timeout=60)
    package_file = tmp_path / "new.hsm"
    exported = export(MODEL, package_file, "--report", out / "v1.json")
    assert exported.returncode == 0, exported.stderr
    library = windows({"action": "import", "package": package_file.read_bytes()})
    assert library["ok"] and library["selected_id"] == current["selected_id"]
    added, = [m for m in library["models"] if m["id"] != prior["id"]]
    report = added["evaluation"]
    assert report["decision_sha256"] == hashlib.sha256((out / "decision.json").read_bytes()).hexdigest()
    assert report["decision"]["recommended"] is None
    assert "示例" in report["decision"]["rows"][0]
    assert added["vocab_sha256"] == report["candidate_vocab_sha256"]

    with zipfile.ZipFile(package_file) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    manifest["evaluation"]["decision"]["recommended"] = "newer"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.write(MODEL, "model.pt")
    response = windows({"action": "import", "package": buf.getvalue()})
    assert not response["ok"] and "decision_sha256" in response["error"]
    assert windows({"action": "list"}) == library
