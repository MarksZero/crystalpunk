import random
import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ability_generation import STANDARD_ARRAY, ABILITIES, roll_one_score, roll_six_scores, is_valid_rolls, assigned_base_scores, final_scores

class AbilityGeneratorTests(unittest.TestCase):
    def test_standard_array(self):
        self.assertEqual(STANDARD_ARRAY, (15,14,13,12,10,8))

    def test_rolls_have_four_dice_and_drop_lowest(self):
        rolls = roll_six_scores(random.Random(37))
        self.assertTrue(is_valid_rolls(rolls))
        self.assertEqual(len(rolls), 6)
        for roll in rolls:
            self.assertEqual(sum(roll['dice'])-min(roll['dice']), roll['total'])

    def test_equal_rolls_still_assign_six_slots(self):
        pool = [12,12,12,12,12,12]
        self.assertEqual(assigned_base_scores(pool, dict(zip(ABILITIES,range(6)))), dict.fromkeys(ABILITIES,12))

    def test_reject_reusing_a_value(self):
        with self.assertRaises(ValueError):
            assigned_base_scores(list(STANDARD_ARRAY), dict.fromkeys(ABILITIES,0))

    def test_racial_bonus_previously_applied_and_manual_increase_preserved(self):
        base = dict(zip(ABILITIES, STANDARD_ARRAY))
        finished = final_scores(base, {"str":2},True,[{"ability":"wis","amount":1}])
        self.assertEqual(finished['str'], 17)
        self.assertEqual(finished['wis'], 11)
        self.assertEqual(final_scores(base,{"str":2},False)['str'],15)

    def test_invalid_rolls(self):
        self.assertFalse(is_valid_rolls([{'dice':[1,2,3,4], 'total': 99}]*6))
