"""Automatic football ranges are edited on the original match, even on a cold cache."""
import copy
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from hockey_editor import goals
from hockey_editor.editing import validate_plan
from hockey_editor.engine import Engine
from hockey_editor.media import Cancelled,probe,run
from hockey_editor.model import Block,Clip,EventRequest,EventSelection,MatchSource,Project
from hockey_editor.timeline import Line,Plan,placements


class DirectRanges(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.cancel=threading.Event()
        self.path=self.root/'match.mp4'
        self.path.write_bytes(b'placeholder')
        self.source=MatchSource(str(self.path),'Atlas','Meridian',sport='football')
        self.lines=[Line('Birinchi hujum haqida gaplashamiz.',6,10),Line('Ikkinchi hujum boshlandi.',20,24)]
        b=Block('Atlas — Meridian',script='\n'.join(l.text for l in self.lines),language='uz',sport='football')
        self.p=Project(profile='uz_football',blocks=[b],matches=[self.source],presenter='said')
        b.match_ids=[self.source.id]
        self.events=b.events
        for line,(start,end) in zip(self.lines,[(1,4),(8,15)]):
            choice=EventSelection('id',start,end,start+1.5,goals.source_signature(self.source),True)
            self.events.append(EventRequest(self.source.id,line.text,'play',selection=choice))

    def block(self):
        return goals.montage_block(self.p,0,self.root,self.cancel)

    def test_multiple_durations_one_source_and_manual_clip(self):
        self.p.settings.use_manual_clips=True
        manual=Clip('manual.mp4','Tanaffus',1)
        self.p.blocks[0].clips.append(manual)
        saved=copy.deepcopy(self.p)
        with patch.object(goals,'probe',return_value=dict(duration=60,video=True)),patch.object(goals,'run') as encode:
            block=self.block()
            encode.assert_not_called()
        self.assertEqual(self.p,saved)
        self.assertEqual(block.clips[0],manual)
        self.assertFalse((self.root/'inserts').exists())
        lines=self.lines+[Line('Tanaffus',36,39)]
        result=placements(block,lines,{self.source.path:dict(duration=60),manual.path:dict(duration=2)},40)[0]
        self.assertEqual([(i.source_min,i.source_max) for i in result],[(1,4),(8,15),(0,2)])
        self.assertEqual([i.path for i in result],[self.source.path,self.source.path,manual.path])
        validate_plan(Plan(0,40,[[0,40]],lines,result,[],[],40),check_files=False)

    def test_boundaries_signature_and_cancellation(self):
        self.cancel.set()
        with self.assertRaises(Cancelled):self.block()
        self.cancel.clear()
        with patch.object(goals,'probe',return_value=dict(duration=12,video=True)):
            with self.assertRaisesRegex(ValueError,'Границы'):self.block()
        with patch.object(goals,'probe',return_value=dict(duration=60,video=False)):
            with self.assertRaisesRegex(ValueError,'видео'):self.block()
        self.path.write_bytes(b'source changed')
        with self.assertRaisesRegex(ValueError,'изменилась'):self.block()

    def test_other_profiles_and_explicit_events_keep_their_preparation(self):
        for profile in ('uz_football_shorts','ru_football','ru_hockey'):
            self.p.profile=profile
            with patch.object(goals,'cut_candidate',return_value='preview.mp4') as cut:
                self.assertEqual(len(self.block().clips),2)
                self.assertEqual(cut.call_count,2)
        self.p.profile='uz_football'
        self.events[0].kind='score'
        self.events[1].skipped=True
        with patch.object(goals,'cut_candidate',return_value='preview.mp4') as cut:
            self.assertEqual(self.block().clips[0].path,'preview.mp4')
            cut.assert_called_once()

    def test_export_reads_the_selected_source_interval(self):
        from PIL import Image
        run(['-y','-f','lavfi','-i','color=blue:s=320x180:r=25:d=1',
             '-f','lavfi','-i','color=red:s=320x180:r=25:d=4',
             '-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v]','-map','[v]','-c:v','libx264',self.path])
        self.events[0].selection.source_signature=goals.source_signature(self.source)
        self.events[1].skipped=True
        self.p.host=str(self.root/'host.mp4')
        run(['-y','-f','lavfi','-i','color=green:s=320x180:r=30:d=10','-f','lavfi','-i',
             'anullsrc=r=48000:cl=stereo','-t','10','-c:v','libx264','-c:a','aac',self.p.host])
        self.p.settings.auto_rotate=False
        self.p.settings.denoise=False
        b=self.block()
        inserts=placements(b,self.lines[:1],{self.source.path:probe(self.source.path)},10)[0]
        self.assertEqual([(i.start,i.end,i.source_in) for i in inserts],[(7,10,1)])
        plan=Plan(0,10,[[0,10]],self.lines[:1],inserts,[],[],10)
        out=self.root/'out.mp4'
        Engine(self.p,0,self.root/'cache',self.cancel).render(plan,out,draft=True)
        self.assertFalse((self.root/'inserts').exists())
        self.assertTrue(probe(out)['audio'])
        for second,channel in [(5,1),(7.5,0)]:
            run(['-y','-ss',second,'-i',out,'-frames:v','1',self.root/'check.png'])
            with Image.open(self.root/'check.png') as im:
                rgb=im.convert('RGB').getpixel((im.width//2,im.height//2))
                self.assertGreater(rgb[channel],max(rgb[(channel+1)%3],rgb[(channel+2)%3])+50)
