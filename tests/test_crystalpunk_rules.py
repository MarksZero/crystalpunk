import copy
import unittest

from crystalpunk_rules import (
    campaign_rules, update_campaign_rule, magic_capacity,
    slots_required, magic_summary, add_magic_item,
    awaken_magic_item, set_magic_item_charges,
    recharge_magic_items, special_weapon_properties,
)


def sheet(level=5):
    return {"level": level, "magic_items": []}


class CrystalpunkRulesTests(unittest.TestCase):
    def test_campaign_defaults_and_persistence_of_other_settings(self):
        config = {"rules": {"edge_die": True}, "players": ["X"]}
        updated = update_campaign_rule(config, "blaze_of_glory", True)
        self.assertTrue(updated["edge_die"])
        self.assertTrue(updated["blaze_of_glory"])
        self.assertEqual(config["players"], ["X"])
        self.assertFalse(updated["resurrection_optional"])

    def test_campaign_validation(self):
        with self.assertRaises(ValueError):
            update_campaign_rule({}, "unknown", True)
        with self.assertRaises(ValueError):
            update_campaign_rule({}, "edge_die", "true")

    def test_magic_capacity_and_rarities(self):
        self.assertEqual(magic_capacity(5), 7)
        self.assertEqual(slots_required("Rare", True), 5)
        with self.assertRaises(ValueError):
            magic_capacity(21)
        with self.assertRaises(ValueError):
            slots_required("mythic")

    def test_attunement_and_capacity_limit(self):
        char = sheet(level=5)
        first = add_magic_item(char, name="A", rarity="Rare", attunement=True)
        self.assertEqual(first["slots"], 5)
        with self.assertRaisesRegex(ValueError, "espacios"):
            add_magic_item(char, name="B", rarity="Rare")
        self.assertEqual(len(char["magic_items"]), 1)

    def test_rare_level_prerequisite(self):
        char = sheet(level=1)
        with self.assertRaisesRegex(ValueError, "nivel 5"):
            add_magic_item(char, name="A", rarity="Rare")

    def test_inactive_item_does_not_occupy_slots(self):
        char = sheet(level=1)
        add_magic_item(char, name="A", rarity="Rare", awakened=False)
        self.assertEqual(magic_summary(char["magic_items"], 1)["used"], 0)
        with self.assertRaises(ValueError):
            awaken_magic_item(char, 0)

    def test_awaken_valid_object(self):
        char = sheet(level=5)
        add_magic_item(char, name="A", rarity="Rare", awakened=False)
        awaken_magic_item(char, 0)
        self.assertEqual(magic_summary(char["magic_items"], 5)["used"], 4)

    def test_legacy_items_and_excess_warning(self):
        obj = {"name": "Antiguo", "rarity": "Legendary", "slots": 9, "attunement": False}
        summary = magic_summary([obj], 1)
        self.assertTrue(summary["warnings"])
        self.assertGreater(summary["used"], summary["available"])

    def test_charges_and_recharge(self):
        char = sheet()
        add_magic_item(char, name="Varita", rarity="Common", max_charges=4)
        self.assertEqual(set_magic_item_charges(char, 0, -2), 2)
        with self.assertRaises(ValueError):
            recharge_magic_items(char, long_rest_completed=True, ritual_confirmed=False)
        self.assertEqual(recharge_magic_items(char, long_rest_completed=True, ritual_confirmed=True), 1)
        self.assertEqual(char["magic_items"][0]["charges"], 4)

    def test_weapons_special_detection_is_not_fake_automation(self):
        weapon = {"properties": ["finesse", "burst (2d4)", "defender"]}
        self.assertEqual(special_weapon_properties(weapon), ["burst", "defender"])
        self.assertEqual(special_weapon_properties({"properties": ["light"]}), [])

    def test_original_not_mutated_by_summary(self):
        items = [{"rarity": "Common", "name": "Linterna", "slots": 1}]
        old = copy.deepcopy(items)
        magic_summary(items, 2)
        self.assertEqual(items, old)


if __name__ == "__main__":
    unittest.main()
