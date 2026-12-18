import base64
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import config
import web_ui


@pytest.fixture
def windows(tmp_path, monkeypatch):
    path = tmp_path / "ui_config.json"
    monkeypatch.setattr(config, "CONFIG_PATH", path)
    monkeypatch.setattr(web_ui, "CONFIG_PATH", path)
    # Leave sys.platform intact in shutil.which when running on Linux.
    monkeypatch.setattr(web_ui, "sys", SimpleNamespace(**vars(sys)))
    web_ui.sys.platform = "win32"
    return path


def test_match_mode_survives_console_restart(windows):
    assert web_ui.status_snapshot()["match_mode"] == "standard"
    windows.write_text(json.dumps({"strategy": "hearthpilot:防战"}), encoding="utf8")
    assert web_ui.status_snapshot()["match_mode"] == "standard"
    result = web_ui.api_advisor({"match_mode": "wild"})
    assert result["ok"] and result["match_mode"] == "wild"
    snapshot = web_ui.status_snapshot()
    assert snapshot["match_mode"] == "wild"
    assert not snapshot["running"] and not snapshot["advising"]
    assert snapshot["strategy"]["key"] == "hearthpilot:防战"

    restored = subprocess.check_output(
        [sys.executable, "-c", """
import config, sys, web_ui
from pathlib import Path
config.CONFIG_PATH = web_ui.CONFIG_PATH = Path(sys.argv[1])
sys.platform = 'win32'
print(web_ui.status_snapshot()['match_mode'])
""", str(windows)],
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
        text=True,
    )
    assert restored.strip().splitlines()[-1] == "wild"
    assert web_ui.api_advisor({"match_mode": "standard"})["ok"]
    assert web_ui.status_snapshot()["match_mode"] == "standard"


def test_bad_mode_does_not_replace_selection_or_silently_run_standard(windows, monkeypatch):
    assert web_ui.api_advisor({"match_mode": "wild"})["ok"]
    for bad_mode in ("casual", None, 1, ["wild"]):
        assert not web_ui.api_advisor({"match_mode": bad_mode})["ok"]
    assert web_ui.status_snapshot()["match_mode"] == "wild"
    windows.write_text('{"match_mode":"casual"}', encoding="utf8")
    assert web_ui.status_snapshot()["match_mode"] is None
    result = web_ui.api_advisor({"enabled": True})
    assert not result["ok"] and "对局模式" in result["error"]
    assert web_ui.api_advisor({"match_mode": "standard"})["ok"]
    monkeypatch.setattr(web_ui.sys, "platform", "darwin")
    assert not web_ui.api_advisor({"match_mode": "wild"})["ok"]


def test_wild_requires_personal_deck_and_model_before_advice(windows):
    windows.write_text(json.dumps({"log_root": str(windows.parent)}), encoding="utf8")
    assert web_ui.api_advisor({"match_mode": "wild"})["ok"]
    try:
        result = web_ui.api_advisor({"enabled": True, "strategy": "hearthpilot:防战"})
        assert not result["ok"]
        assert "狂野" in result["error"] and "套牌" in result["error"] and "模型" in result["error"]
        assert not web_ui.status_snapshot()["advising"]

        assert web_ui.api_advisor({"match_mode": "standard"})["ok"]
        assert web_ui.api_advisor({"enabled": True, "strategy": "hearthpilot:防战"})["ok"]
        assert not web_ui.api_advisor({"match_mode": "wild"})["ok"]
        assert web_ui.status_snapshot()["match_mode"] == "standard"
    finally:
        web_ui.api_advisor({"enabled": False})


def test_wild_blocks_automation_even_before_opening_advice(windows):
    assert web_ui.api_advisor({"match_mode": "wild"})["ok"]
    for action in (web_ui.api_start, web_ui.api_prepare, web_ui.api_schedule, web_ui.api_enter_battle,
                   web_ui.api_mode_click, web_ui.api_deck_click, web_ui.api_concede_now,
                   web_ui.api_queue_submit, web_ui.api_restart_hearthstone, web_ui.api_resident):
        result = action({"start": True})
        assert not result["ok"] and "狂野" in result["error"], action
    assert web_ui.api_advisor({"match_mode": "standard"})["ok"]
    assert "狂野" not in web_ui.api_start({"strategy": "invalid"})["error"]


def test_unreadable_mode_fails_closed_without_starting_standard(windows):
    windows.write_text('{"match_mode":"wild"', encoding="utf8")
    assert web_ui.status_snapshot()["match_mode"] is None
    assert "对局模式" in web_ui.api_advisor({"enabled": True})["error"]


@pytest.mark.skipif(not shutil.which("dotnet"), reason="requires .NET 10 SDK")
def test_wild_library_requires_explicit_selection_and_survives_restart(windows):
    assert web_ui.api_advisor({"match_mode": "wild"})["ok"]
    code = json.loads(Path("hearthpilot/exp/standard-decks-v3722.json").read_bytes())["防战"]
    result = web_ui.api_wild_decks({"action": "save", "name": " 自组 ", "code": "### 导出\n" + code})
    assert result["ok"] and result["selected_id"] is None
    deck, = result["decks"]
    assert deck == {"id": deck["id"], "name": "自组", "code": code, "format": 2}
    assert web_ui.api_wild_decks({"action": "select", "id": deck["id"]})["ok"]
    restored = subprocess.check_output(
        [sys.executable, "-c", """
import config, sys, web_ui, json
from pathlib import Path
config.CONFIG_PATH = web_ui.CONFIG_PATH = Path(sys.argv[1])
sys.platform = 'win32'
print(json.dumps(web_ui.api_wild_decks({'action':'list'})))
""", str(windows)],
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}, text=True,
    )
    library = json.loads(restored.strip().splitlines()[-1])
    assert library["selected_id"] == deck["id"] and library["decks"] == [deck]


@pytest.mark.skipif(not shutil.which("dotnet"), reason="requires .NET 10 SDK")
def test_wild_edits_do_not_change_selection_or_standard_strategy(windows):
    windows.write_text(json.dumps({"match_mode": "wild", "strategy": "hearthpilot:防战"}))
    code = json.loads(Path("hearthpilot/exp/standard-decks-v3722.json").read_bytes())["防战"]
    raw = bytearray(base64.b64decode(code))
    raw[2] = 1
    wild_code = base64.b64encode(raw).decode()
    decks = web_ui.api_wild_decks
    first, = decks({"action": "save", "name": "甲", "code": code})["decks"]
    assert decks({"action": "select", "id": first["id"]})["ok"]
    result = decks({"action": "save", "name": "乙", "code": wild_code})
    assert result["selected_id"] == first["id"] and result["decks"][1]["format"] == 1
    second = result["decks"][1]
    result = decks({"action": "save", "id": first["id"], "name": "甲改", "code": wild_code})
    assert result["decks"] == [dict(first, name="甲改", code=wild_code, format=1), second]
    assert result["selected_id"] == first["id"]
    removed = decks({"action": "delete", "id": first["id"]})
    assert removed["selected_id"] is None and removed["decks"] == result["decks"][1:]
    assert not decks({"action": "select", "id": first["id"]})["ok"]
    assert web_ui.api_advisor({"match_mode": "standard"})["ok"]
    assert web_ui.status_snapshot()["strategy"]["key"] == "hearthpilot:防战"
    assert not decks({"action": "delete", "id": removed["decks"][0]["id"]})["ok"]


@pytest.mark.skipif(not shutil.which("dotnet"), reason="requires .NET 10 SDK")
def test_rejected_edits_report_main_side_and_owner_without_replacing_untrained_deck(windows):
    assert web_ui.api_advisor({"match_mode": "wild"})["ok"]
    decks = web_ui.api_wild_decks
    # 防战 with a single substitution from 奇闻战.
    code = "AAECAeP5AwzRngap9QbDgwe2lAfUlweEnQfQsgey2Afd8QeP9web9wfDiwgJj7EHjtQEx4cH/K8HsMEHnMIHxdcHlvcHh/wHAAA="
    deck, = decks({"action": "save", "name": "自组", "code": code})["decks"]
    original = decks({"action": "select", "id": deck["id"]})
    edit = {"action": "save", "name": "失败", "id": deck["id"]}
    assert decks(dict(edit, code="broken"))["reason"] == "invalid_code"
    result = decks(dict(edit, code="AAEBAf+s4gQC+bUDkgQAAAEC+bUD/qziBP2s4gT+rOIEAAA="))
    assert result["reason"] == "unknown_hero" and "9999999" in result["error"]
    assert {m["dbf_id"]: m["status"] for m in result["missing"]} == {
        530: "效果未实现", 56057: "引擎未收录", 9999997: "资料缺失", 9999998: "资料缺失",
    }
    assert decks({"action": "list"}) == original
