"""Offline Wild model packages. A manifest binds the report to the exact weights."""
import hashlib
import io
import json
import re
import tempfile
import zipfile
from pathlib import Path

from card_data import BUILD
from wild_checkpoint import VOCAB_SHA256, load_wild

MAX_PACKAGE = 128 * 1024 * 1024
MAX_MANIFEST = 4 * 1024 * 1024


def valid_model_id(value):
    return isinstance(value, str) and bool(re.fullmatch("[a-f0-9]{64}", value))


def decision_bytes(decision):
    return (json.dumps(decision, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def validate_decision(report, version, digest):
    decision = report.get("decision")
    if (not isinstance(decision, dict)
            or hashlib.sha256(decision_bytes(decision)).hexdigest() != report.get("decision_sha256")):
        raise ValueError("换版判断与 decision_sha256 不符，请重新导出。")
    versions = decision.get("versions")
    result = versions.get(version) if isinstance(versions, dict) else None
    if (report.get("cross") is not True or not isinstance(result, dict)
            or result.get("candidate_sha256") != digest or decision.get("vocab_sha256") != VOCAB_SHA256
            or report.get("baseline") != decision.get("baseline")
            or report.get("baseline_sha256") != decision.get("baseline_sha256")):
        raise ValueError("换版判断与模型版本、权重、词表或基准不匹配。")


def describe(path, evaluation):
    with zipfile.ZipFile(path) as checkpoint:
        entries = checkpoint.infolist()
        if (sum(e.file_size for e in entries) > MAX_PACKAGE
                or any(e.filename.endswith("/constants.pkl") for e in entries)):
            raise ValueError("仅支持狂野训练程序导出的权重文件。")
    try:
        data = load_wild(path)
    except ValueError as exc:
        if "vocabulary" in str(exc):
            raise ValueError("狂野词表不兼容，请使用对应卡牌版本重新训练。") from exc
        raise ValueError(f"狂野模型版本不兼容或权重损坏，请检查训练输出。{exc}") from exc
    info = data["wild"]
    if evaluation is not None and (not isinstance(evaluation, dict)
                                   or evaluation.get("candidate") != info["version"]):
        raise ValueError("评测报告的 candidate 必须与模型版本一致。")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if evaluation:
        # Older packages could include a version-only summary.
        duel = evaluation.get("cross") or "native" in evaluation
        required = duel or info["training"].get("method") == "exit"
        if (required or "candidate_sha256" in evaluation) and evaluation.get("candidate_sha256") != digest:
            raise ValueError("评测报告的 candidate_sha256 缺失或与模型权重不符。")
        for field in ("candidate_vocab_sha256", "baseline_vocab_sha256"):
            if (evaluation.get("cross") or field in evaluation) and evaluation.get(field) != VOCAB_SHA256:
                raise ValueError(f"评测报告的 {field} 缺失或与模型词表不符。")
        for field in ("match_mode", "card_build"):
            if (duel or field in evaluation) and evaluation.get(field) != info[field]:
                raise ValueError(f"评测报告的 {field} 必须与模型一致。")
        if "decision" in evaluation or "decision_sha256" in evaluation:
            validate_decision(evaluation, info["version"], digest)
    return {**info, "sha256": digest, "vocab_sha256": VOCAB_SHA256,
            "vocab_size": len(data["vocab"]), "evaluation": evaluation}


def export(model, target, evaluation):
    if target.exists():
        raise ValueError(f"Output already exists: {target}")
    try:
        info = describe(model, evaluation)
    except zipfile.BadZipFile as exc:
        raise ValueError("模型文件损坏，请重新训练或复制 .pt 文件。") from exc
    manifest = json.dumps(info, allow_nan=False).encode()
    if len(manifest) > MAX_MANIFEST:
        raise ValueError("模型说明和评测报告不得超过 4 MiB。")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        package = Path(folder) / "transfer.hsm"
        with zipfile.ZipFile(package, "w") as archive:
            archive.write(model, "model.pt")
            archive.writestr("manifest.json", manifest)
        if package.stat().st_size > MAX_PACKAGE:
            raise ValueError("模型包不得超过 128 MiB。")
        target.hardlink_to(package)
    return info


def read_manifest(folder):
    raw = (folder / "manifest.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != folder.name:
        raise ValueError("模型说明已损坏，请重新导入。")
    return {**json.loads(raw), "id": folder.name}


def install(root, package):
    if not isinstance(package, bytes) or not 0 < len(package) <= MAX_PACKAGE:
        raise ValueError("请选择不超过 128 MiB 的 .hsm 模型包。")
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as temp:
        folder = Path(temp) / "model"
        folder.mkdir()
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            if sorted(archive.namelist()) != ["manifest.json", "model.pt"]:
                raise ValueError("模型包必须包含 manifest.json 和 model.pt，请重新导出。")
            for entry in archive.infolist():
                limit = MAX_MANIFEST if entry.filename == "manifest.json" else MAX_PACKAGE
                if entry.compress_type != zipfile.ZIP_STORED or entry.file_size > limit:
                    raise ValueError("模型包格式或大小不兼容，请重新导出。")
            raw = archive.read("manifest.json")
            (folder / "manifest.json").write_bytes(raw)
            (folder / "model.pt").write_bytes(archive.read("model.pt"))
        info = json.loads(raw)
        json.dumps(info, allow_nan=False)
        if not isinstance(info, dict) or info != describe(folder / "model.pt", info.get("evaluation")):
            raise ValueError("模型包校验失败，请重新导出。")
        destination = root / hashlib.sha256(raw).hexdigest()
        if not destination.exists():
            folder.rename(destination)
        elif "error" in inspect_model(destination):
            # A fully validated package with the same manifest digest can
            # repair its own files, never a different installed version.
            for name in ("model.pt", "manifest.json"):
                (folder / name).replace(destination / name)
        else:
            raise ValueError("已导入此模型。")


def verify(root, model_id, deck_code=None):
    if not valid_model_id(model_id):
        raise ValueError("请选择已导入的狂野模型。")
    folder = root / model_id
    path = folder / "model.pt"
    try:
        info = read_manifest(folder)
        if info != {"id": model_id, **describe(path, info["evaluation"])}:
            raise ValueError("狂野模型文件已更改或损坏，请重新导入。")
    except FileNotFoundError as exc:
        raise ValueError("模型文件缺失，请重新导入原模型包。") from exc
    except zipfile.BadZipFile as exc:
        raise ValueError("模型权重损坏，请重新导入原模型包。") from exc
    if deck_code is not None and info["kind"] == "specialist" and info["deck_code"] != deck_code:
        raise ValueError("专项模型与当前套牌不匹配，请选择对应套牌或启用通用模型。")
    # The offline exporter needs only weights. Activation also needs a usable
    # opponent catalog for the Wild advisor worker.
    from hslegend.adapters.hearthpilot.diagnostics import validate_training_decks

    try:
        validate_training_decks(info["training"]["decks"])
    except ValueError as exc:
        raise ValueError(f"模型中的训练套牌无效，请检查训练数据。{exc}") from exc
    return dict(info, path=str(path))


def selection(root):
    path = root / "selected.json"
    if not path.exists():
        return None, None
    data = json.loads(path.read_bytes())
    current, previous = data["id"], data.get("previous_id")
    if not valid_model_id(current) or (previous is not None and not valid_model_id(previous)):
        raise ValueError("狂野模型选择记录损坏，请检查 selected.json。")
    return current, previous


def selected_id(root):
    return selection(root)[0]


def update(root, body, deck_code=None):
    action = body.get("action")
    current, previous = selection(root)
    if action == "import":
        try:
            install(root, body.get("package"))
        except (zipfile.BadZipFile, json.JSONDecodeError) as exc:
            raise ValueError("模型包损坏，请重新复制或导出 .hsm 文件。") from exc
    elif action in ("select", "rollback"):
        if action == "rollback" and (not previous or body.get("id") != previous):
            raise ValueError("上一版本已变更或不存在，请重新打开模型列表。")
        model = verify(root, body.get("id"), deck_code)
        if model["id"] != current:
            current, previous = model["id"], current
            with tempfile.TemporaryDirectory(dir=root) as directory:
                path = Path(directory) / "selected.json"
                path.write_bytes(json.dumps({"id": current, "previous_id": previous}).encode())
                path.replace(root / path.name)
    elif action != "list":
        raise ValueError("未知的狂野模型操作。")
    ids = {p.name for p in root.glob("?" * 64) if valid_model_id(p.name)}
    models = [inspect_model(root / model_id, deck_code) for model_id in
              dict.fromkeys([current, previous, *sorted(ids)]) if model_id]
    return dict(models=models, selected_id=current, previous_id=previous)


def inspect_model(folder, deck_code=None):
    # Installation validated the tensors. Check their fingerprint for browsing
    # without loading every checkpoint into Torch on console startup.
    info = {"id": folder.name}
    try:
        info = read_manifest(folder)
        if (info["schema"] != 1 or info["match_mode"] != "wild" or info["card_build"] != BUILD
                or info["vocab_sha256"] != VOCAB_SHA256):
            raise ValueError(f"格式、卡牌版本或词表不兼容，请使用构建 {BUILD} 重新导出。")
        with (folder / "model.pt").open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != info["sha256"]:
                raise ValueError("模型权重损坏，请重新导入原模型包。")
        if info["kind"] == "specialist" and deck_code and info["deck_code"] != deck_code:
            info["deck_mismatch"] = True
        return info
    except FileNotFoundError:
        error = "模型文件缺失，请重新导入原模型包。"
    except (ValueError, OSError, KeyError, TypeError) as exc:
        error = f"无法使用此版本。{exc}"
    return {"id": folder.name, "version": info.get("version"), "error": error}
