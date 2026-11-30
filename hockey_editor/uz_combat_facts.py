"""Uzbek combat evidence; shared fight-night graphics, no invented statistics."""
import re
from .uzbek import norm
from .uz_football_facts import digits as basic_digits, TOKEN, WORDS
from .timeline import Card

RULES=[
 ('JAROHAT VA TIKLANISH',r'jarohat|operatsiya|tiklan|shikast|sog.li|bo.yn|tizza'),
 ('TAYYORGARLIK',r'tayyorgar|mashg.ul|lager|murabbiy|jamoa|almashtir|tanaffus|qaytish|vazn tash|vazn hayda'),
 ('VAZN, BO‘Y VA YOSH',r'kilogram|\bkg\b|santimetr|\bsm\b|bo.yi\b|qo.l.*uzun|yosh|vazn'),
 ('ZARBA STATISTIKASI',r'foiz|%|daqiqa\w*.*zarba|zarba.*daqiqa|aniq zarba\w* soni'),
 ('KURASH VA NAZORAT',r'kurash|grappl|parter|teykdaun|takedown|yiqit|nazorat|klinch|sabmish|bo.g.ish|og.riqli|kimura|gilyotina'),
 ('REKORD VA NATIJALAR',r'rekord|g.alaba|mag.lub|yutqaz|yutgan|yenggan|ketma.ket|seriya'),
 ('JANG DAVOMIYLIGI',r'raund|daqiqa|soniya|nokaut|nokdaun|hakam|yakunla|to.xtat'),
 ('JANG TAKTIKASI',r'zarba|hujum|himoya|masofa|harakat|bosim|temp|sur.at|tezlik|kuch|chidaml|charchoq|nafas|stoyka|tik tur|karate|boks|oyoq|kombinats|oktagon'),
 ('TAJRIBA VA UNVONLAR',r'tajriba|chempion|kamar|titul|faoliyat|olimpiya|reyting|pog.ona'),
 ('JANG HAQIDA',r'turnir|\b(?:noyabr|oktabr|sentabr|dekabr|yanvar|fevral|mart|aprel|iyun|iyul|avgust)\w*'),
]
RISK='EHTIMOL VA XAVF'

def digits(text):
 text=text.translate(str.maketrans({c:"'" for c in '’‘ʻʼ`'}))
 def suffixed(m):
  total=part=0
  for word in m[1].lower().split():
   n=WORDS[word]
   if n==100:part=max(1,part)*100
   elif n==1000:total+=max(1,part)*1000;part=0
   else:part+=n
  return str(total+part)+' '+m[2]
 text=re.sub(r"(?<![\w'])((?:"+TOKEN+r")(?:\s+(?:"+TOKEN+r"))*)(tasini|tasidan|tadan|tasi|tani)(?![\w'])",suffixed,text,flags=re.I)
 t=basic_digits(text)
 t=re.sub(r'\b(\d+)\s+butun\s+(10|100)dan\s+(\d+)\b',lambda m:m[1]+','+m[3].zfill(2 if m[2]=='100' else 1),t)
 t=re.sub(r'\b(\d+)\s+butun\s+(\d+)\b',lambda m:m[1]+','+m[2],t)
 for a,b in [('birinchi','1'),('ikkinchi','2'),('uchinchi','3'),("to'rtinchi",'4'),('beshinchi','5')]:
  t=re.sub(r'\b'+a+r'\s+(?=raund)',b+'-',t,flags=re.I)
 return t

def classify(text):
 t=norm(digits(text))
 if '?' in t or re.search(r'telegram|havola|obuna|izoh|assalomu|ko.rishguncha|prognoz|tanlov|tahlil qilamiz|ko.rib chiqamiz',t):return ''
 title=next((label for label,pattern in RULES if re.search(pattern,t)), '')
 if title and re.search(r'\bagar\w*\b|mu[mn][qk]in|ehtimol|kafolat|ssenariy|degani emas|anglatmaydi|tasdiqlansa',t):return RISK
 return title

LABELS=[(r'g.alaba\w*','G‘alaba'),(r'mag.lubiyat\w*','Mag‘lubiyat'),(r'nokaut\w*','KO'),(r'sabmish\w*','SUB'),(r'raund\w*','Raund'),(r'jang\w*','Jang'),(r'kilogram\w*|kg\b','Vazn, kg'),(r'santimetr\w*|sm\b','Bo‘y / uzunlik, sm'),(r'yosh\w*','Yosh'),(r'zarba\w*','Zarba'),(r'teykdaun\w*|takedown\w*','Teykdaun'),(r'daqiqa\w*','Daqiqa'),(r'soniya\w*','Soniya')]
UNIT='|'.join('(?:'+p+')' for p,_ in LABELS)

def visual(text,title,previous=''):
 source=digits(text);t=norm(source);items=[]
 uncertain=title==RISK or re.search(r'\bagar\w*\b|mu[mn][qk]in|ehtimol|kafolat|degani emas|qozona olma|yutqazmagan|yutqazma|mag.lub bo.lma',t)
 if not uncertain:
  for m in re.finditer(r'(?P<q>kamida\s+|taxminan\s+|atigi\s+)?(?P<n>\d+(?:[,.]\d+)?)\s*(?:-\s*)?(?:ta(?:sini|sidan|si|dan|ni)?\s+)?(?P<u>'+UNIT+r')',t):
   value=(m['q'] or '')+m['n'];label=next(label for p,label in LABELS if re.fullmatch(p,m['u']))
   if re.match(r'\s*(?:ham\s+)?(?:emas|yo.q)',t[m.end():]):continue
   if label=='Zarba' and re.search('daqiqa|minut',t):label='Zarba / min'
   if label=='Bo‘y / uzunlik, sm':label='Qo‘l uzunligi, sm' if re.search('qo.l|uzunlik',t) else 'Bo‘y, sm'
   items.append(dict(value=value.strip(),label=label))
  for m in re.finditer(r'(\d+(?:[,.]\d+)?)\s*(?:foiz\w*|%)',t):
   if not 0<=float(m[1].replace(',','.'))<=100:continue
   label='Teykdaun himoyasi' if re.search('teykdaun|takedown',t) and 'himoya' in t else 'Zarba himoyasi' if 'himoya' in t else 'Zarba aniqligi' if 'zarba' in t else 'Foiz'
   items.append(dict(value=m[1]+'%',label=label))
  for m in re.finditer(r'(\d+)\s+marta\s+taslim',t):items.append(dict(value=m[1],label='SUB'))
  for m in re.finditer(r'(\d+)\s+daqiqa\w*\s+(?:va\s+)?(\d+)\s+soniya\w*',t):
   items=[i for i in items if not (i['label'] in ('Daqiqa','Soniya') and i['value'] in (m[1],m[2]))]
   items.append(dict(value=f'{m[1]}:{int(m[2]):02d}',label='Nazorat vaqti' if 'nazorat' in t else 'Vaqt'))
  for m in re.finditer(r'(\d+)\s*(?:ta\s+)?(?:nokautli|nokaut orqali|sabmish\w* orqali|hakamlar qarori bilan)\s+g.alaba',t):
   label='KO' if 'nokaut' in m[0] else 'SUB' if 'sabmish' in m[0] else 'Hakamlar qarori'
   items=[i for i in items if not(i['value']==m[1] and i['label'] in ('G‘alaba','KO','SUB'))]+[dict(value=m[1],label=label)]
 unique=list({(i['value'],i['label']):i for i in items}.values())[:6]
 return dict(source=source,caption=source,kind=title,metrics=unique,language='uz',sport='combat')

def enrich(block,lines,cards):
 result=list(cards)
 for i,line in enumerate(lines):
  title=classify(line.text)
  if not title or line.end-line.start<.5 or str(i) in block.card_overrides:continue
  if any(c.line==i and (c.asset or c.title in ('ПРОГНОЗ','УСЛОВИЯ ПРОГНОЗА','ТЕЛЕГРАМ','ПОДПИСКА','РАЗБОР МАТЧА','СМЕНА МАТЧА','ИТОГИ ВЫПУСКА','ПОЛНЫЙ РАЗБОР')) for c in result):continue
  result=[c for c in result if c.line!=i];data=visual(line.text,title)
  result.append(Card(line.start,line.end,title,data['source'],line=i,visual=data))
 first=min((c.start for c in result if c.visual),default=float('inf'))
 for c in result:
  if c.title=='РАЗБОР МАТЧА' and c.line<0 and c.start<first<c.end:c.end=first
 return sorted((c for c in result if c.end-c.start>=.15),key=lambda c:c.start)
