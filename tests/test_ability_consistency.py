import json
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ability_consistency import (selected_bonuses, bonuses_for_applied_key,
                                 replace_fixed_bonuses, empty_bonuses)


class RaceBonusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.races = json.loads((ROOT / "data" / "races.json").read_text(encoding="utf-8"))

    def test_subrace_bonus_includes_parent(self):
        self.assertEqual(selected_bonuses(self.races, "Beastfolk", "Furborn")["wis"], 1)
        self.assertEqual(selected_bonuses(self.races, "Beastfolk", "Furborn")["con"], 2)

    def test_swap_beastfolk_subraces(self):
        # Ya aplicada Furborn (+1 WIS, +2 CON); cambiar a Scaleborn (+1 WIS, +2 STR)
        scores = {"str": 15, "dex": 12, "con": 16, "int": 8, "wis": 11, "cha": 13}
        old = selected_bonuses(self.races, "Beastfolk", "Furborn")
        new = selected_bonuses(self.races, "Beastfolk", "Scaleborn")
        result = replace_fixed_bonuses(scores, old, new)
        self.assertEqual(result, {"str": 17, "dex": 12, "con": 14, "int": 8, "wis": 11, "cha": 13})
        self.assertEqual(replace_fixed_bonuses(result, new, new), result)

    def test_change_race_to_race_without_fixed_asi(self):
        old = selected_bonuses(self.races, "Beastfolk", "Furborn")
        new = selected_bonuses(self.races, "Human", None)
        self.assertEqual(sum(new.values()), 0)
        prev = {k: 10+old[k] for k in old}
        self.assertEqual(replace_fixed_bonuses(prev, old, new), dict.fromkeys(old, 10))

    def test_legacy_applied_key_recovers_bonuses(self):
        prev = bonuses_for_applied_key(self.races, "Beastfolk|Furborn|ASI")
        self.assertEqual(prev["con"], 2)

    def test_saved_snapshot_used_when_catalog_changes(self):
        marked = "Beastfolk|Furborn|ASI"
        snapshot = {"key": marked, "bonuses": {**empty_bonuses(), "con": 4}}
        self.assertEqual(bonuses_for_applied_key([], marked, snapshot)["con"], 4)

    def test_unknown_key_does_not_mutate(self):
        self.assertIsNone(bonuses_for_applied_key(self.races, "Unknown|other|ASI"))
        original = dict.fromkeys(empty_bonuses(), 11)
        with self.assertRaises(ValueError):
            replace_fixed_bonuses(original, None, empty_bonuses())
        self.assertEqual(set(original.values()), {11})

    def test_reject_invalid_stat_without_partial_change(self):
        original = dict.fromkeys(empty_bonuses(), 10)
        original["str"] = 1
        with self.assertRaises(ValueError):
            replace_fixed_bonuses(original, {**empty_bonuses(), "str": 2}, empty_bonuses())
        self.assertEqual(original["str"], 1)

    def test_fixed_selection_ignores_unstructured_choices(self):
        bonuses = selected_bonuses(self.races, "Curseborn")
        self.assertEqual(bonuses["con"], 2)
        self.assertEqual(sum(bonuses.values()), 2)


if __name__ == "__main__":
    unittest.main()
