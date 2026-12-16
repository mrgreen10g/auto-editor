import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from hockey_editor import ru_speech, uz_speech, speech_cache, profiles
from hockey_editor.engine import Engine
from hockey_editor.media import run
from hockey_editor.model import Project, Block
from hockey_editor.timeline import Line, Plan


class Release16(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.a, self.b, self.mic = (str(self.root/name) for name in ('a.mp4','b.mp4','mic.wav'))
        self.block = Block('Nasaf — Buxoro', language='uz', sport='football',
                           script='Nasaf 3-o‘rin, 41 ochko\nBuxoro 5-o‘rin, 35 ochko')
        self.p = Project(host=self.a, blocks=[self.block], profile='uz_football')
        self.plan = Plan(0,2,[(0,2)],[Line('Test',0,2)],[],[],[],2)
        self.engine = Engine(self.p,0,self.root/'cache',threading.Event())

    def test_microphone_position(self):
        for f in (self.a,self.b,self.mic):Path(f).touch()
        self.p.hosts = [self.a,self.b]
        for module in (ru_speech,uz_speech):
            with self.subTest(module=module.__name__):
                self.p.microphones = {self.a:self.mic}
                key = module.recording_key(self.p)
                self.p.microphones = {self.b:self.mic}
                self.assertNotEqual(module.recording_key(self.p),key)

    def test_pcm_changed_microphone(self):
        run(['-f','lavfi','-i','sine=frequency=300:duration=1',self.a])
        Path(self.mic).touch()
        with patch('hockey_editor.host_media.analysis_source',return_value=(self.a,1,[])) as source:
            for microphones in ({},{self.a:self.mic},{self.a:self.mic}):
                self.p.microphones = microphones
                speech_cache.prepared_audio(self.p,self.root,threading.Event(),lambda _:None)
            self.assertEqual(source.call_count,2)

    def test_profile_return(self):
        p = self.p
        p.recording_times = '00:01'
        p.blocks[0].card_overrides = {'0':{'text':'Manual'}}
        p.settings.width,p.settings.height = 1280,720
        p.settings.insert_frequency = 'none'
        with patch('hockey_editor.profiles.load_materials'):
            profiles.apply_profile(p,'uz_football_shorts')
            self.assertFalse(p.blocks[0].card_overrides)
            profiles.apply_profile(p,'uz_football')
        self.assertEqual(p.recording_times,'00:01')
        self.assertEqual(p.blocks[0].card_overrides['0']['text'],'Manual')
        self.assertEqual((p.settings.width,p.settings.height,p.settings.insert_frequency),(1280,720,'none'))

    def test_owner(self):
        from hockey_editor.football_schedule import disagreement
        from hockey_editor.football_scenes import scenes
        for heard in ('Nasaf 5-o‘rinda, Buxoro 3-o‘rinda.', 'Nasaf 35 ochko, Buxoro 41 ochko.'):
            with self.subTest(heard=heard):
                self.assertFalse(any(c.visual.get('feature')=='table' for c in scenes(
                    self.block,[Line(heard,0,7,recognized=heard)],[])))
                self.assertTrue(disagreement({'title':self.block.title},heard,self.block.script))

    def test_fourth_match(self):
        from hockey_editor.shorts import parse_script
        s="Bugungi o'yinlar.\n"+'\n'.join(t+" o'yin — Arsenal va Chelsea.\nBugun o'yin bor."
            for t in ['Birinchi','Ikkinchi','Uchinchi',"To'rtinchi",'Beshinchi'])+"\nDemak: yakun."
        self.assertEqual(len(parse_script(s)[1]),5)

    def video(self,path,color):
        run(['-f','lavfi','-i',f'color=c={color}:s=320x180:r=30:d=2','-f','lavfi','-i',
             'sine=frequency=300:duration=2','-c:v','libx264','-c:a','aac',path])

    def test_sidecar_guard(self):
        self.video(self.a,'red')
        for suffix in ('.srt','.timing.json','.partial.mp4'):
            with self.subTest(suffix=suffix):
                target=self.root/(suffix[1:]+'.mp4')
                side=target.with_suffix(suffix)
                side.write_bytes(b'old')
                with self.assertRaises(ValueError):self.engine.render(self.plan,target,True)
                self.assertEqual(side.read_bytes(),b'old')
                self.assertFalse(target.exists())

    def test_base_roundtrip(self):
        from PIL import Image
        self.video(self.a,'red')
        self.video(self.b,'blue')
        for index,multi in enumerate((False,True,False)):
            target=self.root/f'result{index}.mp4'
            self.plan.media=[dict(path=self.b,start=0,end=2,rotation=0,kind='host')] if multi else []
            self.engine.render(self.plan,target,True)
            run(['-y','-i',target,'-frames:v','1',self.root/'frame.png'])
            with Image.open(self.root/'frame.png') as frame:
                r,_,b=frame.convert('RGB').getpixel((10,10))
                self.assertEqual(r>b,not multi)

    def test_require_approval(self):
        from hockey_editor.review import require_approval
        self.plan.review_items=[{'status':'pending'}]
        with self.assertRaises(ValueError):require_approval(self.p,self.plan,0)
        self.plan.review_items[0]['status']='accepted'
        require_approval(self.p,self.plan,0)

    def test_late_collision_rolls_back_own_sidecar(self):
        from hockey_editor.engine import publish_export
        cache=self.engine.cache
        target=self.root/'late.mp4'
        for name in ('timing.srt','edit-plan.json'):(cache/name).write_text('new')
        target.with_suffix('.timing.json').write_text('old')
        with self.assertRaises(FileExistsError):publish_export(self.root/'temp',target,cache)
        self.assertFalse(target.with_suffix('.srt').exists())
        self.assertEqual(target.with_suffix('.timing.json').read_text(),'old')

    def test_different_script_does_not_restore_edits(self):
        self.block.card_overrides={'0':'manual'}
        with patch('hockey_editor.profiles.load_materials'):
            profiles.apply_profile(self.p,'uz_football_shorts')
            self.block.script='Another episode'
            profiles.apply_profile(self.p,'uz_football')
        self.assertFalse(self.block.card_overrides)

    def test_warm_general_editor_never_loads_model(self):
        from hockey_editor import ai_editor,local_ai
        from hockey_editor.timeline import Card
        self.plan.lines[0].recognized='Команда не проиграет.'
        self.plan.cards=[Card(0,2,'ПРОГНОЗ','Прогноз')]
        with patch.object(local_ai,'Session') as make,patch.object(local_ai,'enabled',return_value=True),patch(
                'hockey_editor.framing.forecast_text',return_value=self.plan.lines[0].recognized):
            session=make.return_value
            session.spec={'sha':'test'}
            session.config={'context':2048}
            session.__enter__.return_value=session
            session.request.return_value={'choices':[{'message':{'content':'{"role":"prediction"}'}}]}
            session.judge.return_value=dict(verdict='equivalent',reason='ok')
            for _ in range(2):
                self.assertTrue(ai_editor.analyze(self.plan,Block(script='test'),self.root,threading.Event(),print))
            self.assertEqual(session.__enter__.call_count,1)
            self.assertEqual(session.judge.call_count,1)

    def test_zooms_through_closing_minutes(self):
        from hockey_editor.football_motion import camera
        self.plan.duration=180
        windows=camera(self.plan,'uz_football')
        self.assertGreaterEqual(len(windows),22)
        self.assertGreater(windows[-1][-1],172)
        self.assertTrue(all(b[0]-a[-1]>=1.59 for a,b in zip(windows,windows[1:])))

    def test_frequency_requires_two_matching_sources_and_owner(self):
        from hockey_editor.football_angles import frequency
        from hockey_editor.football_motion import frame,fullscreen
        from hockey_editor.uz_football_facts import editorial,enrich
        from hockey_editor.graphics import block_teams
        teams=block_teams(self.block.title)
        for ending in ('gol urdi','gol o‘tkazmadi'):
            said='Nasaf so‘nggi 8 o‘yinning 5 tasida '+ending+'.'
            line=Line(said,0,6,recognized=said)
            self.block.script=said
            def cards():
                result=editorial(enrich(self.block,[line],[]),self.block,[line])
                return [c for c in result if c.visual.get('feature')=='frequency']
            c,=cards()
            self.assertTrue(fullscreen(c))
            self.assertEqual(frame(c).size,(1280,720))
            self.assertEqual(c.visual['details']['scored'],ending=='gol urdi')
            for bad in (said.replace('Nasaf','Buxoro'),said.replace('5','4'),said.replace('8','7')):
                self.block.script=bad
                self.assertFalse(cards())
            self.assertIsNone(frequency(said.replace('5','9'),teams))
            self.assertIsNone(frequency('Agar '+said,teams))

    def test_speech_memory_budget_and_unload(self):
        with patch('hockey_editor.ai_config.free_memory',return_value=1024**3),patch(
                'hockey_editor.speech_cache.cpu_threads',return_value=7),patch(
                'hockey_editor.speech_cache.preferred_device',return_value=('cpu','int8')),patch(
                'faster_whisper.WhisperModel') as create:
            self.assertEqual(speech_cache.with_model('test',lambda _: 42,lambda _:None),42)
            self.assertEqual(create.call_args.kwargs['cpu_threads'],2)
            create.return_value.model.unload_model.assert_called_once()

    def test_conflicting_metrics_cannot_return_as_side_cards(self):
        from hockey_editor.uz_football_facts import editorial,enrich
        from hockey_editor.football_angles import duel
        for heard in ('Nasaf 5-o‘rinda, Buxoro 3-o‘rinda.', 'Nasaf 35 ochko, Buxoro 41 ochko.'):
            with self.subTest(heard=heard):
                lines=[Line(heard,0,6,recognized=heard)]
                cards=editorial(enrich(self.block,lines,[]),self.block,lines)
                self.assertTrue(cards)
                self.assertTrue(all(c.review_reason and not c.visual['metrics'] for c in cards))
                self.assertFalse(duel(self.block,heard))

    def test_spoken_fraction_preserves_scope(self):
        from hockey_editor.uz_football_facts import editorial,enrich
        from hockey_editor.football_story import facts,GA
        text='Nasaf so‘nggi sakkiz o‘yinning beshtasida gol o‘tkazmadi.'
        self.assertNotIn(dict(value='0',label=GA),facts(text,'TAHLIL'))
        lines=[Line(text,0,6,recognized=text)]
        self.block.script='Nasaf so‘nggi 8 o‘yinning 5 tasida gol o‘tkazmadi.'
        card,=editorial(enrich(self.block,lines,[]),self.block,lines)
        self.assertEqual(card.visual.get('feature'),'frequency')
        self.block.script=self.block.script.replace('5','4')
        card,=editorial(enrich(self.block,lines,[]),self.block,lines)
        self.assertTrue(card.review_reason)
        self.assertFalse(card.visual['metrics'])
