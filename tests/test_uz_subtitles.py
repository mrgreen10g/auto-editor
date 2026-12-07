import copy,json,tempfile,unittest
from pathlib import Path
from hockey_editor.model import Project,Settings,Block
from hockey_editor.profiles import apply_profile
from hockey_editor.timeline import Line,Plan,Card
from hockey_editor.uz_speech import make_lines
from hockey_editor.subtitles import enabled,cut_words,caption_events,write_ass
from hockey_editor.live_cards import base_key

class UzbekSubtitleTests(unittest.TestCase):
    def test_presenters_formats_and_explicit_disable(self):
        for actor in ('sardor','said'):
            for sport in ('football','combat','hockey'):
                p=Project(presenter=actor);apply_profile(p,'uz_'+sport+'_shorts')
                self.assertEqual(p.presenter,actor);self.assertTrue(enabled(p))
                p.settings.subtitles=False
                apply_profile(p,'uz_'+('combat' if sport!='combat' else 'football')+'_shorts')
                self.assertFalse(enabled(p))
                p.settings.subtitles=True;apply_profile(p,'uz_'+sport)
                self.assertFalse(enabled(p))
        p=Project();apply_profile(p,'ru_football_shorts');self.assertFalse(enabled(p))

    def test_native_word_times_unicode_pause_cut_and_preview(self):
        tokens=['O‘z','maydonida','g‘alaba!','To‘liq','tahlilda!']
        words=[dict(word=w,start=t,end=t+.4) for w,t in zip(tokens,(10.,10.5,11.,14.,14.5))]
        segments=[dict(start=10,end=15,text=' '.join(tokens),words=words)]
        rows,_=make_lines(segments,10,15,[],sentence_split=False)
        original=Line(**rows[0]);line=copy.deepcopy(original);line.start=0;line.end=2.4
        line.words=cut_words(original,line,10,[(0,1.4),(4,5)])
        plan=Plan(10,15,[(0,1.4),(4,5)],[line],[],[],[],2.4)
        events=caption_events(plan)
        self.assertEqual([e['words'][e['active']] for e in events],tokens)
        self.assertAlmostEqual(events[3]['start'],1.4)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'uz.ass';self.assertTrue(write_ass(plan,path))
            value=path.read_text(encoding='utf-8-sig')
            for w in tokens:self.assertIn(w,value)
            self.assertIn('PlayResY: 1280',value);self.assertIn(r'\pos(340,1180)',value)
            for actor in ('sardor','said'):
                p=Project(profile='uz_football_shorts',presenter=actor,settings=Settings(subtitles=True))
                before=base_key(plan,p);changed=copy.deepcopy(plan);changed.lines[0].words[0]['word']='Boshqa'
                self.assertNotEqual(base_key(changed,p),before)
                p.settings.subtitles=False;self.assertNotEqual(base_key(plan,p),before)
                p.save(Path(d)/'saved.hockeyproj');self.assertFalse(Project.load(Path(d)/'saved.hockeyproj').settings.subtitles)
        self.assertEqual(caption_events(Plan.from_dict(json.loads(json.dumps(plan.to_dict())))),events)

    def test_legacy_phrase_and_telegram_asset(self):
        plan=Plan(0,4,[(0,4)],[Line('Qo‘shimcha prognozlarim faqat Telegramda!',0,4)],[],[Card(1,3,'ТЕЛЕГРАМ','',asset='promo.mp4')],[],4)
        events=caption_events(plan)
        self.assertTrue(events);self.assertTrue(all(e['active']==-1 for e in events))
        self.assertTrue(all(e['end']<=1 or e['start']>=3 for e in events))
