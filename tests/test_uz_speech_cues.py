"""Synthetic speech only. Never commit production recordings or transcripts."""
import unittest
from hockey_editor.football_angles import scenario, frequency
from hockey_editor.football_editorial import decorate
from hockey_editor.football_motion import frame, fullscreen
from hockey_editor.football_story import facts, tactical_topic
from hockey_editor.model import Block
from hockey_editor.timeline import Line
from hockey_editor.uz_football_facts import enrich

RESPONSE = 'Agar Atlas hisobni ochsa, Meridian oldinga chiqishi kerak.'
VACANCY = 'Agar raqib oldinga chiqsa, himoyada bo‘sh hudud qoladi.'


def cards(text, *, speech=None, seconds=4, manual=False):
    b = Block('Meridian — Atlas', script=text, language='uz', sport='football')
    if manual:
        b.card_overrides['0'] = {}
    lines = [Line(text, 0, seconds, recognized=text if speech is None else speech)]
    return decorate(enrich(b,lines,[]),b,lines)


class Tactics(unittest.TestCase):
    def test_explicit_cause_and_effect(self):
        for text,mode in [(RESPONSE,'response'), (VACANCY,'vacancy'),
                          ('Atlas birinchi bo‘lib go‘l uradigan bo‘lsa, raqib oldinga chiqishi zarur.', 'response'),
                          ('Atlas hisobni ochsa, raqibni oldinga chiqarishga majbur qiladi.', 'response'),
                          ('Birinchi bo‘lib gol ursa, ular hujumga o‘tishga majbur.', 'response')]:
            c, = cards(text)
            self.assertTrue(fullscreen(c))
            self.assertEqual(c.visual['details']['mode'], mode)
            self.assertEqual(c.title,'EHTIMOLIY SSENARIY')
            self.assertEqual(c.visual['metrics'],[])
            self.assertEqual(frame(c).size,(1280,720))
            self.assertNotEqual(frame(c,.24).tobytes(),frame(c,1).tobytes())

    def test_ordinal_only_from_speech(self):
        generic='Atlas go‘l uradigan bo‘lsa, Meridian oldinga chiqishi kerak.'
        c, = cards(RESPONSE,speech=generic)
        self.assertEqual(c.visual['details']['first'],'Gol urilsa')
        self.assertEqual(scenario(RESPONSE)['first'],'Birinchi gol')
        self.assertFalse(scenario(generic.replace('uradigan bo‘lsa','urdi')))

    def test_reject_unsupported_causes(self):
        for text in ['Oldinga chiqishi kerak.', 'Hisobni ochsa. Ular oldinga chiqishi kerak.',
                     'Hisobni ochsa\nUlar oldinga chiqishi kerak.',
                     'Hisobni ochsa ham ular oldinga chiqishi kerak.',
                     'Hisobni ochmasa, oldinga chiqishi kerak.', RESPONSE+' Bu haqiqat emas.',
                     'Hisobni ochsa ham hujumga o‘tishi kerak emas.',
                     'Raqib oldinga chiqsa, bo‘sh zona qolmaydi.',
                     'Hisobni ochsa, lekin oldinga chiqishi kerak.', RESPONSE+' 1:0',
                     'Telegram '+RESPONSE,'Tanlovimiz '+RESPONSE,RESPONSE+'?']:
            self.assertFalse(scenario(text),text)
        for kwargs in [dict(speech=''),dict(speech='Hisobni ochsa.'),dict(seconds=2),dict(manual=True)]:
            self.assertFalse(any(c.visual.get('feature')=='scenario' for c in cards(RESPONSE,**kwargs)))

    def test_side_cues_are_grounded(self):
        for text,title in [('Bu yerda gol bo‘lishi shart.', 'Gol ehtimoli'),
                           ('Hisobni tenglashtirish uchun kurashadi.', 'Hisobni tenglashtirish'),
                           ('Bugun himoyaviy o‘yin bo‘ladi.', 'Himoyaviy o‘yin'),
                           ('Atlas hisobni ochsa.', 'Birinchi gol omili')]:
            c, = cards(text)
            self.assertFalse(fullscreen(c))
            self.assertEqual(c.visual['headline'],title)
            self.assertFalse(c.visual['metrics'])
            self.assertNotIn(title,[v.visual.get('headline') for v in cards(text,speech='Gap boshqa.')])
        self.assertFalse(tactical_topic("gol bo'lishi shart emas"))
        self.assertFalse(facts('Bu yerda 3 ta gol bo‘lishi shart.', 'TAHLIL'))
        self.assertFalse(facts('Hisobni ochsa, 3 ochko oladi.', 'TAHLIL'))

    def test_one_after_tens(self):
        for tens,count in [('',1),('o‘n ',11),('yigirma ',21),('o‘ttiz ',31)]:
            text=f'Atlas so‘nggi 32 uchrashuvning {tens}bittasida gol urdi.'
            self.assertEqual(frequency(text,['Atlas'])['count'],count)
        self.assertFalse(frequency('Atlas so‘nggi 8 uchrashuvning o‘n bittasida gol urdi.', ['Atlas']))


class Language(unittest.TestCase):
    def test_preserve_conditional_and_negative_together(self):
        from hockey_editor.football_planner import safe_focus
        from hockey_editor.football_evidence import evidence_focus
        for select in [safe_focus,evidence_focus]:
            self.assertFalse(select('Gol bo‘lishi mumkin emas','Gol bo‘lishi mumkin'))
            self.assertFalse(select('Hisobni ochsa, g‘alaba mumkin','g‘alaba mumkin'))
            self.assertFalse(select('Kuchli hujum bo‘lmay qoladi','Kuchli hujum'))
            self.assertFalse(select('Tezkor hujum qila olmaydi','Tezkor hujum'))
            self.assertFalse(select('Bu himoyaviy o‘yinlar','himoyaviy o‘yin'))
            self.assertEqual(select('Gol bo‘lishi mumkin emas','Gol bo‘lishi mumkin emas'),
                             'Gol bo‘lishi mumkin emas')

    def test_disjoint_recurrent_evidence_only(self):
        from scripts.train_uz_language import adapt
        one=dict(script='TeamPrivate mag‘lub o‘z maydonida 77',recognized='TeamHidden ma’lub o‘z maydonida 78',split='train')
        two=dict(script='Boshqa mag‘lub o‘z maydonida',recognized='Bugun ma’lub o‘z maydonida',split='train')
        self.assertEqual(adapt([one,one]),({},{}))
        self.assertEqual(adapt([one,dict(two,recognized=one['recognized'])]),({},{}))
        self.assertEqual(adapt([one,dict(two,recognized='Bugun mag‘lub o‘z\nmaydonida')]),({},{}))
        self.assertEqual(adapt([one,two]),({("o'z","maydonida"):2},{"ma'lub":("mag'lub",2)}))
        for split in ('test','validation',None):
            with self.assertRaises(ValueError):
                adapt([one,dict(two,split=split)])

    def test_new_retrieval_weights_are_bounded(self):
        from hockey_editor import uz_language
        from unittest.mock import patch
        said='Ular o‘z maydonida ma’lub bo‘ldi.'
        self.assertEqual(uz_language.search_text(said),"ular o'z maydonida mag'lub bo'ldi.")
        score=uz_language.weight(said)
        with patch.object(uz_language,'CUES',{}):
            self.assertGreater(score,uz_language.weight(said))
        self.assertLessEqual(uz_language.weight(said*100),2.)
        self.assertEqual(uz_language.search_text('11 ta gol emas'), '11 ta gol emas')

    def test_require_distinct_team_evidence(self):
        from scripts.train_uz_language import supported_clip, screen
        games=[('Nasaf','Buxoro'),('Liverpool','Arsenal')]
        self.assertTrue(supported_clip(games,'Nasaf va Buxoro'))
        self.assertTrue(supported_clip(games,'Nasaf bugun Nasaf'))
        self.assertFalse(supported_clip(games,'Nasaf'))
        self.assertFalse(supported_clip(games,'Nasaf va Arsenal'))
        self.assertFalse(supported_clip(games,'Hech nima'))
        self.assertFalse(list(screen([dict(profile='uz_football',split='test'),
                                      dict(profile='uz_hockey',split='train')])))
