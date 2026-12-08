import copy,tempfile,unittest
from pathlib import Path
from hockey_editor.timeline import Plan,Line,Card,Insert
from hockey_editor.timeline_tools import split,speech_clips,reorder,card_lanes
from hockey_editor.mobile_editing import cut_range
from hockey_editor.model import Project,Block
from hockey_editor.episode import combine,store_episode,saved_episode
from hockey_editor.editing import saved_plan,validate_plan
from hockey_editor.folder_import import numbered_parts
from hockey_editor.telegram_cues import ensure

class TimelineToolsTests(unittest.TestCase):
 def test_razor_across_sections_cut_and_roundtrip(self):
  with tempfile.TemporaryDirectory() as tmp:
   host=Path(tmp)/'host.mp4';host.touch()
   project=Project(host=str(host),whole_episode=True,blocks=[Block(title='A'),Block(title='B')])
   plans=[Plan(n,n+5,[(0,5)],[Line('Speech',0,5)],[],[],[],5) for n in (0,5)]
   p=combine(project,plans);p.media=[dict(path=str(host),start=0,end=10)]
   p=split(split(p,'host',0,4),'host',1,6)
   self.assertEqual(speech_clips(p),[(0,4),(4,6),(6,10)])
   p=cut_range(p,4,6);self.assertEqual(p.duration,8)
   self.assertEqual(speech_clips(p),[(0,4),(4,8)])
   self.assertEqual([(m['start'],m['end']) for m in p.media],[(0,4),(6,10)])
   store_episode(project,p);file=Path(tmp)/'test.hockeyproj';project.save(file)
   self.assertEqual(saved_episode(Project.load(file)).video_cuts,[4])
 def test_single_frame_can_be_removed(self):
  p=Plan(0,5,[(0,5)],[],[],[],[],5)
  p=split(split(p,'host',0,1),'host',1,1+1/30)
  p=cut_range(p,1,1+1/30);self.assertAlmostEqual(p.duration,5-1/30)
 def test_asset_and_insert_cross_boundary_store_source_offsets(self):
  with tempfile.TemporaryDirectory() as tmp:
   asset=Path(tmp)/'asset.mp4';asset.touch()
   project=Project(host=str(asset),whole_episode=True,blocks=[Block(title='A'),Block(title='B')])
   p=combine(project,[Plan(n,n+5,[(0,5)],[Line('Speech',0,5)],[],[],[],5) for n in (0,5)])
   p.cards=[Card(4,7,'ТЕЛЕГРАМ','Telegram',-1,str(asset),2)]
   p.inserts=[Insert(str(asset),4,7,3,'game',source_max=10)]
   store_episode(project,p)
   self.assertEqual([(c.start,c.end,c.source_in) for c in saved_plan(project,1).cards],[(0,2,3)])
   self.assertEqual(saved_plan(project,1).inserts[0].source_in,4)
 def test_z_order_swaps_nearest_overlapping_card(self):
  p=Plan(0,10,[(0,10)],[],[],[Card(0,4,'a','a'),Card(5,9,'b','b'),Card(1,3,'c','c')],[],10)
  self.assertEqual(card_lanes(p),[0,0,1]);q,index=reorder(p,0,1)
  self.assertEqual(index,2);self.assertEqual([c.text for c in q.cards],['c','b','a'])
  q,index=reorder(q,index,-1);self.assertEqual(q.to_dict(),p.to_dict())
 def test_numbered_parts_numeric_not_lexical(self):
  self.assertEqual([p.stem for p in numbered_parts([Path(x) for x in ('10.mp4','2.mp4','1.mp4','match.mp4')])],['1','2','10'])
  self.assertEqual(numbered_parts([Path('1.mp4'),Path('01.mov')]),[])
 def test_mid_telegram_covers_invitation_and_link_only(self):
  project=Project(profile='uz_football',assets={'telegram':'telegram.mp4'})
  p=Plan(0,20,[(0,20)],[Line('Birinchi tanlov',0,3),Line('Do‘stlar, qo‘shimcha sport tahlillari va YouTube’da aytmaydigan prognozlarim Telegram kanalimda!',3,9),Line('Havola tavsifda va biriktirilgan izohda!',9,12),Line('Obuna bo‘lib qo‘ying!',12,14),Line('Ikkinchi uchrashuv',14,20)],[],[],[],20)
  ensure(p,project);ensure(p,project)
  self.assertEqual([(c.start,c.end) for c in p.cards],[(3,14)])
 def test_invalid_cut_rejected(self):
  p=Plan(0,5,[(0,5)],[],[],[],[],5,video_cuts=[float('nan')])
  with self.assertRaises(ValueError):validate_plan(p)
 def test_razor_only_does_not_invalidate_media_preparation(self):
  from hockey_editor.live_timeline import request_key
  p=Plan(0,5,[(0,5)],[],[],[],[],5)
  project=Project()
  self.assertEqual(request_key(project,p),request_key(project,split(p,'host',0,2)))
 def test_asset_and_static_cards_follow_same_stack(self):
  from PIL import Image
  from unittest.mock import patch
  from hockey_editor.live_cards import LiveCards
  project=Project();project.settings.animate_cards=False;project.settings.wobble=False
  p=Plan(0,5,[(0,5)],[],[],[Card(0,5,'СТАТИСТИКА','one'),Card(0,5,'ТЕЛЕГРАМ','two',asset='mock.mp4')],[],5)
  raw=Image.new('RGB',(640,360),'blue');asset=Image.new('RGBA',(100,100),'red');static=Image.new('RGBA',(200,200),'green')
  with tempfile.TemporaryDirectory() as tmp:
   overlays=LiveCards(project,Path(tmp));raw.info['asset_layers']={1:(asset,0,0)}
   with patch.object(overlays,'artwork',return_value=(static,0,0)):
    self.assertEqual(overlays.compose(raw,2,p).getpixel((10,10)),(255,0,0))
    p,_=reorder(p,0,1);raw.info['asset_layers']={0:(asset,0,0)}
    self.assertEqual(overlays.compose(raw,2,p).getpixel((10,10)),(0,128,0))
