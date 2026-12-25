"""Camera display matrices must not rotate already oriented frames a second time."""
import shutil,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from hockey_editor.media import run,probe,normalize_encoded_orientation
from hockey_editor.engine import Engine
from hockey_editor.model import Project,Block,Settings
from hockey_editor.timeline import Plan,Line

class DisplayOrientationTests(unittest.TestCase):
    def make_video(self,d):
        upright=d/'upright.mp4'
        run(['-y','-f','lavfi','-i','color=c=blue:s=180x320:r=30:d=2',
             '-f','lavfi','-i','sine=f=220:r=48000:d=2','-vf',
             'drawbox=x=0:y=0:w=180:h=100:color=red:t=fill','-t',2,'-c:v','libx264','-c:a','aac',upright])
        return upright

    def assert_portrait(self,path,d):
        info=probe(path)
        self.assertEqual((info['width'],info['height']),(360,640))
        self.assertEqual(info['sample_aspect_ratio'],[1,1]);self.assertEqual(info['rotation'],0)
        self.assertTrue(info['audio']);self.assertAlmostEqual(info['duration'],2,delta=.08)
        image=d/(path.stem+'.png');run(['-y','-ss',.5,'-i',path,'-frames:v',1,image])
        with Image.open(image) as im:
            self.assertGreater(im.getpixel((180,50))[0],200)
            self.assertGreater(im.getpixel((180,400))[2],200)

    def test_phone_matrix_matches_ffmpeg_for_analysis_and_placement(self):
        import cv2
        import numpy as np
        from hockey_editor.football_faces import read_presenter_frame
        from hockey_editor.football_motion import VERSION
        from hockey_editor.football_tracking import track
        from hockey_editor.football_vision import observe
        from hockey_editor.timeline import Card
        with tempfile.TemporaryDirectory() as folder:
            d=Path(folder)
            upright=self.make_video(d)
            host=d/'phone.MOV'
            run(['-y','-display_rotation:v:0',-90,'-i',upright,'-c','copy',host])
            run(['-y','-i',host,'-frames:v',1,d/'expected.png'])
            expected=cv2.imread(str(d/'expected.png'))
            self.assertEqual(expected.shape,(180,320,3))
            for auto in (0,1):
                cap=cv2.VideoCapture(str(host))
                try:
                    cap.set(cv2.CAP_PROP_ORIENTATION_AUTO,auto)
                    actual=read_presenter_frame(cv2,cap,0)
                    self.assertIsNotNone(actual)
                    self.assertEqual(actual.shape,expected.shape)
                    self.assertLess(float(np.mean(cv2.absdiff(actual,expected))),3)
                finally:cap.release()
            p=Project(profile='uz_football',host=str(host))
            c=Card(.1,1.8,'T','Test',line=0,visual=dict(design=VERSION,source='Test',
                   scene='fact',layout='side',side='left',headline='Test',metrics=[]))
            plan=Plan(0,2,[(0,2)],[Line('Test',0,2,recognized='Test')],[],[c],[],2)
            cancel=threading.Event()
            for mirror in (False,True):
                p.settings.mirror_host=mirror
                with patch('hockey_editor.football_vision.measure_face',return_value=(110,30,40,40)) as measure:
                    observations=observe(p,plan,d,cancel,lambda _:None)
                    self.assertEqual(observations[0]['frame'],'medium')
                    image=measure.call_args.args[3]
                    target=cv2.flip(expected,1) if mirror else expected
                    self.assertEqual(image.shape,target.shape)
                    self.assertLess(float(np.mean(cv2.absdiff(image,target))),3)
            track(plan,p,cancel,lambda _:None)
            self.assertIn('light',c.visual)

    def test_manual_rotation_is_relative_to_display_and_missing_frames_stay_missing(self):
        from unittest.mock import Mock
        import cv2
        import numpy as np
        from hockey_editor.football_faces import read_presenter_frame
        raw=np.arange(18,dtype=np.uint8).reshape((3,2,3))
        cap=Mock()
        for auto in (True,False):
            for turn in (0,90,180,270,-90):
                cap.get.side_effect={cv2.CAP_PROP_ORIENTATION_AUTO:auto,cv2.CAP_PROP_ORIENTATION_META:turn}.get
                upright=np.rot90(raw,-turn//90)
                cap.read.return_value=(True,upright if auto else raw)
                for extra in (None,0,90,180,270):
                    result=read_presenter_frame(cv2,cap,extra)
                    np.testing.assert_array_equal(result,np.rot90(upright,-(extra or 0)//90))
        cap.read.return_value=(False,None)
        self.assertIsNone(read_presenter_frame(cv2,cap,0))

    def test_camera_rotation_is_applied_once(self):
        with tempfile.TemporaryDirectory() as folder:
            d=Path(folder);upright=self.make_video(d)
            run(['-y','-i',upright,'-vf','transpose=clock','-c:v','libx264','-c:a','copy',d/'landscape.mp4'])
            run(['-y','-display_rotation:v:0',90,'-i',d/'landscape.mp4','-c','copy',d/'camera.mp4'])
            self.assertEqual(probe(d/'camera.mp4')['rotation'],90)
            p=Project(host=str(d/'camera.mp4'),profile='uz_football_shorts',blocks=[Block(language='uz',script='Tanlovim — Angliya X2 va total 1,5 dan ko‘p.')],settings=Settings(width=720,height=1280,auto_rotate=False,color=False,zoom=False))
            # Exercise both base render paths, including multi-part/full episode.
            for multi in (False,True):
                plan=Plan(0,2,[(0,2)],[Line('Test',0,2)],[],[],[],2,0)
                if multi:plan.media=[dict(path=p.host,start=0,end=2,rotation=0,kind='host')]
                target=d/f'output-{multi}.mp4'
                Engine(p,0,d/f'cache-{multi}',threading.Event()).render(plan,target,draft=True)
                self.assert_portrait(target,d)
                self.assertEqual(probe(d/f'cache-{multi}'/'host-prepared.mp4')['rotation'],0)
            self.assertEqual(probe(d/'camera.mp4')['rotation'],90)  # Original untouched.

    def test_old_cached_portrait_matrix_is_removed_without_encoding(self):
        with tempfile.TemporaryDirectory() as folder:
            d=Path(folder);upright=self.make_video(d)
            run(['-y','-display_rotation:v:0',90,'-i',upright,'-c','copy',d/'old-base.mp4'])
            p=Project(host=str(upright),profile='uz_football_shorts',blocks=[Block(language='uz',script='Tanlovim — Angliya X2 va total 1,5 dan ko‘p.')],settings=Settings(width=720,height=1280,color=False,zoom=False))
            plan=Plan(0,2,[(0,2)],[Line('Test',0,2)],[],[],[],2,0,[],[dict(path=p.host,start=0,end=2,rotation=0,kind='host')])
            def cached(engine,plan,base):shutil.copyfile(d/'old-base.mp4',base)
            with patch('hockey_editor.host_media.prepare_base',side_effect=cached):
                Engine(p,0,d/'cache',threading.Event()).render(plan,d/'fixed.mp4',draft=True)
            self.assert_portrait(d/'fixed.mp4',d)
            base=d/'cache/host-prepared.mp4';stamp=base.stat().st_mtime_ns
            normalize_encoded_orientation(base)
            self.assertEqual(base.stat().st_mtime_ns,stamp)

if __name__=='__main__':unittest.main()
