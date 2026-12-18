"""Offline Wild model packages. A manifest binds the report to the exact weights."""
import hashlib
import io
import json
import re
import tempfile
import zipfile
from pathlib import Path

from wild_checkpoint import VOCAB_SHA256, load_wild

MAX_PACKAGE = 128 * 1024 * 1024
MAX_MANIFEST = 4 * 1024 * 1024


def describe(path, evaluation):
    with zipfile.ZipFile(path) as checkpoint:
        entries = checkpoint.infolist()
        if (sum(e.file_size for e in entries) > MAX_PACKAGE
                or any(e.filename.endswith("/constants.pkl") for e in entries)):
            raise ValueError("仅支持 wild_train 导出的权重文件。")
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
    if evaluation and evaluation.get("candidate_sha256", digest) != digest:
        raise ValueError("评测报告的 candidate_sha256 与模型权重不符。")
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
        if destination.exists():
            raise ValueError("已导入此模型。")
        folder.rename(destination)


def verify(root, model_id):
    if not isinstance(model_id, str) or not re.fullmatch("[a-f0-9]{64}", model_id):
        raise ValueError("请选择已导入的狂野模型。")
    folder = root / model_id
    info = read_manifest(folder)
    path = folder / "model.pt"
    if info != {"id": model_id, **describe(path, info["evaluation"])}:
        raise ValueError("狂野模型校验失败，请重新导入。")
    return dict(info, path=str(path))


def selected_id(root):
    path = root / "selected.json"
    return json.loads(path.read_bytes())["id"] if path.exists() else None


def update(root, body):
    action = body.get("action")
    if action == "import":
        try:
            install(root, body.get("package"))
        except (zipfile.BadZipFile, json.JSONDecodeError) as exc:
            raise ValueError("模型包损坏，请重新复制或导出 .hsm 文件。") from exc
    elif action == "select":
        model = verify(root, body.get("id"))
        with tempfile.TemporaryDirectory(dir=root) as directory:
            path = Path(directory) / "selected.json"
            path.write_text(json.dumps({"id": model["id"]}), encoding="utf-8")
            path.replace(root / path.name)
    elif action != "list":
        raise ValueError("未知的狂野模型操作。")
    models = []
    for folder in sorted(root.glob("?" * 64)):
        if not folder.is_dir():
            continue
        try:
            models.append(read_manifest(folder))
        except (ValueError, OSError) as exc:
            models.append({"id": folder.name, "error": f"模型说明无法读取，请检查模型目录。{exc}"})
    return dict(models=models, selected_id=selected_id(root))
