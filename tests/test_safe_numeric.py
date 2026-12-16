"""Regression cases for automatic football tiles, series and the graphics fallback."""
import unittest
from hockey_editor import football_facts as ru, uz_football_facts as uz
from hockey_editor.football_art import _points
from hockey_editor.football_story import facts
from hockey_editor.model import Block
from hockey_editor.timeline import Line


class SafeNumeric(unittest.TestCase):
    def test_not_a_run_of_losses_or_wins(self):
        for verb in ('проиграла', 'выиграла', 'победила'):
            with self.subTest(verb=verb):
                text=f'Команда не {verb} пять матчей подряд.'
                card,=ru.enrich(Block(),[Line(text,0,6)],[])
                self.assertEqual(card.visual['caption'],ru.digits(text))
                self.assertFalse(any('подряд' in m['label'] for m in card.visual['metrics']))
        text='Команда проиграла пять матчей подряд.'
        self.assertIn(dict(value='5',label='поражений подряд'),ru.visual(text,ru.classify(text))['metrics'])

    def test_time_is_not_a_score(self):
        text='Матч начнётся в 19:00.'
        self.assertNotEqual(ru.classify(text),'РЕЗУЛЬТАТ ВСТРЕЧИ')
        self.assertFalse(ru.visual(text,ru.classify(text))['metrics'])
        text='Итог игры в 19:30 — 2:1.'
        self.assertEqual(ru.visual(text,ru.classify(text))['metrics'],[dict(label='Счёт',value='2:1')])
        self.assertEqual([m['value'] for m in facts('19:30. Hisob 2:1.', 'X')],['2:1'])

    def test_hundreds(self):
        for words,n in [('сто двадцать три',123),('сто пятнадцать',115),('двести шестьдесят',260)]:
            with self.subTest(words=words):
                text=f'Команда получила {words} очков.'
                card,=ru.enrich(Block(),[Line(text,0,6)],[])
                self.assertEqual(card.visual['metrics'],[dict(value=str(n),label='очков')])

    def test_negated_uzbek_form(self):
        for word,label in [('mag‘lubiyatsiz','Mag‘lubiyatlar'),('g‘alabasiz','G‘alabalar'),
                           ('mag‘lubiyatga uchramagan','Mag‘lubiyatlar'),('g‘alaba qozonmagan','G‘alabalar')]:
            with self.subTest(word=word):
                text=f'Rovers ketma-ket 5 {word} uchrashuv o‘tkazdi.'
                block=Block('Rovers — City',language='uz',sport='football',script=text)
                lines=[Line(text,0,6,recognized=text)]
                cards=uz.enrich(block,lines,[])
                decorated=uz.editorial(cards,block,lines)
                self.assertFalse(any(_points(c.visual) for c in decorated))
                for c in cards+decorated:
                    self.assertNotIn(dict(value='5',label=label),c.visual['metrics'])

    def test_true_run_survives(self):
        for word,outcome in [('mag‘lubiyat','L'),('g‘alaba','W')]:
            text=f'Rovers ketma-ket 5 {word}.'
            block=Block('Rovers — City',language='uz',sport='football',script=text)
            lines=[Line(text,0,6,recognized=text)]
            card,=uz.editorial(uz.enrich(block,lines,[]),block,lines)
            self.assertEqual(_points(card.visual),[outcome]*5)

    def test_reference_cannot_restore_negated_defeats(self):
        text='Rovers ketma-ket 5 mag‘lubiyatsiz uchrashuv o‘tkazdi.'
        block=Block('Rovers — City',language='uz',sport='football',script=text.replace('siz',''))
        lines=[Line(text,0,6,recognized=text)]
        card,=uz.editorial(uz.enrich(block,lines,[]),block,lines)
        self.assertNotIn(dict(value='5',label='Mag‘lubiyatlar'),card.visual['metrics'])

    def test_old_automatic_streak_is_repaired_without_redoing_the_director(self):
        from dataclasses import asdict
        from hockey_editor.football_editorial import restore
        from hockey_editor.model import Project
        from hockey_editor.timeline import Plan
        text='Rovers ketma-ket 5 mag‘lubiyatsiz uchrashuv o‘tkazdi.'
        block=Block('Rovers — City',language='uz',sport='football',script=text)
        lines=[Line(text,0,6,recognized=text),Line('City 12 ochko oldi.',6,11),Line('City 3 gol urdi.',11,15)]
        bad,other=uz.enrich(block,lines[:2],[])
        bad.visual['series']=dict(count=5,result='L')
        other.visual['direction']='full'
        bad.review_id='bad'
        other.review_id='safe'
        plan=Plan(0,15,[(0,15)],lines,[],[bad,other],[],15)
        plan.edit_baseline={'cards':[asdict(c) for c in plan.cards]}
        plan.football_cards_revision=6
        project=Project(profile='uz_football',blocks=[block])
        confirmed=Plan.from_dict(plan.to_dict())
        confirmed.review_items=[dict(id='bad',status='confirmed')]
        restore(confirmed,project,block)
        self.assertIn(bad,confirmed.cards)
        restore(plan,project,block)
        self.assertFalse(any(_points(c.visual) for c in plan.cards))
        self.assertIn(other,plan.cards)
        self.assertFalse(any(c.line==2 for c in plan.cards))
