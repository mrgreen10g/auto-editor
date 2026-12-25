"""Automatic football selections use the complete, fixture-local sentence."""
from dataclasses import asdict
from pathlib import Path
import copy
import tempfile
import unittest

from hockey_editor.football_evidence import MISMATCH
from hockey_editor.football_picks import marked_pick, resolve_picks
from hockey_editor.framing import forecast_text
from hockey_editor.model import Block, Project
from hockey_editor.review import attach, pending, preserve_edits, resolve
from hockey_editor.timeline import Card, Line, Plan
from hockey_editor.uzbek import bet, classify


def fixture(script, title='Atlas — Meridian'):
    return Block(title, language='uz', sport='football', script=script)


def draft(script='', text='', heard='', reason='Проверьте время'):
    b=fixture(script)
    p=Project(profile='uz_football', blocks=[b])
    line=Line(script,0,4,recognized=heard)
    card=Card(0,4,'ПРОГНОЗ',text,0,review_reason=reason)
    plan=Plan(0,4,[[0,4]],[line],[],[card],[],4)
    return p,attach(plan,b,p)


class FootballPicks(unittest.TestCase):
    def test_complete_sentence_precedes_summary_and_excludes_explanation(self):
        for cue,choice in [
            ('Birinchi prognozim:', 'Atlas yutqazmaydi va ikkala jamoa gol uradi'),
            ('Ikkinchi prognozim:', 'Meridian X2 va jami 2.5 tadan kam gol'),
            ('IKKINCHI PROGNOZIM：', 'Atlas (-1,5) fora bilan g‘alaba qozonadi'),
            ('Birinchi prognozim:', 'Birinchi bo‘lib hisobni Meridian ochadi'),
            ('Ikkinchi prognozim:', 'Ikkala jamoa ham uradi'),
            ('Mening tanlovim:', '1:0 yoki 2:0'),
        ]:
            with self.subTest(cue=cue,choice=choice):
                script=f'{cue} {choice}. Keyingi uchrashuvda esa 5 gol.'
                self.assertEqual(forecast_text(fixture(script)),choice)
                self.assertEqual(classify(script),('ПРОГНОЗ',choice))
                self.assertEqual(bet(script),choice)
                p,plan=draft(script,'Atlas — Meridian — уточните прогноз')
                self.assertEqual(resolve_picks(p,plan),1)
                self.assertEqual(plan.cards[0].text,choice)
                self.assertEqual(plan.edit_baseline['cards'],[asdict(plan.cards[0])])
                self.assertFalse(pending(plan))
                self.assertEqual(resolve_picks(p,plan),0)

    def test_line_breaks_and_original_manual_text(self):
        script='O‘yin.\nBirinchi prognozim:\nAtlas 1X va\n2,5 dan ko‘p gol. Sababi bor.'
        b=fixture(script)
        self.assertEqual(forecast_text(b),'Atlas 1X va 2,5 dan ko‘p gol')
        b.card_overrides['1']='Atlas 1X'
        self.assertEqual(forecast_text(b),'Atlas 1X')
        b.edit_plan={'cards':[dict(title='ПРОГНОЗ',text='Meridian X2')]}
        self.assertEqual(forecast_text(b),'Meridian X2')

    def test_speech_annotations_and_recap_keep_complete_selections(self):
        from test_uz_speech import project,sample
        from hockey_editor.uz_speech import prepare
        with tempfile.TemporaryDirectory() as work:
            path=Path(work)/'host.mp4'
            path.touch()
            p=project(path)
            for block in p.blocks:block.sport='football'
            first='Bayer X2 va 1.5 tadan ko‘p gol'
            second='Dortmund g‘alaba qiladi va 1,5 tadan ko‘p gol'
            p.blocks[0].script=f'Birinchi prognozim:\n{first}. Sababi bor.'
            p.blocks[1].script=f'Ikkinchi prognozim: {second}.'
            prepare(p,sample())
            recap={c['forecast_id']:c['text'] for c in p.outro.speech_cards.values()
                   if c['title']=='ПРОГНОЗ'}
            for b,choice in zip(p.blocks,(first,second)):
                self.assertEqual([c['text'] for c in b.speech_cards.values()
                                  if c['title']=='ПРОГНОЗ'],[choice])
                self.assertEqual(recap[b.uid],choice)

    def test_explicit_text_is_accepted_even_when_alignment_is_uncertain(self):
        for text in ('Atlas g‘alabasi','Meridian X2','Jami gollar: 3,5 dan kam','BTTS'):
            p,plan=draft('Birinchi prognozim: Atlas 1X.',text,'')
            self.assertEqual(resolve_picks(p,plan),1)
            self.assertEqual(plan.cards[0].text,text)
            self.assertFalse(pending(plan))

    def test_placeholder_or_invalid_body_stays_pending_even_without_old_task(self):
        for text in ('', '…', 'Atlas', 'Atlas — Meridian','Birinchi prognozim:',
                     'Ikkinchi prognozim: total.', 'Birinchi prognozim: Atlas yutadimi?',
                     'Atlas g‘alabasi va', 'Telegramda Atlas g‘alabasi.'):
            with self.subTest(text=text):
                p,q=draft(text,text,reason='')
                self.assertEqual(resolve_picks(p,q),0)
                self.assertEqual(resolve_picks(p,q),0)
                self.assertEqual(len(pending(q)),1)
                self.assertTrue(q.cards[0].text.strip())
                self.assertTrue(q.cards[0].review_reason)

    def test_split_speech_when_no_script_and_no_unrelated_script_import(self):
        p,q=draft(heard='Birinchi prognozim:')
        q.lines[0].end=2
        q.lines.append(Line('',2,4,words=[{'word':'Atlas'},{'word':'1X.'}]))
        self.assertEqual(resolve_picks(p,q),1)
        self.assertEqual(q.cards[0].text,'Atlas 1X')
        p,q=draft('Birinchi prognozim: Atlas 1X.')
        q.lines[0].review_reason=MISMATCH
        self.assertEqual(resolve_picks(p,q),0)
        self.assertEqual(len(pending(q)),1)
        self.assertFalse(q.cards[0].text)

    def test_ambiguous_or_empty_cues_never_choose_the_last_match(self):
        script='Birinchi prognozim: Atlas 1X. Ikkinchi prognozim: Meridian X2.'
        self.assertFalse(marked_pick(script))
        self.assertFalse(forecast_text(fixture(script)))
        self.assertFalse(marked_pick('Ikkinchi prognozim:\n\nAtlas 1X.'))

    def test_recap_and_speech_only_search_use_the_owning_analysis(self):
        p,q=draft(heard='Tahlil.')
        other=fixture('', 'North — South')
        p.blocks.append(other)
        q.lines.extend([Line('',4,8,recognized='Ikkinchi prognozim: North 1X.'),
                        Line('',8,12,recognized='Birinchi prognozim: Meridian X2.')])
        q.duration=q.source_end=12
        q.keep=[[0,12]]
        q.sections=[dict(block_id=b.uid,start=i*4,end=i*4+4,line_start=i,line_count=1)
                    for i,b in enumerate([*p.blocks,p.outro])]
        card=Card(8,12,'ПРОГНОЗ','',2,forecast_id=other.uid,review_id='recap')
        q.cards.append(card)
        q.edit_baseline['cards'].append(asdict(card))
        q.review_items.append(dict(id='recap',block_id=p.outro.uid,status='pending'))
        self.assertEqual(resolve_picks(p,q),1)
        self.assertEqual(card.text,'North 1X')
        self.assertEqual([x['id'] for x in pending(q)],[q.cards[0].review_id])

    def test_human_review_survives_reanalysis_automatic_acceptance_does_not(self):
        p,q=draft(text='Atlas 1X')
        original=copy.deepcopy(q)
        self.assertEqual(resolve_picks(p,q),1)
        self.assertTrue(q.review_items[0]['auto'])
        again=preserve_edits(q.to_dict(),copy.deepcopy(original))
        self.assertEqual(len(pending(again)),1)
        for status in ('confirmed','deleted'):
            human=resolve(q,q.cards[0].review_id,status)
            self.assertNotIn('auto',human.review_items[0])
            again=preserve_edits(human.to_dict(),copy.deepcopy(original))
            self.assertEqual(resolve_picks(p,again),0)
            self.assertEqual(again.review_items[0]['status'],status)
            self.assertEqual(len(again.cards),int(status=='confirmed'))

    def test_manual_changes_and_overrides_are_protected(self):
        p,q=draft('Birinchi prognozim: Atlas 1X.')
        q.cards[0].text='Meridian X2'
        original=copy.deepcopy(q)
        self.assertEqual(resolve_picks(p,q),0)
        self.assertEqual(q,original)
        p,q=draft('Birinchi prognozim: Atlas 1X.')
        p.blocks[0].card_overrides['0']=''
        original=copy.deepcopy(q)
        self.assertEqual(resolve_picks(p,q),0)
        self.assertEqual(q,original)

    def test_return_to_review_remains_a_manual_decision_after_realigning(self):
        p,q=draft(text='Atlas 1X')
        original=copy.deepcopy(q)
        resolve_picks(p,q)
        ident=q.cards[0].review_id
        reopened=resolve(q,ident,'pending')
        fresh=preserve_edits(reopened.to_dict(),original)
        self.assertEqual(resolve_picks(p,fresh),0)
        self.assertEqual([x['id'] for x in pending(fresh)],[ident])
        self.assertFalse(pending(resolve(fresh,ident,'confirmed')))

    def test_human_deletion_after_automatic_removal_survives_realignment(self):
        _,q=draft(text='Atlas 1X')
        original=copy.deepcopy(q)
        ident=q.cards[0].review_id
        q.review_items[0].update(status='deleted',deleted_card=asdict(q.cards.pop()),auto=True)
        q.edit_baseline['cards']=[]
        manual=resolve(q,ident,'deleted')
        fresh=preserve_edits(manual.to_dict(),original)
        self.assertFalse(fresh.cards)
        self.assertFalse(pending(fresh))

    def test_deciding_on_a_recovered_pick_survives_regeneration_of_placeholder(self):
        p,q=draft('Birinchi prognozim: Atlas 1X.')
        original=copy.deepcopy(q)
        resolve_picks(p,q)
        for status in ('deleted','confirmed','pending'):
            with self.subTest(status=status):
                manual=resolve(q,q.cards[0].review_id,status)
                fresh=preserve_edits(manual.to_dict(),copy.deepcopy(original))
                self.assertEqual(resolve_picks(p,fresh),0)
                self.assertEqual(fresh.review_items[0]['status'],status)
                self.assertEqual([c.text for c in fresh.cards],[] if status=='deleted' else ['Atlas 1X'])
