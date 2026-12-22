import json
import tempfile
import threading
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from hockey_editor import football_edit as editor
from hockey_editor.engine import Engine
from hockey_editor.episode import trim_overlap
from hockey_editor.football_evidence import MISMATCH
from hockey_editor.football_motion import VERSION,camera,fullscreen,frame as art
from hockey_editor.football_planner import safe_focus
from hockey_editor.goals import source_signature
from hockey_editor.media import Cancelled
from hockey_editor.model import Project,Block,EventRequest,MatchSource,EventSelection
from hockey_editor.timeline import Line,Plan,Card,frame


class Scripted:
    spec={'sha':'test'}
    config=dict(context=4096,seconds=300,tasks=4)

    def __init__(self):
        self.calls=[]
        self.choices={}
        self.changes={}
        self.bad=False

    def request(self,path,payload,timeout):
        data=json.loads(payload['messages'][1]['content'])
        self.calls.append(data)
        if 'paragraphs' in data:
            value=dict(key=[data['paragraphs'][0][0],-123])
        elif 'prior' in data:
            value=dict(changes=[dict(id=r['id'],**self.changes[r['id']]) for r in data['rows'] if r['id'] in self.changes])
        else:
            items=[]
            for row in data['rows']:
                i=row['id']
                item=dict(id=i,show='none',role='analysis',ref=-1,focus='')
                item.update(self.choices.get(i,{}))
                items.append(item)
            spec=payload['response_format']['schema']['properties']['items']
            assert spec['required']==[str(row['id']) for row in data['rows']]
            value=dict(items={str(item['id']):item for item in items})
            value['items']['1000']=dict(role='analysis',show='full')
        if self.bad:value={'items':[{'role':[],'id':0}]}
        return dict(choices=[dict(message=dict(content=json.dumps(value)))])

    def judge(self,task):return dict(verdict='equivalent',reason='ok')


class PlannerTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.lines=[
            'Paxtakor yuqori pressing bilan raqibga bosim qiladi.',
            'Jamoa 12 ta gol urdi.',
            'O‘ng qanotdagi bo‘sh joy hal qiluvchi bo‘ldi.',
            'Mezbonlar tezkor hujumni boshlaydi.',
            'Mehmonlar markazda to‘pni saqlaydi.']
        self.block=Block('Paxtakor — Nasaf',script='\n'.join(self.lines),sport='football',language='uz')
        self.p=Project(profile='uz_football',blocks=[self.block])
        self.logs=[]
        self.engine=Engine(self.p,0,self.root,threading.Event(),self.logs.append)
        lines=[Line(s,i*6,i*6+5,recognized=s,review_id='line'+str(i)) for i,s in enumerate(self.lines)]
        self.plan=Plan(0,30,[[0,30]],lines,[],[],[],30,edit_baseline={'cards':[],'inserts':[]})
        self.ai=Scripted()
        self.ai.choices={0:dict(show='full',focus='yuqori pressing',ref=0),
                         1:dict(show='side',ref=1),3:dict(show='push',focus='tezkor hujumni')}
        self.ai.changes={2:dict(show='side',focus='O‘ng qanotdagi bo‘sh joy')}
        self.vision={i:dict(frame='medium',movement='low',left='clear',light='bright') for i in range(5)}

    def enhance(self):
        with patch.object(editor.local_ai,'enabled',return_value=True), \
             patch.object(editor.local_ai,'Session') as session, \
             patch.object(editor.local_ai,'annotate'),patch.object(editor,'observe',return_value=self.vision):
            session.return_value.__enter__.return_value=self.ai
            return editor.enhance(self.engine,self.plan)

    def fact(self,i):
        c=Card(i*6,i*6+4,'Taktika','Yuqori pressing',i,review_id='c'+str(i),
               visual=dict(design=VERSION,layout='side',side='left',source='Yuqori pressing',
                           scene='fact',headline='Yuqori pressing',metrics=[]))
        self.plan.cards.append(c)
        self.plan.edit_baseline['cards'].append(asdict(c))
        return c

    def test_all_stages_cache_review_repair_and_media_clock(self):
        self.plan.lines[3].words=[dict(word='tezkor',start=1,end=1.3),dict(word='hujumni',start=1.3,end=1.5)]
        q=self.enhance()
        self.assertEqual(len(q.cards),3,self.logs)
        self.assertEqual(q.lines[0].direction['reference'],self.lines[0])
        self.assertEqual(q.cards[0].visual['scene'],'pitch')
        self.assertTrue(fullscreen(q.cards[0]))
        self.assertEqual(q.cards[1].visual['metrics'][0]['value'],'12')
        self.assertEqual(q.cards[2].visual['headline'],'O‘ng qanotdagi bo‘sh joy')
        self.assertIn('Перепроверка',editor.timeline_text(q,True))
        self.assertTrue(any(abs(a-18.75)<.01 for a,*_ in camera(q,self.p.profile)))
        self.assertEqual(Plan.from_dict(q.to_dict()).lines,q.lines)
        self.assertEqual(self.plan.cards,[])
        for c in q.cards:
            self.assertIn(asdict(c),q.edit_baseline['cards'])
            self.assertGreater(art(c,.6).width,0)
        calls=len(self.ai.calls)
        self.assertTrue(any('prior' in data and 'on_screen' in data['rows'][0] for data in self.ai.calls))
        self.assertEqual(q,self.enhance())
        self.assertEqual(calls,len(self.ai.calls))
        self.block.script+='\nBu juda muhim.'
        self.enhance()
        self.assertGreater(len(self.ai.calls),calls)

    def test_persisted_action_counts_match_decisions_and_survive_cache(self):
        from hockey_editor.run_stats import Run,read,report
        stats=Run(self.root/'measure.json')
        for warm in (False,True):
            with stats.phase('cards'):
                q=self.enhance()
            row=read(stats.path)['cards']
            saved=json.loads((self.root/'ai-editor'/'director.json').read_text(encoding='utf-8'))
            self.assertEqual(row['actions'],saved['impact']['actions'])
            self.assertEqual(row['calls']==0,warm)
            self.assertEqual(row['zooms'],1)
            self.assertEqual(saved['outcomes']['3']['outcome'],'applied')
            self.assertEqual(saved['outcomes']['2']['action'],'side')
            self.assertEqual(row['added'],len(q.cards))
            self.assertIn('Решения ИИ по типам',report(read(stats.path)))

    def test_advice_on_trimmed_plan_is_separate_and_read_only(self):
        from hockey_editor.football_advice import analyze_snapshot,read_advice,report_path
        from hockey_editor.timeline import Insert
        self.plan.edit_baseline={}
        self.plan.cards.append(Card(1,2,'T','Manual',line=-1))
        self.plan.inserts=[Insert('clip.mp4',18,22,1,'Manual')]
        self.plan.lines[4].text='Trimmed'
        self.plan.video_cuts=[13]
        before=self.plan.to_dict()
        (self.root/'ai-editor').mkdir()
        old=self.root/'ai-editor'/'director.json'
        old.write_bytes(b'original')
        with patch.object(editor.local_ai,'enabled',return_value=True), patch.object(editor.local_ai,'Session') as session, \
                patch.object(editor,'observe',return_value=self.vision),patch.object(editor,'validate_plan') as check:
            session.return_value.__enter__.return_value=self.ai
            for _ in range(2):
                analyze_snapshot(self.p,0,self.root,self.plan,threading.Event(),self.logs.append)
                self.assertEqual(self.plan.to_dict(),before)
                self.assertEqual(old.read_bytes(),b'original')
                self.assertIn('Рекомендации после ручной обрезки',read_advice(self.root,self.p,self.plan),self.logs)
                self.assertEqual([i['id'] for call in self.ai.calls if 'rows' in call and 'prior' not in call
                                  for i in call['rows']],[1])
        row=json.loads(report_path(self.root,self.p,self.plan).read_text(encoding='utf-8'))['stats']
        self.assertEqual((row['calls'],row['recommendations']),(0,1))
        self.assertNotIn('added',row)
        self.plan.cards[0].start+=.25
        self.assertFalse(read_advice(self.root,self.p,self.plan))

    def test_cut_has_no_free_rows_and_never_opens_model(self):
        from hockey_editor.football_advice import analyze_snapshot,read_advice
        self.plan.edit_baseline={}
        self.plan.cards.append(Card(0,30,'T','Manual',line=-1))
        with patch.object(editor.local_ai,'enabled',return_value=True),patch.object(editor.local_ai,'Session') as session:
            analyze_snapshot(self.p,0,self.root,self.plan,threading.Event(),self.logs.append)
            session.assert_not_called()
        self.assertFalse(read_advice(self.root,self.p,self.plan))

    def test_entire_script_in_parts_and_no_cross_section_reference(self):
        self.block.script='\n'.join(f'{i} '+('uzun ' * 128) for i in range(45))
        other=Block('Other',script='Boshqa jamoa hujum qiladi.',language='uz',sport='football')
        self.p.blocks.append(other)
        self.plan.sections=[dict(block_id=b.uid,start=a*6,end=z*6,line_start=a,line_count=z-a,
                                 title=b.title,kind=b.kind) for b,a,z in [(self.block,0,3),(other,3,5)]]
        self.ai.choices[3]=dict(ref=0,show='none')
        q=self.enhance()
        paras=[p for call in self.ai.calls for j,p in call.get('paragraphs',[])]
        self.assertEqual(' '.join(paras).split(),(self.block.script+' '+other.script).split())
        self.assertEqual(q.lines[3].direction['reference'],other.script)
        self.assertTrue(any(other.title in c.get('episode','') for c in self.ai.calls))

    def test_unknown_and_tight_shots_block_camera_even_in_fallback(self):
        self.vision[3]['frame']='tight'
        self.vision.pop(4)
        q=self.enhance()
        self.assertEqual(q.lines[3].direction['camera'],'hold')
        self.assertEqual(q.lines[4].direction['camera'],'hold')
        self.assertFalse(any(z>18 for *_,z in camera(q,self.p.profile)))

    def test_manual_card_deletion_confirmation_and_review_protected(self):
        manual=self.fact(0);manual.offset_y=45
        self.plan.cards.remove(self.fact(1))
        confirmed=self.fact(2)
        self.plan.review_items.append(dict(id=confirmed.review_id,status='confirmed',start=12,end=16))
        self.block.card_overrides['3']='Custom'
        self.ai.changes={0:dict(show='check'),1:dict(show='full'),2:dict(show='full'),
                         3:dict(show='side',focus='tezkor hujumni')}
        q=self.enhance()
        self.assertEqual(q.cards,[manual,confirmed])
        self.assertEqual(q.review_items,self.plan.review_items)
        self.assertEqual(q.edit_baseline,self.plan.edit_baseline)

    def test_second_pass_removes_only_real_duplicate_and_flags_conflict(self):
        self.fact(0);self.fact(1);c=self.fact(2);self.fact(3)
        c.visual['subject']='Other'
        self.plan.edit_baseline['cards'][2]=asdict(c)
        self.ai.choices={}
        self.ai.changes={1:dict(show='duplicate',earlier=0),2:dict(show='duplicate',earlier=0),3:dict(show='check')}
        q=self.enhance()
        self.assertEqual([x.line for x in q.cards],[0,2,3])
        self.assertEqual(len(q.review_items),1)
        self.assertEqual(q.review_items[0]['status'],'pending')
        self.assertEqual(len(q.edit_baseline['cards']),3)

    def test_verified_footage_only_within_the_source_range(self):
        path=self.root/'verified.mp4';path.touch()
        m=MatchSource(str(path),'Paxtakor','Nasaf',sport='football')
        s=EventSelection('clip',123.5,126.5,125,source_signature(m),True)
        self.p.matches=[m]
        self.block.match_ids=[m.id]
        self.block.events=[EventRequest(m.id,self.lines[3],kind='play',selection=s)]
        self.ai.choices={3:dict(show='cutaway',path='wrong',start=1000)}
        self.ai.changes={}
        q=self.enhance()
        self.assertEqual(len(q.inserts),1,self.logs)
        clip=q.inserts[0]
        self.assertEqual(clip.path,m.path)
        self.assertEqual((clip.start,clip.end,clip.source_in,clip.source_max),(18,21,123.5,126.5))
        s.accepted=False
        self.assertFalse(self.enhance().inserts)
        s.accepted=True
        path.write_bytes(b'changed')
        self.assertFalse(self.enhance().inserts)

    def test_lost_script_and_unsafe_focus_not_used(self):
        self.plan.lines[0].review_reason=MISMATCH
        self.ai.choices={0:dict(show='full',ref=0,focus='invented words'),
                         2:dict(show='side',focus='999 ta gol')}
        self.ai.changes={}
        q=self.enhance()
        self.assertEqual(q.lines[0].direction['reference'],'')
        self.assertFalse(any('paragraphs' in c for c in self.ai.calls))
        self.assertFalse(any(c.line==2 for c in q.cards))
        self.assertEqual(safe_focus('Ular g‘alaba qozona olmagan','g‘alaba qozona'),'')
        self.assertEqual(safe_focus('U sakkizta gol urdi','sakkizta gol'),'')
        self.assertEqual(safe_focus('Bu tezkor pas emas','tezkor pas'),'')

    def test_no_model_or_corrupt_reply_or_cut_returns_unchanged(self):
        with patch.object(editor.local_ai,'enabled',return_value=False):
            self.assertIs(editor.enhance(self.engine,self.plan),self.plan)
        self.ai.bad=True
        self.assertIs(self.enhance(),self.plan)
        self.ai.bad=False
        with patch.object(editor.local_ai,'enabled',return_value=True),patch.object(editor.local_ai,'Session',side_effect=MemoryError()):
            self.assertIs(editor.enhance(self.engine,self.plan),self.plan)
        self.engine.cancel.set()
        with self.assertRaises(Cancelled):self.enhance()
        self.engine.cancel.clear()
        self.plan.edit_baseline={}
        self.assertIs(self.enhance(),self.plan)

    def test_hallucinated_match_cannot_turn_nine_into_twelve(self):
        self.block.script=self.block.script.replace('12 ta gol','9 ta gol')
        q=self.enhance()
        self.assertEqual(q.lines[1].direction['review'],'check')
        self.assertFalse(any(c.line==1 for c in q.cards))
        self.assertTrue(any('Сверьте речь' in w for w in q.warnings))

    def test_review_cannot_suppress_a_different_statistic(self):
        self.ai.changes={1:dict(show='duplicate',earlier=0)}
        self.ai.choices[1]['ref']=-1
        q=self.enhance()
        self.assertIn(1,[c.line for c in q.cards])
        self.assertEqual(q.lines[1].direction['reference'],self.lines[1])
        self.assertFalse(q.lines[1].direction['review'])

    def test_overlap_baseline_stays_in_output_time(self):
        self.fact(1)
        self.plan.review_items=[dict(id='c1',start=6,end=10,status='pending')]
        clean=trim_overlap(self.plan,2/30)
        self.assertEqual(clean.edit_baseline['cards'][0],asdict(clean.cards[0]))
        self.assertEqual(clean.review_items[0]['start'],frame(6-2/30))
        self.plan.cards[0].start+=1
        edited=trim_overlap(self.plan,2/30)
        self.assertNotEqual(edited.edit_baseline['cards'][0],asdict(edited.cards[0]))
