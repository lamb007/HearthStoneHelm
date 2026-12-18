"""Start the native Wild run from a separately preserved, untrained model."""
import hashlib
import json
import os
import re
import shutil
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


def test_repeats_and_bad_sources_cannot_replace_existing_models(pair, tmp_path):
    before = {p.name: checksum(p) for p in pair.iterdir()}
    again = initialize(STANDARD, pair)
    assert again.returncode == 2 and "already exists" in again.stderr
    assert before == {p.name: checksum(p) for p in pair.iterdir()}
    selected = tmp_path / "selected.pt"
    selected.write_bytes(b"existing version")
    bad = initialize(selected, tmp_path)
    assert bad.returncode == 2 and "SHA-256" in bad.stderr
    assert selected.read_bytes() == b"existing version"
    # A previous experiment may have retained only its frozen opponent.
    selected.rename(tmp_path / "baseline.pt")
    protected = initialize(STANDARD, tmp_path)
    assert protected.returncode == 2 and "baseline.pt" in protected.stderr
    assert (tmp_path / "baseline.pt").read_bytes() == b"existing version"
    assert not (tmp_path / "initial.pt").exists()


def test_verify_rejects_damaged_or_incompatible_checkpoints(pair, tmp_path):
    import torch

    def verify(path):
        return subprocess.run([sys.executable, ROOT / "scripts/wild_init.py", "--verify", path],
                              capture_output=True, encoding="utf-8", timeout=120)

    result = verify(pair)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == json.loads((pair / "manifest.json").read_bytes())
    shutil.copytree(pair, tmp_path, dirs_exist_ok=True)
    baseline = tmp_path / "baseline.pt"
    original = torch.load(baseline, weights_only=True, map_location="cpu")
    with baseline.open("ab") as stream:
        stream.write(b"unexpected trailing bytes")
    changed = verify(tmp_path)
    assert changed.returncode == 2 and "SHA-256" in changed.stderr
    original["wild"]["card_build"] = "old"
    torch.save(original, baseline)
    bad_build = verify(tmp_path)
    assert bad_build.returncode == 2 and "260747" in bad_build.stderr
    original["wild"]["card_build"] = "260747"
    original["vocab"]["AV_100"] = 0
    torch.save(original, baseline)
    bad_vocab = verify(tmp_path)
    assert bad_vocab.returncode == 2 and "vocabulary" in bad_vocab.stderr
    baseline.write_bytes(b"broken")
    damaged = verify(tmp_path)
    assert damaged.returncode == 2 and "baseline.pt" in damaged.stderr


@pytest.mark.skipif(not shutil.which("dotnet"), reason="requires .NET 10 SDK")
def test_cpu_services_agree_on_a_legal_wild_recommendation(pair, tmp_path, monkeypatch):
    from hslegend.adapters.hearthpilot.advisor import ReadOnlyAdvisor
    from hslegend.adapters.hearthpilot.planner import WildSession

    subprocess.run(["dotnet", "build", ROOT / "hearthpilot/exp", "-c", "Release"], check=True)
    monkeypatch.setenv("HEARTHPILOT_DEVICE", "cpu")
    session = tmp_path / "Hearthstone_2026_12_16_14_00_00"
    session.mkdir()
    code = "AAECAeP5AwzRngap9QbDgwe2lAfUlweEnQfQsgey2Afd8QeP9web9wfDiwgJj7EHjtQEx4cH/K8HsMEHnMIHxdcHlvcHh/wHAAA="
    lines = (ROOT / "tests/fixtures/wild_warrior.power.log").read_bytes().splitlines(True)
    (session / "Power.log").write_bytes(b"".join(lines[:90]))

    def replay(model):
        wild = WildSession("自组战", code, str(model), "wild-init-v1", (code,))
        advisor = ReadOnlyAdvisor(tmp_path, "wild", print, wild=wild)
        try:
            advisor.poll()
            recommendation = advisor.match["recommendation"]
            assert "T3" in recommendation and "胜率" in recommendation
            assert "当前推荐：打出3号位活体烈焰" in recommendation
            # Compare the line, value and alternatives, excluding wall-clock latency.
            return re.sub(r" · \d+ms", "", recommendation)
        finally:
            advisor.close()

    assert replay(pair / "initial.pt") == replay(pair / "baseline.pt")
