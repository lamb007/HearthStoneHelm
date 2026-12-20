from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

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


@pytest.mark.parametrize("error", [
    FileNotFoundError("Experiment.dll missing"),
    PermissionError(13, "access denied", "Power.log"),
    BrokenPipeError("worker disconnected"),
])
def test_advisor_logs_engine_and_access_errors_then_stops(monkeypatch, error):
    monkeypatch.setattr(web_ui, "CTRL", web_ui._Controller())
    advisor = web_ui.CTRL.advisor = Mock()
    advisor.stopped.is_set.side_effect = [False, True]
    advisor.poll.side_effect = error
    monkeypatch.setattr(web_ui, "_log", Mock())
    web_ui._advisor_worker(advisor)
    assert web_ui.CTRL.advisor is None
    assert str(error) in (web_ui.CTRL.last_error or "")
    web_ui._log.assert_called_once_with("ERROR", web_ui.CTRL.last_error)
    advisor.close.assert_called_once()


def test_advisor_retries_when_game_rotates_log(monkeypatch, tmp_path):
    monkeypatch.setattr(web_ui, "CTRL", web_ui._Controller())
    advisor = web_ui.CTRL.advisor = Mock()
    advisor.stopped.is_set.side_effect = [False, False, True]
    advisor.poll.side_effect = [FileNotFoundError(2, "rotated", str(tmp_path / "Power.log")), None]
    web_ui._advisor_worker(advisor)
    assert advisor.poll.call_count == 2 and not web_ui.CTRL.last_error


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
    client = Mock(ready_info={"ownDeckCards": ["FIR_929", "FIR_929"],
                              "implementedCards": ["CS2_102", "FIR_929", "CS2_182"]})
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


def test_wild_generated_card_never_offers_a_placeholder_or_its_continuation(tmp_path, monkeypatch):
    from hslegend.adapters.hearthpilot.planner import WildSession

    session = tmp_path / "Hearthstone_2026_12_16_14_00_00"
    session.mkdir()
    lines = (Path(__file__).parent / "fixtures/wild_warrior.power.log").read_bytes().splitlines(True)
    log = session / "Power.log"
    log.write_bytes(b"".join(lines[:90]))
    client = Mock(ready_info={
        "ownDeckCards": ["FIR_929", "FIR_929"],
        "implementedCards": ["TLC_602", "CORE_EX1_606", "FIR_929", "CS2_102", "CS2_182", "BE_009"],
    })
    play = {"type": "PLAY_CARD", "sourceEntityId": 34, "source": "FIR_929"}
    client.advise.return_value = {"ok": True, "winProb": .7, "line": [play]}
    monkeypatch.setattr(HearthPilotPlanner, "_ensure_client", lambda self: client)
    advisor = ReadOnlyAdvisor(tmp_path, "wild", lambda _: None, wild=WildSession("自组", "deck", "model.pt", "v1", ()))
    try:
        advisor.poll()
        assert "活体烈焰" in advisor.match["recommendation"] and not advisor.match["warning"]
        # Player enchantments need not appear in the model payload or
        # change the options ID. Their effects still invalidate old odds.
        with log.open("ab") as stream:
            stream.write(b"D 23:00:11.0000000 GameState.DebugPrintPower() - FULL_ENTITY - Creating ID=51 CardID=AURA_51\n")
            for tag, value in (("CONTROLLER", "2"), ("CARDTYPE", "ENCHANTMENT"), ("ATTACHED", "3"), ("ZONE", "PLAY")):
                stream.write(f"D 23:00:11.0000000 GameState.DebugPrintPower() -     tag={tag} value={value}\n".encode())
        advisor.poll()
        assert "AURA_51" in advisor.match["warning"] and "%" not in advisor.match["recommendation"]
        with log.open("ab") as stream:
            stream.write(b"D 23:00:12.0000000 GameState.DebugPrintPower() - TAG_CHANGE Entity=51 tag=ZONE value=REMOVEDFROMGAME\n")
        advisor.poll()
        assert not advisor.match["warning"] and "%" in advisor.match["recommendation"]
        generated = b"".join(lines[63:71]).replace(b"ID=34", b"ID=42").replace(b"FIR_929", b"GENERATED_42")
        generated = generated.replace(b"ZONE_POSITION value=3", b"ZONE_POSITION value=4")
        options = b"".join(lines[84:90]).replace(b"id=2\n", b"id=3\n")
        option = lines[88].replace(b"id=34", b"id=42").replace(b"FIR_929", b"GENERATED_42")
        with log.open("ab") as stream:
            stream.write(generated + options + option)
        fake = {"type": "PLAY_CARD", "sourceEntityId": 42, "source": "CS2_182"}
        client.advise.return_value = {
            "ok": True, "winProb": 1, "lethal": True,
            "line": [fake, play], "candidates": [{"step": dict(fake, source="GENERATED_42")}],
        }
        advisor.poll()
        assert "GENERATED_42" in advisor.match["warning"]
        assert advisor.match["recommendation"] is None
        client.advise.return_value["candidates"].append({"step": play, "winProb": .8})
        with log.open("ab") as stream:
            stream.write(options.replace(b"id=3\n", b"id=4\n") + option)
        advisor.poll()
        text = advisor.match["recommendation"]
        assert "活体烈焰" in text
        assert not any(x in text for x in ("冰风雪人", "GENERATED_42", "%", "斩杀"))
        with log.open("ab") as stream:
            stream.writelines(lines[:53])
        advisor.poll()
        assert not advisor.match["warning"] and advisor.match["recommendation"] is None
    finally:
        advisor.close()


def test_wild_unknown_discover_choice_does_not_displace_a_supported_slot(tmp_path, monkeypatch):
    from hslegend.adapters.hearthpilot.planner import WildSession

    session = tmp_path / "Hearthstone_2026_12_16_14_00_00"
    session.mkdir()
    replay = (Path(__file__).parent / "fixtures/wild_warrior.power.log").read_bytes().splitlines(True)
    (session / "Power.log").write_bytes(b"".join(replay[:-6]).replace(b"CS2_179", b"UNKNOWN_802"))
    client = Mock(ready_info={
        "ownDeckCards": ["FIR_929", "FIR_929"],
        "implementedCards": ["FIR_929", "CS2_102", "CS2_182", "CORE_EX1_169"],
    })
    client.choose.return_value = {
        "ok": True, "winProb": .98,
        "options": [
            {"entityId": 802, "cardId": "UNKNOWN_802", "recommended": True},
            {"entityId": 803, "cardId": "CORE_EX1_169", "winProb": .8},
            {"entityId": 801, "cardId": "CS2_182", "winProb": .5},
        ],
    }
    monkeypatch.setattr(HearthPilotPlanner, "_ensure_client", lambda self: client)
    advisor = ReadOnlyAdvisor(tmp_path, "wild", lambda _: None, wild=WildSession("自组", "deck", "model.pt", "v1", ()))
    try:
        advisor.poll()
        assert "UNKNOWN_802" in advisor.match["warning"]
        text = advisor.match["recommendation"]
        assert "选 3号位「激活」" in text and "UNKNOWN_802" not in text and "%" not in text
    finally:
        advisor.close()


def wild_replay(tmp_path, monkeypatch):
    from hslegend.adapters.hearthpilot.planner import WildSession

    session = tmp_path / "Hearthstone_2026_12_16_14_00_00"
    session.mkdir()
    lines = (Path(__file__).parent / "fixtures/wild_warrior.power.log").read_bytes().splitlines(True)
    client = Mock(ready_info={
        "ownDeckCards": ["FIR_929", "FIR_929"],
        "implementedCards": ["TLC_602", "CORE_EX1_606", "FIR_929", "CS2_102", "CS2_182", "BE_009"],
    })
    monkeypatch.setattr(HearthPilotPlanner, "_ensure_client", lambda self: client)
    advisor = ReadOnlyAdvisor(tmp_path, "wild", lambda _: None, wild=WildSession("自组", "deck", "model.pt", "v1", ()))
    return advisor, client, session / "Power.log", lines


def test_wild_opening_with_trailing_whitespace_and_windows_newlines(tmp_path, monkeypatch):
    advisor, client, log, lines = wild_replay(tmp_path, monkeypatch)
    client.mulligan.return_value = {"ok": True, "replace": [{"EntityId": 31}]}
    opening = b"".join(line.rstrip() + b" \t\r\n" for line in lines[:57])
    log.write_bytes(opening)
    try:
        advisor.poll()
        assert advisor.match and advisor.match["mulligan"]
        assert "替换 [1号位" in advisor.match["recommendation"]
        previous = advisor.match["id"]
        with log.open("ab") as stream:
            stream.write(opening)
        advisor.poll()
        assert advisor.match["id"] != previous
        assert client.mulligan.call_count == 2
    finally:
        advisor.close()


@pytest.mark.parametrize("our_power,enemy_power", [
    ("CS2_102_H1", "HERO_07ebp"),
    ("HERO_01bp", "HERO_07bp"),
    ("CS2_102", "CS2_056"),
])
def test_wild_cosmetic_powers_keep_legal_advice(tmp_path, monkeypatch, our_power, enemy_power):
    advisor, client, log, lines = wild_replay(tmp_path, monkeypatch)
    client.ready_info["implementedCards"].append("CS2_056")
    client.advise.return_value = {
        "ok": True, "winProb": .65,
        "line": [{"type": "HERO_POWER", "sourceEntityId": 13, "source": "CS2_102"}],
    }
    lines[13] = lines[13].replace(b"HERO_01", b"HERO_01a")
    lines[23] = lines[23].replace(b"HERO_01", b"HERO_07bx")
    lines[28] = lines[28].replace(b"CS2_102", enemy_power.encode())
    lines[22] = lines[22].replace(b"value=2", b"value=1")
    log.write_bytes(b"".join(lines[:90]).replace(b"CS2_102", our_power.encode()))
    try:
        advisor.poll()
        request = client.advise.call_args.args[0]
        assert request["ownHero"]["heroPowerId"] == "CS2_102"
        assert request["enemyHero"]["heroPowerId"] == "CS2_056"
        assert request["ownHero"]["heroPowerCost"] == 1
        assert not advisor.match["warning"]
        assert "全副武装" in advisor.match["recommendation"] and "65.0%" in advisor.match["recommendation"]
        with log.open("ab") as stream:
            stream.write(lines[84].replace(b"id=2", b"id=3"))
            stream.write(lines[89].replace(b"CS2_102", our_power.encode()).replace(b"error=NONE", b"error=REQ_EXHAUSTED"))
        advisor.poll()
        assert not advisor.match["recommendation"]
    finally:
        advisor.close()


def test_wild_does_not_reduce_upgraded_powers_to_basic_ones(tmp_path, monkeypatch):
    advisor, client, log, lines = wild_replay(tmp_path, monkeypatch)
    log.write_bytes(b"".join(lines[:90]).replace(b"CS2_102", b"CS2_102_H1_AT_132"))
    client.advise.return_value = {"ok": True, "line": [
        {"type": "HERO_POWER", "sourceEntityId": 13, "source": "CS2_102"},
    ]}
    try:
        advisor.poll()
        assert client.advise.call_args.args[0]["ownHero"]["heroPowerId"] == "CS2_102_H1_AT_132"
        assert advisor.match["warning"] and not advisor.match["recommendation"]
    finally:
        advisor.close()


def test_wild_generated_hero_in_hand_is_not_a_portrait(tmp_path, monkeypatch):
    advisor, client, log, lines = wild_replay(tmp_path, monkeypatch)
    lines[67] = lines[67].replace(b"MINION", b"HERO")
    log.write_bytes(b"".join(lines[:90]).replace(b"FIR_929", b"WW_0700"))
    client.advise.return_value = {"ok": True, "winProb": .8, "line": [
        {"type": "PLAY_CARD", "sourceEntityId": 34, "source": "WW_0700"},
    ]}
    try:
        advisor.poll()
        assert "孤胆游侠雷诺" in advisor.match["warning"]
        assert advisor.match["recommendation"] is None
    finally:
        advisor.close()


def test_wild_masked_assemble_does_not_guess_a_slot(tmp_path, monkeypatch):
    advisor, client, log, lines = wild_replay(tmp_path, monkeypatch)
    choice = b"".join(lines[-5:]).replace(b"EX1_160a", b"").replace(b"EX1_160b", b"").replace(b"EX1_160", b"BE_004")
    log.write_bytes(b"".join(lines[:90]) + choice)
    client.choose.return_value = {"ok": False}
    try:
        advisor.poll()
        assert advisor.match["recommendation"] is None
    finally:
        advisor.close()


def test_wild_target_failure_never_uses_a_guess_or_old_continuation(tmp_path, monkeypatch):
    advisor, client, log, lines = wild_replay(tmp_path, monkeypatch)
    client.ready_info["implementedCards"].append("CATA_200")
    board = b"".join(lines[:90]).replace(b"FIR_929", b"CATA_200")
    board += b"D 23:00:10.1000000 GameState.DebugPrintGame() - PlayerID=1, PlayerName=One\n"
    log.write_bytes(board)
    client.advise.return_value = {"ok": True, "winProb": .8, "line": [
        {"type": "PLAY_CARD", "sourceEntityId": 34, "source": "CATA_200"},
        {"type": "CHOOSE", "targetEntityId": 32, "target": "CORE_EX1_606"},
    ]}
    client.choose.return_value = {"ok": False}
    client.request.return_value = {"ok": False}
    choice = b"".join(lines[-5:]).replace(b"Player=1", b"Player=One").replace(b"GENERAL", b"TARGET")
    choice = choice.replace(b"EX1_160a", b"TLC_602").replace(b"EX1_160b", b"CORE_EX1_606").replace(b"EX1_160", b"CATA_200")
    choice = choice.replace(b"SETASIDE", b"HAND").replace(b"id=811", b"id=31").replace(b"id=812", b"id=32")
    try:
        advisor.poll()
        assert "古神的眼线" in advisor.match["recommendation"]
        with log.open("ab") as stream:
            stream.write(choice)
        advisor.poll()
        assert advisor.match["recommendation"] is None
        with log.open("ab") as stream:
            stream.write(board + choice)
        advisor.poll()
        assert advisor.match["recommendation"] is None
        client.request.side_effect = [{"ok": True, "winProb": 0}, {"ok": True, "winProb": .4}]
        with log.open("ab") as stream:
            stream.write(choice.replace(b"id=5", b"id=6"))
        advisor.poll()
        assert "盾牌格挡" in advisor.match["recommendation"]
    finally:
        advisor.close()


def test_wild_forge_advice_names_the_hand_card(tmp_path, monkeypatch):
    advisor, client, log, lines = wild_replay(tmp_path, monkeypatch)
    client.ready_info["implementedCards"].extend(["YOG_502", "YOG_502t"])
    lines[67] = lines[67].replace(b"MINION", b"SPELL")
    lines[68] = lines[68].replace(b"value=2", b"value=4")
    lines[69] = lines[69].replace(b"ATK value=3", b"FORGE value=1")
    lines[70] = lines[70].replace(b"HEALTH", b"DECK_ACTION_COST")
    play = lines[88].replace(b"option 3", b"option 5").replace(b"error=NONE", b"error=REQ_ENOUGH_MANA")
    replay = (b"".join(lines[:90]) + play).replace(b"FIR_929", b"YOG_502")
    log.write_bytes(replay.replace("活体烈焰".encode(), "清理污染".encode()))
    client.advise.return_value = {"ok": True, "line": [
        {"type": "FORGE_CARD", "sourceEntityId": 34, "source": "YOG_502"},
    ]}
    try:
        advisor.poll()
        text = advisor.match["recommendation"]
        assert "锻造" in text and "清理污染" in text
    finally:
        advisor.close()


def test_wild_zephrys_warns_and_recommends_only_visible_wishes(tmp_path, monkeypatch):
    advisor, client, log, lines = wild_replay(tmp_path, monkeypatch)
    client.ready_info["implementedCards"].extend(["ULD_003", "CORE_CS2_029", "CS2_179", "CORE_EX1_169"])
    log.write_bytes(b"".join(lines[:90]).replace(b"FIR_929", b"ULD_003"))
    client.advise.return_value = {"ok": True, "line": [
        {"type": "PLAY_CARD", "sourceEntityId": 34, "source": "ULD_003"},
    ]}
    client.choose.return_value = {
        "ok": True,
        "options": [
            {"entityId": 801, "cardId": "CORE_CS2_029", "recommended": True},
            {"entityId": 802, "cardId": "CS2_179"},
        ],
    }
    try:
        advisor.poll()
        assert "杰弗里斯" in advisor.match["warning"] and "模拟候选" in advisor.match["warning"]
        with log.open("ab") as stream:
            stream.write(b"D 23:00:11.0000000 GameState.DebugPrintPower() - TAG_CHANGE Entity=34 tag=ZONE value=PLAY\n")
            stream.write(b"".join(lines[-12:-6]).replace(b"EDR_102t", b"ULD_003").replace(b"id=800", b"id=34"))
        advisor.poll()
        text = advisor.match["recommendation"]
        assert "选 2号位「森金持盾卫士」" in text and "火球" not in text
        assert "杰弗里斯" in advisor.match["warning"] and "客户端" in advisor.match["warning"]
        with log.open("ab") as stream:
            stream.write(lines[-6])
        advisor.poll()
        assert not advisor.match["warning"]
    finally:
        advisor.close()


def test_reno_warning_clears_when_bullet_is_visible(tmp_path, monkeypatch):
    advisor, client, log, lines = wild_replay(tmp_path, monkeypatch)
    client.ready_info["implementedCards"].extend(["WW_0700p", "WW_0700p1"])
    lines[18] = lines[18].replace(b"CS2_102", b"WW_0700p")
    log.write_bytes(b"".join(lines[:90]))
    client.advise.return_value = {"ok": True, "line": [{"type": "END_TURN"}]}
    try:
        advisor.poll()
        assert "魔法子弹" in advisor.match["warning"]
        with log.open("ab") as stream:
            stream.write(b"D 23:00:11.0000000 GameState.DebugPrintPower() - CHANGE_ENTITY - Updating Entity=13 CardID=WW_0700p1\n")
        advisor.poll()
        assert not advisor.match["warning"]
    finally:
        advisor.close()


def test_wild_choice_warns_about_hidden_deck_order(tmp_path, monkeypatch):
    advisor, client, log, lines = wild_replay(tmp_path, monkeypatch)
    client.ready_info["implementedCards"].extend(["WON_103", "CS2_179", "CORE_EX1_169"])
    log.write_bytes(b"".join(lines[:90] + lines[-12:-6]).replace(b"EDR_102t", b"WON_103"))
    client.choose.return_value = {
        "ok": True, "options": [{"entityId": 802, "cardId": "CS2_179", "recommended": True}]}
    try:
        advisor.poll()
        assert "牌库顺序" in advisor.match["warning"]
        assert "森金持盾卫士" in advisor.match["recommendation"]
    finally:
        advisor.close()


def test_lookahead_reports_complete_samples_and_real_mulligan_slots(tmp_path, monkeypatch):
    from hslegend.adapters.hearthpilot.planner import WildSession

    session = tmp_path / "Hearthstone_2026_12_16_14_00_00"
    session.mkdir()
    lines = (Path(__file__).parent / "fixtures/wild_warrior.power.log").read_bytes().splitlines(True)
    (session / "Power.log").write_bytes(b"".join(lines[:57]))
    cards = ["TLC_602", "CORE_EX1_606", "BE_009"]
    client = Mock(ready_info={"lookahead": True, "ownDeckCards": cards, "implementedCards": cards})
    client.mulligan.return_value = {
        "ok": True, "openingSearch": True, "openingSamples": 12, "replace": [{"EntityId": 33}],
    }
    monkeypatch.setattr(HearthPilotPlanner, "_ensure_client", lambda self: client)
    advisor = ReadOnlyAdvisor(tmp_path, "wild", lambda _: None, wild=WildSession("试用", "code", "m.pt", "v", ()))
    try:
        advisor.poll()
        text = advisor.match["recommendation"]
        assert "前三回合推演 12 组" in text and "替换 [3号位" in text
        assert "胜率" not in text and not client.mulligan.call_args.args[0]["hasCoin"]
    finally:
        advisor.close()


def test_lookahead_previews_summoned_attacks_only_after_a_legal_first_step(tmp_path, monkeypatch):
    from hslegend.adapters.hearthpilot.planner import WildSession

    session = tmp_path / "Hearthstone_2026_12_16_14_00_00"
    session.mkdir()
    lines = (Path(__file__).parent / "fixtures/wild_warrior.power.log").read_bytes().splitlines(True)
    (session / "Power.log").write_bytes(b"".join(lines[:90]))
    client = Mock(ready_info={
        "lookahead": True, "ownDeckCards": ["FIR_929", "FIR_929"],
        "implementedCards": ["TLC_602", "CORE_EX1_606", "FIR_929", "CS2_102", "CS2_182", "JAIL_421", "BE_009"],
    })
    play = {"type": "PLAY_CARD", "sourceEntityId": 34, "source": "FIR_929"}
    future = {"type": "MINION_ATTACK", "source": "JAIL_421", "sourceEntityId": 0, "target": "__ENEMY_HERO__"}
    client.advise.return_value = {
        "ok": True, "line": [play, future, future], "lethal": True, "winProb": 1, "neuralWinProb": 0.81,
        "candidates": [{"step": play}, {"step": {"type": "END_TURN"}, "winProb": 0.37}],
    }
    monkeypatch.setattr(HearthPilotPlanner, "_ensure_client", lambda self: client)
    advisor = ReadOnlyAdvisor(tmp_path, "wild", lambda _: None, wild=WildSession("试用", "code", "m.pt", "v", ()))
    try:
        advisor.poll()
        text = advisor.match["recommendation"]
        assert "若成功召唤" in text and text.count("突牙") == 2
        assert "斩杀" not in text and "突牙" not in text.split("当前推荐：")[-1]
        assert "模型估计胜率 81.0%" in text and "100.0%" not in text
        assert "备选首步" in text and "37.0%" not in text
        assert advisor._planner.win_prob_percent() == 81.0
    finally:
        advisor.close()


def test_lookahead_shows_a_coin_followup_but_stops_at_unseen_draws(tmp_path, monkeypatch):
    from hslegend.adapters.hearthpilot.planner import WildSession

    session = tmp_path / "Hearthstone_2026_12_16_14_00_00"
    session.mkdir()
    lines = (Path(__file__).parent / "fixtures/wild_warrior.power.log").read_text(encoding="utf-8").splitlines(True)
    lines[37] = lines[37].replace("SPELL", "MINION")
    lines[67] = lines[67].replace("MINION", "SPELL")
    lines[68] = lines[68].replace("COST value=2", "COST value=0")
    log = "".join(lines[:90]).replace("TLC_602", "NX2_050").replace("FIR_929", "GAME_005")
    log = log.replace("tag=RESOURCES_USED value=0", "tag=RESOURCES_USED value=3")
    log = log.replace("cardId=NX2_050 player=1] error=NONE", "cardId=NX2_050 player=1] error=REQ_RESOURCES")
    (session / "Power.log").write_text(log, encoding="utf-8")
    client = Mock(ready_info={
        "lookahead": True, "ownDeckCards": ["NX2_050", "CORE_EX1_606"],
        "implementedCards": ["NX2_050", "CORE_EX1_606", "GAME_005", "CS2_102", "CS2_182", "JAIL_421", "BE_009"],
    })
    coin = {"type": "PLAY_CARD", "sourceEntityId": 34, "source": "GAME_005"}
    hand = {"type": "PLAY_CARD", "sourceEntityId": 31, "source": "NX2_050"}
    unseen = {"type": "PLAY_CARD", "sourceEntityId": 0, "source": "JAIL_421"}
    client.advise.return_value = {"ok": True, "line": [coin, hand, unseen], "lethal": False}
    monkeypatch.setattr(HearthPilotPlanner, "_ensure_client", lambda self: client)
    advisor = ReadOnlyAdvisor(tmp_path, "wild", lambda _: None, wild=WildSession("试用", "code", "m.pt", "v", ()))
    try:
        advisor.poll()
        text = advisor.match["recommendation"]
        assert "若局面符合推演，可接" in text and "错误产物" in text and "突牙" not in text
        now = text.split("当前推荐：")[-1]
        assert "幸运币" in now and "错误产物" not in now
    finally:
        advisor.close()
