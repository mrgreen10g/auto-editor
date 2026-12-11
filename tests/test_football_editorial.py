import copy
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from hockey_editor.model import Block,Project
from hockey_editor.timeline import Card,Line,Plan,Insert
from hockey_editor.uz_football_facts import enrich,editorial,visual
from hockey_editor.football_editorial import restore,concise,REVISION
from hockey_editor.card_schedule import exclusive


class FootballEditorialTests(unittest.TestCase):
    def setUp(self):
        self.b=Block(title='Chili — Kolumbiya',language='uz',sport='football')
        self.p=Project(profile='uz_football',blocks=[self.b])

    def plan(self,texts):
        lines=[Line(t,i*5,i*5+4,review_id=f'{self.b.uid}:line:{i}') for i,t in enumerate(texts)]
        duration=len(lines)*5
        return Plan(0,duration,[(0,duration)],lines,[],[],[],duration)

    def test_information_survives_without_number_or_exact_team_name(self):
        texts=["Murabbiy yangi avlod vakillariga imkoniyat beradi.",
               "Chili tarkibida tajribali futbolchilar yo'q.",
               "Jamoa 9 ochko olgan.",
               "Kolumbiyasi to'p nazoratini qo'lga olib, qanotlardan hujum qiladi.",
               "Himoyada tartibni saqlash va tezkor qarshi hujumga o'tish muhim."]
        plan=self.plan(texts);before=enrich(self.b,plan.lines,[])
        after,omitted=exclusive(editorial(before,self.b))
        self.assertEqual(len(before),len(texts));self.assertEqual({c.line for c in after},set(range(len(texts))))
        self.assertFalse(omitted);self.assertTrue(all(c.visual['design'] for c in after))
        self.assertEqual([c.text for c in before],texts)

    def test_aliases_and_no_stale_owner_inheritance(self):
        b=Block(title='Liverpul — Chelsea',language='uz',sport='football')
        plan=self.plan(['Liverpool 14 ta gol urgan.','Jamoa 7 ochko olgan.','Chelsea qarshi hujum qiladi.'])
        cards=editorial(enrich(b,plan.lines,[]),b)
        self.assertEqual(cards[0].visual['subject'],'Liverpul')
        self.assertEqual(cards[1].visual['subject'],'')
        self.assertEqual(cards[2].visual['subject'],'')

    def test_hypothetical_and_corrupted_numbers_not_charted(self):
        self.assertFalse(visual("Agar jamoa 3 marta yutgan bo'lsa, vaziyat o'zgarishi mumkin.",'JAMOA FORMASI')['metrics'])
        self.assertFalse(visual('Jamoa 10 1 ta gol urgan.','HUJUM VA HIMOYA')['metrics'])
        cards=editorial(enrich(self.b,self.plan(["Agar Chili 3 gol ursa, g'alaba qozonishi mumkin."]).lines,[]),self.b)
        self.assertEqual(len(cards),1);self.assertFalse(cards[0].visual['metrics'])
        self.assertIn('mumkin',cards[0].visual['summary'])

    def test_full_source_is_preserved_and_display_is_bounded(self):
        text="Chili tarkibidagi futbolchilar " + 'muhim '*40 + "o'yinda qatnashmaydi."
        plan=self.plan([text]);cards=editorial(enrich(self.b,plan.lines,[]),self.b)
        self.assertEqual(cards[0].text,text);self.assertLessEqual(len(cards[0].visual['summary']),110)
        self.assertTrue(cards[0].review_reason)
        short="Chili g'alaba qozona olmagan."
        self.assertEqual(concise(short),(short,False))

    def test_migration_preserves_manual_changes_deletions_and_video_cuts(self):
        plan=self.plan(['Chili 5 gol urgan.','Kolumbiya 9 ochko olgan.','Jamoa yuqori pressing qiladi.','Himoyada tartib muhim.'])
        plan.cards=enrich(self.b,plan.lines[:2],[])
        for i,c in enumerate(plan.cards):c.review_id=f'old-{i}'
        plan.edit_baseline={'cards':[asdict(c) for c in plan.cards],'inserts':[]}
        plan.cards.pop(0)  # Intentional deletion must not be resurrected.
        plan.cards[0].text='MANUAL';plan.cards[0].offset_x=51
        plan.video_cuts=[2,7];plan.inserts=[Insert('game.mp4',2,4,0,'game')]
        immutable=copy.deepcopy((plan.keep,plan.lines,plan.inserts,plan.video_cuts))
        restore(plan,self.p,self.b)
        self.assertFalse(any(c.line==0 for c in plan.cards));self.assertEqual(plan.cards[0].text,'MANUAL')
        self.assertEqual(plan.cards[0].offset_x,51);self.assertEqual({c.line for c in plan.cards},{1,2,3})
        self.assertEqual((plan.keep,plan.lines,plan.inserts,plan.video_cuts),immutable)
        snapshot=plan.to_dict();restore(plan,self.p,self.b);self.assertEqual(snapshot,plan.to_dict())

    def test_migration_refreshes_only_unchanged_automatic_cards(self):
        plan=self.plan(['Chili 5 gol urgan.','Himoyada tartib muhim.'])
        plan.cards=enrich(self.b,plan.lines[:1],[]);plan.cards[0].review_id='old'
        plan.edit_baseline={'cards':[asdict(c) for c in plan.cards],'inserts':[]}
        restore(plan,self.p,self.b)
        self.assertEqual(len(plan.cards),2);self.assertEqual(plan.football_cards_revision,REVISION)
        self.assertEqual(len(plan.edit_baseline['cards']),2)

    def test_existing_untracked_card_keeps_priority(self):
        plan=self.plan(['Chili 5 gol urgan.','Himoyada tartib muhim.'])
        custom=Card(0,7,'MANUAL','MY CARD',offset_x=99)
        plan.cards=[custom];restore(plan,self.p,self.b)
        self.assertEqual(plan.cards[0],custom)
        self.assertTrue(all(c.start>=7 for c in plan.cards[1:]))

    def test_deleting_one_of_two_panels_does_not_remove_the_other(self):
        plan=self.plan(['Chili 5 gol urgan.'])
        c=enrich(self.b,plan.lines,[])[0];c.review_id='left'
        other=copy.deepcopy(c);other.review_id='right'
        plan.edit_baseline={'cards':[asdict(c),asdict(other)]}
        plan.cards=[other];restore(plan,self.p,self.b)
        self.assertEqual(plan.cards,[other])

    def test_legacy_plan_without_lines_is_not_destroyed(self):
        plan=Plan(0,5,[(0,5)],[],[],[Card(0,4,'X','Y')],[],5)
        old=plan.to_dict();restore(plan,self.p,self.b);self.assertEqual(plan.to_dict(),old)

    def test_saved_plan_and_episode_repair_for_both_presenters(self):
        from hockey_editor.editing import store_plan,saved_plan
        from hockey_editor.episode import combine,store_episode,saved_episode
        for presenter in ('sardor','said'):
            p=copy.deepcopy(self.p);p.presenter=presenter
            plan=self.plan(['Chili 5 gol urgan.','Himoyada tartib muhim.'])
            store_plan(p,0,plan)
            fixed=saved_plan(p,0);self.assertEqual(len(fixed.cards),2)
            joined=combine(p,[plan]);p.whole_episode=True;store_episode(p,joined)
            fixed=saved_episode(p);self.assertEqual(len(fixed.cards),2)
            store_episode(p,fixed)
            self.assertEqual(saved_episode(p).to_dict(),fixed.to_dict())
            self.assertEqual(saved_plan(p,0).football_cards_revision,REVISION)

    def test_off_and_other_profiles_are_untouched(self):
        plan=self.plan(['Chili 5 gol urgan.']);original=plan.to_dict()
        self.p.settings.informative_cards=False;restore(plan,self.p,self.b)
        self.assertEqual(original,plan.to_dict())
        self.p.settings.informative_cards=True;self.p.profile='uz_football_shorts';restore(plan,self.p,self.b)
        self.assertEqual(original,plan.to_dict())

    def test_side_and_fullscreen_animation_and_mini_artwork(self):
        from hockey_editor.football_motion import frame,hidden,sheet
        b=Block(title='Portugaliya — Uels')
        texts=["Portugaliya ketma-ket 5 g'alaba qozongan.",'Jamoa yuqori pressing qiladi.']
        cards=editorial(enrich(b,self.plan(texts).lines,[]),b)
        self.assertEqual(cards[0].visual['layout'],'full')
        self.assertEqual(cards[1].visual['layout'],'side')
        for c in cards:self.assertNotEqual(frame(c,0).tobytes(),frame(c,1).tobytes())
        self.assertTrue(hidden(Card(0,4,'TG','TG',asset='tg.mp4'),1,cards))
        with tempfile.TemporaryDirectory() as d:
            from PIL import Image
            for i,c in enumerate(cards):
                path=Path(d)/f'{i}.png';w,h=sheet(c,path)
                with Image.open(path) as im:self.assertEqual(im.size,(w//2*4,h//2*3))
