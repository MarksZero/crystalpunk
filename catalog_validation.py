"""Comprobaciones automáticas de catálogos Crystalpunk.

Los errores detectan datos estructurales; las advertencias señalan cobertura
incompleta del material base de D&D 5e sin inventar datos nuevos.
"""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

CATALOGS = {
    "races": ("name", "subraces"),
    "classes": ("name", "hit_die", "subclasses"),
    "backgrounds": ("name",),
    "spells": ("name", "level", "classes"),
    "weapons": ("name", "damage", "properties"),
    "armor": ("name", "type"),
    "gear": ("name", "category"),
}

REQUIRED_OBJECTS = ("rules", "evolutionist_data", "soulshaper_data")


def validate_catalogs(data_dir):
    folder = Path(data_dir)
    errors, warnings, sizes = [], [], {}
    tables = {}
    for label, required in CATALOGS.items():
        try:
            data = json.loads((folder / f"{label}.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{label}: no se puede leer JSON ({exc})")
            continue
        if not isinstance(data, list):
            errors.append(f"{label}: se esperaba una lista")
            continue
        tables[label] = data
        sizes[label] = len(data)
        if not data:
            errors.append(f"{label}: catálogo vacío")
        names = []
        for idx, item in enumerate(data, 1):
            if not isinstance(item, dict):
                errors.append(f"{label}[{idx}]: se esperaba un objeto")
                continue
            for field in required:
                if field not in item:
                    errors.append(f"{label}[{idx}]: falta {field}")
            name = item.get("name")
            if not isinstance(name, str) or not name.strip():
                errors.append(f"{label}[{idx}]: nombre vacío")
            else:
                names.append(name.strip().casefold())
        duplicate_names = sorted(k for k, n in Counter(names).items() if n > 1)
        for name in duplicate_names:
            errors.append(f"{label}: nombre duplicado: {name}")
    for label in REQUIRED_OBJECTS:
        try:
            data = json.loads((folder / f"{label}.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{label}: no se puede leer JSON ({exc})")
            continue
        if not isinstance(data, dict) or not data:
            errors.append(f"{label}: se esperaba objeto no vacío")

    class_names = {x["name"] for x in tables.get("classes", [])
                   if isinstance(x, dict) and isinstance(x.get("name"), str)}
    for idx, item in enumerate(tables.get("spells", []), 1):
        if not isinstance(item, dict):
            continue
        level = item.get("level")
        if type(level) is not int or level < 0 or level > 9:
            errors.append(f"spells[{idx}]: nivel inválido")
        classes = item.get("classes", [])
        if not isinstance(classes, list):
            errors.append(f"spells[{idx}]: clases debe ser una lista")
        else:
            for cl in classes:
                if cl not in class_names:
                    errors.append(f"spells[{idx}]: clase no encontrada: {cl!r}")

    for idx, item in enumerate(tables.get("classes", []), 1):
        if not isinstance(item, dict):
            continue
        die = item.get("hit_die")
        if die not in ("d6", "d8", "d10", "d12"):
            errors.append(f"classes[{idx}]: hit_die inválido")
        subclasses = item.get("subclasses", [])
        if not isinstance(subclasses, list):
            errors.append(f"classes[{idx}]: subclases inválidas")
        if not item.get("features"):
            warnings.append(f"{item.get('name', idx)}: progresión de clase base no estructurada")

    for idx, item in enumerate(tables.get("races", []), 1):
        if not isinstance(item, dict):
            continue
        subraces = item.get("subraces")
        if subraces is not None and not isinstance(subraces, list):
            errors.append(f"races[{idx}]: subrazas inválidas")

    for idx, item in enumerate(tables.get("weapons", []), 1):
        if not isinstance(item, dict):
            continue
        if not isinstance(item.get("properties"), list):
            errors.append(f"weapons[{idx}]: propiedades inválidas")

    for idx, item in enumerate(tables.get("armor", []), 1):
        if not isinstance(item, dict):
            continue
        for key in ("base_ac_1_4", "base_ac_5_plus"):
            if key in item and type(item[key]) is not int:
                errors.append(f"armor[{idx}]: {key} inválido")

    if sizes.get("spells", 0) == 24:
        warnings.append("Hechizos: el catálogo solo contiene los 24 nuevos de Crystalpunk; falta el catálogo base autorizado")
    return {"ok": not errors, "errors": errors, "warnings": warnings, "counts": sizes}


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Validación de JSON Crystalpunk")
    parser.add_argument("--data", default=str(Path(__file__).resolve().parent / "data"))
    args = parser.parse_args()
    report = validate_catalogs(args.data)
    for entry in report["errors"]:
        print("ERROR:", entry)
    for entry in report["warnings"]:
        print("AVISO:", entry)
    print("Catálogos:", report["counts"])
    raise SystemExit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
