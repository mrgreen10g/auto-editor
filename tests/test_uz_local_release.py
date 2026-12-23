import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch,Mock
from dataclasses import asdict

from hockey_editor import notifications,run_stats,local_ai
from hockey_editor.engine import Engine
from hockey_editor.football_angles import duel,scenario,scoring
from hockey_editor.football_budget import BudgetSession,GIB,shortlist
from hockey_editor.football_edit import enhance,impact
from hockey_editor.football_editorial import decorate
from hockey_editor.football_motion import camera,frame,fullscreen,VERSION
from hockey_editor.football_planner import sections
from hockey_editor.football_schedule import inputs,schedule,commit
from hockey_editor.model import Project,Block
from hockey_editor.timeline import Line,Plan,Card,Insert
from hockey_editor.uz_language import search_text,weight
from scripts.train_uz_language import train


def setup(texts):
    block=Block('Nasaf — Buxoro',script='\n'.join(texts),sport='football',language='uz')
    project=Project(profile='uz_football',blocks=[block])
    lines=[Line(s,i*6,i*6+5,recognized=s,review_id=f'line-{i}') for i,s in enumerate(texts)]
    plan=Plan(0,len(lines)*6,[[0,len(lines)*6]],lines,[],[],[],len(lines)*6,
              edit_baseline={'cards':[],'inserts':[]})
    return project,plan


class Timing(unittest.TestCase):
    def test_separate_jobs_nested_times_ram_and_telegram(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(run_stats,'system_load',return_value=76):
            p,q=setup(['Time test'])
            app=SimpleNamespace(cache_path=lambda:Path(tmp),index=0,project=p,notifier=Mock())
            notifications.begin(app,'goals')
            app.run_stats.started-=72
            run_stats.finish_goals(app)
            notifications.begin(app,'analyze')
            r=app.run_stats
            r.fields.update(speech=41,ai=29,ai_status='Готово',added=3)
            r.save('cards',106)
            r.save('preview',4)
            r.close()
            notifications.begin(app,'render')
            r=app.run_stats
            with r.phase('cards',SimpleNamespace(restored=True)):
                pass
            r.save('preview',2)
            r.save('render',123)
            r.close()
            notifications.emit(app,'render','Готово')
            content=app.notifier.emit.call_args.args[2]
            for clue in ['Подбор кадров   1 мин 12 с','плашек   1 мин 46 с','Рендер   2 мин 3 с',
                         'ИИ   29 с','распознавание   41 с','76%','5 мин 7 с','сохранённая']:
                self.assertIn(clue,content)
            self.assertNotIn('Time test',content)
            app.run_stats=None
            self.assertIn('render',run_stats.current(app))
            p.presenter='said'
            self.assertEqual(run_stats.current(app),{})
            self.assertNotIn('0 мин',run_stats.report({}))

    def test_partial_run_does_not_replace_successful_time(self):
        run=run_stats.Run(None)
        run.save('render',13)
        with self.assertRaises(RuntimeError),run.phase('render'):
            raise RuntimeError()
        self.assertEqual(run.stages['render']['seconds'],13)
        with run.phase('cards'):
            run_stats.timed('speech')(lambda:None)()
            run_stats.timed('ai')(lambda:run_stats.note(added=7))()
        self.assertNotIn('render',run.stages)
        self.assertEqual(run.stages['cards']['added'],7)
        self.assertIn('speech',run.stages['cards'])

    def test_whisper_is_unloaded_even_after_failure(self):
        from hockey_editor.speech_cache import with_model
        model=Mock()
        package=SimpleNamespace(WhisperModel=lambda *a,**kw:model)
        with patch.dict('sys.modules',{'faster_whisper':package}),patch('hockey_editor.speech_cache.preferred_device',return_value=('cpu','int8')):
            with self.assertRaises(ValueError):
                with_model('x',lambda m:(_ for _ in ()).throw(ValueError()),lambda m:None)
        model.model.unload_model.assert_called_once_with()


class Production(unittest.TestCase):
    def test_idle_project_and_pressure_no_server(self):
        config=dict(model='balanced',seconds=1800,threads=8,context=8192,tasks=40)
        with patch.object(local_ai,'configuration',return_value=config),patch.object(local_ai,'free_memory',return_value=5*GIB),patch.object(local_ai,'Session') as start:
            with BudgetSession(threading.Event(),lambda _:None) as s:
                self.assertEqual(s.config['context'],2048)
                self.assertLessEqual(s.config['seconds'],150)
                self.assertFalse(s.prepare())
            self.assertEqual(config['context'],8192)
            start.assert_not_called()

    def test_memory_drop_stops_further_generation(self):
        config=dict(model='balanced',seconds=3600,threads=8,context=4096,tasks=40)
        with patch.object(local_ai,'configuration',return_value=config),patch.object(local_ai,'free_memory',return_value=11*GIB) as ram,patch.object(local_ai,'Session'):
            with BudgetSession(threading.Event(),lambda _:None) as s:
                self.assertEqual(s.config['seconds'],240)
                self.assertTrue(s.prepare())
                ram.return_value=.5*GIB
                self.assertFalse(s.prepare())
                self.assertIn('ОЗУ',s.reason)

    def test_long_episode_nominations_cache_and_manual_protection(self):
        texts=[f'Jamoa {i+1} ta gol urdi.' for i in range(25)]
        p,q=setup(texts+[texts[0]])
        p.blocks[0].card_overrides['1']={}
        parts=sections(p,q,0)
        options,_=inputs(p,q,parts)
        picks=shortlist(parts,q,options,dict(tasks=40,context=4096))
        self.assertNotIn(1,picks)
        self.assertNotIn(25,parts[0]['eligible'])
        self.assertLess(len(picks),10)
        nominee=next(i for i in parts[0]['eligible'] if i not in picks)
        requests=[]
        def answer(path,payload,timeout):
            data=json.loads(payload['messages'][1]['content'])
            requests.append(data)
            if 'paragraphs' in data:
                self.assertNotIn(1,[n for n,s in data['paragraphs']])
                res={'key':[nominee,1]}
            elif 'prior' in data:
                res={'changes':[]}
            else:
                res={'items':{str(x['id']):dict(role='analysis',ref=-1,show='side' if x['id']==nominee else 'none',focus='') for x in data['rows']}}
            return {'choices':[{'message':{'content':json.dumps(res)}}]}
        config=dict(model='balanced',threads=4,seconds=600,context=4096,tasks=40)
        with tempfile.TemporaryDirectory() as tmp,patch.object(local_ai,'configuration',return_value=config),patch.object(local_ai,'enabled',return_value=True),patch.object(local_ai,'free_memory',return_value=None),patch.object(local_ai,'Session') as start,patch('hockey_editor.football_edit.observe',return_value={}):
            start.return_value.__enter__.return_value.request.side_effect=answer
            logs=[]
            e=Engine(p,0,Path(tmp),threading.Event(),logs.append)
            run=run_stats.Run(None)
            with run.phase('cards'):
                result=enhance(e,q)
            self.assertIn(nominee,[c.line for c in result.cards],logs)
            self.assertEqual(run.stages['cards']['added'],1)
            self.assertLessEqual(len(requests),3)
            self.assertFalse(result.lines[1].direction)
            self.assertEqual(start.call_count,1)
            with run.phase('cards'):
                again=enhance(e,q)
            self.assertEqual(result,again)
            self.assertEqual(start.call_count,1)
            self.assertEqual(run.stages['cards']['calls'],0)
            self.assertGreater(run.stages['cards']['cached'],0)

    def test_failed_restart_keeps_session_available_for_cache(self):
        config=dict(model='balanced',threads=4,seconds=600,context=4096,tasks=40,football_mode='extended')
        with patch.object(local_ai,'configuration',return_value=config),patch.object(local_ai,'free_memory',return_value=None), \
                patch.object(local_ai,'Session') as start, BudgetSession(threading.Event(),lambda _:None) as session:
            self.assertTrue(session.prepare())
            session.request('/test',{},1)
            session.stop_generation()
            start.side_effect=OSError()
            self.assertFalse(session.prepare())
            self.assertFalse(session.prepare())
            self.assertIn('перезапустить',session.reason)
            self.assertEqual(start.call_count,2)

    def test_timeout_releases_server_and_reports_recovery(self):
        p,q=setup([f'Jamoa {i+1} ta gol urdi.' for i in range(12)])
        config=dict(model='balanced',threads=4,seconds=600,context=4096,tasks=40,football_mode='extended')
        events=[]
        class Server:
            def __init__(self,cancel):pass
            def __enter__(self):
                events.append(('start',self.deadline))
                return self
            def __exit__(self,*args):
                events.append(('stop',self.deadline))
            def request(self,path,payload,timeout):
                if len(events)==1:raise TimeoutError('private diagnostics')
                data=json.loads(payload['messages'][1]['content'])
                reply={'changes':[]} if 'prior' in data else {
                    'items':{str(x['id']):dict(role='analysis',ref=-1,show='none',focus='') for x in data['rows']}}
                return dict(choices=[dict(message=dict(content=json.dumps(reply)))])
        with tempfile.TemporaryDirectory() as tmp,patch.object(local_ai,'configuration',return_value=config), \
                patch.object(local_ai,'enabled',return_value=True),patch.object(local_ai,'free_memory',return_value=None), \
                patch.object(local_ai,'Session',Server),patch('hockey_editor.football_edit.observe',return_value={}):
            logs=[]
            e=Engine(p,0,Path(tmp),threading.Event(),logs.append)
            run=run_stats.Run(None)
            with run.phase('cards'):
                enhance(e,q)
            self.assertEqual([x[0] for x in events],['start','stop','start','stop'])
            self.assertEqual(len(set(x[1] for x in events)),1)
            row=run.stages['cards']
            self.assertEqual((row['decided'],row['missed'],row['failed'],row['timeouts']),(12,0,1,1))
            self.assertEqual(row['ai_status'],'анализ завершён после повтора')
            report=run_stats.report(run.stages)
            self.assertIn('Реплик восстановлено повтором   5',report)
            self.assertIn('Последний лимит ответа, с   120',report)
            self.assertNotIn('private diagnostics',report+' '.join(logs))

    def test_short_pulse_stays_gentle_and_keeps_studio_headroom(self):
        from hockey_editor.live_player import zoom_at
        from hockey_editor.football_motion import FOCUS_Y
        from hockey_editor.zoom_expression import expression
        project,plan=setup(['Studio take'])
        spans=camera(plan,project.profile)
        self.assertEqual(len(spans),1)
        scene=dict(zoom=spans,football_camera=True,settings=dict(zoom_max=1.2))
        z=zoom_at(scene,spans[0][1])
        self.assertAlmostEqual(z,1.084)
        self.assertIn('0.42*',expression(spans,.2,True))
        self.assertLess(FOCUS_Y*(1-1/1.2),.01)

    def test_repeated_motion_respects_graphics_cuts_and_hold(self):
        p,q=setup(['A long take']*30)
        q.lines[4].direction={'camera':'hold'}
        q.video_cuts=[49.,120.]
        q.inserts=[Insert('game',36,44,0,'clip')]
        q.cards=[Card(88,94,'match','x',visual=dict(design=VERSION,layout='full',source='x'))]
        spans=camera(q,p.profile)
        self.assertGreater(len(spans),10)
        self.assertTrue(any(a>150 for a,*_ in spans))
        for a,b,c,z in spans:
            self.assertTrue(a<b<=c<z<=q.duration)
            for x,y in [(24,29),(36,44),(49,49),(88,94),(120,120)]:
                self.assertFalse(a<y and x<z)


class LanguageAndArt(unittest.TestCase):
    def test_privacy_and_tokens(self):
        data=[dict(script='XususiyKlub qarshi hujum 17 gol',recognized='qarshi hujum 19 go‘l')]*3
        model=train(data)
        self.assertNotIn('xususiy',repr(model))
        self.assertNotIn('17',repr(model))
        self.assertIn(('qarshi','hujum'),model[1])
        self.assertEqual(search_text('17 go‘l emas'),'17 gol emas')
        self.assertGreater(weight('qarshi hujum'),weight('xususiy 17'))

    def test_domain_retrieval_keeps_the_original_audio_text(self):
        from hockey_editor.football_evidence import closest,script_rows
        heard='12 achqa va 17 go‘l'
        ref='12 ochko va 17 gol.'
        p,q=setup([heard])
        self.assertEqual(closest(q.lines[0].recognized,script_rows(ref)),ref)
        self.assertEqual(q.lines[0].recognized,heard)
        self.assertEqual(search_text(heard),'12 ochko va 17 gol')

    def test_two_owners_and_conflict(self):
        text='Nasaf 21 ochko, Buxoro esa 18 ochko.'
        p,q=setup([text])
        self.assertEqual(duel(p.blocks[0],text)['values'],[21,18])
        for bad in ['Nasaf 18 ochko, Buxoro 21 ochko.', 'Nasaf 21 ochko, Buxoro 5 gol.',
                    'Nasaf 21 ochko, Buxoro ham olishi mumkin.','Nasaf 21 ochko, Nasaf 18 ochko.']:
            self.assertFalse(duel(p.blocks[0],bad))
        parts=sections(p,q,0)
        options,clips=inputs(p,q,parts)
        act={0:dict(role='analysis',show='compare',focus='',ref=0)}
        result,touched=schedule(p,q,parts,options,clips,act,{},{})
        commit(result,touched)
        self.assertTrue(fullscreen(result.cards[0]))
        self.assertIn(asdict(result.cards[0]),result.edit_baseline['cards'])
        stats=impact(q,result,act,{},True)
        for key in ('proposed','added','comparisons','full'):self.assertEqual(stats[key],1)
        self.assertEqual(stats['rejected'],0)
        self.assertEqual(frame(result.cards[0],1).size,(1280,720))
        q.inserts=[Insert('game',1,5,0,'clip')]
        opts,clips=inputs(p,q,parts)
        self.assertEqual(schedule(p,q,parts,opts,clips,act,{},{})[0].cards,[])

    def test_single_damaged_tens_word_requires_review_and_one_exact_anchor(self):
        clear="Nasaf 40 ochko, Buxoro 28 ochko."
        p,q=setup([clear])
        heard="Nasafda qerq achiko, Buxoroda esa yigirma sakkiz achiko."
        q.lines[0].recognized=heard
        c=decorate([],p.blocks[0],q.lines)[0]
        self.assertTrue(c.review_reason)
        self.assertEqual(c.visual['details']['values'],[40,28])
        self.assertFalse(duel(p.blocks[0],heard.replace('sakkiz','yetti')))
        self.assertFalse(duel(p.blocks[0],heard.replace('qerq','ellik')))
        self.assertFalse(duel(p.blocks[0],heard.replace('sakkiz','besh')))
        self.assertFalse(duel(p.blocks[0],heard.replace('qerq','noma’lum')))

    def test_scenarios_require_both_spoken_halves(self):
        self.assertFalse(scenario('Erta gol.'))
        self.assertFalse(scenario('Erta gol chiqsa ham ochilmaydi.'))
        self.assertFalse(scoring('Jamoa 9 ta o‘yinda 16 ta gol urishi mumkin.',[]))
        for text,kind in [('Erta gol bo‘lsa, o‘yin ochiladi.','scenario'),
                          ('Nasaf 11 ta uchrashuvda 17 ta gol urdi.','scoring')]:
            p,q=setup([text])
            c=decorate([],p.blocks[0],q.lines)[0]
            self.assertTrue(fullscreen(c))
            self.assertEqual(c.visual['feature'],kind)
            self.assertNotEqual(frame(c,.25).tobytes(),frame(c,1).tobytes())
        self.assertFalse(c.visual['details']['rounds'])
        self.assertTrue(scoring('Jamoa 17 turdan keyin 21 ta gol urgan.',[])['rounds'])
        self.assertFalse(scoring('Jamoa 17 turdan keyin 21 ta gol urmagan.',[]))
