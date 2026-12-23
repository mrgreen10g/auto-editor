"""Frame fallback, its deadline, and completeness of the observation cache."""
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock,patch

import cv2
import numpy as np

from hockey_editor import football_vision as vision
from hockey_editor.model import Project


class ShotCheck(unittest.TestCase):
    def test_retry_reuses_pixels_and_preserves_coordinate_scale(self):
        image=np.zeros((360,640,3),np.uint8)
        small=np.zeros((144,256),np.uint8)
        detector=Mock()
        detector.empty.return_value=False
        detector.detectMultiScale.side_effect=[[],[(200,12,100,100)]]
        self.assertEqual(vision.measure_face(cv2,detector,small,image,float('inf')),(100,6,50,50))
        self.assertEqual(detector.detectMultiScale.call_count,2)
        self.assertEqual(detector.detectMultiScale.call_args.args[0].shape,(288,512))
        detector.detectMultiScale.side_effect=[[]]
        self.assertIsNone(vision.measure_face(cv2,detector,small,image,0))
        detector.detectMultiScale.side_effect=[[(8,5,50,50)]]
        self.assertEqual(vision.measure_face(cv2,detector,small,image,float('inf')),(8,5,50,50))

    def test_partial_decode_retries_then_complete_cache_stops_video_io(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)
            src=directory/'sample.mp4'
            src.touch()
            p=Project(host=str(src))
            samples=[(i,str(src),i,0,0) for i in range(2)]
            frame=np.zeros((360,640,3),np.uint8)
            cap=Mock()
            cap.read.side_effect=[(True,frame),(False,None),(True,frame),(True,frame)]
            with patch.object(vision,'sample_times',return_value=samples), \
                    patch.object(cv2,'VideoCapture',return_value=cap) as open_video, \
                    patch.object(vision,'measure_face',side_effect=[None,(150,30,30,30),(10,4,50,50)]):
                def observe():
                    return vision.observe(p,None,directory,threading.Event(),lambda _:None)
                partial=observe()
                self.assertEqual((partial[0]['frame'],partial[0]['left']),('unknown','unknown'))
                self.assertFalse(list(directory.glob('vision-*.json')))
                done=observe()
                self.assertEqual([done[i]['frame'] for i in range(2)],['medium','tight'])
                self.assertEqual(done[1]['left'],'occupied')
                self.assertEqual(observe(),done)
                self.assertEqual(open_video.call_count,2)
                self.assertEqual(cap.release.call_count,2)

    def test_packaged_models_load_from_memory_and_neural_boxes_are_conservative(self):
        from hockey_editor.football_faces import load_cascade,load_yunet,neural_face
        raw=np.zeros((360,640,3),np.uint8)
        self.assertFalse(load_cascade(cv2).empty())
        self.assertIsNone(neural_face(cv2,load_yunet(cv2),raw))
        detector=Mock()
        box=[200.,12.,76.,94.,.93]
        detector.detect.return_value=(1,[box])
        self.assertEqual(neural_face(cv2,detector,raw),(100,6,38,47))
        for boxes in ([box,box],[[200,12,76,94,.85]],[[200,12,10,14,.98]]):
            detector.detect.return_value=(1,boxes)
            self.assertIsNone(neural_face(cv2,detector,raw))

    def test_stale_misses_and_missing_weights_do_not_disable_next_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)
            src=directory/'sample.mp4'
            src.touch()
            p=Project(host=str(src))
            samples=[(i,str(src),i,0,0) for i in range(2)]
            cap=Mock()
            cap.read.return_value=(True,np.zeros((288,512,3),np.uint8))
            with patch.object(vision,'sample_times',return_value=samples), \
                    patch.object(cv2,'VideoCapture',return_value=cap), \
                    patch.object(vision,'load_cascade',return_value=cv2.CascadeClassifier()), \
                    patch.object(vision,'load_yunet',side_effect=[OSError(),Mock(),Mock()]) as load, \
                    patch.object(vision,'neural_face',side_effect=[None,None,(121,20,45,56),(110,3,44,55)]):
                def observe():
                    return vision.observe(p,None,directory,threading.Event(),lambda _:None)
                for _ in range(2):
                    self.assertTrue(all(v['frame']=='unknown' for v in observe().values()))
                    self.assertFalse(list(directory.glob('vision-*.json')))
                done=observe()
                self.assertEqual([o['frame'] for o in done.values()],['medium','tight'])
                self.assertTrue(all(o['detector']=='yunet' for o in done.values()))
                self.assertEqual(done,observe())
                self.assertEqual((load.call_count,cap.release.call_count),(3,3))
