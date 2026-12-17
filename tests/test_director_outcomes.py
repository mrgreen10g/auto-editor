"""Regression cases for the local football director. All inputs are synthetic."""
from dataclasses import asdict
import copy
import threading
import unittest
from unittest.mock import patch

from hockey_editor import local_ai, run_stats
from hockey_editor.football_budget import BudgetSession, GIB, shortlist
from hockey_editor.football_edit import impact, timeline_text
from hockey_editor.football_motion import camera, frame, VERSION
from hockey_editor.football_outcomes import prepared
from hockey_editor.football_planner import sections, safe_focus, focus_problem
from hockey_editor.football_schedule import inputs, schedule, free_slot, commit
from hockey_editor.model import Block, Project
from hockey_editor.timeline import Card, Line, Plan, Insert


def sample(texts,seconds=6):
    b=Block('Atlas — Meridian',language='uz',sport='football',script='\n'.join(texts))
    p=Project(profile='uz_football',blocks=[b])
    lines=[Line(s,i*seconds,(i+1)*seconds-.2,recognized=s,review_id=f'line{i}') for i,s in enumerate(texts)]
    d=seconds*len(lines)
    return p,Plan(0,d,[[0,d]],lines,[],[],[],d,edit_baseline={'cards':[],'inserts':[]})


def run(p,t,actions,observations=None):
    parts=sections(p,t,0)
    opts,clips=inputs(p,t,parts)
    decisions={i:dict(role='analysis',ref=-1,show=a,focus='') for i,a in enumerate(actions)}
    vision={i:dict(frame='medium',movement='low',left='clear') for i in decisions}
    vision.update(observations or {})
    result,touched=schedule(p,t,parts,opts,clips,decisions,{},vision)
    commit(result,touched)
    return result,impact(t,result,decisions,{},p.settings.zoom,p)


class Outcomes(unittest.TestCase):
    def test_nine_new_proposals_are_not_eleven_new_card_failures(self):
        p,t=sample(['Jamoa bugun maydonda.']*14)
        for i in range(9,14):
            line=t.lines[i]
            c=Card(line.start,line.end,'TAHLIL',line.text,line=i,review_id=f'card{i}',
                   visual=dict(source=line.text,scene='pitch' if i>11 else 'fact',
                               layout='full' if i>11 else 'side',design=VERSION))
            t.cards.append(c)
            t.edit_baseline['cards'].append(asdict(c))
        q,m=run(p,t,['side']*14)
        self.assertEqual((m['proposed'],m['added'],m['new_failed'],m['rejected']),(9,0,9,11))
        self.assertEqual(m['actions']['side']['kept'],3)
        self.assertEqual(m['reasons'],{'speech':9,'format':2})
        self.assertEqual(q.lines[12].direction['outcome'],'rejected')
        self.assertIn('отклонено',timeline_text(q,True,p))
        report=run_stats.report({'cards':dict(m,seconds=80,ai_status='Готово')})
        self.assertIn('Боковая плашка   14 / 0 / 0 / 3 / 0 / 11',report)
        self.assertIn('Новых плашек не размещено   9',report)
        self.assertLess(len(report),3500)

    def test_invalid_quote_can_only_fall_back_to_a_supported_neutral_topic(self):
        p,t=sample(['Ular hujumda 8 ta gol va 6 ta gol qayd etdi.',
                    'Jamoa liga uchrashuvida ochko oldi.',
                    'Jamoa liga uchrashuvida ochko olishi mumkin.',
                    'Bugun hujumda gol urish kerak emas.',
                    'Telegram uchun liga va ochko.',
                    'Ular liga uchrashuvida ochko oldi.'])
        q,m=run(p,t,['side']*6,{5:dict(left='occupied',frame='medium')})
        self.assertEqual([c.line for c in q.cards],[0,1])
        self.assertEqual((m['added'],m['neutral'],m['new_failed']),(2,2,4))
        for c in q.cards:
            self.assertFalse(c.visual['metrics'])
            self.assertFalse(c.visual['subject'])
            self.assertNotRegex(c.visual['headline'],r'\d')
            self.assertGreater(frame(c).height,100)
        self.assertEqual(q.lines[5].direction['reason'],'left')
        saved=Plan.from_dict(q.to_dict())
        again,stats=run(p,saved,['side']*6,{5:dict(left='occupied',frame='medium')})
        self.assertEqual(stats['added'],0)
        self.assertEqual([c.review_id for c in q.cards],[c.review_id for c in again.cards])

    def test_keep_manual_decisions_and_disallow_unverified_topics(self):
        p,t=sample(['Liga uchrashuvida ochko oldi.', 'Natija haqida gaplashamiz.'])
        p.blocks[0].card_overrides['0']={}
        other=copy.deepcopy(t)
        q,m=run(p,t,['side','side'])
        self.assertEqual(q.cards,[])
        self.assertEqual(t,other)
        self.assertEqual(m['reasons']['locked'],1)
        self.assertFalse(safe_focus('Gol bo‘lishi mumkin emas','Gol bo‘lishi mumkin'))
        self.assertIn('отрицание',focus_problem('Gol bo‘lishi mumkin emas','Gol bo‘lishi mumkin'))

    def test_detached_manual_card_keeps_its_identity_only_within_original_speech(self):
        p,t=sample(['Liga uchrashuvida ochko oldi.', 'Ikkinchi gap.'])
        c=Card(0,2,'T','Manual',line=0,review_id='known')
        t.edit_baseline['cards']=[asdict(c)]
        c.line=-1
        t.cards.append(c)
        q,m=run(p,t,['side'])
        self.assertEqual(q.cards,[c])
        self.assertEqual((m['proposed'],m['actions']['side']['kept']),(0,1))
        c.start,c.end=6,8
        q,m=run(p,t,['side'])
        self.assertEqual((m['proposed'],m['added']),(1,1))
        self.assertIn(c,q.cards)

    def test_only_direct_placements_count_even_when_entire_rhythm_shifts(self):
        p,t=sample(['Bugun yaxshi o‘yin.']*15)
        q,m=run(p,t,['side']*15,{1:dict(frame='tight',left='clear')})
        self.assertEqual(m['safety_holds'],1)
        self.assertGreater(m['shifted'],0)
        self.assertEqual(m['zooms'],0)
        q,m=run(p,t,['push','push','push'],{1:dict(frame='tight'),2:dict(frame='medium',movement='high')})
        self.assertEqual(m['zooms'],1)
        self.assertEqual(m['actions']['push']['rejected'],2)
        self.assertEqual(m['reasons'],{'camera':2})
        p.settings.zoom=False
        _,m=run(p,t,['push'])
        self.assertEqual(m['zooms'],0)
        self.assertEqual(m['reasons'],{'disabled':1})

    def test_slot_stays_in_speech_and_clear_of_neighbours(self):
        p,t=sample(['Uchrashuvda 7 ta gol urdi.'])
        t.cards=[Card(0,1.3,'Manual','Text',line=-1),Card(4.5,5.5,'Manual','Text',line=-1)]
        original=copy.deepcopy(t.cards)
        q,m=run(p,t,['side'])
        self.assertEqual(m['adjusted'],1)
        self.assertGreaterEqual(q.cards[1].start,1.35)
        self.assertLessEqual(q.cards[1].end,4.45)
        self.assertEqual(q.cards[::2],original)
        t.inserts=[Insert('g',2,4,0,'clip')]
        self.assertIsNone(free_slot(t,0,5.8,4.7))

    def test_export_uses_exact_render_windows_after_styling(self):
        p,t=sample(['Studio']*10)
        t.cards=[Card(1,8,'СМЕНА МАТЧА','Atlas — Meridian')]
        original=copy.deepcopy(t)
        r=prepared(t,p)
        self.assertNotEqual(camera(r,p.profile),camera(t,p.profile))
        stats=run_stats.Run(None)
        with stats.phase('cards'):
            run_stats.output(t,p)
        with stats.phase('render'):
            run_stats.output(r,p,windows=[(1,2,3,4)])
        self.assertEqual(t,original)
        self.assertEqual(stats.stages['cards']['pushes'],len(camera(r,p.profile)))
        self.assertEqual(stats.stages['render']['pushes'],1)
        self.assertIn('старому подсчёту',run_stats.report({'cards':dict(seconds=2,zooms=13)}))

    def test_mode_limits_and_ram(self):
        for mode,lines,cap,coverage in [('fast',65,240,1),('extended',65,480,2),('deep',65,900,3),
                                        ('auto',10,240,1),('auto',65,480,2),('auto',150,900,3)]:
            config=dict(model='balanced',seconds=1200,threads=8,context=4096,tasks=40,football_mode=mode)
            with patch.object(local_ai,'configuration',return_value=config),patch.object(local_ai,'free_memory',return_value=14*GIB):
                session=BudgetSession(threading.Event(),lambda _:None,lines)
                self.assertEqual((session.config['seconds'],session.config['coverage']),(cap,coverage))
            with patch.object(local_ai,'configuration',return_value=config),patch.object(local_ai,'free_memory',return_value=7*GIB):
                session=BudgetSession(threading.Event(),lambda _:None,lines)
                self.assertEqual((session.config['seconds'],session.config['coverage']),(150,1))
        p,t=sample([f'Jamoa {n} ta gol urdi.' for n in range(15)])
        parts=sections(p,t,0)
        opts,_=inputs(p,t,parts)
        for factor,expected in [(1,7),(2,15),(3,15)]:
            picks=shortlist(parts,t,opts,dict(context=4096,tasks=40,coverage=factor))
            self.assertEqual(len(picks),expected)
