import copy
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from character_services import (
    SCHEMA_VERSION, ability_breakdown, migrate_character,
    ensure_campaign, duplicate_character, send_character_to_trash,
    restore_latest_character_backup, export_character_json, import_character_json,
    create_campaign_zip, restore_campaign_zip,
)
from character_files import read_character_json, write_character_json


def sample(name="Ark"):
    return {
        "name": name,
        "abilities": {"str": 17, "dex": 12, "con": 14, "int": 10, "wis": 10, "cha": 8},
        "manual_asi_choices": [{"ability": "str", "amount": 2}],
        "race_asi_applied": "Beastfolk|Furborn|ASI",
        "race_asi_snapshot": {
            "key": "Beastfolk|Furborn|ASI",
            "bonuses": {"str": 1, "dex": 0, "con": 0, "int": 0, "wis": 0, "cha": 0},
        },
    }


class PersistenceSprintTests(unittest.TestCase):
    def test_migrate_legacy_without_changing_original(self):
        original = sample()
        snapshot = copy.deepcopy(original)
        new = migrate_character(original)
        self.assertEqual(original, snapshot)
        self.assertEqual(new["_meta"]["schema_version"], SCHEMA_VERSION)
        self.assertEqual(new["ability_components"]["base"]["str"], 14)
        self.assertEqual(new["ability_components"]["race"]["str"], 1)
        self.assertEqual(new["ability_components"]["level"]["str"], 2)
        self.assertEqual(new["abilities"]["str"], 17)

    def test_migrate_preserves_unknown_fields(self):
        src = sample()
        src["custom_extensions"] = {"data": [1, 2, 3]}
        self.assertEqual(migrate_character(src)["custom_extensions"], src["custom_extensions"])

    def test_future_schema_is_rejected(self):
        src = sample()
        src["_meta"] = {"schema_version": 500}
        with self.assertRaisesRegex(ValueError, "futuro"):
            migrate_character(src)

    def test_ability_manual_delta_keeps_scores(self):
        src = sample()
        src["abilities_base"] = {"str": 13, "dex": 12, "con": 14, "int": 10, "wis": 10, "cha": 8}
        comps = ability_breakdown(src)
        self.assertEqual(comps["manual"]["str"], 1)
        total = sum(comps[k]["str"] for k in ("base", "race", "level", "items", "manual"))
        self.assertEqual(total, 17)

    def test_creating_campaign_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = ensure_campaign(Path(tmp) / "campaigns", "Mi Mundo")
            conf = read_character_json(p)
            self.assertEqual(conf["name"], "mi_mundo")
            conf["rules"]["edge_die"] = True
            write_character_json(p, conf)
            ensure_campaign(Path(tmp) / "campaigns", "Mi Mundo")
            self.assertTrue(read_character_json(p)["rules"]["edge_die"])

    def test_duplicate_then_send_to_trash(self):
        with tempfile.TemporaryDirectory() as tmp:
            origin = Path(tmp) / "default" / "ark.json"
            write_character_json(origin, sample())
            first = duplicate_character(origin)
            second = duplicate_character(origin)
            self.assertNotEqual(first, second)
            self.assertTrue(first.is_file())
            self.assertTrue(origin.is_file())
            self.assertTrue(read_character_json(first)["name"].endswith("(copia)"))
            deleted = send_character_to_trash(first)
            self.assertTrue(deleted.is_file())
            self.assertFalse(first.exists())
            self.assertTrue(origin.exists())

    def test_restore_previous_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ark.json"
            write_character_json(path, sample("Primera"))
            write_character_json(path, sample("Segunda"))
            restore_latest_character_backup(path)
            self.assertEqual(read_character_json(path)["name"], "Primera")

    def test_import_export_json_is_non_destructive(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "in" / "ark.json"
            write_character_json(source, sample())
            first = export_character_json(source, Path(tmp) / "out")
            second = export_character_json(source, Path(tmp) / "out")
            self.assertNotEqual(first, second)
            self.assertTrue(first.exists())
            imported = import_character_json(first, Path(tmp) / "characters")
            self.assertEqual(read_character_json(imported)["name"], "Ark")

    def test_campaign_zip_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            chars = root / "characters" / "demo"
            write_character_json(chars / "ark.json", sample())
            write_character_json(chars / "_backups" / "ark.old.json", sample("old"))
            config = ensure_campaign(root / "campaigns", "demo")
            archive = create_campaign_zip(chars, config, root / "out" / "demo.zip")
            with zipfile.ZipFile(archive) as z:
                self.assertIn("characters/ark.json", z.namelist())
                self.assertNotIn("characters/_backups/ark.old.json", z.namelist())
            one = restore_campaign_zip(archive, root / "characters", root / "campaigns", "demo")
            two = restore_campaign_zip(archive, root / "characters", root / "campaigns", "demo")
            self.assertNotEqual(one, two)
            self.assertTrue((root / "characters" / one / "ark.json").is_file())
            self.assertEqual(read_character_json(chars / "ark.json")["name"], "Ark")

    def test_zip_path_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "unsafe.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("manifest.json", json.dumps({"format": "crystalpunk-campaign", "version": 1}))
                z.writestr("../escape.json", "{}")
            with self.assertRaisesRegex(ValueError, "rutas"):
                restore_campaign_zip(archive, root / "characters", root / "campaigns", "demo")
            self.assertFalse((root / "characters" / "demo").exists())

    def test_no_automatic_overwrite_on_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "elsewhere" / "ark.json"
            target = root / "campaign" / "ark.json"
            write_character_json(source, sample("Importado"))
            write_character_json(target, sample("Original"))
            imported = import_character_json(source, target.parent)
            self.assertNotEqual(imported, target)
            self.assertEqual(read_character_json(target)["name"], "Original")

if __name__ == "__main__":
    unittest.main()
