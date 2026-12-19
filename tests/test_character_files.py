import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from character_files import normalize_character_filename, read_character_json, write_character_json

class CharacterStorageTests(unittest.TestCase):
    def test_filename_idempotent(self):
        for raw in ('ark', 'ark.json', 'ark.JSON', ' ark.json '):
            with self.subTest(raw=raw):
                self.assertEqual(normalize_character_filename(raw), 'ark.json')
        self.assertEqual(normalize_character_filename('ark.json.json'), 'ark_json.json')
    def test_filename_sanitizes_paths(self):
        self.assertEqual(normalize_character_filename('../../EL MAL.JSON'), 'el_mal.json')
        self.assertEqual(normalize_character_filename(''), 'personaje.json')
    def test_round_trip_and_rotating_backup(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/'campana'/'ark.json'
            for n in range(8):
                write_character_json(path, {'name':'ark','version':n}, keep_backups=3)
            self.assertEqual(read_character_json(path)['version'], 7)
            backups = sorted((path.parent/'_backups').glob('ark.*.json'))
            self.assertEqual(len(backups), 3)
            self.assertEqual([json.loads(p.read_text())['version'] for p in backups], [4,5,6])
            self.assertFalse(list(path.parent.glob('*.tmp')))
    def test_bad_data_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/'ark.json'
            write_character_json(path, {'value':1})
            with self.assertRaises(TypeError):
                write_character_json(path, {'broken': {1}})
            self.assertEqual(read_character_json(path), {'value':1})
    def test_read_rejects_non_object(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'ark.json'
            path.write_text('[1,2,3]')
            with self.assertRaises(ValueError):
                read_character_json(path)
    def test_no_backups_if_disabled(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'ark.json'
            write_character_json(path, {'n':1}, keep_backups=0)
            write_character_json(path, {'n':2}, keep_backups=0)
            self.assertFalse((path.parent/'_backups').exists())
if __name__ == '__main__':
    unittest.main()
