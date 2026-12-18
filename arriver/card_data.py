"""Pinned zhCN data shared by the client and offline deck validation."""
import hashlib
import json
import os
import tempfile
from pathlib import Path
from urllib.request import urlopen

BUILD = "260747"
DEFAULT_CARDS = Path(__file__).resolve().with_name("cards.json")
URL = f"https://api.hearthstonejson.com/v1/{BUILD}/zhCN/cards.json"
SHA256 = "71623ae5469a21917bec06dbbc5acdfbaf09f6f52a33bfd1bc790deb06909e9c"


def verify_catalog(data, path):
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError(f"卡牌库校验失败，请核对 {BUILD} 数据源或缓存 {path}")


def catalog(path=DEFAULT_CARDS, *, refresh=False):
    path = Path(path)
    download = refresh or not path.exists()
    if download:
        with urlopen(os.getenv("HS_JSON_URL", URL),
                     timeout=int(os.getenv("HS_DOWNLOAD_TIMEOUT_SECONDS", "60"))) as response:
            data = response.read()
    else:
        data = path.read_bytes()
    verify_catalog(data, path)
    if download:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(data)
        try:
            Path(tmp.name).replace(path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    return {c["dbfId"]: c for c in json.loads(data)}
