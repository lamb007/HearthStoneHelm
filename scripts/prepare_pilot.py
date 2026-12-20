"""Apply the local engine changes to the pinned HearthPilot checkout before building."""
import argparse
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PILOT = ROOT / "hearthpilot"
PATCH = ROOT / "patches/wild.patch"
LOOKAHEAD = ROOT / "patches/lookahead.patch"


def prepare(undo=False):
    if not (PILOT / ".git").exists():
        raise SystemExit("Initialize HearthPilot with git submodule update --init --recursive")
    git = ["git", "-C", str(PILOT)]
    expected = subprocess.check_output(["git", "rev-parse", "HEAD:hearthpilot"], cwd=ROOT)
    if subprocess.check_output([*git, "rev-parse", "HEAD"]) != expected:
        raise SystemExit("HearthPilot revision differs from the pinned submodule")
    apply = [*git, "apply", "--whitespace=nowarn"]
    def applied(patch):
        return subprocess.run([*apply, "--check", "--reverse", patch],
                              stderr=subprocess.DEVNULL).returncode == 0

    # The second patch edits lines introduced by the first. Check and undo it
    # first, so an already prepared tree is never patched a second time.
    if applied(LOOKAHEAD):
        if not undo:
            return
        subprocess.run([*apply, "--reverse", LOOKAHEAD], check=True)
    if undo:
        if subprocess.run([*apply, "--check", PATCH], stderr=subprocess.DEVNULL).returncode:
            subprocess.run([*apply, "--reverse", PATCH], check=True)
    else:
        if not applied(PATCH):
            subprocess.run([*apply, PATCH], check=True)
        subprocess.run([*apply, LOOKAHEAD], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--undo", action="store_true", help="Remove the applied patch before updating")
    prepare(parser.parse_args().undo)
