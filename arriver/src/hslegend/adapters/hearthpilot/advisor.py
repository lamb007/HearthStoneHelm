"""Read Power.log and publish advice without instantiating an input controller."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Callable

import log_op
from log_state import LogState, update_state
from power_log import find_latest_power_log
from strategy import StrategyState

from .planner import HearthPilotPlanner, WildSession


class ReadOnlyAdvisor:
    def __init__(self, root: Path, strategy: str, emit: Callable[[str], None], *, wild: WildSession | None = None):
        self.wild = wild
        self.root = root
        self.strategy = strategy
        self.emit = emit
        self.match: dict | None = None
        self.stopped = threading.Event()
        self._path = None
        self._offset = 0
        self._inode = None
        self._state = LogState()
        self._planner: HearthPilotPlanner | None = None
        self._decision = None
        self._reports: list[str] = []
        self._awaiting_options = False

    def stop(self):
        self.stopped.set()

    def close(self):
        if self._planner:
            self._planner.close()
        self._planner = None
        self._path = None
        self._decision = None
        self.match = None

    def _read(self, path: Path):
        stat = path.stat()
        if path != self._path or stat.st_ino != self._inode or stat.st_size < self._offset:
            self.close()
            self._state = LogState()
            # A fixed path disables the planner's own tailer. Both parsers must
            # observe the same complete lines, including during log rotation.
            self._planner = HearthPilotPlanner(
                strategy_key=self.strategy, wild=self.wild, log_path=path, report=self._reports.append,
                respect_wall_timers=False, assemble_detector=lambda: False,
            )
            self._path, self._inode, self._offset = path, stat.st_ino, 0
        if stat.st_size == self._offset:
            return
        with path.open("rb") as stream:
            stream.seek(self._offset)
            data = stream.read()
        end = data.rfind(b"\n") + 1
        if not end:
            return
        self._offset += end
        # On mid-session attachment only the latest match matters.
        start = data.rfind(b"GameState.DebugPrintPower() - CREATE_GAME", 0, end)
        start = data.rfind(b"\n", 0, start) + 1 if start >= 0 else 0
        lines = [line.rstrip(" \t") for line in data[start:end].decode("utf-8", errors="replace").splitlines()]
        for line in lines:
            if "GameState.SendOption()" in line or "GameState.SendChoices()" in line:
                self._awaiting_options = True
            elif ("GameState.DebugPrintOptions() - id=" in line
                  or "GameState.DebugPrintEntityChoices() - id=" in line
                  or line.endswith(" - CREATE_GAME")):
                self._awaiting_options = False
            record = log_op.parse_line(line)
            if record is not None:
                update_state(self._state, record)
        planner = self._planner
        if start or any(line.endswith(" - CREATE_GAME") for line in lines):
            self.match = None
            self._decision = None
            planner.reset_game()
        planner.sync_decks_log(path.parent / "Decks.log")
        planner.feed_lines(lines)

    def _key(self):
        if self._awaiting_options:
            return None
        tracker = self._planner.tracker
        payload = tracker.advisor_request()
        if payload:
            # The same options id can survive a board update. Freeze mutable
            # request lists and include changes to legal targets as well.
            return (payload["type"], tracker.advisor_choice_id(payload), self._state.game_generation,
                    json.dumps(payload, sort_keys=True), repr(tracker.option_entries), repr(tracker.sub_options),
                    self._planner.unsupported_cards())
        if not self.wild and self._state.general_choice_pending:
            return "choice", self._state.general_choice_id, self._state.game_generation
        return None

    def poll(self):
        path = find_latest_power_log(self.root)
        if not path:
            self.close()
            return
        self._read(path)
        planner = self._planner
        state = self._state
        if not planner.tracker.in_game or not state.available or not state.my_entity_id:
            self.match = None
            self._decision = None
            return
        turn = state.game_num_turns_in_play
        mulligan = state.game_step == "BEGIN_MULLIGAN"
        ours = state.is_my_turn
        previous = self.match or {}
        key = self._key()
        changed = key != self._decision or turn != previous.get("turn")
        self.match = {
            "id": previous.get("id") or str(time.monotonic_ns()),
            "started": previous.get("started") or time.time(),
            "turn": turn, "our_turn": ours, "mulligan": mulligan,
            "recommendation": None if changed else previous.get("recommendation"),
        }
        if self.wild:
            self.match.update(deck=planner.tracker.deck_name, model=self.wild.version,
                              warning=planner.approximation_warning())
        if turn != previous.get("turn") or ours != previous.get("our_turn"):
            self.emit("起手换牌" if mulligan else ("我方回合开始" if ours else "对手回合开始"))
        if not key:
            self._decision = None
            return
        if not changed or self.stopped.is_set():
            return
        snapshot = StrategyState(state)
        snapshot.log_revision = state.revision
        self._reports.clear()
        if key[0] == "mulligan":
            slots = planner.choose_mulligan(snapshot)
            replace = "、".join(f"{i+1}号位" for i in slots)
            fallback = "替换 " + replace if slots else "全部保留"
        else:
            actions, _ = planner.plan(snapshot, 0, stopped=self.stopped.is_set)
            if not actions:
                return
            fallback = actions[0].raw_instruction
        if self.stopped.is_set():
            return
        # The player can act while a search is running. Never publish the old
        # result if a newer options block or another game has arrived.
        match = self.match
        if find_latest_power_log(self.root) != path:
            self.close()
            return
        self._read(path)
        if self.match is not match or not planner.tracker.in_game or self._key() != key:
            self.match = None if not planner.tracker.in_game else self.match
            return
        text = self._reports[-1] if self._reports else f"[策略推荐] T{turn} 推荐：{fallback}"
        text = text.replace("当前执行：", "当前推荐：")
        self._decision = key
        self.match = {**match, "recommendation": text}
        self.emit(text)
