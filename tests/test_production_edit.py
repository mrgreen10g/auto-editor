import tempfile,unittest,os
from pathlib import Path
from unittest.mock import patch
from hockey_editor.profiles import apply_profile,kit_path
from hockey_editor.material_folder import save_kit
from hockey_editor.model import Project,Block
from hockey_editor.timeline import Plan,Line,Insert
from hockey_editor.mobile_editing import cut_range
from hockey_editor.episode import combine,saved_episode,store_episode
from hockey_editor.editing import validate_plan
from hockey_editor.folder_import import parse_episode
from hockey_editor.framing import forecast_text

class ProductionTests(unittest.TestCase):
 def test_distant_razor_preserves_exact_source_in_both_directions(self):
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'game.mp4';f.touch()
   p=Plan(0,600,[(0,600)],[],[Insert(str(f),t,t+6,102.742,'goal',source_min=102.742,source_max=108.742) for t in (3,530)],[],[],600)
   q=cut_range(p,501.5,503.9)
   self.assertEqual([x.source_in for x in q.inserts],[102.742]*2)
   self.assertAlmostEqual(q.inserts[1].start,527.6)
   q=cut_range(q,4.2,5.2)
   self.assertAlmostEqual(q.inserts[1].source_in,104.942)
   q.inserts[0].source_in-=.01
   with self.assertRaises(ValueError):validate_plan(q)
 def test_razor_can_remove_whole_middle_section(self):
  with tempfile.TemporaryDirectory() as d:
   p=Project(blocks=[Block(uid=str(i)) for i in range(3)],whole_episode=True)
   q=combine(p,[Plan(i,i+3,[(0,3)],[Line('test',0,3)],[],[],[],3) for i in (0,3,6)])
   q=cut_range(q,1/30,6.5)
   self.assertEqual(q.removed_blocks,['1'])
   store_episode(p,q)
   f=Path(d)/'test.hockeyproj';p.save(f)
   updated=saved_episode(Project.load(f))
   self.assertEqual(list(map(tuple,updated.keep)),[(0,1/30),(6.5,9.)])
   self.assertEqual([s['block_id'] for s in updated.sections],['0','2'])
 def test_kit_switch_without_change_of_sport(self):
  with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,LOCALAPPDATA=d):
   p=Project()
   for profile in ('uz_football','uz_football_shorts'):
    for speaker in ('said','sardor'):
     folder=Path(d)/(profile+speaker);folder.mkdir();tg=folder/'tg.mp4';tg.touch()
     save_kit(kit_path(profile,speaker),str(folder),{'telegram':str(tg)})
   for profile in ('uz_football','uz_football_shorts','uz_football'):
    for speaker in ('said','sardor','said'):
     apply_profile(p,profile,speaker)
     self.assertEqual(Path(p.asset_folder).name,profile+speaker)
     self.assertEqual(Path(p.assets['telegram']).parent.name,profile+speaker)
 def test_editorial_header_and_cup_progression(self):
  text="""AKTYOR UCHUN SENARIY — SAID TAHLIL
KIRISH
Bugun futbol tahlili.
1-O‘YIN — A TEAM / B TEAM | LIGA | 14-DEKABR
Birinchi prognozim: A TEAM G‘ALABASI.
2-O‘YIN — LIVERPUL / BORNMUT | LIGA KUBOGI | 16-DEKABR
Ikkinchi prognozim: LIVERPUL KEYINGI BOSQICHGA CHIQADI. Bunda faqat 90 daqiqalik natija emas.
YAKUN
Xayr."""
  intro,bs,_=parse_episode(text,'uz_football')
  self.assertEqual(len(bs),2);self.assertEqual(len(intro.featured_pairs),2)
  self.assertEqual(forecast_text(bs[1]),'LIVERPUL KEYINGI BOSQICHGA CHIQADI')
