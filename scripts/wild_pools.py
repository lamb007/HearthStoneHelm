"""Rebuild the embedded Wild generation catalog from the scanner's pinned input."""
import gzip
import xml.etree.ElementTree as ET

from scripts.wild_scan import BUILD, ROOT, catalog, wild


def generate():
    cards = catalog(ROOT / f"hearthpilot/data/wild/{BUILD}/cards.json")
    dest = ROOT / "hearthpilot/fasterstone/engine/SabberStoneCore/resources/Data"
    # HearthstoneJSON omits a few generation restrictions. Preserve the engine's
    # Colossal, Herald and Old God tags for the same printing.
    existing = {int(c.attrib["dbfId"]): c for c in
                ET.parse(dest / "OfflinePoolCatalog.xml").findall("Members/Card")}
    pool = ET.Element("Wild", build=BUILD)
    for dbf, c in sorted(cards.items()):
        if not wild(c) or sum(c.get("runeCost", {}).values()) >= 3:
            continue
        row = ET.SubElement(pool, "Card", dbfId=str(dbf), cardId=c["id"], scope="Past",
                            set=c["set"], proofKey=BUILD, registrationKind="legacy",
                            type=c["type"], cost=str(c["cost"]), attack=str(c.get("attack", 0)),
                            health=str(c.get("health", 0)), rarity=c["rarity"],
                            spellSchool=c.get("spellSchool", "NONE"))
        for name in c.get("classes") or [c["cardClass"]]:
            ET.SubElement(row, "Class", name=name)
        for name in c.get("races") or ([c["race"]] if "race" in c else []):
            ET.SubElement(row, "Race", name=name)
        tags = {}
        if dbf in existing and existing[dbf].get("cardId") == c["id"]:
            tags.update({t.get("id"): t.get("value") for t in existing[dbf].findall("Tag")
                         if t.get("id") in {"2247", "4538", "4754"}})
        if "COLOSSAL" in c.get("mechanics", []):
            tags.setdefault("2247", "1")
        for key, value in tags.items():
            ET.SubElement(row, "Tag", id=key, value=value)
    with (dest / "WildPool.xml.gz").open("wb") as f:
        with gzip.GzipFile(filename="", fileobj=f, mode="wb", mtime=0) as output:
            ET.ElementTree(pool).write(output, encoding="utf-8")


if __name__ == "__main__":
    generate()
