"""Run python -m scripts.generate_hero_skins when upgrading the Wild catalog."""
from collections import defaultdict
from pathlib import Path

from arriver.card_data import BUILD, catalog

ROOT = Path(__file__).resolve().parents[1]


def main():
    heroes = defaultdict(list)
    for dbf, card in catalog().items():
        if card["set"] == "HERO_SKINS" and card.get("type") == "HERO" and card.get("collectible"):
            heroes[card["cardClass"]].append(dbf)

    lines = [
        f"// Generated from HearthstoneJSON {BUILD} by python -m scripts.generate_hero_skins.",
        "using SabberStoneCore.Enums;",
        "",
        "internal static class DeckHeroes",
        "{",
        "    public static CardClass ClassFor(int dbfId) => dbfId switch",
        "    {",
    ]
    for name, ids in sorted(heroes.items()):
        ids.sort()
        for i in range(0, len(ids), 8):
            values = " or ".join(map(str, ids[i:i + 8]))
            lines.append(f"        {values} => CardClass.{name},")
    lines.extend(["        _ => CardClass.INVALID", "    };", "}", ""])
    (ROOT / "hearthpilot/exp/DeckHeroes.cs").write_text("\n".join(lines), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
