import json
import tempfile
import threading
import unittest
from unittest.mock import patch
from hockey_editor import ai_editor,local_ai
from hockey_editor.football_evidence import evidence_focus,reference_facts
from hockey_editor.football_motion import active,arrange,camera,frame,pose,position,sprite_index,styled
from hockey_editor.football_story import facts,group_results
from hockey_editor.model import Block,Project
from hockey_editor.timeline import Line,Card,Plan,Insert
from hockey_editor.uz_football_facts import editorial,enrich,speech_visuals

class DirectorTests(unittest.TestCase):
    def setUp(self):
        self.b=Block(title='Rovers — United',sport='football',language='uz')
        self.p=Project(profile='uz_football',blocks=[self.b])
    def plan(self,texts):
        lines=[Line(t,i*8,i*8+6,recognized=t) for i,t in enumerate(texts)]
        return Plan(0,60,[(0,60)],lines,[],[],[],60)
    def test_legacy_and_modified_cards_are_modern_in_both_templates(self):
        for presenter in ('said','sardor'):
            self.p.presenter=presenter
            for title in ('ИНФОРМАЦИЯ','СТАТИСТИКА','УСЛОВИЯ ПРОГНОЗА','СОСТАВ КОМАНДЫ','ДРУГОЕ'):
                c=Card(.5,4,title,'Rovers 2 ta gol urgan.',visual={'source':'old','side':'right'})
                a=styled(c,self.p)
                self.assertTrue(active(a,self.p.profile))
                self.assertEqual(position(a)[0],48)
                self.assertNotEqual(pose(a,1,True),pose(a,2,True))
                self.assertEqual(pose(a,2,False),(0,0,0))
                self.assertEqual(sprite_index(a,3.966667),0)
                self.assertGreater(sprite_index(a,2),sprite_index(a,3.8))
                self.assertEqual(frame(a,0).getbbox(),None)
                self.assertEqual(c.visual['source'],'old')
        fixture=styled(Card(0,4,'РАЗБОР МАТЧА','Rovers — United'),self.p)
        self.assertGreaterEqual(frame(fixture).width,1100)
        self.assertEqual(frame(fixture,0).getbbox(),None)
    def test_shorts_dont_disable_long_motion_on_template_switch(self):
        from hockey_editor.profiles import apply_profile
        for presenter in ('said','sardor'):
            project=Project()
            apply_profile(project,'uz_football_shorts',presenter)
            self.assertFalse(project.settings.wobble)
            apply_profile(project,'uz_football',presenter)
            self.assertTrue(project.settings.wobble)
            for choice in (True,False):
                project.settings.wobble=choice
                apply_profile(project,'uz_football_shorts',presenter)
                self.assertFalse(project.settings.wobble)
                apply_profile(project,'uz_football',presenter)
                self.assertEqual(project.settings.wobble,choice)

    def test_lower_third_starts_after_divider(self):
        q=self.plan(['Rovers — United'])
        q.cards=[Card(0,4,'РАЗБОР МАТЧА','Rovers — United'),Card(0,.8,'СМЕНА МАТЧА','Rovers — United')]
        arrange(q,self.p)
        self.assertAlmostEqual(q.cards[0].start,.8)
        self.assertEqual(sprite_index(q.cards[0],.8),0)
    def test_short_club_never_matches_uzbek_preposition(self):
        from hockey_editor.football_story import matches
        from hockey_editor.uz_speech import name_hits
        self.assertEqual(matches(['Milan'],'Rovers 5 ochko bilan 2-o‘rinda'),[])
        self.assertFalse(name_hits("Milan",[dict(word="bilan")]))
    def test_right_panel_requires_a_partner_even_after_a_deletion(self):
        plan=self.plan(['Rovers 8 ochko, United 5 ochko.'])
        plan.cards=editorial(enrich(self.b,plan.lines,[]),self.b,plan.lines)
        arrange(plan,self.p)
        self.assertEqual([c.visual['side'] for c in plan.cards],['left','right'])
        plan.cards.pop(0)
        self.assertEqual(arrange(plan,self.p).cards[0].visual['side'],'left')
    def test_short_gap_recovery_respects_silence_and_existing_words(self):
        import wave
        from pathlib import Path
        from types import SimpleNamespace
        from hockey_editor.uz_refine import fill_short_holes
        import numpy as np
        rows=[dict(start=0,end=2),dict(start=5,end=7),dict(start=10,end=11)]
        seen=[]
        def transcribe(samples,**kwargs):
            seen.append(True)
            words=[SimpleNamespace(word='go',start=v,end=v+.5,probability=.9)
                   for v in (0.,2.1,2.8,3.8,5.1)]
            return [SimpleNamespace(words=words)],None
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.wav'
            with wave.open(str(path),'wb') as sound:
                sound.setparams((1,2,16000,0,'NONE',''))
                pcm=np.zeros(16000*11,dtype='<i2');pcm[32000:80000]=2000
                sound.writeframes(pcm.tobytes())
            filled=fill_short_holes(SimpleNamespace(transcribe=transcribe),path,rows,threading.Event(),lambda _:None)
        self.assertEqual(len(seen),1)
        self.assertEqual(len(filled),4)
        self.assertEqual(len(filled[1]['words']),3)
        self.assertTrue(2<=filled[1]['start']<filled[1]['end']<=5)
    def test_points_are_not_an_episode_recap(self):
        from hockey_editor.uz_speech import recap_cue
        self.assertFalse(recap_cue("Demek, jamoa beshta uchrashuvda olti achko’jamlardi."))
        self.assertTrue(recap_cue('Endi ikkala tanlovni jamlaymiz.'))
    def test_asr_variants_do_not_drop_tens_or_negation(self):
        self.assertEqual(facts('Jamoa uchuv bir hisobida yutgan.','X')[0]['value'],'3:1')
        self.assertEqual(facts('Jamoa o‘o’n ikkita gol urgan.','X')[0]['value'],'12')
        self.assertFalse(facts('Jamoa o‘o ikkita gol urgan.','X'))
        self.assertEqual(facts('Jamoa o‘n ikkita go‘urib, g‘alaba qozondi.','X')[0]['value'],'12')
        self.assertEqual(facts("Jamoa otis to'r achqiqo.",'X')[0]['value'],'34')
        self.assertEqual(facts('5 ta o‘yinda mag‘lub bo‘lmagan','X')[-1]['value'],'0')
        self.assertFalse(reference_facts('Rovers 9 ochko oldi','Rovers 8 ochko oldi','X',['Rovers']))
    def test_automatic_schedule_and_anchored_full_scenes(self):
        self.b.script=('11-dekabr, Toshkent vaqti bilan soat 21:00!\nRovers — 3-o‘rin, 20 ochko!\n'
                       'United — 5-o‘rin, 15 ochko!\n2026-yil 7-may: United — Rovers, 2:4!\n'
                       '2026-yil 17-yanvar: Rovers — United, 3:2!')
        q=self.plan(['Rovers va United Toshkent vaqti bilan soat 21:00 da.',
                     'Rovers 20 ochko bilan 3-o‘rinda, United 15 ochko bilan 5-o‘rinda.',
                     'O‘zaro bahslar tarixida United va Rovers 2:4 hisobida o‘ynagan.'])
        q.cards=editorial(enrich(self.b,q.lines,[]),self.b,q.lines)
        self.assertEqual([c.visual['scene'] for c in q.cards],['matchday','table','meetings'])
        for c in q.cards:
            self.assertTrue(c.review_reason)
            for p in (0,.5,1):self.assertEqual(frame(c,p).getchannel('A').getextrema(),(255,255))
        mismatch=self.plan(['Rovers va United Toshkent vaqti bilan soat 20:00 da.'])
        self.assertFalse(any(c.visual.get('feature') for c in editorial([],self.b,mismatch.lines)))
    def test_declared_owner_cannot_take_opponents_record(self):
        self.b.script=('Rovers — 28 ochko, 5-o‘rin!\nUnited — 30 ochko, 4-o‘rin!\n'
                       'ROVERS — MAVSUMDAGI STATISTIKA\n8 ta g‘alaba, 4 ta durang, 1 ta mag‘lubiyat!\n'
                       'UNITED — MAVSUMDAGI STATISTIKA\n10 ta g‘alaba, 0 ta durang, 4 ta mag‘lubiyat!')
        q=self.plan(['Rovers esa 14 ta uchrashuvda 10 ta g‘alaba va 4 ta mag‘lubiyat.'])
        cards=editorial(enrich(self.b,q.lines,[]),self.b,q.lines)
        self.assertTrue(cards[0].review_reason)
        self.assertEqual(cards[0].visual['metrics'],[])
        self.assertEqual(cards[0].visual['subject'],'')
    def test_season_record_checks_dated_games_before_repairing_one_number(self):
        from hockey_editor.football_story import LOSS
        self.b.script=('Rovers — 8 ochko, 3-o‘rin!\nUnited — 6 ochko, 4-o‘rin!\n'
                       'ROVERS — JORIY LIGA STATISTIKASI\n2 ta g‘alaba!\n2 ta durang!\n1 ta mag‘lubiyat!\n')
        text='Rovers 2 ta g‘alaba, 2 ta durang, 2 ta mag‘lubiyat bilan 8 ochko jamg‘ardi.'
        def analyze(raw):
            q=self.plan([raw])
            c=editorial(enrich(self.b,q.lines,[]),self.b,q.lines)[0]
            self.assertEqual(q.lines[0].recognized,raw)
            return c,{m['label']:m['value'] for m in c.visual['metrics']}
        c,values=analyze(text)
        self.assertNotIn(LOSS,values)
        self.assertFalse(c.visual['comparable'])
        self.assertTrue(c.review_reason)
        self.b.script+=('01.10.2026 — Rovers — Albion, 1:0!\n02.10.2026 — City — Rovers, 1:2!\n'
                        '03.10.2026 — Rovers — Town, 0:0!\n04.10.2026 — FC — Rovers, 1:1!\n'
                        '05.10.2026 — Rovers — Juventus, 1:2!\n')
        c,values=analyze(text)
        self.assertEqual(values[LOSS],'1')
        self.assertIn('исправлено',c.review_reason)
        self.assertTrue(c.visual['comparable'])
        self.assertEqual(analyze(text.replace('Rovers','Rovers safarda'))[1][LOSS],'2')
        # Five recent matches do not establish season totals when the
        # source actually lists more games.
        prefix='30.09.2026 — Rovers — Roma, 0:1!\n'
        self.b.script=prefix+self.b.script
        self.assertNotIn(LOSS,analyze(text)[1])
        self.b.script=self.b.script[len(prefix):].replace('Juventus, 1:2','Juventus, 1:1')
        self.assertNotIn(LOSS,analyze(text)[1])

    def test_comparison_requires_both_spoken_numbers_and_matching_owners(self):
        from hockey_editor.football_scenes import corroborated_pair
        table=[dict(team='Rovers',points=11),dict(team='United',points=9)]
        self.assertEqual(corroborated_pair('Rovers 11 ochko, Unitazasi 9 ochko',table),[('Rovers','11'),('United','9')])
        self.assertFalse(corroborated_pair('Rovers 9 ochko, Unitazasi 11 ochko',table))
        self.assertFalse(corroborated_pair('Rovers 11 ochko, Albion 9 ochko',table))
    def test_new_results_notation_has_correct_ownership_and_order(self):
        self.b.script='03.04.2026 — Rovers — Blackpool, 1:1!\n01.04.2026 — Derby — Rovers, 2:0!\n02.04.2026 — Rovers — Albion, 3:1!'
        self.assertEqual([r['result'] for r in group_results(self.b)['Rovers']],['L','W','D'])
    def test_slow_pushes_and_held_accents_exclude_game(self):
        q=self.plan(['','United 10 ochko oldi.'])
        q.cards=editorial(enrich(self.b,q.lines,[]),self.b,q.lines)
        q.inserts=[Insert('game',24,33,0,'clip')]
        windows=camera(q,'uz_football')
        self.assertTrue(any(b-a>2 for a,b,c,d in windows))
        self.assertTrue(any(c-b>=2 and b-a<1 for a,b,c,d in windows))
        self.assertTrue(all(d<=24 or a>=33 for a,b,c,d in windows))
    def test_model_can_choose_grounded_non_keyword_focus(self):
        text='Jamoa bugun yangi uslubni sinaydi'
        q=self.plan([text]);q.lines[0].words=[dict(word=w,start=i*.6,end=i*.6+.5) for i,w in enumerate(text.split())]
        class Session:
            spec={'sha':'test'}
            def __init__(self,*args):pass
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def request(self,path,payload,timeout):
                data={'items':[dict(id=0,role='analysis',focus='yangi uslubni sinaydi',show='full',start=33)]}
                return {'choices':[{'message':{'content':json.dumps(data)}}]}
        with tempfile.TemporaryDirectory() as tmp,patch.object(local_ai,'Session',Session),patch.object(local_ai,'enabled',return_value=True):
            rows=ai_editor.analyze(q,self.b,tmp,threading.Event(),print,football=True)
            speech_visuals(q,self.b,tmp,rows)
        result=editorial(q.cards,self.b,q.lines)
        self.assertEqual(result[0].visual['scene'],'spotlight')
        self.assertAlmostEqual(result[0].start,1.1)
        self.assertFalse(evidence_focus(text,'3 ta gol'))
        self.assertFalse(evidence_focus(text,'invented sentence'))
