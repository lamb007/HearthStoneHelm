from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import web_ui
from hslegend.adapters.hearthpilot.advisor import ReadOnlyAdvisor
from hslegend.adapters.hearthpilot.planner import HearthPilotPlanner


GAME = (Path(__file__).parent / "fixtures/standard_cthun_druid_match.power.log").read_bytes()


def test_live_advice_uses_log_only_and_expires_on_game_end(tmp_path, monkeypatch):
    session = tmp_path / "Hearthstone_2026_12_16_14_00_00"
    session.mkdir()
    log = session / "Power.log"
    log.write_bytes(b"".join(GAME.splitlines(keepends=True)[:90]))
    client = Mock()
    client.advise.return_value = {"ok": True, "line": [{"type": "END_TURN"}]}
    monkeypatch.setattr(HearthPilotPlanner, "_ensure_client", lambda self: client)
    events = []
    advisor = ReadOnlyAdvisor(tmp_path, "hearthpilot:克苏恩德", events.append)
    try:
        advisor.poll()
        advisor.poll()
        assert advisor.match["turn"] == 3
        assert advisor.match["our_turn"]
        assert "结束回合" in advisor.match["recommendation"]
        client.advise.assert_called_once()
        assert web_ui.CTRL.automation_thread is None
        with log.open("ab") as stream:
            stream.write(b"D 23:00:11.0000000 GameState.DebugPrintPower() - TAG_CHANGE Entity=GameEntity tag=STATE value=COMPLETE \n")
        advisor.poll()
        assert advisor.match is None
    finally:
        advisor.close()


def test_recommendation_refuses_to_start_during_automation(monkeypatch):
    monkeypatch.setattr(web_ui.CTRL, "starting", True)
    assert not web_ui.api_advisor({"enabled": True, "strategy": "hearthpilot:克苏恩德"})["ok"]


def test_read_only_mode_blocks_automation_and_mouse_commands(monkeypatch):
    monkeypatch.setattr(web_ui.CTRL, "advisor", SimpleNamespace(match=None))
    for command in (web_ui.api_start, web_ui.api_enter_battle, web_ui.api_concede_now, web_ui.api_schedule):
        result = command({})
        assert not result["ok"] and "推荐" in result["error"]


def test_stop_advice_does_not_send_automation_stop(monkeypatch):
    advisor = Mock()
    monkeypatch.setattr(web_ui.CTRL, "advisor", advisor)
    fsm = Mock()
    monkeypatch.setattr(web_ui.CTRL, "fsm", fsm)
    monkeypatch.setattr(web_ui, "_log", Mock())
    assert web_ui.api_advisor({"enabled": False})["ok"]
    advisor.stop.assert_called_once()
    fsm.request_immediate_stop.assert_not_called()


def test_input_during_search_clears_same_options_until_new_options(tmp_path, monkeypatch):
    session = tmp_path / "Hearthstone_2026_12_16_14_00_00"
    session.mkdir()
    log = session / "Power.log"
    log.write_bytes(b"".join(GAME.splitlines(keepends=True)[:90]))

    def slow_search(payload):
        with log.open("ab") as stream:
            stream.write(b"D 23:00:10.0020000 GameState.SendOption() - selectedOption=1\n")
        return {"ok": True, "line": [{"type": "END_TURN"}]}

    client = Mock()
    client.advise.side_effect = slow_search
    monkeypatch.setattr(HearthPilotPlanner, "_ensure_client", lambda self: client)
    events = []
    advisor = ReadOnlyAdvisor(tmp_path, "hearthpilot:克苏恩德", events.append)
    try:
        advisor.poll()
        advisor.poll()
        assert not advisor.match["recommendation"]
        assert not any("结束回合" in text for text in events)
    finally:
        advisor.close()


def test_wild_drops_an_illegal_lethal_line_without_inventing_end_turn(tmp_path, monkeypatch):
    from hslegend.adapters.hearthpilot.planner import WildSession

    session = tmp_path / "Hearthstone_2026_12_16_14_00_00"
    session.mkdir()
    lines = (Path(__file__).parent / "fixtures/wild_warrior.power.log").read_bytes().splitlines(True)
    (session / "Power.log").write_bytes(b"".join(lines[:118]))
    client = Mock(ready_info={"ownDeckCards": ["FIR_929", "FIR_929"]})
    client.advise.return_value = {
        "ok": True, "lethal": True, "winProb": 1,
        "line": [{"type": "MINION_ATTACK", "sourceEntityId": 35, "targetEntityId": 999,
                  "source": "FIR_929", "target": "__ENEMY_HERO__"}],
    }
    monkeypatch.setattr(HearthPilotPlanner, "_ensure_client", lambda self: client)
    wild = WildSession("自组", "deck", "model.pt", "v1", ())
    events = []
    advisor = ReadOnlyAdvisor(tmp_path, "wild", events.append, wild=wild)
    try:
        advisor.poll()
        assert advisor.match["turn"] == 7
        assert advisor.match["recommendation"] is None
    finally:
        advisor.close()
