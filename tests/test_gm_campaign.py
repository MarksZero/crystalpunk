import json
import tempfile
import unittest
from pathlib import Path

import gm_campaign as gm
from character_files import read_character_json, write_character_json
from character_services import ensure_campaign, create_campaign_zip, restore_campaign_zip


class GMTests(unittest.TestCase):
    def test_group_unique_and_migration(self):
        config = {"group": {"name": "Equipo", "notes": "Sesión uno"}, "rules": {"edge_die": True}}
        data = gm.gm_from_config(config)
        self.assertEqual(data["group"]["name"], "Equipo")
        added = gm.add_member(data, "Ark")
        self.assertEqual(data["group"]["members"], [])
        with self.assertRaises(ValueError):
            gm.add_member(added, "ark")
        self.assertEqual(gm.remove_member(added, added["group"]["members"][0]["id"])["group"]["members"], [])
        self.assertEqual(gm.normalize_gm({}), gm.default_gm())

    def test_vehicles_and_creatures_combat(self):
        data, vehicle = gm.create_entry(gm.default_gm(), "vehicles", "Camión", ac=15, hp=24, speed=60)
        data = gm.vehicle_upgrade(data, vehicle, "Blindaje")
        data = gm.adjust_hp(data, "vehicles", vehicle, -100)
        self.assertEqual(gm.get_entry(data, "vehicles", vehicle)["current_hp"], 0)
        data = gm.adjust_hp(data, "vehicles", vehicle, 100)
        self.assertEqual(gm.get_entry(data, "vehicles", vehicle)["current_hp"], 24)
        data, creature = gm.create_entry(data, "creatures", "Sombra", ac=12, hp=8, creature_kind="living_nightmare")
        data, encounter = gm.create_entry(data, "encounters", "Combate")
        data = gm.add_participant(data, encounter, creature, 5)
        data = gm.add_participant(data, encounter, creature, 15)
        data = gm.add_participant(data, encounter, vehicle, 10, source_kind="vehicles")
        participants = gm.get_entry(data, "encounters", encounter)["participants"]
        self.assertEqual([p["initiative"] for p in participants], [15, 10, 5])
        data = gm.change_participant_hp(data, encounter, participants[0]["id"], -3)
        self.assertEqual([p["hp"] for p in gm.get_entry(data, "encounters", encounter)["participants"]], [5, 24, 8])
        self.assertEqual(gm.get_entry(data, "creatures", creature)["current_hp"], 8)
        with self.assertRaises(ValueError):
            gm.delete_entry(data, "vehicles", vehicle)
        data = gm.advance_encounter(data, encounter)
        self.assertEqual(gm.get_entry(data, "encounters", encounter)["round"], 1)
        data = gm.set_status(data, "encounters", encounter, "finished")
        with self.assertRaises(ValueError):
            gm.advance_encounter(data, encounter)
        data = gm.remove_participant(data, encounter, participants[1]["id"])
        gm.delete_entry(data, "vehicles", vehicle)

    def test_missions_link_events_and_edit(self):
        data, mission = gm.create_entry(gm.default_gm(), "missions", "Entrega", reward_gems=100)
        data, event = gm.mission_event(data, mission, "Completada")
        with self.assertRaises(ValueError):
            gm.delete_entry(data, "missions", mission)
        data = gm.set_status(data, "missions", mission, "completed")
        data = gm.edit_entry(data, "missions", mission, "Nueva entrega", "Detalles", reward_gems=150)
        self.assertEqual(gm.get_entry(data, "missions", mission)["reward_gems"], 150)
        self.assertEqual(gm.get_entry(data, "missions", mission)["status"], "completed")
        data = gm.edit_entry(data, "events", event, "Sin relación", "", mission_id=None)
        gm.delete_entry(data, "missions", mission)
        with self.assertRaises(ValueError):
            gm.edit_entry(data, "events", event, "Inválida", "", mission_id="missing")

    def test_persistence_isolation_and_zip(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            campaigns, characters = root / "campaigns", root / "characters"
            path = ensure_campaign(campaigns, "primera")
            other = ensure_campaign(campaigns, "segunda")
            old = read_character_json(path)
            old["players"] = [{"name": "Jugador"}]
            old["rules"]["edge_die"] = True
            write_character_json(path, old)
            gm.update_gm_config(path, gm.set_group, "Grupo A", "Notas")
            gm.update_gm_config(path, gm.add_member, "Ark")
            gm.update_gm_config(path, gm.create_entry, "missions", "Viaje", reward_gems=15)
            result = read_character_json(path)
            self.assertEqual(result["rules"], old["rules"])
            self.assertEqual(result["players"], old["players"])
            self.assertEqual(result["group"]["name"], "Grupo A")
            self.assertEqual(gm.gm_from_config(read_character_json(other)), gm.default_gm())
            previous = path.read_bytes()
            with self.assertRaises(ValueError):
                gm.update_gm_config(path, gm.add_member, "Ark")
            self.assertEqual(previous, path.read_bytes())
            for index in range(8):
                gm.update_gm_config(path, gm.set_group, "Grupo A", str(index))
            self.assertEqual(len(list((path.parent / "_backups").glob("config.*.json"))), 5)
            folder = characters / "primera"
            folder.mkdir(parents=True)
            file = create_campaign_zip(folder, path, root / "export.zip")
            restored = restore_campaign_zip(file, characters, campaigns, "primera")
            self.assertNotEqual(restored, "primera")
            copy = read_character_json(campaigns / restored / "config.json")
            self.assertEqual(copy["gm"], read_character_json(path)["gm"])
            self.assertEqual(copy["rules"], old["rules"])

    def test_invalid_schema_and_values_rejected(self):
        with self.assertRaises(ValueError):
            gm.normalize_gm({"schema_version": 2})
        with self.assertRaises(ValueError):
            gm.create_entry(gm.default_gm(), "creatures", "A", ac=True, hp=1)
        with self.assertRaises(ValueError):
            gm.create_entry(gm.default_gm(), "vehicles", "A", ac=10, hp=0)
        data, ident = gm.create_entry(gm.default_gm(), "vehicles", "A", ac=10, hp=5)
        data = gm.edit_entry(data, "vehicles", ident, "B", "", ac=11, hp=2)
        self.assertEqual(gm.get_entry(data, "vehicles", ident)["current_hp"], 2)
        data["vehicles"][0]["upgrades"] = [42]
        with self.assertRaises(ValueError):
            gm.validate_gm(data)


if __name__ == "__main__":
    unittest.main()
