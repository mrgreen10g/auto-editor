"""The actual constrained local model protocol, without requiring weights."""
import copy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock,patch

from hockey_editor import local_ai,run_stats
from hockey_editor.engine import Engine
from hockey_editor.football_edit import enhance
from hockey_editor.football_planner import Reader,CONTEXTUAL
from hockey_editor.timeline import Line
from test_football_feature import sample,FORM


def reply(value):
    return dict(choices=[dict(message=dict(content=json.dumps(value) if isinstance(value,dict) else value))])


class CreativePass(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.config=dict(model='balanced',threads=4,seconds=480,context=4096,tasks=40,football_mode='extended')

    def test_chart_and_refusals_are_not_asked_twice_and_survive_cache(self):
        p,t,_,card=sample()
        # One proven graphic and ten possible framing accents.
        for i in range(1,11):
            text=f'Atlas yaxshi o‘ynadi va {i} ochko oldi.'
            t.lines.append(Line(text,6*i,6*i+4,recognized=text))
        t.duration=t.source_end=66
        t.keep=[(0,66)]
        p.blocks[0].script=FORM+' Boshqa mavzu.'
        t.lines[0].text=FORM
        engine=Engine(p,0,self.root,threading.Event())
        def send(path,payload,timeout):
            rows=json.loads(payload['messages'][1]['content'])['rows']
            self.assertEqual(len(rows),11)
            self.assertEqual(rows[0]['offer'],'full')
            return reply(dict(items={str(r['id']):'full' if r['id']==0 else 'push' if r['id']==2 else 'none' for r in rows}))
        obs={i:dict(frame='medium',movement='low',left='clear') for i in range(11)}
        stats=run_stats.Run(None)
        with patch.object(local_ai,'enabled',return_value=True),patch.object(local_ai,'configuration',return_value=self.config), \
                patch.object(local_ai,'free_memory',return_value=None),patch.object(local_ai,'Session') as start, \
                patch('hockey_editor.football_edit.observe',return_value=obs):
            session=start.return_value.__enter__.return_value
            session.request.side_effect=send
            for calls in (1,0):
                with stats.phase('cards'):
                    edited=enhance(engine,copy.deepcopy(t))
                row=stats.stages['cards']
                self.assertEqual((row['calls'],row['cached']),(calls,1-calls))
                self.assertEqual((row['selected'],row['decided'],row['missed']),(11,11,0))
                self.assertEqual((row['features'],row['added'],row['zooms']),(1,0,1))
                self.assertEqual(row['actions']['full']['applied'],1)
                self.assertEqual(row['nominated'],2)
                self.assertEqual(edited.cards[0].visual.get('director_feature'),'form')
                self.assertIn('Статистика оформлена диаграммой   1',run_stats.report(stats.stages))
            session.request.assert_called_once()
            start.assert_called_once()
        self.assertNotIn('director_feature',card.visual)

    def test_incomplete_duplicate_or_unoffered_response_is_never_cached(self):
        session=Mock(spec=['request'])
        session.spec={'sha':'test'}
        data=dict(rows=[dict(id=3,offer='side'),dict(id=5,offer='push')])
        for raw in ('{"items":{"3":"side"}}','{"items":{"3":"side","3":"none","5":"push"}}',
                    '{"items":{"3":"full","5":"push"}}'):
            session.request.return_value=reply(raw)
            reader=Reader(session,self.root,self.config,threading.Event(),lambda _:None)
            self.assertFalse(reader.request('beats','offer',data,100))
            self.assertEqual(reader.stats['invalid'],1)
            self.assertFalse(list(self.root.glob('beats-*')))

    def test_editorial_bridges_are_not_promoted_to_graphics(self):
        from hockey_editor.football_planner import safe_focus
        for line in ('Keyingi uchrashuvga o‘tamiz.', 'Tahlilni boshlaymiz.'):
            self.assertEqual(safe_focus(line,line),'')
        self.assertTrue(safe_focus('Himoyada muammolar bor.','Himoyada muammolar'))

    def test_compact_plan_unpacks_roles_and_omits_unusable_quotes(self):
        session=Mock(spec=['request'])
        session.spec={'sha':'test'}
        session.request.return_value=reply(dict(items={'0':dict(show='full',ref=0),
                                                       '1':dict(show='prediction',ref=-1)}))
        rows=[dict(id=i,card='gap',refs=[[0,FORM]],speech=FORM,shot='medium',footage=False,
                   available=['full','none']) for i in range(2)]
        reader=Reader(session,self.root,self.config,threading.Event(),lambda _:None)
        reader.fast=True
        values=reader.request('plan',CONTEXTUAL,dict(rows=rows),100)
        fields=session.request.call_args.args[1]['response_format']['schema']['properties']['items']['properties']
        self.assertEqual(set(fields['0']['required']),{'show','ref'})
        self.assertEqual([(v['role'],v['show']) for v in values],[('analysis','full'),('prediction','none')])

    def test_silhouette_does_not_depend_on_the_previous_shot(self):
        import cv2
        import numpy as np
        from hockey_editor.football_tracking import track
        from hockey_editor.live_timeline import request_key
        p,t,_,card=sample()
        source=self.root/'host.mp4'
        source.touch()
        p.host=str(source)
        card.visual.update(layout='side',side='left',scene='fact')
        detector=Mock()
        detector.empty.return_value=False
        detector.detectMultiScale.return_value=[(123,36,52,52)]
        capture=Mock()
        capture.get.return_value=30
        rng=np.random.default_rng(42)
        image=rng.integers(30,150,size=(180,320,3),dtype=np.uint8)
        image[36:165,120:180]=rng.integers(58,188,size=(129,60,3),dtype=np.uint8)
        keys=[]
        with patch.object(cv2,'VideoCapture',return_value=capture), \
                patch('hockey_editor.football_faces.load_cascade',return_value=detector), \
                patch('hockey_editor.football_faces.read_presenter_frame',return_value=image):
            for seed in (109,41,507):
                cv2.setRNGSeed(seed)
                plan=copy.deepcopy(t)
                track(plan,p,threading.Event(),lambda _:None)
                self.assertIn('silhouette',plan.cards[0].visual)
                keys.append(request_key(p,plan))
        self.assertEqual(len(set(keys)),1)
