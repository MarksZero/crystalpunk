import json
import tempfile
import unittest
from pathlib import Path

from quality_tools import (
    field_changes, record_change, glossary_markdown,
    readonly_character_html, translate_term, AUDIT_LIMIT,
)
from catalog_validation import validate_catalogs


class QualityToolsTests(unittest.TestCase):
    def test_history_records_changed_fields_only(self):
        previous = {"name": "Uno", "level": 1, "_meta": {"saved_at": "old"}}
        current = {"name": "Uno", "level": 2, "_meta": {"saved_at": "new"}}
        self.assertEqual(field_changes(previous, current), ["level"])
        entry = record_change(current, previous)
        self.assertEqual(entry["fields"], ["level"])
        self.assertIsNone(record_change(current, current.copy()))

    def test_history_limit_and_creation(self):
        sheet = {"name": "Ara"}
        self.assertEqual(record_change(sheet, None)["fields"], ["ficha_creada"])
        for i in range(AUDIT_LIMIT + 5):
            old = {"level": i}
            sheet["level"] = i + 1
            record_change(sheet, old)
        self.assertEqual(len(sheet["change_history"]), AUDIT_LIMIT)

    def test_glossary(self):
        self.assertEqual(translate_term("hit_dice", "es"), "Dados de golpe")
        self.assertEqual(translate_term("hit_dice", "en"), "Hit Dice")
        self.assertIn("Espacios de conjuro", glossary_markdown("es"))
        with self.assertRaises(ValueError):
            glossary_markdown("fr")

    def test_readonly_html_escapes_untrusted_fields(self):
        sheet = {
            "name": "<script>alert(1)</script>",
            "notes": "<img src=x onerror=alert(1)>",
            "weapons": [{"name": '<b>Arma</b>'}],
            "abilities": {"str": 13},
        }
        page = readonly_character_html(sheet)
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;img", page)
        self.assertNotIn("contenteditable", page)
        self.assertNotIn("<input", page)
        self.assertNotIn("javascript:", page)
        self.assertIn("<!doctype html>", page)

    def test_readonly_does_not_mutate(self):
        character = {"name": "M", "notes": "Texto"}
        original = dict(character)
        readonly_character_html(character)
        self.assertEqual(original, character)

    def test_catalogs_real_directory(self):
        data_dir = Path(__file__).resolve().parents[1] / "data"
        report = validate_catalogs(data_dir)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["counts"]["classes"], 14)
        self.assertEqual(report["counts"]["spells"], 24)
        self.assertTrue(report["warnings"])

    def test_duplicate_catalog_names_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            for name, keys in {
                "races": [{"name": "A", "subraces": []}, {"name": "a", "subraces": []}],
                "classes": [{"name": "C", "hit_die": "d8", "subclasses": []}],
                "backgrounds": [{"name": "B"}],
                "spells": [{"name": "S", "level": 1, "classes": ["C"]}],
                "weapons": [{"name": "W", "damage": "1d6", "properties": []}],
                "armor": [{"name": "R", "type": "light"}],
                "gear": [{"name": "G", "category": "pack"}],
                "rules": {"source": "S"},
                "evolutionist_data": {"source": "S"},
                "soulshaper_data": {"source": "S"},
            }.items():
                (p / (name + ".json")).write_text(json.dumps(keys), encoding="utf-8")
            report = validate_catalogs(p)
            self.assertFalse(report["ok"])
            self.assertTrue(any("duplicado" in e for e in report["errors"]))


if __name__ == "__main__":
    unittest.main()
