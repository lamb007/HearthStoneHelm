"""Verify #83's CLI output and compare with an optional stock turn_log."""
import gzip
import json
from pathlib import Path
import sys


def read(path):
    with (gzip.open if path.suffix == ".gz" else open)(path, "rt", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def check(folder, reference=None):
    path = folder / "turns.jsonl"
    turns = read(path if path.exists() else folder / "turns.jsonl.gz")
    games = sorted(read(folder / "games.jsonl"), key=lambda row: row["Seat"])
    assert [game["Seat"] for game in games] == [1, 2]
    if reference:
        # Workers may finish in a different order.
        def ordered(rows):
            return sorted(rows, key=lambda row: (row["Seat"], row["Turn"]))

        stock = [{k: v for k, v in row.items() if k != "Decisions"} for row in turns]
        assert ordered(stock) == ordered(read(reference))

    assert len(turns) == sum(game["Turns"] for game in games)
    for game in games:
        assert game["Seed"] == 7800066 and game["Winner"] in (1, 2) and not game.get("Error")
        assert (game["Primary"], game["Opponent"]) == ("奇迹德", "恩佐斯贼")
        seat = game["Seat"]
        rows = [row for row in turns if row["Seat"] == seat]
        assert [row["Turn"] for row in rows] == list(range(1, game["Turns"] + 1))
        own = [row for row in rows if row["ActorSeat"] == seat]
        actions = [step for row in own for step in row["Decisions"]]
        assert len(actions) == game["Steps"]
        assert all(step["Reused"] or "Beam" in step or len(step["Legal"]) == 1 for step in actions)
        assert sum(step["Reused"] for step in actions) == game["PlanReuseHits"]
        for row in rows:
            assert row["Seed"] == game["Seed"] and row["Winner"] == game["Winner"]
            assert row["Deck"] == game["Primary" if row["ActorSeat"] == seat else "Opponent"]
            assert not row["TelemetryErrorCount"] and len(row["Decisions"]) == len(row["Actions"])
            for step in row["Decisions"]:
                assert step["Move"] in step["Legal"] and "OwnHp" in step["After"]
                if "Beam" in step:
                    beam = step["Beam"]
                    assert not step["Reused"] and set(beam.get("Roots", [])) <= set(step["Legal"])
                    finalists = beam["Finalists"]
                    best = finalists[beam["Winner"]]
                    assert best["Path"][0] == step["Move"]
                    assert best["EV"] == max(plan["EV"] for plan in finalists)
        faces = [row["Turn"] for row in own if row["UnusedMinionFaceAttacks"] or row["UnusedHeroFaceAttack"]]
        print(f"seat {seat}, winner {game['Winner']}, {len(rows)} turns, {len(actions)} Druid actions, "
              f"{game[f'MissedFreeDamageSeat{seat}']} flags, unused face attacks on {faces}")


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent
    check(folder, Path(sys.argv[2]) if len(sys.argv) > 2 else None)
