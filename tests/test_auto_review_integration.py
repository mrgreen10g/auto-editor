"""Automatic reviews must run on the production path, including saved decisions."""
import copy
import json
from dataclasses import asdict
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock,patch

from hockey_editor import local_ai,run_stats
from hockey_editor.editing import saved_plan, store_plan
from hockey_editor.engine import Engine
from hockey_editor.football_edit import enhance
from hockey_editor.football_editorial import REVISION
from hockey_editor.football_motion import VERSION
from hockey_editor.football_planner import Reader
from hockey_editor.football_review import resolve_known,verify
from hockey_editor.football_schedule import commit,flag
from hockey_editor.model import Block, Project
from hockey_editor.review import attach, pending, require_approval, resolve
from hockey_editor.timeline import Card, Line, Plan


PICK='Atlas g‘alaba qozonadi.'
PAIR='Atlas — Meridian'
INFO='СТАТИСТИКА'


def example(*rows):
    """Match the attachment order and baseline used by Engine._analyze."""
    block=Block(PAIR,language='uz',sport='football',script='\n'.join(text for _,text,_ in rows))
    project=Project(profile='uz_football',blocks=[block])
    lines=[];cards=[]
    for i,(title,text,heard) in enumerate(rows):
        start=i*7
        lines.append(Line(text,start,start+4,recognized=heard))
        visual={}
        if title==INFO:
            visual=dict(design=VERSION,source=text,scene='fact',layout='side',side='left',headline=text,metrics=[])
        cards.append(Card(start,start+4,title,text,i,review_reason='Проверить',visual=visual))
    end=7*len(rows)
    plan=Plan(0,end,[[0,end]],lines,[],cards,[],end,football_cards_revision=REVISION)
    return project,attach(plan,block,project)


def fixture_and_pick(text=PICK):
    return example(('РАЗБОР МАТЧА',PAIR,'Atlas va Meridian.'),('ПРОГНОЗ',text,text))


class AutomaticReviewTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def engine(self,p):
        return Engine(p,0,self.root,threading.Event())

    def reader(self,session=None):
        config=dict(context=4096,tasks=40,seconds=480,coverage=2)
        return Reader(session,self.root,config,threading.Event(),lambda _:None)

    def roundtrip(self,p,plan):
        store_plan(p,0,plan)
        filename=self.root/'review.hockeyproj'
        p.save(filename)
        loaded=Project.load(filename)
        restored=saved_plan(loaded,0)
        self.assertIsNotNone(restored)
        return restored

    def test_existing_pick_and_match_intro_no_external_model_needed(self):
        p,plan=fixture_and_pick()
        self.assertEqual(len(pending(plan)),2)
        with patch.object(local_ai,'enabled',return_value=False),patch.object(local_ai,'Session') as start:
            result=enhance(self.engine(p),plan)
            start.assert_not_called()
        self.assertFalse(pending(result))
        self.assertEqual([(c.text,c.line) for c in result.cards],[(PAIR,0),(PICK,1)])
        require_approval(p,result,0)
        self.assertFalse(pending(self.roundtrip(p,result)))

    def test_unresolved_bet_placeholder_still_blocks_export(self):
        p,plan=fixture_and_pick(PAIR+' — уточните прогноз')
        with patch.object(local_ai,'enabled',return_value=False):
            result=enhance(self.engine(p),plan)
        self.assertEqual([x['id'] for x in pending(result)],[result.cards[1].review_id])
        with self.assertRaises(ValueError):require_approval(p,result,0)

    def test_legacy_or_trimmed_and_other_profiles_are_not_rewritten(self):
        for profile in ('uz_football','ru_football','uz_hockey','uz_combat','uz_football_shorts'):
            with self.subTest(profile=profile):
                p,plan=fixture_and_pick()
                if profile=='uz_football':plan.edit_baseline={}
                p.profile=profile
                old=copy.deepcopy(plan)
                with patch.object(local_ai,'enabled',return_value=False):
                    self.assertEqual(enhance(self.engine(p),plan),old)

    def test_missing_evidence_and_unavailable_model_never_authorize_deletion(self):
        p,q=example((INFO,'Atlas hujumni boshladi.',''),
                    (INFO,'Meridian himoyani kuchaytirdi.','Meridian himoyani kuchaytirdi.'),
                    ('ПРОГНОЗ',PICK,PICK))
        resolve_known(p,q)
        reader=self.reader()
        reader.fast=True
        seen=[]
        def unavailable(stage,instruction,data,*args,**kwargs):
            seen.extend(r['id'] for r in data['rows'])
            return []
        reader.request=unavailable
        expected={c.review_id for c in q.cards[:2]}
        verify(reader,p,q,{})
        self.assertEqual(seen,[1])
        self.assertEqual({x['id'] for x in pending(q)},expected)
        self.assertEqual(len(q.cards),3)

    def test_production_path_verifies_pending_cards_even_without_free_slots(self):
        self.check_pipeline(free_slot=False)

    def test_production_path_verifies_pending_cards_after_planning(self):
        self.check_pipeline(free_slot=True)

    def check_pipeline(self,free_slot):
        heard='Atlas himoyani kuchaytirdi.'
        disputed='Meridian safarda g‘alaba qozondi.'
        unclear='Atlas hujumda faol o‘ynadi.'
        p,q=example(('РАЗБОР МАТЧА',PAIR,PAIR),(INFO,heard,heard),
                    (INFO,disputed,'Meridian uyda g‘alaba qozondi.'),
                    (INFO,unclear,'Atlas hujumga o‘tdi.'),('ПРОГНОЗ',PICK,PICK))
        if free_slot:
            q.lines.append(Line(heard,32,34,recognized=heard))
        ids=[c.review_id for c in q.cards]
        stats=run_stats.Run(self.root/'timings.json')
        batches=[]
        def reply(path,payload,timeout):
            data=json.loads(payload['messages'][1]['content'])
            if 'paragraphs' in data:
                value=dict(key=[])
            elif 'prior' in data:
                value=dict(changes=[])
            elif 'rows' in data and 'refs' in data['rows'][0]:
                value=dict(items={str(r['id']):dict(role='analysis',ref=-1,show='none',focus='')
                                  for r in data['rows']})
            else:
                batches.append(data['rows'])
                value=dict(items={'3':'uncertain','2':'mismatch','1':'match'})
            return dict(choices=[dict(message=dict(content=json.dumps(value)))])
        config=dict(model='balanced',threads=4,seconds=480,context=4096,tasks=40,football_mode='extended')
        with patch.object(local_ai,'enabled',return_value=True),patch.object(local_ai,'configuration',return_value=config), \
                patch.object(local_ai,'free_memory',return_value=None), \
                patch('hockey_editor.football_edit.observe',return_value={}),patch.object(local_ai,'Session') as start:
            session=start.return_value.__enter__.return_value
            session.request.side_effect=reply
            with stats.phase('cards'):
                result=enhance(self.engine(p),copy.deepcopy(q))
            session.judge.assert_not_called()
            start.assert_called_once()
            cold=run_stats.read(stats.path)['cards']
            self.assertEqual(cold['calls'],session.request.call_count)
            self.assertEqual(bool(cold.get('decided')),free_slot)
            start.reset_mock()
            with stats.phase('cards'):
                warm=enhance(self.engine(p),copy.deepcopy(q))
            start.assert_not_called()
            self.assertEqual(result,warm)
            cached=run_stats.read(stats.path)['cards']
            self.assertEqual(cached['calls'],0)
            self.assertEqual(cached['cached'],cold['calls'])
            for stage in (cold,cached):
                for key in ('picks_accepted','fixtures_accepted','review_kept','review_removed','review_pending'):
                    self.assertEqual(stage[key],1,key)
        self.assertEqual(len(batches),1)
        self.assertCountEqual([row['id'] for row in batches[0]],[1,2,3])
        self.assertIn('uyda',str(batches[0]))
        self.assertIn('safarda',str(batches[0]))
        for output in (result,self.roundtrip(p,result)):
            self.assertEqual([c.review_id for c in output.cards],[ids[0],ids[1],ids[3],ids[4]])
            self.assertEqual([t['id'] for t in pending(output)],[ids[3]])
            self.assertNotIn(ids[2],[c['review_id'] for c in output.edit_baseline['cards']])

    def test_flag_added_by_director_is_verified_before_committing_touched_cards(self):
        p,q=example((INFO,'Meridian uyda yutdi.','Meridian safarda yutdi.'),('ПРОГНОЗ',PICK,PICK))
        resolve_known(p,q)
        card=q.cards[0]
        q.review_items=[t for t in q.review_items if t['id']!=card.review_id]
        card.review_reason=''
        q.edit_baseline['cards'][0]=asdict(card)
        flag(q,dict(block=p.blocks[0]),q.lines[0],card,'Meridian uyda yutdi.')
        touched={card.review_id:card}
        with patch.object(Reader,'request',return_value=[dict(id=0,verdict='mismatch')]) as request:
            verify(self.reader(),p,q,touched)
            request.assert_called_once()
        commit(q,touched)
        self.assertNotIn(card.review_id,touched)
        self.assertFalse(any(c.review_id==card.review_id for c in q.cards))
        self.assertFalse(any(c['review_id']==card.review_id for c in q.edit_baseline['cards']))
        require_approval(p,q,0)

    def test_manual_card_and_decisions_are_not_submitted_or_overwritten(self):
        text='Atlas himoyani kuchaytirdi.'
        p,q=example(*[(INFO,text,text)]*3,('ПРОГНОЗ',PICK,PICK))
        q=resolve(q,q.cards[2].review_id,'deleted')
        q=resolve(q,q.cards[1].review_id,'confirmed',text='Tasdiqlandi.')
        q.cards[0].text='Tahrir qilindi.'
        resolve_known(p,q)
        old=copy.deepcopy(q)
        with patch.object(Reader,'request') as request:
            verify(self.reader(),p,q,{})
            request.assert_not_called()
        self.assertEqual(q,old)

    def test_from_script_first_and_second_pick_keep_decimals_and_conditions(self):
        for ordinal in ('Birinchi', 'Ikkinchi'):
            with self.subTest(ordinal=ordinal):
                p,q=fixture_and_pick(PAIR+' — уточните прогноз')
                choice='Atlas yutqazmaydi va jami 2.5 dan ko‘p gol bo‘ladi'
                p.blocks[0].script=f'{ordinal} prognozim:\n{choice}. Keyingi uchrashuvni ko‘ramiz.'
                with patch.object(local_ai,'enabled',return_value=False):
                    result=enhance(self.engine(p),q)
                self.assertEqual(result.cards[1].text.rstrip('.'),choice)
                self.assertFalse(pending(result))
                self.assertEqual(result.edit_baseline['cards'][1],asdict(result.cards[1]))
                self.assertFalse(pending(self.roundtrip(p,result)))

    def test_overrides_and_assets_are_never_sent_for_verification(self):
        text='Atlas himoyani kuchaytirdi.'
        p,q=example(('СМЕНА МАТЧА',PAIR,PAIR),(INFO,text,text),(INFO,text,text),('ПРОГНОЗ',PICK,PICK))
        p.blocks[0].card_overrides={str(k):{'text':'Tahrir qilindi.'} for k in (0,1,3)}
        q.cards[2].asset='manual.mov'
        q.edit_baseline['cards'][2]=asdict(q.cards[2])
        old=copy.deepcopy(q)
        self.assertFalse(any(resolve_known(p,q).values()))
        with patch.object(Reader,'request') as request:
            self.assertFalse(any(verify(self.reader(),p,q,{}).values()))
            request.assert_not_called()
        self.assertEqual(q,old)

    def test_checks_only_anchored_speech_including_word_level_transcription(self):
        text='Atlas himoyani kuchaytirdi.'
        p,q=example((INFO,text,''),(INFO,text,text),(INFO,text,text*200),('ПРОГНОЗ',PICK,PICK))
        q.lines[0].words=[dict(word=w,start=n,end=n+1) for n,w in enumerate(text.split())]
        q.lines[1].start=11.5
        q.lines[1].end=12.
        with patch.object(Reader,'request',return_value=[dict(id=0,verdict='match')]) as request:
            counts=verify(self.reader(),p,q,{})
        rows=request.call_args.args[2]['rows']
        self.assertEqual([(r['id'],r['speech']) for r in rows],[(0,text)])
        self.assertEqual(counts,dict(review_kept=1,review_removed=0,review_pending=2))

    def test_invalid_duplicate_and_foreign_answers_cannot_cancel_or_confirm(self):
        text='Atlas himoyani kuchaytirdi.'
        p,q=example(*[(INFO,text,text)]*3,('ПРОГНОЗ',PICK,PICK))
        old=copy.deepcopy(q)
        malformed=[dict(id=i,verdict=v) for i,v in (
            (0,'match'),(0,'mismatch'),(True,'mismatch'),('1','mismatch'),(2,'yes'),(3,'mismatch'),(-1,'match'))]
        with patch.object(Reader,'request',return_value=malformed):
            counts=verify(self.reader(),p,q,{})
        self.assertEqual(counts,dict(review_kept=0,review_removed=0,review_pending=3))
        self.assertEqual(q,old)

    def test_model_cannot_authorize_incorrect_numbers_even_when_both_are_spoken(self):
        spoken='Atlas 7 ta gol urdi va 3 ta gol o‘tkazdi.'
        p,q=example((INFO,spoken,spoken),(INFO,'Atlas 3 ta gol urdi.','Atlas uchta gol urdi.'),
                    (INFO,'Atlas 8 ta gol urdi.','Atlas uchta gol urdi.'),('ПРОГНОЗ',PICK,PICK))
        for i,value in enumerate(('3','3')):
            q.cards[i].visual['metrics']=[dict(label='Gollar',value=value)]
            q.edit_baseline['cards'][i]=asdict(q.cards[i])
        ids=[c.review_id for c in q.cards]
        with patch.object(Reader,'request',return_value=[dict(id=i,verdict='match') for i in range(3)]):
            counts=verify(self.reader(),p,q,{})
        self.assertEqual(counts,dict(review_kept=1,review_removed=2,review_pending=0))
        self.assertEqual([c.review_id for c in q.cards],[ids[1],ids[3]])
        for t in q.review_items:
            if t['id'] in (ids[0],ids[2]):
                self.assertEqual(t['deleted_card']['review_id'],t['id'])

    def test_new_card_pending_before_first_commit_can_be_confirmed(self):
        text='Atlas himoyani kuchaytirdi.'
        p,q=example((INFO,text,text),('ПРОГНОЗ',PICK,PICK))
        card=q.cards[0]
        q.edit_baseline['cards'].pop(0)
        touched={card.review_id:card}
        with patch.object(Reader,'request',return_value=[dict(id=0,verdict='match')]):
            counts=verify(self.reader(),p,q,touched)
        commit(q,touched)
        self.assertEqual(counts,dict(review_kept=1,review_removed=0,review_pending=0))
        self.assertEqual([c for c in q.edit_baseline['cards'] if c['review_id']==card.review_id],[asdict(card)])

    def test_realignment_reassesses_automatic_decisions_but_respects_manual_undo(self):
        from hockey_editor.review import preserve_edits
        text='Atlas himoyani kuchaytirdi.'
        p,q=example((INFO,text,text),(INFO,text,'Atlas hujumni boshladi.'),('ПРОГНОЗ',PICK,PICK))
        q.input_key='same-input'
        first,second,bet=[c.review_id for c in q.cards]
        fresh=copy.deepcopy(q)
        resolve_known(p,q)
        reply=[dict(id=0,verdict='match'),dict(id=1,verdict='mismatch')]
        with patch.object(Reader,'request',return_value=reply):
            verify(self.reader(),p,q,{})
        self.assertEqual([c.review_id for c in q.cards],[first,bet])
        auto=preserve_edits(q.to_dict(),copy.deepcopy(fresh))
        self.assertEqual([r['id'] for r in pending(auto)],[first,second,bet])
        self.assertEqual([c.review_id for c in auto.cards],[first,second,bet])
        manual=resolve(q,second,'confirmed',text='Tahrir qilindi.')
        manual=resolve(manual,first,'deleted')
        restored=preserve_edits(manual.to_dict(),fresh)
        resolve_known(p,restored)
        with patch.object(Reader,'request') as request:
            verify(self.reader(),p,restored,{})
            request.assert_not_called()
        self.assertEqual([c.review_id for c in restored.cards],[second,bet])
        self.assertEqual(restored.cards[0].text,'Tahrir qilindi.')
        self.assertFalse(pending(restored))

    def test_verdict_cache_requires_same_spoken_words_and_rendered_claim(self):
        text='Atlas himoyani kuchaytirdi.'
        session=Mock(spec=['request'])
        session.spec={'sha':'synthetic'}
        session.request.return_value=dict(choices=[dict(message=dict(content='{"items":{"0":"match"}}'))])
        for spoken,claim,cached in ((text,text,False),(text,text,True),
                    ('Atlas hujumni boshladi.',text,False),('Atlas hujumni boshladi.','Atlas hujumda.',False)):
            p,q=example((INFO,text,spoken),('ПРОГНОЗ',PICK,PICK))
            q.cards[0].visual['headline']=claim
            q.edit_baseline['cards'][0]=asdict(q.cards[0])
            reader=self.reader(session)
            reader.fast=True
            if cached:reader.expires=0
            counts=verify(reader,p,q,{})
            self.assertEqual(counts['review_kept'],1)
            self.assertEqual(reader.stats['cached'],int(cached))
            self.assertEqual(reader.stats['requests'],int(not cached))
        self.assertEqual(session.request.call_count,3)
        payload=session.request.call_args.args[1]
        fields=payload['response_format']['schema']['properties']['items']
        self.assertEqual(fields['required'],['0'])
        self.assertCountEqual(fields['properties']['0']['enum'],['match','mismatch','uncertain'])

    def test_bad_output_does_not_poison_cache_and_no_budget_preserves_pending(self):
        text='Atlas himoyani kuchaytirdi.'
        p,q=example((INFO,text,text),('ПРОГНОЗ',PICK,PICK))
        old=copy.deepcopy(q)
        session=Mock(spec=['request'])
        session.spec={'sha':'synthetic'}
        session.request.side_effect=[dict(choices=[dict(message=dict(content=body))])
            for body in ('{"items":{"0":"yes"}}','{"items":{"0":"match"}}')]
        reader=self.reader(session)
        reader.fast=True
        reader.config['requests']=0
        self.assertEqual(verify(reader,p,q,{})['review_pending'],1)
        session.request.assert_not_called()
        self.assertEqual(q,old)
        self.assertEqual(verify(self.reader(session),p,q,{})['review_pending'],1)
        self.assertEqual(q,old)
        self.assertEqual(verify(self.reader(session),p,q,{})['review_kept'],1)
        self.assertEqual(session.request.call_count,2)

    def test_episode_offsets_keep_per_match_overrides_and_deleted_card_undo_times(self):
        from hockey_editor.episode import combine,saved_episode,store_episode
        text='Atlas himoyani kuchaytirdi.'
        p,a=example((INFO,text,text),('ПРОГНОЗ',PICK,PICK))
        other,b=example((INFO,'Alfa safarda yutdi.','Alfa uyda yutdi.'),('ПРОГНОЗ','Alfa 1X','Alfa 1X'))
        other.blocks[0].title='Alfa — Beta'
        p.blocks[0].card_overrides['0']=text
        p.blocks.extend(other.blocks)
        p.whole_episode=True
        b.source_start=a.source_end
        b.source_end=b.source_start+b.duration
        q=combine(p,[a,b])
        first,second=a.cards[0].review_id,b.cards[0].review_id
        self.assertEqual(resolve_known(p,q)['picks_accepted'],2)
        with patch.object(Reader,'request',return_value=[dict(id=2,verdict='mismatch')]) as request:
            self.assertEqual(verify(self.reader(),p,q,{})['review_removed'],1)
        self.assertEqual([r['speech'] for r in request.call_args.args[2]['rows']],['Alfa uyda yutdi.'])
        store_episode(p,q)
        saved=saved_episode(p)
        self.assertEqual([t['id'] for t in pending(saved)],[first])
        self.assertNotIn(second,[c.review_id for c in saved.cards])
        for plan,start in ((saved,a.duration),(saved_plan(p,1),0)):
            restored=resolve(plan,second,'confirmed')
            card=next(c for c in restored.cards if c.review_id==second)
            self.assertEqual((card.start,card.end),(start,start+4))
