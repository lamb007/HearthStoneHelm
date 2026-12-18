import json
import os
import subprocess
import sys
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
