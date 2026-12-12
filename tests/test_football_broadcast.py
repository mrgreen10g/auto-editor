import unittest
from hockey_editor.football_story import facts,WIN,LOSS,DRAW,GF,GA,RANK,PTS,group_results
from hockey_editor.football_motion import frame,position,fullscreen,hidden,styled,camera
from hockey_editor.model import Project,Block
from hockey_editor.timeline import Line,Card,Plan,Insert
from hockey_editor.uz_football_facts import enrich,editorial
from hockey_editor.uz_speech import spoken_summary
from hockey_editor.card_schedule import exclusive
from hockey_editor.card_sounds import accents

class FootballBroadcastTests(unittest.TestCase):
    def setUp(self):
        self.b=Block(title='Rovers — United',language='uz',sport='football')
        self.p=Project(profile='uz_football',blocks=[self.b])
    def ready(self,texts):
        lines=[Line(t,i*8,i*8+5) for i,t in enumerate(texts)]
        return exclusive(editorial(enrich(self.b,lines,[]),self.b,lines))[0]
    def test_scored_conceded_and_no_clock_score(self):
        for text in ['40 ta urilgan gol, 21 ta o‘tkazilgan gol',
                     'Qirqta gol urgan va yigirma bitta gol o‘tqazgan']:
            self.assertEqual([(i['label'],i['value']) for i in facts(text,'X')],[(GF,'40'),(GA,'21')])
        self.assertFalse(facts('13-dekabr soat 18:00','X'))
        self.assertFalse(facts('Bir gol o‘yinni o‘zgartiradi','X'))
        self.assertEqual(facts('ikki nol hisobida yengdi','X'),[{'value':'2:0','label':'Hisob'}])
    def test_only_genuine_comparison_can_open_left(self):
        cards=self.ready(['Rovers 14 ta gol urgan.','Rovers 3-o‘rin, 33 ochko! United 13-o‘rin, 15 ochko!',
                          'Rovers 3 ochko olgan.'])
        self.assertEqual([c.visual['side'] for c in cards],['right','left','right','right'])
        self.assertEqual([m['value'] for c in cards[1:3] for m in c.visual['metrics']],['3','33','13','15'])
        self.assertTrue(all(position(c)[0]+frame(c).width==1270 for c in (cards[0],cards[-1])))
        self.assertLess(frame(cards[0]).width,frame(cards[1]).width)
    def test_no_tied_position_from_dropped_tens(self):
        a,b=self.ready(['Rovers 33 ochko bilan uchinchi o‘rinda, United 15 ochko bilan uchinchi o‘rinda.'])
        for c in (a,b):
            self.assertEqual([m['label'] for m in c.visual['metrics']],[PTS])
            self.assertTrue(c.review_reason)
    def test_season_counts_do_not_imply_chronology(self):
        c=self.ready(['Rovers 14 ta liga bahsida 10 ta g‘alaba, 3 ta durang, 1 ta mag‘lubiyat qayd etdi.'])[0]
        self.assertTrue(fullscreen(c));self.assertFalse(c.visual.get('results'))
        self.assertEqual([m['label'] for m in c.visual['metrics']],[WIN,DRAW,LOSS])
        self.assertEqual(frame(c).getchannel('A').getextrema(),(255,255))
        self.assertTrue(hidden(Card(0,5,'ПРОГНОЗ','X'),1,[c]))
    def test_dated_results_order_and_away_score(self):
        self.b.script='03.04.2026 — Rovers 1:1 Blackpool!\n01.04.2026 — Derby 2:0 Rovers!\n02.04.2026 — Rovers 3:1 Albion!'
        rows=group_results(self.b)['Rovers']
        self.assertEqual([r['result'] for r in rows],['L','W','D'])
        self.assertEqual(rows[0]['score'],'0:2')
        self.assertFalse(any(c.visual.get('results') for c in self.ready(['Rovers 3 ochko oldi.'])))
        c=self.ready(['Rovers so‘nggi uchrashuvlarda Derby va Albion bilan o‘ynadi, Blackpool bilan durang.'])[0]
        self.assertTrue(fullscreen(c));self.assertEqual(c.visual['results'],rows)
        self.assertTrue(c.review_reason)
    def test_tactical_scene_never_invents_formation(self):
        c=self.ready(['Rovers qanotlardan hujum qilishi mumkin.'])[0]
        self.assertTrue(fullscreen(c));self.assertFalse(c.visual['formation'])
        self.assertEqual(c.visual['diagram'],'wing')
        self.assertNotEqual(frame(c,.3).tobytes(),frame(c).tobytes())
    def test_profiles_and_camera(self):
        c=Card(0,1,'СМЕНА МАТЧА','Rovers — United')
        self.assertTrue(fullscreen(styled(c,self.p)))
        self.assertFalse(fullscreen(c))
        self.p.profile='uz_football_shorts'
        self.assertIs(styled(c,self.p),c)
        cards=self.ready(['Rovers 7 ochko oldi.']*4)
        plan=Plan(0,32,[(0,32)],[],[Insert('sport.mp4',7,17,0,'game')],cards,[],32)
        zoom=camera(plan,'uz_football')
        self.assertTrue(zoom)
        self.assertTrue(all(a>=17 or d<=7 for a,b,c,d in zoom))
        self.assertFalse(accents(plan,self.p.settings))
    def test_explicit_summary_cue(self):
        self.assertTrue(spoken_summary('Do‘stlar, bugun ikkita prognozimiz quyidagicha'))
        self.assertFalse(spoken_summary('Bugun ikkita prognozimiz bor.'))

    def test_intro_never_pools_different_clubs(self):
        intro=Block(kind='intro',title='Boshlanish',language='uz',sport='football')
        lines=[Line("Rovers 14 liga uchrashuvda 40 ta gol urgan, United esa so‘nggi beshta o‘yinda g‘alaba qozonolmadi.",0,5)]
        panels=editorial(enrich(intro,lines,[]),intro,lines,[self.b.title])
        self.assertEqual([(c.visual['subject'],[m['value'] for m in c.visual['metrics']]) for c in panels],
                         [('Rovers',['14','40']),('United',['5','0'])])
    def test_no_script_navigation_card(self):
        line=Line("Bugun ikkita prognozimiz va statistikani ko‘ramiz.",0,5)
        plain=Card(0,5,'СТАТИСТИКА',line.text,line=0)
        self.assertEqual(editorial([plain],self.b,[line]),[])
        self.b.card_overrides['0']=plain.text
        self.assertEqual(editorial([plain],self.b,[line]),[plain])
    def test_damaged_double_chance_is_review_only(self):
        from hockey_editor.uz_forecasts import uncertain_double_recap
        words=[dict(start=i,end=i+1,word=w) for i,w in enumerate("Ikkinchisi esa United Rovers ma’lubimiydi.".split())]
        args=([dict(words=words)],0,5,self.b,'1X — ROVERS MAG‘LUB BO‘LMAYDI')
        row=uncertain_double_recap(*args,1,[])
        self.assertTrue(row['needs_review'])
        self.assertIsNone(uncertain_double_recap(*args,0,[]))
        self.assertIsNone(uncertain_double_recap(*args,1,[(4,6)]))

    def test_middle_promo_binds_the_selected_presenter_asset_before_save(self):
        from hockey_editor.telegram_cues import bind_promos
        from hockey_editor.review import attach,remove_old_subtitles
        self.b.script="Qo‘shimcha ma’lumot Telegram kanalida."
        self.b.speech_cards={'0':dict(title='ТЕЛЕГРАМ',text='Telegram')}
        self.p.assets={'telegram':'fixture.mp4'}
        c=Card(0,4,'ТЕЛЕГРАМ','Telegram',line=0)
        q=Plan(0,5,[(0,5)],[Line("Telegram kanalida",0,4)],[],[c],[],5)
        bind_promos(q,self.p,self.b)
        self.assertEqual(c.asset,'fixture.mp4')
        attach(q,self.b,self.p)
        data=q.to_dict()
        remove_old_subtitles(data)
        self.assertIn('fixture.mp4',[row['asset'] for row in data['cards']])

    def test_every_frame_of_odd_frame_divider_hides_the_host(self):
        import tempfile,threading,cv2
        from pathlib import Path
        from hockey_editor.engine import Engine
        from hockey_editor.media import run
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);host=root/'source.mp4';out=root/'out.mp4'
            run(['-y','-f','lavfi','-i','color=red:s=640x360:r=30:d=3','-f','lavfi','-i','sine=frequency=340:duration=3',
                 '-c:v','libx264','-threads','2','-pix_fmt','yuv420p','-c:a','aac',host])
            self.p.host=str(host);self.p.settings.auto_rotate=False;self.p.settings.zoom=False
            self.b.script='Rovers va United bugungi futbol uchrashuviga tayyorlanmoqda.'
            title=Card(19/30,43/30,'СМЕНА МАТЧА',self.b.title)
            plan=Plan(0,3,[(0,3)],[Line('ok',0,3)],[],[title],[],3)
            Engine(self.p,0,root/'cache',threading.Event()).render(plan,out,draft=True)
            cap=cv2.VideoCapture(str(out))
            try:
                for i in range(50):
                    ok,im=cap.read()
                    self.assertTrue(ok)
                    self.assertEqual(bool(im[:,:,2].mean()<140),19<=i<43,i)
            finally:cap.release()
