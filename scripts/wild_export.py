"""Export an offline Wild model package for the Windows read-only advisor."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "arriver"))
from web_runtime.wild_models import export


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True, help="Wild checkpoint (.pt)")
    parser.add_argument("--out", type=Path, required=True, help="New package path (.hsm)")
    parser.add_argument("--report", type=Path, help="Optional evaluation JSON for this candidate")
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_text(encoding="utf-8-sig")) if args.report else None
        print(json.dumps(export(args.model, args.out, report)))
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
