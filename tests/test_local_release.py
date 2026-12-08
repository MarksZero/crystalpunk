import ast
import importlib.util
import json
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = [
    "races", "classes", "backgrounds", "rules", "spells", "spell_rules",
    "weapons", "armor", "gear", "equipment_rules", "evolutionist_data", "soulshaper_data",
]

def import_without_flet():
    fake = types.ModuleType("flet")
    fake.Page = type("Page", (), {})
    module_spec = importlib.util.spec_from_file_location("crystalpunk_local_test_app", ROOT / "app.py")
    module = importlib.util.module_from_spec(module_spec)
    with patch.dict(sys.modules, {"flet": fake}):
        module_spec.loader.exec_module(module)
    return module

class LocalReleaseChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = import_without_flet()

    def test_app_parses(self):
        ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))

    def test_required_json_present_and_decodable(self):
        for name in EXPECTED:
            with self.subTest(name=name):
                with (ROOT / "data" / f"{name}.json").open(encoding="utf-8") as f:
                    self.assertTrue(json.load(f) is not None)

    def test_catalog_nonempty(self):
        for name in ("races", "classes", "backgrounds", "weapons", "gear", "spells", "armor"):
            with self.subTest(catalog=name):
                objects = self.app.load_json(f"{name}.json")
                self.assertIsInstance(objects, list)
                self.assertTrue(all(isinstance(o, dict) and o.get("name") for o in objects))
                self.assertEqual(len(objects), len({o["name"] for o in objects}))

    def test_all_reference_names_present(self):
        self.assertEqual(len(self.app.load_json("races.json")), 21)
        self.assertEqual(len(self.app.load_json("classes.json")), 14)
        self.assertEqual(len(self.app.load_json("backgrounds.json")), 23)

    def test_defaults_have_base_abilities(self):
        obj = self.app.default_character()
        self.assertEqual(set(obj["abilities"]), set(self.app.ABILITIES))
        self.assertEqual(set(obj["abilities"].values()), {10})
        self.assertIsInstance(obj["manual_asi_choices"], list)
        self.assertIsInstance(obj["proficient_skills"], list)

    def test_local_backend_even_with_old_aws_env(self):
        env={"CRYSTALPUNK_LOCAL_ONLY": "1", "CRYSTALPUNK_STORAGE": "mysql"}
        with patch.dict(os.environ, env):
            self.assertEqual(self.app.storage_backend(), "files")
            self.assertFalse(self.app.db_enabled())

    def test_ability_modifier(self):
        self.assertEqual(self.app.ability_modifier(10), 0)
        self.assertEqual(self.app.ability_modifier(8), -1)
        self.assertEqual(self.app.ability_modifier(15), 2)

    def test_bonifier_level_progression(self):
        self.assertEqual(self.app.proficiency_bonus(1), 2)
        self.assertEqual(self.app.proficiency_bonus(5), 3)
        self.assertEqual(self.app.proficiency_bonus(17), 6)

    def test_backgrounds_exist(self):
        self.assertEqual(len(self.app.background_pool_files()), 5)

    def test_no_known_failed_v43_ui(self):
        src = (ROOT / "app.py").read_text(encoding="utf-8")
        for forbidden in ("Guía del dossier", "ft.alignment.center", "ft.ImageFit", "ft.border.all", "POINT_BUY_BUDGET", "chk.disabled = True"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden,src)

if __name__ == "__main__":
    unittest.main()
