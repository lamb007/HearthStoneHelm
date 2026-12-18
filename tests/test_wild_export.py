"""Transfer an offline Wild checkpoint through the export CLI and Windows advisor API."""
import hashlib
import io
import json
import os
import shutil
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
    if supplied := os.getenv("HELM_WILD_REPORT"):
        evaluation = Path(supplied)
        report = json.loads(evaluation.read_bytes())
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
    general, = windows({"action": "import", "package": target.read_bytes()})["models"]
    assert windows({"action": "select", "id": general["id"]})["ok"]
    library = windows({"action": "import", "package": specialist.read_bytes()})
    assert library["selected_id"] == general["id"]
    other, = [model for model in library["models"] if model["kind"] == "specialist"]
    assert other["deck_code"] in other["training"]["decks"]
    assert windows({"action": "select", "id": other["id"]})["ok"]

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
""", config.CONFIG_PATH, web_ui.WILD_MODELS_DIR, general["id"]],
                            cwd=ROOT, capture_output=True, timeout=120)
    assert result.returncode == 0, result.stderr
    before, after = json.loads(result.stdout.splitlines()[-1])
    assert before["selected_id"] == other["id"]
    assert after["ok"], after
    assert after["selected_id"] == general["id"] and after["previous_id"] == other["id"]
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
