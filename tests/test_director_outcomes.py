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

    def test_shared_subject_only_allows_a_grounded_neutral_title(self):
        texts=["Atlas 15 ochko va Meridian 20 ochko bilan jadvalda.",
               "Atlas va Meridian oxirgi o‘zaro uchrashuvda durang o‘ynadi.",
               "Uyda va safarda durang qayd etildi.",
               "Atlas va Meridian 7 ta gol urdi.",
               "Agar Atlas va Meridian o‘zaro uchrashuvda durang o‘ynasa.",
               "Uyda va safarda durang emas.",
               "Atlas va Meridian o‘zaro uchrashuvda 1:1 hisobida durang o‘ynadi."]
        p,t=sample(texts,seconds=15)
        q,m=run(p,t,['side']*len(texts))
        self.assertEqual([c.text for c in q.cards],['Turnir jadvalidagi o‘rin','O‘zaro uchrashuvlar','Uy va safar natijalari'])
        self.assertEqual(m['neutral'],3)
        for c in q.cards:
            self.assertEqual(c.visual['headline'],c.text)
            self.assertEqual(c.visual['source'],c.text)
            self.assertFalse(c.visual['metrics'] or c.visual['subject'])
            self.assertFalse(any(c.visual.get(k) for k in ('results','recent','details','teams','series')))
            self.assertGreater(frame(c).height,50)
        self.assertFalse(run(p,t,['full','full'])[0].cards)

    def test_versions_and_selection_are_not_inferred_for_old_reports(self):
        from hockey_editor import __version__
        stats=run_stats.Run(None)
        stats.stages['cards']=dict(seconds=22,eligible=36,selected=14,decided=14,zooms=25)
        stats.save('render',6)
        report=run_stats.report(stats.stages)
        self.assertIn('Анализ   ·   версия не записана',report)
        self.assertIn('Рендер   ·   '+__version__,report)
        self.assertIn('Выбрано для анализа   14 из 36',report)
        self.assertIn('Старый отчёт',report)
        self.assertNotIn('Выполнено команд ИИ',report)

    def test_extended_plan_sees_layout_without_an_example_favouring_side(self):
        from collections import Counter
        from types import SimpleNamespace
        from unittest.mock import Mock
        from hockey_editor.football_planner import outline,select
        p,t=sample([f'Jamoa {n} ta gol urdi.' for n in range(12)])
        c=Card(0,4,'T','Label',line=0,review_id='known',
               visual=dict(design=VERSION,source='Label',layout='full',scene='fact'))
        t.cards.append(c)
        t.edit_baseline['cards']=[asdict(c)]
        for factor,layout in [(1,'editable'),(2,'full')]:
            parts=sections(p,t,0)
            opts,_=inputs(p,t,parts)
            config=dict(context=4096,tasks=40,coverage=factor,seconds=480)
            shortlist(parts,t,opts,config)
            parts[0]['picks'].add(0)
            reader=SimpleNamespace(config=config,fast=True,stats=Counter(),log=Mock(),request=Mock(return_value=[]))
            rows,_=select(reader,parts,outline(reader,parts),t,{},opts)
            self.assertEqual(rows[0]['card'],layout)
            prompt=reader.request.call_args.args[1]
            self.assertEqual('"show":"side"' in prompt,factor==1)
            self.assertIn('focus',prompt.lower())

    def test_old_suggestions_are_rechecked_against_moved_inserts_and_trimmed_words(self):
        from hockey_editor.football_advice import previous_topics
        p,t=sample(['Uyda va safarda durang qayd etildi.','Oxirgi o‘zaro o‘yinda durang qayd etildi.'])
        t.sections=[dict(block_id=p.blocks[0].uid,line_start=0,line_count=2,start=0,end=12)]
        t.edit_baseline={}
        for line in t.lines:line.direction=dict(requested='side',role='analysis',reference='')
        t.lines[1].text='Qayta'
        t.inserts=[Insert('clip.mp4',0,2,0,'game')]
        before=copy.deepcopy(t)
        advice=previous_topics(p,t)
        self.assertIn('00:02.00 – 00:05.40   Uy va safar natijalari',advice)
        self.assertNotIn('O‘zaro',advice)
        self.assertEqual(t,before)
        t.inserts[0].end=5
        self.assertFalse(previous_topics(p,t))
        t.inserts.clear()
        t.lines[0].direction['added']=True
        self.assertFalse(previous_topics(p,t))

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


class SavedTopics(unittest.TestCase):
    def test_feasible_shots_only_without_editing_the_original_timeline(self):
        from hockey_editor.football_planner import response_format
        from hockey_editor.football_schedule import shot_options
        p,t=sample(['Jamoa 9 ta gol urdi.', 'Bugun soat 12:45 da boshlanadi.',
                    'Atlas va Meridian oxirgi 4 ta uchrashuvda g‘alaba qayd etdi.',
                    'Himoyada xatolar bor.', 'Qo‘lda tahrirlangan.'])
        p.settings.insert_frequency='low'
        p.settings.zoom=True
        p.blocks[0].card_overrides['4']={}
        parts=sections(p,t,0)
        opts,_=inputs(p,t,parts)
        parts[0]['picks']=set(opts)
        opts[1]['footage']=True
        t.inserts=[Insert('game',40+5*i,43+5*i,0,'game') for i in range(10)]
        frames={i:dict(frame='medium',movement='low',left='clear') for i in opts}
        frames[3]=dict(frame='unknown',left='occupied')
        before=copy.deepcopy((t,opts))
        got=shot_options(p,t,parts,opts,frames)
        self.assertIn('side',got[0]['available'])
        self.assertIn('push',got[0]['available'])
        self.assertTrue({'side','full','cutaway'}.isdisjoint(got[1]['available']))
        self.assertIn('side',got[2]['available'])
        self.assertNotIn('full',got[2]['available'])
        self.assertEqual(got[2]['side_topic'],'So‘nggi uchrashuvlar')
        self.assertIn('none',got[2]['available'])
        self.assertNotIn('side_topic',got[3])
        self.assertTrue({'side','push'}.isdisjoint(got[3]['available']))
        self.assertTrue(got[4]['locked'])
        self.assertEqual(got[4],opts[4])
        row=dict(got[1],id=1,refs=[],speech=t.lines[1].recognized)
        schema=response_format('plan',dict(rows=[row]),contextual=True)['schema']
        fields=schema['properties']['items']['properties']['1']['properties']
        self.assertCountEqual(fields['show']['enum'],got[1]['available'])
        self.assertEqual(fields['focus']['enum'],[''])
        self.assertEqual((t,opts),before)

    def test_topic_is_offered_without_forcing_a_new_card(self):
        from hockey_editor.football_planner import compact_context
        from hockey_editor.football_schedule import shot_options
        p,t=sample(['Jamoa himoyasida xatolar bor.', 'Atlas va Meridian gol urdi.'])
        parts=sections(p,t,0)
        opts,_=inputs(p,t,parts)
        parts[0]['picks']=set(opts)
        got=shot_options(p,t,parts,opts,{})
        self.assertNotIn('full',got[0]['available'])
        self.assertIn('side',got[0]['available'])
        self.assertNotIn('push',got[0]['available'])
        self.assertTrue({'side','full'}.isdisjoint(got[1]['available']))
        data=compact_context(dict(rows=[dict(got[0],id=0,refs=[],shot='unknown')]))
        row=data['rows'][0]
        self.assertNotIn('available',row)
        self.assertEqual(row['side_topic'],'Himoyadagi xatolar')
        self.assertFalse(run(p,t,['none','none'])[0].cards)
        self.assertEqual(run(p,t,['side','none'])[0].cards[0].text,row['side_topic'])

    def test_grounded_labels_do_not_turn_shared_or_uncertain_figures_into_claims(self):
        texts=['Atlas va Meridian oxirgi 4 ta uchrashuvda g‘alaba qayd etdi.',
               'Jamoa himoyasida xatolar bor.',
               'Klub gol urdi va gol o‘tkazdi.',
               'Himoyada xatolar yo‘q.',
               'Agar himoyada xatolar bo‘lsa.',
               'Atlas va Meridian himoyasida xatolar bor.',
               'Himoyada xatolar bo‘lishi mumkin.',
               'Atlas va Meridian oxirgi o‘yinda 1:3 hisobida g‘alaba qozondi.']
        p,t=sample(texts,seconds=14)
        q,m=run(p,t,['side']*len(texts))
        self.assertEqual([c.text for c in q.cards],['So‘nggi uchrashuvlar','Himoyadagi xatolar','Urilgan va o‘tkazilgan gollar'])
        self.assertEqual(m['neutral'],3)
        for card in q.cards:
            self.assertFalse(card.visual['metrics'] or card.visual['subject'])
            self.assertEqual(card.visual['headline'],card.text)
            self.assertGreater(frame(card).height,50)

    def test_trimmed_timeline_add_selected_once_and_undo(self):
        from hockey_editor.editing import EditHistory
        from hockey_editor.football_advice import topic_candidates,with_topics
        p,t=sample(['Jamoa himoyasida xatolar bor.', 'Mehmonlar gol urdi va gol o‘tkazdi.'])
        t.sections=[dict(block_id=p.blocks[0].uid,line_start=0,line_count=2,start=0,end=12)]
        for line in t.lines:line.direction=dict(requested='side',role='analysis',reason='speech')
        self.assertEqual(topic_candidates(p,t),[])
        t.edit_baseline={}
        before=copy.deepcopy(t)
        candidates=topic_candidates(p,t)
        self.assertEqual(len(candidates),2)
        h=EditHistory(t)
        h.replace(with_topics(p,t,candidates[1:]))
        self.assertEqual(t,before)
        self.assertEqual(h.plan.lines,before.lines)
        self.assertFalse(h.plan.edit_baseline)
        from hockey_editor.football_motion import position
        for c in candidates:
            x,y=position(c)
            self.assertGreaterEqual(y,450)
            self.assertLess(y+frame(c).height,700)
        self.assertEqual([c.line for c in h.plan.cards],[1])
        self.assertTrue(h.plan.cards[0].visual['approved_topic'])
        with self.assertRaises(ValueError):with_topics(p,h.plan,candidates)
        self.assertTrue(h.undo())
        self.assertEqual(h.plan,before)
        self.assertTrue(h.redo())
        self.assertEqual(len(h.plan.cards),1)
        candidates[0].text='Untrusted'
        with self.assertRaises(ValueError):with_topics(p,t,candidates)
        t.video_cuts=[7]
        self.assertEqual([c.line for c in topic_candidates(p,t)],[0])
        t.lines[0].text='Edited'
        self.assertFalse(topic_candidates(p,t))
