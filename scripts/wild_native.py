"""Shared HearthPilot worker and deck schedule for Wild self-play and duels."""
import os
import subprocess
import sys
from types import SimpleNamespace

from wild_train import ROOT, auto
import eval_autostone

EXP = ROOT / "hearthpilot/exp"


def server_options(device):
    cuda = device == "cuda"
    return SimpleNamespace(port=0, device=device, bf16=cuda, fast_sampling=cuda, compile=False)


def build_worker():
    dotnet = os.getenv("HEARTHPILOT_DOTNET") or "dotnet"
    subprocess.run([dotnet, "build", EXP, "-c", "Release", "--nologo", "-v:q"],
                   stdout=sys.stderr, check=True)
    return SimpleNamespace(dotnet=dotnet, worker=EXP / "bin/Release/net10.0/Experiment.dll")


def duel_schedule(worker, decks, first, seeds, output, **options):
    # Both native modes choose the ordered pair with AutoRun.DeckPair(seed).
    command = auto.worker_command(worker, "autostone-duel", match_mode="wild", decks=decks.resolve(),
                                  first=first, seeds=seeds, **options)
    subprocess.run([*command, "schedule_only=1", f"out={output.resolve()}"], cwd=EXP, check=True)
    plan = eval_autostone.read_results(output)
    if len(plan) != seeds * 2:
        raise ValueError("Incomplete native schedule")
    return command, plan
