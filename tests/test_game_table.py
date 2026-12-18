import random
import unittest

from game_table import (
    CONDITIONS, apply_damage, change_gems, death_save, default_table, heal,
    record_roll, roll_dice, spend_hit_die, table_state, take_rest, toggle_condition,
)

class DiceAndCombatTests(unittest.TestCase):
    def test_roll_dice(self):
        class Fake:
            def randint(self, lo, hi):
                return hi
        result = roll_dice("2d6+3", rng=Fake())
        self.assertEqual(result["total"], 15)
        self.assertEqual(result["dice"], [6, 6])
    def test_advantage_and_disadvantage(self):
        class Fake:
            def __init__(self):
                self.values = iter([4, 17])
            def randint(self, lo, hi):
                return next(self.values)
        self.assertEqual(roll_dice("1d20+2", "ventaja", Fake())["total"], 19)
        self.assertEqual(roll_dice("1d20-1", "desventaja", Fake())["total"], 3)
    def test_reject_unsafe_dice(self):
        for expr in ("500d20", "2d1", "d20", "1d20+1000", "import os"):
            with self.subTest(expr=expr):
                with self.assertRaises(ValueError):
                    roll_dice(expr)
        with self.assertRaises(ValueError):
            roll_dice("2d6", "ventaja")
    def test_roll_history_limited(self):
        char = {}
        for _ in range(35):
            record_roll(char, "1d6")
        self.assertEqual(len(table_state(char)["dice_history"]), 30)
    def test_hp_and_temporary_hp(self):
        char = {"max_hp": 40, "current_hp": 20, "temp_hp": 5}
        self.assertEqual(apply_damage(char, 9), 16)
        self.assertEqual(char["temp_hp"], 0)
        self.assertEqual(heal(char, 50), 40)
    def test_death_saves(self):
        char = {}
        death_save(char, "success")
        self.assertEqual(table_state(char)["death_saves"]["success"], 1)
        death_save(char, "reset")
        self.assertEqual(table_state(char)["death_saves"]["success"], 0)
    def test_conditions_toggle(self):
        char = {}
        first = CONDITIONS[0]
        toggle_condition(char, first)
        self.assertEqual(table_state(char)["conditions"], [first])
        toggle_condition(char, first)
        self.assertEqual(table_state(char)["conditions"], [])
    def test_hit_die_limits(self):
        char = {"level": 2}
        self.assertEqual(spend_hit_die(char), 1)
        self.assertEqual(spend_hit_die(char), 0)
        with self.assertRaises(ValueError):
            spend_hit_die(char)
    def test_rest_and_limits(self):
        char = {"level": 4, "max_hp": 28, "current_hp": 5}
        take_rest(char, "short")
        take_rest(char, "short")
        with self.assertRaises(ValueError):
            take_rest(char, "short")
        take_rest(char, "long")
        self.assertEqual(char["current_hp"], 28)
        self.assertEqual(table_state(char)["short_rest_benefits"], 0)
    def test_currency_ledger(self):
        char = {}
        self.assertEqual(change_gems(char, 250, "Premio"), 250)
        self.assertEqual(change_gems(char, -40, "Poción"), 210)
        with self.assertRaises(ValueError):
            change_gems(char, -999, "Exceso")
        self.assertEqual(table_state(char)["currency"]["gem_pieces"], 210)
        self.assertEqual(len(table_state(char)["currency"]["transactions"]), 2)
    def test_existing_table_data_remains(self):
        char = {"tabletop": {"custom": "preservado", "currency": {"gem_pieces": 300}}}
        self.assertEqual(table_state(char)["custom"], "preservado")
        self.assertEqual(table_state(char)["currency"]["gem_pieces"], 300)

if __name__ == "__main__":
    unittest.main()
