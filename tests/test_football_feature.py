"""Approved charts reuse the checked card in the live editor and renderer."""
import copy
from dataclasses import asdict
from pathlib import Path
import tempfile
import unittest

from PIL import Image,ImageChops

from hockey_editor.football_editorial import decorate
from hockey_editor.football_feature import offer,apply_feature
from hockey_editor.football_motion import frame,sequence
from hockey_editor.football_planner import sections
from hockey_editor.football_schedule import commit,inputs,schedule,styling
from hockey_editor.live_cards import LiveCards
from hockey_editor.model import Block,Project
from hockey_editor.timeline import Card,Line,Plan,Insert
from hockey_editor.uz_football_facts import visual


FORM='Atlas 10 ta uchrashuvda 6 ta g‘alaba, 3 ta durang va 1 ta mag‘lubiyat.'
GOALS='Atlas 8 ta gol urdi va 3 ta gol o‘tkazdi.'


def sample(text=FORM):
    b=Block('Atlas — Meridian',language='uz',sport='football',script=text)
    p=Project(profile='uz_football',blocks=[b])
    line=Line(text,.5,4,recognized=text)
    v=visual(text,'JAMOA FORMASI')
    c=Card(.5,4,'JAMOA FORMASI',v['source'],line=0,visual=v)
    c=decorate([c],b,[line])[0]
    c.review_id='original'
    plan=Plan(0,5,[(0,5)],[line],[],[c],[],5,edit_baseline={'cards':[asdict(c)],'inserts':[]})
    return p,plan,sections(p,plan,0)[0],c


class DirectorChartTests(unittest.TestCase):
    def test_only_authorized_full_screen_choice_renders_a_chart(self):
        project,plan,part,card=sample()
        def direct(action,review=None):
            options,clips=inputs(project,plan,[part])
            choice={0:dict(role='analysis',show=action,focus='',ref=-1)}
            out,touched=schedule(project,plan,[part],options,clips,choice,review or {},{})
            self.assertNotIn('director_feature',card.visual)
            if out.lines[0].direction.get('feature'):
                self.assertIn(card.review_id,touched)
            return out.cards[0].visual.get('director_feature')
        self.assertEqual(direct('full'),'form')
        for action in ['side','none','hold']:
            self.assertIsNone(direct(action))
        self.assertIsNone(direct('full',{0:dict(show='check')}))
        card.offset_x=1
        self.assertIsNone(direct('full'))

    def test_selectable_form_preserves_facts_and_uses_same_artwork_in_preview_and_export(self):
        p,t,part,c=sample()
        old=copy.deepcopy(c)
        self.assertIn('full',offer(t,part,0))
        self.assertEqual(old,c)
        self.assertTrue(apply_feature(t,part,0,c))
        self.assertFalse(apply_feature(t,part,0,c))
        self.assertEqual(c.visual['director_feature'],'form')
        restored=Plan.from_dict(t.to_dict())
        final=frame(restored.cards[0])
        self.assertNotEqual(final.tobytes(),frame(old).tobytes())
        self.assertNotEqual(final.tobytes(),frame(c,.2).tobytes())
        with tempfile.TemporaryDirectory() as k:
            path=sequence(c,Path(k))
            with Image.open(path/'11.png') as im:
                self.assertEqual(im.size,(1280,720))
                preview=LiveCards(p,Path(k)/'live').compose(Image.new('RGB',im.size),2,restored)
                self.assertIsNone(ImageChops.difference(im.convert('RGB'),preview).getbbox())
        self.assertEqual(c.visual.pop('director_feature'),'form')
        self.assertEqual(old,c)

    def test_goals_stay_side_until_fullscreen_authorized(self):
        p,t,part,c=sample(GOALS)
        c.visual['layout']='side'
        t.edit_baseline['cards']=[asdict(c)]
        self.assertIn('goals',offer(t,part,0))
        self.assertFalse(apply_feature(t,part,0,c))
        styling(t,c,'full','',{})
        self.assertTrue(apply_feature(t,part,0,c))
        self.assertEqual(c.visual['director_feature'],'goals')
        self.assertEqual(frame(c).size,(1280,720))
        commit(t,{c.review_id:c})
        self.assertFalse(offer(t,part,0))
        self.assertFalse(apply_feature(t,part,0,c))

    def test_no_joining_two_sentences_or_replacing_uncertain_numbers(self):
        _,t,part,c=sample()
        for other in ['',FORM.replace('6 ta','8 ta'),FORM.replace('Atlas','Meridian'),
                      FORM.replace(', 3 ta','. 3 ta'),FORM.replace('10 ta','11 ta')]:
            with self.subTest(script=other):
                part['block'].script=other
                self.assertFalse(offer(t,part,0))
        part['block'].script=FORM
        for spoken in ['',FORM.replace('Atlas','Meridian'),FORM.replace('1 ta','4 ta'),
                       'Agar '+FORM,FORM+' Meridian 2 ta g‘alaba.',FORM.replace(', 3 ta','. 3 ta')]:
            t.lines[0].recognized=spoken
            self.assertFalse(apply_feature(t,part,0,c))
        self.assertNotIn('director_feature',c.visual)

    def test_script_total_can_disprove_an_incomplete_recording(self):
        _,t,part,c=sample(FORM.replace('10 ta uchrashuvda ',''))
        self.assertTrue(offer(t,part,0))
        part['block'].script=FORM.replace('10 ta','9 ta')
        self.assertFalse(apply_feature(t,part,0,c))

    def test_skip_manual_layout_override_and_isolated_sections(self):
        _,t,part,c=sample()
        c.visual['layout']='side'
        self.assertFalse(offer(t,part,0))
        c.visual['layout']='full'
        part['block'].card_overrides['0']=c.text
        self.assertFalse(apply_feature(t,part,0,c))
        part['block'].card_overrides.clear()
        part['isolated']=True
        self.assertFalse(apply_feature(t,part,0,c))
        self.assertNotIn('director_feature',c.visual)

    def test_scheduling_revalidates_current_card_and_free_space(self):
        _,t,part,c=sample()
        self.assertTrue(offer(t,part,0))
        c.offset_y=4
        self.assertFalse(apply_feature(t,part,0,c))
        c.offset_y=0
        t.inserts=[Insert('game',2,3,0,'clip')]
        self.assertFalse(apply_feature(t,part,0,c))
        t.inserts=[]
        t.review_items=[dict(id=c.review_id,status='pending')]
        self.assertFalse(offer(t,part,0))
        t.review_items[0]['status']='accepted'
        self.assertFalse(apply_feature(t,part,0,c))
        t.review_items=[]
        t.edit_baseline={}
        self.assertFalse(offer(t,part,0))
