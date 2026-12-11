import tempfile,unittest,threading,copy
from pathlib import Path
from hockey_editor.timeline import Card,Line,Plan
from hockey_editor.model import Block,Project
from hockey_editor.uz_football_facts import visual,editorial
from hockey_editor.football_motion import frame,hidden,active
class FootballMotionTests(unittest.TestCase):
 def card(self,text="Portugaliya ketma-ket 5 g'alaba qozongan."):
  c=Card(0,4,'JAMOA FORMASI',text,visual=visual(text,'JAMOA FORMASI'))
  return editorial([c],Block(title='Portugaliya — Uels'))[0]
 def test_spoken_wins_and_minute_are_distinct(self):
  data=visual("Barselona 10 o'yinda 10 marta yutgan.",'JAMOA FORMASI')
  self.assertIn({'value':'10','label':'G‘alabalar'},data['metrics'])
  data=visual("Lekin 88 inchi daqiqada gol o'tkazib yubordi.",'TAQVIM')
  self.assertIn({'value':'88','label':'Daqiqa'},data['metrics'])
  self.assertFalse(any(m['value']=='88' and 'goll' in m['label'].lower() for m in data['metrics']))
 def test_motion_and_fullscreen(self):
  c=self.card();self.assertEqual(frame(c).size,(1280,720));self.assertNotEqual(frame(c,0).tobytes(),frame(c,1).tobytes())
  self.assertTrue(hidden(Card(0,4,'X','Y'),2,[c]));self.assertFalse(hidden(c,2,[c]))
 def test_prose_and_mixed_team_statistics_are_not_deleted(self):
  c=Card(0,4,'X','Portugaliya yaxshi jamoa.',visual=visual('Portugaliya yaxshi jamoa.','X'))
  self.assertEqual(len(editorial([c],Block(title='Portugaliya — Uels'))),1)
  text='Portugaliya 5 gol urgan. Uels 2 ochko olgan.'
  cards=editorial([Card(0,4,'X',text,visual=visual(text,'X'))],Block(title='Portugaliya — Uels'))
  self.assertEqual(len(cards),1);self.assertFalse(cards[0].visual['metrics']);self.assertIn('Uels',cards[0].visual['summary'])
 def test_formation_only_when_explicit_and_valid(self):
  self.assertEqual(visual('Taktik sxema 4-3-3.','TAKTIKA')['formation'],[4,3,3])
  self.assertFalse(visual('Hisob 4-3-3.','X')['formation'])
 def test_actual_export_and_live(self):
  from hockey_editor.media import run,probe
  from hockey_editor.engine import Engine
  from hockey_editor.live_cards import LiveCards
  from PIL import Image
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);host=root/'host.mp4'
   run(['-y','-f','lavfi','-i','color=blue:s=640x360:r=30:d=4','-f','lavfi','-i','sine=frequency=440:duration=4','-c:v','libx264','-threads','2','-pix_fmt','yuv420p','-c:a','aac','-shortest',host])
   p=Project(host=str(host),profile='uz_football',blocks=[Block(title='Portugaliya — Uels',language='uz',sport='football',script='Portugaliya ketma-ket beshta galaba qozongan. Bu muhim malumot.')]);p.settings.auto_rotate=False;p.settings.zoom=False;p.settings.color=False;p.settings.denoise=False;p.settings.wobble=False
   c=self.card();plan=Plan(0,4,[(0,4)],[Line('Speech',0,4)],[],[c,Card(0,4,'ИНФОРМАЦИЯ','SHOULD BE HIDDEN')],[],4)
   output=root/'result.mp4';Engine(p,0,root/'cache',threading.Event()).render(plan,output,draft=True)
   self.assertAlmostEqual(probe(output)['duration'],4,delta=.1)
   live=LiveCards(p,root/'live').compose(Image.new('RGB',(640,360),'blue'),2,plan)
   self.assertNotEqual(live.getpixel((320,180)),(0,0,255))
