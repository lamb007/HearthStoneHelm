"""Compatibility checks shared by the offline trainer and Wild model importer."""
import hashlib
import json
import math
import pickle

from card_data import BUILD

# Schema 1 uses r12a-eotv3-mild-18k plus all sets with Wild collectible
# printings in build 260747. Pin the mapping, not just the vocabulary size.
VOCAB_SHA256 = "8cb1c77b3021dafbbdc43a90022a7a9a8529e6e0a668eb0948b8fb319d97ac28"
CONFIG_SHA256 = "814c178b08bfd4629a63ec55b38de9b2f518355166141f415bd479f82830c2c0"
LAYOUT_SHA256 = "06abba95354e7cca9ae03c7c2b597bcf7d5eab864e83d8bf179413eae8e8ecf3"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def load_wild(path, *, initial=False):
    """Return the weights-only checkpoint after checking its model and training metadata."""
    import torch

    try:
        data = torch.load(path, map_location="cpu", weights_only=True)
        meta = data.get("wild")
        if (not isinstance(meta, dict) or meta.get("schema") != 1 or meta.get("match_mode") != "wild"
                or meta.get("card_build") != BUILD or not meta.get("version", "").strip()
                or meta.get("kind") not in ("general", "specialist")):
            raise ValueError(f"Expected Wild model schema 1, card build {BUILD}")
        if initial:
            if (meta.get("stage") != "initial" or meta["kind"] != "general" or "training" in meta
                    or meta.get("vocab_sha256") != VOCAB_SHA256):
                raise ValueError("Expected an untrained Wild initial model with compatible vocabulary")
        else:
            training = meta["training"]
            decks = training["decks"]
            if (not isinstance(decks, list) or not decks or not all(isinstance(c, str) and c for c in decks)
                    or training["games"] < 1 or training["epochs"] < 1 or not math.isfinite(training["loss"])
                    or (meta["kind"] == "specialist" and meta.get("deck_code") not in decks)):
                raise ValueError("Invalid Wild training metadata")
        if data.get("unknown_card_id_start") is not None or digest(data["vocab"]) != VOCAB_SHA256:
            raise ValueError(f"Incompatible Wild vocabulary for build {BUILD}")
        if digest(data["config"]) != CONFIG_SHA256:
            raise ValueError("Incompatible Wild model configuration")
        state = data["state_dict"]
        layout = {k: (str(v.dtype), list(v.shape)) for k, v in state.items()}
        if digest(layout) != LAYOUT_SHA256 or not all(torch.isfinite(v).all() for v in state.values()):
            raise ValueError("Invalid Wild model weights")
        return data
    except (KeyError, AttributeError, TypeError, RuntimeError, pickle.UnpicklingError, EOFError, IndexError) as exc:
        raise ValueError(f"Invalid Wild checkpoint: {exc}") from exc
