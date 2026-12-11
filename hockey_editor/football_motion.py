"""Deterministic football motion graphics shared by export and both previews."""
import copy,hashlib,json,math,re
from pathlib import Path
from PIL import Image,ImageDraw
FRAMES=12
FPS=15
VERSION='football-motion-1'
RENDER_VERSION='football-motion-render-2'

def active(card,profile):return profile=='uz_football' and card.visual.get('design')==VERSION and card.visual.get('source')==card.text

def fullscreen(card):return card.visual.get('layout')=='full' and card.visual.get('design')==VERSION and card.visual.get('source')==card.text

def position(card):
 x,y=(0,0) if fullscreen(card) else (856 if card.visual.get('side')=='right' else 24,110)
 return x+card.offset_x,y+card.offset_y

def frame(card,progress=1):
 from .graphics import font,wrap
 data=card.visual;full=fullscreen(card);w,h=(1280,720) if full else (400,340 if data.get('metrics') else 280)
 im=Image.new('RGBA',(w,h),(12,17,30,255) if full else (0,0,0,0));d=ImageDraw.Draw(im)
 accent='#c9f34a';red='#ff647c';white='#f3f6fa';muted='#a3afbf'
 if full:
  for x in range(-h,w,64):d.line((x,0,x+h,h),fill='#151f34',width=22)
 else:d.rounded_rectangle((0,0,w-1,h-1),18,fill=(12,17,30,248),outline='#31415d',width=2)
 margin=70 if full else 22
 d.rectangle((margin,28,margin+5,58),fill=accent)
 title=data.get('kind',card.title);d.text((margin+16,31),title,font=font(19 if full else 14,True),fill=accent)
 subject=data.get('subject','')
 for n,line in enumerate(wrap(d,subject,font(40 if full else 25,True),w-margin*2)[:2]):d.text((margin,78+n*(46 if full else 30)),line,font=font(40 if full else 25,True),fill=white)
 metrics=data.get('metrics',[])[:6 if full else 2];top=215 if full else (130 if subject else 80)
 count=max(1,len(metrics));gap=18 if full else 12;cell=(w-2*margin-gap*(count-1))//count
 if data.get('formation') and full:
  d.rounded_rectangle((70,210,1210,650),20,fill='#12382f',outline='#93b8a8',width=3)
  d.line((640,210,640,650),fill='#93b8a8',width=2);d.ellipse((570,360,710,500),outline='#93b8a8',width=2)
  formation=[1,*data['formation']]
  for col,n in enumerate(formation):
   for row in range(n):
    if progress<(col*.12+row*.03):continue
    x=180+col*290;y=230+(row+1)*390/(n+1);d.ellipse((x-17,y-17,x+17,y+17),fill=accent,outline=white,width=2)
  d.text((950,155),'-'.join(map(str,data['formation'])),font=font(36,True),fill=accent)
 def paragraph(text,y,height,size,bold=False):
  while size>12:
   rows=wrap(d,text,font(size,bold),w-margin*2)
   if len(rows)*(size+5)<=height:break
   size-=1
  for n,line in enumerate(rows):d.text((margin,y+n*(size+5)),line,font=font(size,bold),fill=white)
 if not metrics and not data.get('formation'):
  y=145 if subject else 85
  paragraph(data.get('summary') or data.get('headline',''),y,h-y-42,24,True)
  d.rectangle((margin,h-24,margin+(w-margin*2)*max(.01,min(1,progress)),h-21),fill=accent)
 for i,m in enumerate(metrics):
  x=margin+i*(cell+gap);y=top;reveal=max(0,min(1,(progress-i*.12)/.65));color=red if 'Mag‘lub' in m['label'] or 'O‘tkazilgan' in m['label'] else accent
  d.rounded_rectangle((x,y,x+cell,y+(260 if full else 130)),14,fill='#1d2940')
  size=82 if full else 44
  while size>15 and d.textlength(m['value'],font=font(size,True))>cell-24:size-=1
  d.text((x+12,y+18),m['value'],font=font(size,True),fill=color)
  for j,line in enumerate(wrap(d,m['label'],font(21 if full else 14,True),cell-24)[:2]):d.text((x+12,y+(120 if full else 72)+j*19),line,font=font(21 if full else 14,True),fill=white)
  # Percent bars have an explicit 0–100 scale; other metrics use an ornamental underline.
  value=m['value'];pct=float(value[:-1].replace(',','.'))/100 if re.fullmatch(r'\d+(?:[.,]\d+)?%',value) else None
  ratio=pct if pct is not None else 1
  if data.get('comparable') and all(re.fullmatch(r'\d+(?:[.,]\d+)?',m['value']) for m in metrics):
   values=[float(m['value'].replace(',','.')) for m in metrics];ratio=values[i]/max(1,max(values))
  width=(cell-24)*ratio*reveal
  yy=y+(225 if full else 115);d.rectangle((x+12,yy,x+cell-12,yy+5),fill='#34415a')
  if width:d.rectangle((x+12,yy,x+12+width,yy+5),fill=color)
 series=data.get('series')
 if data.get('summary') and (metrics or data.get('formation')):
  if full:paragraph(data['summary'],155,52,21)
  else:paragraph(data['summary'],top+142,h-top-156,17)
 if series and full:
  n=min(12,int(series['count']));y=545;size=44
  for i in range(n):
   x=margin+i*58;c=red if series['result']=='L' else accent
   if progress>i/max(1,n)*.8:
    d.rounded_rectangle((x,y,x+size,y+size),8,fill=c);d.text((x+13,y+8),series['result'],font=font(22,True),fill='#101827')
  d.text((margin,y+60),'KETMA-KET NATIJALAR',font=font(16,True),fill=muted)
 return im.resize((round(w*card.scale),round(h*card.scale)),Image.Resampling.LANCZOS) if card.scale!=1 else im

def sequence(card,cache):
 root=Path(cache)/RENDER_VERSION/hashlib.sha256(json.dumps([card.visual,card.scale],sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:24];root.mkdir(parents=True,exist_ok=True)
 if not (root/'11.png').exists():
  for i in range(FRAMES):frame(card,i/(FRAMES-1)).save(root/f'{i:02}.png')
 return root

def sheet(card,path):
 first=frame(card,0);w,h=first.size;sw,sh=w//2,h//2;im=Image.new('RGBA',(sw*4,sh*3))
 for i in range(FRAMES):im.paste(frame(card,i/(FRAMES-1)).resize((sw,sh),Image.Resampling.LANCZOS),((i%4)*sw,(i//4)*sh))
 im.save(path);return w,h

def hidden(card,t,cards):return not fullscreen(card) and any(fullscreen(c) and c.start<=t<c.end for c in cards)
