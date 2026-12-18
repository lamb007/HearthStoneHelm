"""Apply the local engine changes to the pinned HearthPilot checkout before building."""
import argparse
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PILOT = ROOT / "hearthpilot"
PATCH = ROOT / "patches/wild.patch"


def prepare(undo=False):
    if not (PILOT / ".git").exists():
        raise SystemExit("Initialize HearthPilot with git submodule update --init --recursive")
    git = ["git", "-C", str(PILOT)]
    expected = subprocess.check_output(["git", "rev-parse", "HEAD:hearthpilot"], cwd=ROOT)
    if subprocess.check_output([*git, "rev-parse", "HEAD"]) != expected:
        raise SystemExit("HearthPilot revision differs from the pinned submodule")
    apply = [*git, "apply", "--whitespace=nowarn"]
    args = ["--reverse"] if undo else []
    inverse = [] if undo else ["--reverse"]
    already_done = subprocess.run([*apply, "--check", *inverse, PATCH], stderr=subprocess.DEVNULL)
    if already_done.returncode:
        # Git checks every hunk before writing. Never reset the user's checkout.
        subprocess.run([*apply, *args, PATCH], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--undo", action="store_true", help="Remove the applied patch before updating")
    prepare(parser.parse_args().undo)
