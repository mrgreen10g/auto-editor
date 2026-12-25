"""Real export regression: informational panels + quiet accents + unchanged length."""
import sys,tempfile,threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hockey_editor.model import Project,Block,Settings
from hockey_editor.timeline import Line,Plan
from hockey_editor.football_facts import enrich
from hockey_editor.media import run,probe
from hockey_editor.engine import Engine

def check(profile='ru_football'):
 with tempfile.TemporaryDirectory() as tmp:
  root=Path(tmp);source=root/'source.mp4'
  run(['-y','-f','lavfi','-i','color=c=gray:s=1280x720:r=30:d=4','-f','lavfi','-i','sine=frequency=220:sample_rate=48000:duration=4','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',source])
  text='Команда владела мячом пятьдесят четыре процента времени.';block=Block(script=text,sport='football')
  if 'combat' in profile:
   text='Боец одержал восемнадцать побед и потерпел четыре поражения.';block=Block(script=text,sport='combat')
  if profile.startswith('uz_'):
   text="Jangchi o'n sakkizta g'alaba va to'rtta mag'lubiyatga ega.";block=Block(script=text,sport='combat',language='uz')
  project=Project(host=str(source),profile=profile,blocks=[block],settings=Settings(auto_rotate=False,color=False,denoise=False,zoom=False,wobble=False))
  if profile.endswith('_shorts'):project.settings.width=720;project.settings.height=1280
  lines=[Line(text,.5,3.8)];cards=enrich(block,lines,[])
  if 'combat' in profile:
   from hockey_editor.combat_facts import enrich as combat_enrich
   if profile.startswith('uz_'):
    from hockey_editor.uz_combat_facts import enrich as combat_enrich
   cards=combat_enrich(block,lines,[])
  if profile.endswith('_shorts'):
   from hockey_editor.shorts_cta import cards as cta_cards
   cards[0].end=2
   if profile.startswith('uz_'):
    cards+=cta_cards([Line('Prognozlarim to‘liq tahlilda! Shu Shorts ostidagi bog‘langan videoni bosing!',2,3.9)],4)
   else:cards+=cta_cards([Line('Мои прогнозы на эти матчи — в полном разборе. Жми на видео под этим роликом!',2,3.9)],4)
  plan=Plan(0,4,[(0,4)],lines,[],cards,[],4,rotation=0)
  cache=root/'cache';out=root/'result.mp4';Engine(project,0,cache,threading.Event()).render(plan,out,draft=True)
  info=probe(out);assert info['audio'] and abs(info['duration']-4)<.1,info
  graph=(cache/'final-filter.txt').read_text();assert '[fxaudio]' in graph and 'overlay=' in graph
  print('INFORMATIONAL EXPORT OK')

def check_uz_motion(presenter):
 from hockey_editor.uz_football_facts import enrich as uz_enrich,editorial
 from hockey_editor.timeline import Card
 from hockey_editor.live_cards import LiveCards
 from PIL import Image,ImageChops
 with tempfile.TemporaryDirectory() as tmp:
  root=Path(tmp);source=root/'source.mp4'
  run(['-y','-f','lavfi','-i','color=c=gray:s=1280x720:r=30:d=8','-f','lavfi','-i','sine=frequency=220:sample_rate=48000:duration=8','-c:v','libx264','-threads','2','-pix_fmt','yuv420p','-c:a','aac',source])
  texts=["Portugaliya ketma-ket 5 g'alaba qozongan.","Uels 9 ochko olgan."]
  block=Block(title='Portugaliya — Uels',script=' '.join(texts),sport='football',language='uz')
  p=Project(host=str(source),profile='uz_football',presenter=presenter,blocks=[block],settings=Settings(auto_rotate=False,color=False,denoise=False,zoom=False,wobble=False))
  lines=[Line(texts[0],.4,3.8),Line(texts[1],4.2,7.8)]
  cards=editorial(uz_enrich(block,lines,[]),block)
  assert len(cards)==2 and cards[0].visual['layout']=='full' and cards[1].visual['layout']=='side'
  plan=Plan(0,8,[(0,8)],lines,[],cards,[],8)
  small=Card(.4,3.8,'ИНФОРМАЦИЯ','SHOULD NOT APPEAR');plan.cards.append(small)
  out=root/'result.mp4';Engine(p,0,root/'cache',threading.Event()).render(plan,out,draft=True)
  assert abs(probe(out)['duration']-8)<.1
  build=Path('build');build.mkdir(exist_ok=True)
  live=LiveCards(p,root/'live')
  for t,label in [(1.5,'full'),(5.5,'side'),(7.6,'exit')]:
   png=build/f'football-{presenter}-{label}.png'
   run(['-y','-ss',t,'-i',out,'-frames:v','1',png])
   with Image.open(png) as im:rendered=im.convert('RGB')
   preview=live.compose(Image.new('RGB',rendered.size,(128,128,128)),t,plan)
   # Compare graphics areas with export after animation completes. Compression
   # is lossy, so measure mean pixel error rather than exact equality.
   sx,sy=rendered.width/1280,rendered.height/720
   box=(0,0,rendered.width,rendered.height) if label=='full' else tuple(round(v*s) for v,s in zip((38,80,540,450),(sx,sy,sx,sy)))
   from PIL import ImageStat
   error=sum(ImageStat.Stat(ImageChops.difference(rendered.crop(box),preview.crop(box))).mean)/3
   assert error<12,(presenter,label,error)
  print('UZ FOOTBALL PREVIEW/EXPORT OK',presenter)

def check_director_chart(presenter,text,kind):
 from dataclasses import asdict
 from PIL import Image,ImageChops,ImageStat
 from hockey_editor.football_editorial import decorate
 from hockey_editor.football_planner import sections
 from hockey_editor.football_schedule import inputs,schedule,commit
 from hockey_editor.live_cards import LiveCards
 from hockey_editor.timeline import Card
 from hockey_editor.uz_football_facts import visual
 with tempfile.TemporaryDirectory() as tmp:
  root=Path(tmp);source=root/'source.mp4'
  run(['-y','-f','lavfi','-i','color=c=gray:s=1280x720:r=30:d=5','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','5','-c:v','libx264','-threads','2','-pix_fmt','yuv420p','-c:a','aac',source])
  block=Block('Atlas — Meridian',language='uz',sport='football',script=text)
  p=Project(host=str(source),profile='uz_football',presenter=presenter,blocks=[block],settings=Settings(auto_rotate=False,color=False,denoise=False,zoom=False,wobble=False))
  line=Line(text,.5,4,recognized=text)
  v=visual(text,'JAMOA FORMASI')
  card=decorate([Card(.5,4,'JAMOA FORMASI',v['source'],line=0,visual=v)],block,[line])[0]
  card.review_id='demo'
  t=Plan(0,5,[(0,5)],[line],[],[card],[],5,edit_baseline={'cards':[asdict(card)],'inserts':[]})
  parts=sections(p,t,0)
  options,clips=inputs(p,t,parts)
  t,changed=schedule(p,t,parts,options,clips,{0:dict(role='analysis',ref=-1,show='full',focus='')},{},{})
  commit(t,changed)
  assert t.cards[0].visual.get('director_feature')==kind
  build=Path('build');build.mkdir(exist_ok=True)
  out=build/f'football-chart-{kind}.mp4'
  Engine(p,0,root/'cache',threading.Event()).render(t,out,draft=True)
  info=probe(out)
  assert info['audio'] and abs(info['duration']-5)<.1
  live=LiveCards(p,root/'live')
  for at in (.8,2,3.8):
   png=root/'rendered.png'
   run(['-y','-ss',at,'-i',out,'-frames:v','1',png])
   with Image.open(png) as im:frame=im.convert('RGB')
   preview=live.compose(Image.new('RGB',frame.size,(128,128,128)),at,t)
   error=sum(ImageStat.Stat(ImageChops.difference(frame,preview)).mean)/3
   assert error<12,(presenter,kind,at,error)
  print('UZ DIRECTOR CHART OK',presenter,kind)

if __name__=='__main__':
 check()
 check('ru_football_shorts')

 check('ru_combat')
 check('ru_combat_shorts')

 check('uz_combat')
 check('uz_combat_shorts')
 check_uz_motion('sardor')
 check_uz_motion('said')
 check_director_chart('sardor','Atlas 10 ta uchrashuvda 6 ta g‘alaba, 3 ta durang va 1 ta mag‘lubiyat.','form')
 check_director_chart('said','Atlas 8 ta gol urdi va 3 ta gol o‘tkazdi.','goals')
