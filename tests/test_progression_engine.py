import copy
import unittest

from progression_engine import (
    preview_level_up, apply_level_up, initialize_hit_points,
    feature_names_at_level, milestone_choices, choose_progression_note,
    starting_hit_points, hit_die_sides,
)


def sample(**patch):
    result = {
        "level": 1,
        "char_class": "Fighter",
        "abilities": {"str": 16, "dex": 12, "con": 14, "int": 10, "wis": 10, "cha": 8},
        "max_hp": 12,
        "current_hp": 7,
    }
    result.update(patch)
    return result


FIGHTER = {"name": "Fighter", "hit_die": "d10"}
EVOLUTIONIST = {
    "name": "Evolutionist", "hit_die": "d10",
    "features": [
        {"level": 2, "name": "Reconstruction"},
        {"level": 3, "name": "Evolutionist feature"},
    ],
}


class ProgressionTests(unittest.TestCase):
    def test_level_up_preview_does_not_mutate(self):
        player = sample()
        original = copy.deepcopy(player)
        preview = preview_level_up(player, FIGHTER)
        self.assertEqual(player, original)
        self.assertEqual(preview["from_level"], 1)
        self.assertEqual(preview["to_level"], 2)
        self.assertEqual(preview["hp_gain"], 8)
        self.assertEqual(preview["max_hp_after"], 20)
        self.assertEqual(preview["current_hp_after"], 15)

    def test_apply_level_up_and_history(self):
        player = sample()
        preview = apply_level_up(player, FIGHTER)
        self.assertEqual(player["level"], 2)
        self.assertEqual(player["max_hp"], preview["max_hp_after"])
        self.assertEqual(len(player["progression_log"]), 1)
        self.assertIn("choices_pending", player["progression_log"][0])

    def test_ability_increase_milestones(self):
        for lvl in (4, 8, 12, 16, 19):
            self.assertTrue(any("dote" in s for s in milestone_choices(FIGHTER, lvl)))
        for lvl in (6, 14):
            self.assertTrue(any("dote" in s for s in milestone_choices(FIGHTER, lvl)))
        self.assertTrue(any("dote" in s for s in milestone_choices({"name": "Rogue"}, 10)))
        self.assertFalse(any("dote" in s for s in milestone_choices({"name": "Wizard"}, 6)))

    def test_die_values_and_features(self):
        self.assertEqual(hit_die_sides({"hit_die": "d12"}), 12)
        self.assertEqual(feature_names_at_level(EVOLUTIONIST, 2), ["Reconstruction"])
        self.assertEqual(feature_names_at_level(EVOLUTIONIST, 4), [])

    def test_dice_hp(self):
        player = sample()
        result = preview_level_up(player, FIGHTER, "dice", 9)
        self.assertEqual(result["hp_gain"], 11)
        with self.assertRaises(ValueError):
            preview_level_up(player, FIGHTER, "dice", 20)

    def test_manual_increment_is_final(self):
        player = sample()
        self.assertEqual(preview_level_up(player, FIGHTER, "manual", 6)["hp_gain"], 6)

    def test_initial_hp_preserves_existing(self):
        player = sample(max_hp=0, current_hp=0)
        self.assertEqual(starting_hit_points(player, FIGHTER), 12)
        initialize_hit_points(player, FIGHTER)
        self.assertEqual(player["current_hp"], 12)
        with self.assertRaises(ValueError):
            initialize_hit_points(player, FIGHTER)

    def test_max_level_rejected(self):
        with self.assertRaises(ValueError):
            preview_level_up(sample(level=20), FIGHTER)

    def test_class_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            preview_level_up(sample(), EVOLUTIONIST)

    def test_notes_saved_without_automatic_bonuses(self):
        player = sample()
        result = choose_progression_note(player, "Subclase revisada")
        self.assertEqual(result["level"], 1)
        self.assertEqual(player["progression_decisions"][0]["description"], "Subclase revisada")
        with self.assertRaises(ValueError):
            choose_progression_note(player, "")

    def test_future_levels_are_not_applied(self):
        player = sample()
        before = copy.deepcopy(player)
        with self.assertRaises(ValueError):
            preview_level_up(player, FIGHTER, "manual", -1)
        self.assertEqual(player, before)

    def test_low_hp_gain_is_at_least_one(self):
        player = sample(abilities={"str": 6, "dex": 10, "con": 1, "int": 10, "wis": 10, "cha": 10})
        self.assertEqual(preview_level_up(player, FIGHTER)["hp_gain"], 1)


if __name__ == "__main__":
    unittest.main()
