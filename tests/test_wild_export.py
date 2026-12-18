"""Transfer an offline Wild checkpoint through the export CLI and Windows advisor API."""
import hashlib
import io
import json
import os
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
    evaluation = folder / "eval.json"
    evaluation.write_text(json.dumps(report))
    target = folder / "transfer.hsm"
    result = export(MODEL, target, "--report", evaluation)
    assert result.returncode == 0, result.stderr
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
    for reason in ("词表", "260747"):
        data = torch.load(MODEL, map_location="cpu", weights_only=True)
        if reason == "词表":
            data["vocab"].popitem()
        else:
            data["wild"]["schema"] = 2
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

    try:
        result = web_ui.api_advisor({"enabled": True, "strategy": "hearthpilot:防战"})
        assert result["ok"], result
        assert not web_ui.api_start({})["ok"]
        assert not decks({"action": "delete", "id": deck["id"]})["ok"]
        assert not windows({"action": "select", "id": model["id"]})["ok"]
        start = wait_for(lambda m: m and m["recommendation"])
        assert start["deck"] == "自组战" and start["model"] == info["version"]
        assert "换牌决策" in start["recommendation"] and "3号位" in start["recommendation"]

        def advance(chunk, expected, previous=None):
            with log.open("ab") as stream:
                stream.writelines(chunk)
            match = wait_for(lambda m: m and expected in (m["recommendation"] or "") and m["recommendation"] != previous)
            return match["recommendation"]

        normal = advance(lines[57:90], "T3")
        assert "胜率" in normal and "1. " in normal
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
    assert web_ui.api_advisor({"match_mode": "standard"})["ok"]
    assert web_ui.status_snapshot()["strategy"]["key"] == "hearthpilot:防战"
