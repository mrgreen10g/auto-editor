import tempfile,unittest
from pathlib import Path
from hockey_editor.model import Project,Block
from hockey_editor.timeline import Plan,Insert,Line
from hockey_editor.episode import combine,store_episode

class SourceTimebaseTests(unittest.TestCase):
 def test_source_boundary_survives_episode_save(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'video.mp4';path.touch()
   p=Project(host=str(path),blocks=[Block(title='Match',uid='match')])
   part=Plan(0,4,[(0,4)],[Line("Speech",0,4)],[Insert(str(path),0,2,102.75,'Goal',source_min=102.75,source_max=105.25)],[],[],4)
   merged=combine(p,[part])
   for _ in range(3):store_episode(p,merged)
   self.assertEqual(p.blocks[0].edit_plan['inserts'][0]['source_in'],102.75)
