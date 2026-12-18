"""Personal decks for Wild advice. The player alone chooses the active deck."""
import json
import tempfile
import threading
from pathlib import Path
from uuid import uuid4

from hslegend.adapters.hearthpilot.diagnostics import diagnose

# The validator builds a shared .NET project. Keep it off the controller lock.
_scan_lock = threading.Lock()


def validate(body):
    name, code = body.get("name"), body.get("code")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("请填写套牌名称。")
    if not isinstance(code, str):
        raise ValueError("请粘贴套牌代码。")
    with _scan_lock:
        return diagnose({name.strip(): code})["decks"][name.strip()]


def load(path: Path):
    try:
        data = json.loads(path.read_bytes())
        decks = data["decks"]
        selected = data["selected_id"]
        if not isinstance(decks, list) or not all(
            isinstance(d, dict) and d["format"] in (1, 2)
            and all(isinstance(d[k], str) and d[k].strip() for k in ("id", "name", "code"))
            for d in decks
        ):
            raise ValueError
        ids = {d["id"] for d in decks}
        if len(ids) != len(decks) or (selected is not None and selected not in ids):
            raise ValueError
        return data
    except FileNotFoundError:
        return {"decks": [], "selected_id": None}
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise ValueError(f"无法读取狂野套牌库，请检查 {path}") from exc


def selected_deck(path: Path):
    data = load(path)
    return next((d for d in data["decks"] if d["id"] == data["selected_id"]), None)


def update(path: Path, body, validated):
    data = load(path)
    action = body.get("action")
    if action == "list":
        return data
    decks = data["decks"]
    deck = next((d for d in decks if d["id"] == body.get("id")), None)
    if deck is None and (action != "save" or "id" in body):
        raise ValueError("套牌不存在，请刷新套牌库。")
    if action == "save":
        name = body["name"].strip()
        if any(d is not deck and d["name"] == name for d in decks):
            raise ValueError("套牌名称已存在，请使用其他名称。")
        if deck is None:
            deck = {"id": uuid4().hex}
            decks.append(deck)
        deck.update(name=name, code=validated["code"], format=validated["format"])
    elif action == "select":
        data["selected_id"] = deck["id"]
    elif action == "delete":
        decks.remove(deck)
        if data["selected_id"] == deck["id"]:
            data["selected_id"] = None
    else:
        raise ValueError("未知的套牌操作。")

    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(json.dumps(data, ensure_ascii=False).encode())
    try:
        Path(tmp.name).replace(path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return data
