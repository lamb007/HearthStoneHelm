"""Start the native Wild run from a separately preserved, untrained model."""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from env_bootstrap import DEFAULT_CHECKPOINT_FILENAME, DEFAULT_CHECKPOINT_SHA256
from wild_checkpoint import VOCAB_SHA256, digest

ROOT = Path(__file__).resolve().parents[1]
STANDARD = Path(os.getenv("HELM_STANDARD_PT", ROOT / "hearthpilot/checkpoints" / DEFAULT_CHECKPOINT_FILENAME))


def initialize(source, out):
    return subprocess.run([sys.executable, ROOT / "scripts/wild_init.py", "--init", source,
                           "--out", out, "--version", "wild-init-v1"],
                          capture_output=True, encoding="utf-8", timeout=120)


@pytest.fixture(scope="module")
def pair(tmp_path_factory):
    if not STANDARD.exists():
        pytest.skip("requires official standard checkpoint")
    out = tmp_path_factory.mktemp("wild") / "init"
    result = initialize(STANDARD, out)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == json.loads((out / "manifest.json").read_bytes())
    return out


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_initial_and_frozen_models_preserve_the_official_weights(pair):
    import torch

    initial, baseline = pair / "initial.pt", pair / "baseline.pt"
    report = json.loads((pair / "manifest.json").read_bytes())
    assert not initial.samefile(baseline)
    assert checksum(initial) == checksum(baseline) == report["initial_sha256"] == report["baseline_sha256"]
    assert checksum(STANDARD) == DEFAULT_CHECKPOINT_SHA256 == report["source_sha256"]
    standard = torch.load(STANDARD, weights_only=True, map_location="cpu")
    model = torch.load(initial, weights_only=True, map_location="cpu")
    assert model["wild"]["stage"] == "initial"
    assert model["wild"]["version"] == report["version"] == "wild-init-v1"
    assert report["match_mode"] == "wild" and report["card_build"] == "260747"
    assert digest(model["vocab"]) == VOCAB_SHA256 == report["vocab_sha256"]
    assert model["vocab"].items() > standard["vocab"].items()
    for name, reference in standard["state_dict"].items():
        actual = model["state_dict"][name]
        assert torch.equal(actual[:len(reference)] if reference.ndim else actual, reference), name
