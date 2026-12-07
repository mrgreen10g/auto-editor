import copy,threading,tempfile,unittest,wave
from pathlib import Path
from unittest.mock import patch,Mock
from hockey_editor.live_timeline import build,Preparation,schedule,request_key
from hockey_editor.live_player import Frames,compose
from hockey_editor.media import run,probe
from hockey_editor.model import Project
from hockey_editor.timeline import Plan,Line,Insert,Card
from hockey_editor.mobile_editing import cut_range

class LiveTimelineTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.root=Path(cls.tmp.name);cls.host=cls.root/'host.mp4';cls.game=cls.root/'game.mp4'
  run(['-y','-f','lavfi','-i','color=c=blue:s=320x180:r=30:d=4','-f','lavfi','-i','sine=f=440:r=48000:d=4','-c:v','libx264','-c:a','aac',cls.host])
  run(['-y','-f','lavfi','-i','color=c=red:s=320x180:r=30:d=4','-c:v','libx264',cls.game])
 @classmethod
 def tearDownClass(cls):cls.tmp.cleanup()
 def project_plan(self):
  p=Project(host=str(self.host));p.settings.zoom=False;p.settings.auto_rotate=False;p.settings.transitions=False
  plan=Plan(0,4,[(0,4)],[Line('Один два три',0,4,words=[dict(word='Один',start=0,end=1),dict(word='два',start=1,end=2),dict(word='три',start=3,end=4)])],[Insert(str(self.game),1,2,0,'Игра')],[],[],4,0)
  return p,plan
 def test_cut_move_undo_reuses_video_and_maps_original_sources(self):
  p,plan=self.project_plan();root=self.root/'cache'
  with patch('hockey_editor.engine.Engine.render',side_effect=AssertionError('No timeline video render')):
   first=build(p,plan,root,threading.Event())
   stamps={f.name:f.stat().st_mtime_ns for f in root.glob('*.mp4')}
   cut=cut_range(plan,.5,1.5);second=build(p,cut,root,threading.Event())
   self.assertEqual(second['duration'],3)
   self.assertAlmostEqual(second['host'][1]['source_in'],1.5)
   self.assertAlmostEqual(cut.inserts[0].source_in,.5)
   self.assertEqual(cut.lines[0].words[-1]['start'],2)
   self.assertEqual(stamps,{f.name:f.stat().st_mtime_ns for f in root.glob('*.mp4')})
   moved=copy.deepcopy(cut);moved.inserts[0].start+=1;moved.inserts[0].end+=1
   third=build(p,moved,root,threading.Event());self.assertEqual(third['audio']['id'],second['audio']['id'])
   restored=build(p,plan,root,threading.Event());self.assertEqual(restored['audio']['id'],first['audio']['id'])
   self.assertEqual(stamps,{f.name:f.stat().st_mtime_ns for f in root.glob('*.mp4')})
   reader=Frames()
   try:
    self.assertGreater(compose(second,.2,reader).getpixel((300,100))[2],180)
    self.assertGreater(compose(second,.6,reader).getpixel((300,100))[0],180)
    self.assertGreater(compose(second,2,reader).getpixel((300,100))[2],180)
   finally:reader.close()
   with wave.open(second['audio']['wav']) as w:self.assertAlmostEqual(w.getnframes()/w.getframerate(),3,places=2)
 def test_shorts_subtitles_follow_cut_and_portrait_sources(self):
  p,plan=self.project_plan();p.profile='uz_football_shorts';p.settings.subtitles=True
  plan=cut_range(plan,1,2)
  scene=build(p,plan,self.root/'portrait',threading.Event())
  self.assertEqual((scene['width'],scene['height']),(720,1280))
  self.assertTrue(scene['captions']);self.assertFalse(any('два' in e['text'] for e in scene['captions']))
  self.assertTrue(all(e['end']<=3 for e in scene['captions']))
 def test_source_geometry_changes_invalidate_only_affected_proxy(self):
  p,plan=self.project_plan();root=self.root/'rotate'
  a=build(p,plan,root,threading.Event());p.settings.mirror_host=True;b=build(p,plan,root,threading.Event())
  self.assertNotEqual(a['host'][0]['source'],b['host'][0]['source'])
  self.assertEqual(a['layers'][0]['source'],b['layers'][0]['source'])
 def test_no_inserts_setting_matches_export(self):
  p,plan=self.project_plan();p.settings.insert_frequency='none'
  scene=build(p,plan,self.root/'without-inserts',threading.Event())
  self.assertFalse(scene['layers']);self.assertEqual(len(plan.inserts),1)

 def test_automatic_schedule_and_latest_request(self):
  from types import SimpleNamespace
  p,plan=self.project_plan();app=SimpleNamespace(project=p,plan=plan,cache_path=lambda:self.root)
  app.live_preparation=Mock();app.live_preparation.request.return_value='requested'
  self.assertEqual(schedule(app),'requested');app.live_preparation.request.assert_called_once_with(p,plan)
  prep=Preparation(self.root/'worker');gate=threading.Event();entered=threading.Event()
  def fake(project,plan,*args):entered.set();gate.wait(3);return dict(duration=plan.duration)
  with patch('hockey_editor.live_timeline.build',side_effect=fake):
   a=prep.request(p,plan);self.assertTrue(entered.wait(2))
   plan=copy.deepcopy(plan);plan.cards.append(Card(0,1,'СТАТИСТИКА','Новая'))
   b=prep.request(p,plan);gate.set()
   worker=prep.worker
   if worker:worker.join(5)
   self.assertEqual(prep.status(a)['status'],'ready');self.assertEqual(prep.status(b)['status'],'ready')
   self.assertNotEqual(a,b)
