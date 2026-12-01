import unittest,tempfile
from pathlib import Path
from PIL import Image
from hockey_editor.uz_combat_facts import digits,classify,visual,enrich
from hockey_editor.model import Block,Project
from hockey_editor.timeline import Line,Card
from hockey_editor.graphics import card_image
from hockey_editor.uz_structure import parse
from hockey_editor.shorts_cta import cards,outro_start,spoken_outro_start
from hockey_editor.shorts import finish_cards
from hockey_editor.script_sections import repair_premature_outro
END="""Qo‘shimcha sport prognozlarim faqat Telegramda!
Havola tavsifda — obuna bo‘lib qo‘ying!
Men ikkala uchrashuvni ham batafsil tahlil qildim!
Jamoalarning so‘nggi natijalari va ikkita prognozim — to‘liq tahlilda!
Shu Shorts ostidagi bog‘langan videoni bosing va prognozlarimni bilib oling!"""
class UzbekCombatInformationTests(unittest.TestCase):
 def test_record_time_subtype_and_suffix(self):
  text="Uning rekordi — o'n to'qqizta g'alaba va bitta mag'lubiyat."
  self.assertEqual([(m['value'],m['label']) for m in visual(text,classify(text))['metrics']],[('19','G‘alaba'),('1','Mag‘lubiyat')])
  self.assertEqual(visual('Ikki daqiqa qirq ikki soniya!','JANG DAVOMIYLIGI')['metrics'],[dict(value='2:42',label='Vaqt')])
  self.assertEqual(visual('13 ta nokautli g‘alaba bor.','REKORD VA NATIJALAR')['metrics'],[dict(value='13',label='KO')])
  self.assertEqual(digits('sakkiztasini sabmishen orqali'),'8 tasini sabmishen orqali')
  self.assertEqual(digits('to‘rt butun o‘ndan besh zarba'),'4,5 zarba')
 def test_categories_and_conditions(self):
  for t in ['Bo‘ynidagi jarohati sabab operatsiya o‘tkazgan.','Tayyorgarlik lageri tugadi.','Bo‘yi 180 santimetr.','Qo‘l uzunligi 190 sm.','Vazni 70,3 kilogramm.','Bir daqiqada 4,5 zarba beradi.','Teykdaun himoyasi 80 foiz.','Nol mag‘lubiyat!']:
   self.assertTrue(classify(t),t)
  self.assertEqual(visual('Teykdaun himoyasi 80 foiz.','ZARBA STATISTIKASI')['metrics'],[dict(value='80%',label='Teykdaun himoyasi')])
  for t in ['Agar jang uch raund davom etsa, g‘alaba qozonishi mumkin.','Sportda yuz foiz kafolat yo‘q.','So‘nggi ikki jangida g‘alaba qozona olmagan.']:
   self.assertFalse(visual(t,classify(t))['metrics'])
  for t in ['Mening tanlovim — Horiguchi g‘alabasi!','Horiguchi g‘alaba qozonadimi?']:self.assertFalse(classify(t))
 def test_manual_edits_and_forecasts_survive(self):
  b=Block(language='uz',sport='combat',card_overrides={'0':''});lines=[Line('19 ta g‘alaba!',0,3),Line('Mening tanlovim — Horiguchi g‘alabasi!',3,6)];c=Card(3,6,'ПРОГНОЗ','Horiguchi',1)
  self.assertEqual(enrich(b,lines,[c]),[c])
 def test_fight_artwork_and_manual_rebuild(self):
  text='Uning bo‘yi 180 santimetr.';c=Card(0,5,classify(text),text,visual=visual(text,classify(text)))
  with tempfile.TemporaryDirectory() as tmp:
   for profile in ['uz_combat','uz_combat_shorts']:
    p=Path(tmp)/(profile+'.png');x,y=card_image(c,p,profile=profile)
    with Image.open(p) as im:self.assertGreater(im.height,100);self.assertLess(sum(im.getpixel((0,0))[:3]),180);self.assertLessEqual(y+im.height,1280 if profile.endswith('_shorts') else 720)
   c.text='Uning bo‘yi 185 santimetr.';card_image(c,p,profile='uz_combat')
 def test_script_parsers_and_saved_project_outro(self):
  from hockey_editor.shorts import parse_script
  script="Assalomu alaykum!\nBirinchi o‘yin — Arsenal va Milan!\nArsenal 20 ochko olgan.\nAytgancha, Telegram kanalimda prognozlarim bor!\nHavola tavsifda!\nIkkinchi o‘yin — Inter va Roma!\nInter 25 ochko olgan.\n"+END
  for parser in [parse_script,lambda t:parse(t,'football')]:
   _,blocks,outro=parser(script);self.assertEqual(len(blocks),2);self.assertEqual(outro.script,END);self.assertIn('Telegram',blocks[0].script);self.assertNotIn('Telegram',blocks[-1].script)
  p=Project(profile='uz_football_shorts',blocks=[Block(script='Inter 25 ochko olgan.\n'+END)],outro=Block(kind='outro',language='uz'))
  self.assertTrue(repair_premature_outro(p));self.assertEqual(p.outro.script,END);self.assertFalse(repair_premature_outro(p))
 def test_pointer_both_sports_and_telegram_exclusion(self):
  lines=[Line(t,i*3,(i+1)*3) for i,t in enumerate(END.splitlines()[2:])]
  for sport in ['football','combat']:
   b=Block(kind='outro',language='uz',sport=sport,script='\n'.join(l.text for l in lines));p=Project(profile='uz_'+sport+'_shorts',outro=b)
   result,_=finish_cards(p,b,lines,[],[],9);self.assertEqual(len(result),1);self.assertEqual(result[0].title,'ПОЛНЫЙ РАЗБОР');self.assertEqual((result[0].start,result[0].end),(0,9))
   with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/'cta.png';x,y=card_image(result[0],path,profile=p.profile)
    with Image.open(path) as im:self.assertEqual(im.size,(608,256));self.assertLessEqual(y+im.height,1100)
  self.assertIsNone(outro_start(['Telegram kanalimga obuna bo‘ling!']));self.assertEqual(cards([Line('Telegram kanalimga obuna bo‘ling!',0,3)],3),[])
 def test_combat_parser_cta_and_editorial_headings(self):
  from hockey_editor.combat_shorts import parse_script
  _,blocks,outro=parse_script('Assalomu alaykum!\nBirinchi jang — Petr Yan va Merab Dvalishvili!\nPetr Yan 20 ta g‘alaba qozongan.\n'+END)
  self.assertEqual(len(blocks),1);self.assertEqual(outro.script,END)
  text="Assalomu alaykum!\nBIRINCHI JANG — KYOJI HORIGUCHI VA ASU ALMABAYEV\nBirinchi jang — Kyoji Horiguchi va Asu Almabayev!\nKYOJI HORIGUCHI — YAPONIYALIK TAJRIBA\nHoriguchi 36 ta g'alabaga erishgan.\nASOSIY FARQ — MASOFA\nIKKINCHI JANG — DAN HOOKER VA BRIAN ORTEGA\nIkkinchi jang — Dan Hooker va Brian Ortega!\nBRIAN ORTEGA — SABMISHEN USTASI\nOrtega sakkizta sabmishen bilan g'alaba qozongan.\nYAKUN\nXayr!"
  _,blocks,_=parse(text,'combat');self.assertEqual(len(blocks),2);self.assertIn('36',blocks[0].script)
 def test_spoken_outro_ignores_middle_telegram(self):
  from test_uz_speech import segment
  speech=[segment(5,9,'Telegram kanalimga obuna bo‘ling.'),segment(30,35,'Ikkinchi o‘yin Inter va Roma.'),segment(90,94,'Qo‘shimcha sport prognozlarim faqat Telegramda!'),segment(94,98,'Havola tavsifda obuna bo‘lib qo‘ying!'),segment(98,102,'Men ikkala uchrashuvni ham batafsil tahlil qildim!'),segment(102,108,'Shu Shorts ostidagi bog‘langan videoni bosing va prognozlarimni bilib oling!')]
  self.assertEqual(spoken_outro_start(speech,31,END),90)
 def test_low_confidence_number_needs_review(self):
  from hockey_editor.combat_cards import confidence
  text='19 ta g‘alaba!';data=visual(text,classify(text));c=Card(0,3,classify(text),data['source'],0,visual=data);b=Block(language='uz',sport='combat');p=Project(profile='uz_combat')
  l=Line(text,0,3,recognized=text,words=[dict(word='19',start=0,end=1,probability=.2)])
  self.assertTrue(confidence(c,l,b,p));l.words[0]['probability']=.98;self.assertEqual(confidence(c,l,b,p),'')
 def test_presenter_order_and_formats(self):
  from hockey_editor.profiles import SPEAKER_GROUPS,group_profiles
  self.assertEqual([label for _,label in SPEAKER_GROUPS],['Сардор лонг','Сардор шортс','Саид лонг','Саид шортс','Егор лонг','Егор шортс'])
  for key,_ in SPEAKER_GROUPS:self.assertIn('football',group_profiles(key)[0][0]);self.assertIn('combat',group_profiles(key)[1][0])

 def test_noisy_audio_closing_requires_script_and_heard_analysis(self):
  from test_uz_speech import segment
  speech=[segment(90,94,'Qo‘lishimcha sport prognozlarimiz faqat Telegramda.'),segment(94,101,'Bizda ikkala uchrashuvni ham analiz qilganmiz.'),segment(105,108,'O‘tib tomosha qiling.')]
  self.assertEqual(spoken_outro_start(speech,50,END),90)
  self.assertIsNone(spoken_outro_start(speech,50,'Telegramga obuna bo‘ling.'))
  lines=[Line('Bizda ikkala uchrashuvni ham analiz qilganmiz.',94,101),Line('O‘tib tomosha qiling.',105,108)]
  self.assertEqual([(c.start,c.end) for c in cards(lines,108,END)],[(94,108)])
