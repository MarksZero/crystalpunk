import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skill_guidance import (
    choice_groups, fixed_background_skills, group_selections,
    is_selected_elsewhere, remaining_choices, toggle_choice,
)

MAP = {
    'Arcana':'Arcanos','History':'Historia','Nature':'Naturaleza','Religion':'Religión',
    'Acrobatics':'Acrobacias','Athletics':'Atletismo','Intimidation':'Intimidación',
    'Perception':'Percepción','Stealth':'Sigilo','Streetwise':'Trato con animales / Callejeo',
    'Medicine':'Medicina','Investigation':'Investigación',
    'Survival / Navigation':'Supervivencia / Navegación',
}
KNOWN = set(MAP.values()) | {'Engaño','Perspicacia','Persuasión','Juego de manos', 'Interpretación'}
trans = lambda v: MAP.get(v, v)

class SkillGuidanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backgrounds = json.loads((ROOT/'data/backgrounds.json').read_text(encoding='utf-8'))
        cls.classes = json.loads((ROOT/'data/classes.json').read_text(encoding='utf-8'))
        cls.mercenary = next(x for x in cls.backgrounds if x['name']=='Mercenary')
        cls.evolutionist = next(x for x in cls.classes if x['name']=='Evolutionist')

    def test_has_explicit_groups(self):
        groups = choice_groups(self.mercenary, self.evolutionist, trans, KNOWN)
        self.assertEqual(len(groups),2)
        self.assertEqual(groups[0]['count'],2)
        self.assertEqual(groups[1]['count'],2)

    def test_cannot_duplicate_or_exceed_quota(self):
        bg,cl = choice_groups(self.mercenary,self.evolutionist,trans,KNOWN)
        ledger = {}
        ledger, result = toggle_choice(ledger,bg,'Acrobacias')
        self.assertEqual(result,'added')
        ledger, result = toggle_choice(ledger,cl,'Acrobacias')
        self.assertEqual(result,'duplicate')
        ledger, result = toggle_choice(ledger,bg,'Atletismo')
        self.assertEqual(result,'added')
        ledger, result = toggle_choice(ledger,bg,'Percepción')
        self.assertEqual(result,'full')
        self.assertEqual(remaining_choices(ledger,bg),0)

    def test_can_replace_after_remove(self):
        bg = choice_groups(self.mercenary,None,trans,KNOWN)[0]
        ledger={}
        for s in ['Acrobacias','Atletismo']:
            ledger, _ = toggle_choice(ledger,bg,s)
        ledger,r=toggle_choice(ledger,bg,'Acrobacias')
        self.assertEqual(r,'removed')
        ledger,r=toggle_choice(ledger,bg,'Sigilo')
        self.assertEqual(r,'added')
        self.assertEqual(group_selections(ledger,bg),['Atletismo','Sigilo'])

    def test_background_fixed_not_consumed(self):
        artist = next(x for x in self.backgrounds if x['name']=='Artist')
        fixed = fixed_background_skills(artist,trans,KNOWN)
        self.assertIn('Percepción',fixed)
        group = choice_groups(artist,None,trans,KNOWN)[0]
        self.assertEqual(group['count'],1)
        self.assertEqual(remaining_choices({},group,[]),1)

    def test_non_explicit_class_not_invented(self):
        barbarian=next(x for x in self.classes if x['name']=='Barbarian')
        self.assertEqual(choice_groups(None,barbarian,trans,KNOWN),[])

    def test_unsupported_choice_does_not_create_fake_skill(self):
        spellworker=next(x for x in self.backgrounds if x['name']=='Spellworker')
        group = choice_groups(spellworker,None,trans,KNOWN)[0]
        self.assertEqual(group['options'],[])
        self.assertTrue(group['unrecognized'])
        ledger, result = toggle_choice({},group,'Arcanos')
        self.assertEqual(result,'invalid')

    def test_legacy_selection_fallback(self):
        group = choice_groups(self.mercenary,None,trans,KNOWN)[0]
        self.assertEqual(remaining_choices({},group,['Acrobacias']),1)
        self.assertEqual(remaining_choices({group['id']:[]},group,['Acrobacias']),2)

    def test_legacy_saved_ledger_serializes(self):
        group = choice_groups(self.mercenary,None,trans,KNOWN)[0]
        ledger, _ = toggle_choice({},group,'Acrobacias')
        restored = json.loads(json.dumps(ledger))
        self.assertEqual(group_selections(restored,group),['Acrobacias'])
        self.assertFalse(is_selected_elsewhere(restored,group['id'],'Acrobacias'))

if __name__=='__main__':unittest.main()
