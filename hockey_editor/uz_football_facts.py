"""Uzbek football information, grounded in each timed sentence, never invented."""
import re
from .uzbek import norm,number
from .timeline import Card

ONES={norm(number(n)):n for n in range(10)}
TENS={norm(number(n)):n for n in range(10,100,10)}
WORDS={**ONES,**TENS,'yuz':100,'ming':1000}
TOKEN='|'.join(re.escape(w) for w in sorted(WORDS,key=len,reverse=True))
NUM=re.compile(r"(?<![\w'])((?:"+TOKEN+r")(?:\s+(?:"+TOKEN+r"))*)(ta(?:si|dan)?|tadan|dan|ni|ga|ning)?(?![\w'])",re.I)

def digits(text):
 text=text.translate(str.maketrans({c:"'" for c in '’‘ʻʼ`'}))
 text=re.sub(r"(?<=\w)\s+'(?=\w)","'",text)
 text=re.sub(r"\bgo'l\b",'gol',text,flags=re.I)
 # Scores are spoken as ikkiyu bir / to'rtu nol, not as a decimal.
 score=r'\b('+ '|'.join(re.escape(w) for w in ONES)+r')(?:yu|u)\s+('+ '|'.join(re.escape(w) for w in ONES)+r')(ga|da|dan|ni)?\b'
 text=re.sub(score,lambda m:f'{ONES[m[1].lower()]}:{ONES[m[2].lower()]}' + (m[3] or ''),text,flags=re.I)
 text=re.sub(r'\bbitta\b','1 ta',text,flags=re.I)
 def convert(m):
  total=part=0
  for w in m[1].lower().split():
   n=WORDS[w]
   if n==100:part=max(1,part)*100
   elif n==1000:total+=max(1,part)*1000;part=0
   else:part+=n
  suffix=m[2] or ''
  return str(total+part)+(' '+suffix if suffix.startswith('ta') else suffix)
 return NUM.sub(convert,text)

RULES=[
 ('JAROHAT VA TARKIB',r'jarohat|safdan chiq|diskvalifik|ro.yxat.*kiritilma|ishtirok etmay|maydonga tushmay'),
 ('TARKIB VA ALMASHTIRISHLAR',r'tarkib|almashtir|rotatsiya|yangi avlod|murabbiy|zaxira|yig.in'),
 ('VAR VA HAKAM QARORI',r'\bvar\b|golni bekor|o.yindan tashqari|hakam'),
 ('INTIZOM',r'qizil kart|sariq kart|chetlat|qoida buz'),
 ('TO‘P NAZORATI',r'to.p.*(?:egalik|nazorat)|egalik.*to.p'),
 ('TURNIR JADVALI',r'ochko|jadval|o.rin|guruh.*(?:yetakchi|peshqadam)'),
 ('O‘YIN STATISTIKASI',r'zarba|foiz|%|xg|uzatma|burchak'),
 ('NATIJA',r'\b\d{1,2}:\d{1,2}(?=\b|ga\b|da\b|dan\b|ni\b)|yakuniy hisob|hisobni teng'),
 ('JAMOA FORMASI',r'g.alaba|mag.lub|durang|yutqaz|yutgan|ketma.ket|seriya'),
 ('HUJUM VA HIMOYA',r'gol|hujum|himoya|darvoza|to.sin|vaziyat.*foydalan'),
 ('TAKTIKA',r'pressing|bosim|qanot|markaz|tezlik|temp|sur.at|standart|bo.sh hudud|muvozanat|intizom'),
 ('TAQVIM VA YUKLAMA',r'yuklama|dam ol|safar|noyabr|oktabr|sentabr|daqiq|charchoq'),
 ('MOTIVATSIYA',r'motivatsiya|revansh|saralash|final|chempion|derbi|stadion'),
]

def classify(text):
 t=norm(digits(text))
 if '?' in t or re.search(r'telegram|havola|obuna|izoh|assalomu|ko.rishguncha|prognoz|tanlov|\b[px]\s*(?:ikki|bir|1|2)\b|\b(?:1x|x2)\b',t):return ''
 kind=next((label for label,pattern in RULES if re.search(pattern,t)), '')
 if not kind:return ''
 if re.search(r'\bagar\b|mumkin|ehtimol|kutil|kafolat|degani emas',t):return 'EHTIMOL VA XAVF'
 return kind

def visual(text,title):
 source=digits(text);t=norm(source);t=re.sub(r'(\d+)\s*[-–]\s*(ta|tasi|tadan)\b',r'\1 \2',t);items=[]
 if title!='EHTIMOL VA XAVF' and not re.search(r'qozona olma|gol ura olma|golni bekor|degani emas',t):
  pattern=r'(?P<n>\d+(?:[.,]\d+)?)\s*(?:(?:ta(?:dan|si)?|marta)\s*)?(?P<a>(?:(?:urilgan|o.tkazib yuborilgan|aniq|muhim|so.nggi|oxirgi)\s+)*)(?P<u>%|foiz\w*|gol\w*|ochko\w*|zarba\w*|g.alaba\w*|mag.lubiyat\w*|durang\w*|uchrashuv\w*|o.yin\w*|tur(?:da|dan|ni)?\b|o.rin\w*|daqiqa\w*)'
  for m in re.finditer(pattern,t):
   value=m['n'];unit=m['u'];context=t[max(0,m.start()-35):m.end()+30]
   label=('Gollar' if unit.startswith('gol') else 'Ochkolar' if unit.startswith('ochko') else 'Zarbalar' if unit.startswith('zarba') else 'G‘alabalar' if re.match('g.alaba',unit) else 'Mag‘lubiyatlar' if re.match('mag.lubiyat',unit) else 'Duranglar' if unit.startswith('durang') else 'Uchrashuvlar' if re.match('uchrashuv|o.yin',unit) else 'O‘rin' if re.match('o.rin',unit) else 'Daqiqa' if unit.startswith('daqiqa') else 'Tur')
   if unit=='%' or unit.startswith('foiz'):
    if not 0<=float(value.replace(',','.'))<=100:continue
    value+='%';label='To‘p nazorati' if re.search('to.p|egalik',t) else 'Foiz'
   if label=='Gollar' and ('yubor' in m['a'] or re.match(r'\s*(?:ham\s+)?o.tkazib',t[m.end():])):label='O‘tkazilgan gollar'
   if label in ('Gollar','O‘tkazilgan gollar') and re.match(r"\s*(?:ham\s+)?(?:ko'proq|kamroq)",t[m.end():]):label='Farq · '+label.lower()
   if label=='Gollar' and re.search(r'darvoza.*(?:olib chiq|olibchiq)',context):label='O‘tkazilgan gollar'
   if label in ('Gollar','O‘tkazilgan gollar') and re.search(r'har biri|har bir o.yin',t[:m.start()]):label='Har o‘yinda · '+label.lower()
   if label=='Zarbalar' and 'darvoza' in context and re.search('aniq|to.g.ri|tomon',context):label='Darvoza tomon zarbalar'
   qualifier=re.search(r'(atigi|kamida|taxminan|ko.pi bilan)\s*$',t[:m.start()])
   if qualifier:value=qualifier[1]+' '+value
   items.append(dict(value=value,label=label))
  # Result suffixes and time-of-day must not be confused.
  if not re.search(r'soat|vaqti',t):
   for score in re.findall(r'\b\d{1,2}:\d{1,2}(?=\b|ga\b|da\b|dan\b|ni\b)',source):items.append(dict(value=score,label='Hisob'))
  for m in re.finditer(r'(?:urilgan gollar(?: soni)?|o.tkazib yuborilgan gollar)\s*[—:-]\s*(\d+)\s*(?:ta)?',t):
   items.append(dict(value=m[1],label='O‘tkazilgan gollar' if m[0].startswith("o't") else 'Gollar'))
 for m in re.finditer(r"(\d+)\s*(?:marta\s*)?(yutgan|yutqazgan|durang o.ynagan)\b",t):
  items.append(dict(value=m[1],label='G‘alabalar' if m[2]=='yutgan' else 'Mag‘lubiyatlar' if m[2]=='yutqazgan' else 'Duranglar'))
 for m in re.finditer(r"(\d+)\s*[- ]?(?:inchi|nchi)\s+daqiqa",t):items.append(dict(value=m[1],label='Daqiqa'))
 # Explicit winless runs and ordinal standings need different labels from dates.
 for m in re.finditer(r"(\d+)\s*(?:ta\s*)?(?:o.yin|uchrashuv)\w*.{0,55}(?:g.alaba qozonmagan|g.alaba qozona olmagan)",t):
  items.extend([dict(value=m[1],label='Uchrashuvlar'),dict(value='0',label='G‘alabalar')])
 for m in re.finditer(r"(\d+)\s*[- ]?(?:inchi|nchi)\s+o.rin",t):items.append(dict(value=m[1],label='O‘rin'))
 # Source sentence remains visible so owners, time windows and qualifiers survive.
 unique=list({(i['value'],i['label']):i for i in items}.values())[:6]
 formation=re.search(r'\b([3-5])[-–]([2-5])[-–]([1-3])\b',source) if re.search(r'sxema|taktik|joylash',t) else None
 headline=''
 if not re.search(r'emas|yo.q|agar|mumkin|ehtimol|kutil',t):
  for pattern,label in [(r'yuqori pressing','Yuqori pressing'),(r'qanotlardan hujum','Qanotlardan hujum'),(r'tarkib.*rotatsiya','Tarkibda rotatsiya'),(r'eng barqaror','Barqaror jamoa'),(r'g.alabasiz','G‘alabasiz seriya')]:
   if re.search(pattern,t):headline=label;break
 return dict(source=source,caption=source,kind=title,metrics=unique,headline=headline,language='uz',sport='football',formation=[int(v) for v in formation.groups()] if formation and sum(map(int,formation.groups()))==10 else [])

def spoken_spelling(text,script):
 # Limited acoustic spelling variants, not fuzzy replacement of numbers.
 # A spelling is restored only next to a statistical unit and when the authored
 # block contains that value. Explicit digits are never replaced.
 original=text
 text=digits(text)
 allowed=set(re.findall(r'\b\d+\b',digits(script)))
 # Keep a damaged tens word attached to its units; never display '2 shots'
 # when the recognizer retained a corrupt spoken 'twenty two'.
 if '22' in allowed and re.search(r'\byigriming\s+ikkita\s+zarva',norm(original)):
  text=re.sub(r'\byigriming\s+2 ta\s+zarva', '22 ta zarba',text,flags=re.I)
 variants=[(r"\bo'niki\b",'12'),(r"\bto'qizda\b",'9 ta'),
           (r"\bpeshta\b",'5 ta'),(r"\b20 kita\b",'22 ta')]
 for pattern,value in variants:
  if value.split()[0] not in allowed:continue
  text=re.sub(pattern+r"(?=\s+(?:aniq\s+)?(?:zarba|zarva|achiko[vw]?|ochko|gol)\w*\b)",value,text,flags=re.I)
 text=re.sub(r"\bachiko[vw]?\b",'ochko',text,flags=re.I)
 return text

def enrich(block,lines,cards):
 result=list(cards);context_label='';context_end=-100
 protected={'ПРОГНОЗ','УСЛОВИЯ ПРОГНОЗА','ТЕЛЕГРАМ','ПОДПИСКА','РАЗБОР МАТЧА','СМЕНА МАТЧА','ИТОГИ ВЫПУСКА'}
 for i,line in enumerate(lines):
  text=spoken_spelling(line.text,block.script);title=classify(text);normalized=norm(digits(text));inherited=False
  if not title and context_label and line.start-context_end<=5 and len(text.split())<=8 and len(re.findall(r'\d+',normalized))==1 and (re.fullmatch(r'\d+\s*(?:ta|tasi)?[.!]?',normalized) or re.search(r'\besa\b|[—–:]| - ',normalized)) and not re.search(r'agar|mumkin|emas|yo.q|tanlo|prognoz|soat|yil|noyabr|oktabr|sentabr|daqiqa|\btur\b',normalized):
   text=digits(text).rstrip(' .!')+' — '+context_label;title='O‘YIN STATISTIKASI';inherited=True
  if title and title!='EHTIMOL VA XAVF':
   if re.search(r'o.tkazib yuborilgan goll|gol.*o.tkazib',normalized):context_label='O‘tkazilgan gollar';context_end=line.end
   elif re.search(r'\bgol',normalized):context_label='Gollar';context_end=line.end
   elif 'ochko' in normalized:context_label='Ochkolar';context_end=line.end
   elif 'zarba' in normalized:context_label='Zarbalar';context_end=line.end
  if not title or line.end-line.start<.5 or str(i) in block.card_overrides:continue
  if any(c.line==i and (c.asset or c.title in protected) for c in result):continue
  result=[c for c in result if c.line!=i]
  data=visual(text,title)
  if inherited:data['metrics']=[dict(value=re.search(r'\d+',normalized)[0],label=context_label)]
  result.append(Card(line.start,line.end,title,digits(text),line=i,visual=data))
 first=min((c.start for c in result if c.visual),default=float('inf'))
 for c in result:
  if c.title=='РАЗБОР МАТЧА' and c.line<0 and c.start<first<c.end:c.end=first
 return sorted([c for c in result if c.end-c.start>=.15],key=lambda c:c.start)


def editorial(cards,block):
 from .football_motion import VERSION
 from .graphics import block_teams
 teams=[x for x in block_teams(block.title) if x];last_full=-100;side=0;result=[];last_subject=''
 for c in sorted(cards,key=lambda x:x.start):
  if not c.visual or c.visual.get('sport')!='football':result.append(c);continue
  data=c.visual;source=data['source'];metrics=data.get('metrics',[])
  # No paragraph fallback: uncertain/non-numeric prose stays in speech.
  if not metrics and not data.get("formation") and not data.get("headline"):continue
  owners=[t for t in teams if norm(t) in norm(source)]
  if len(owners)>1 and not re.search(r'ikkala|har biri',norm(source)) and not all(m['label']=='Hisob' for m in metrics):continue
  if not owners and not last_subject and not re.search(r'ikkala|har biri',norm(source)) and not all(m['label']=='Hisob' for m in metrics):continue
  subject=' · '.join(owners) or last_subject or block.title
  if len(owners)==1:last_subject=owners[0]
  series=re.search(r"ketma.ket\s+(\d+)\s*(?:ta\s*)?(g.alaba|mag.lubiyat)",norm(source))
  series=dict(count=int(series[1]),result='W' if series[2].startswith('g') else 'L') if series else None
  comparable=len(metrics)==2 and (all('goll' in m['label'].lower() for m in metrics) or all(m['label'] in ('G‘alabalar','Mag‘lubiyatlar','Duranglar') for m in metrics))
  full=(comparable or data.get('formation') or len(metrics)>=3 or series and series['count']>=4) and c.end-c.start>=3 and c.start-last_full>=25
  if full:last_full=c.start
  data.update(design=VERSION,layout='full' if full else 'side',side='left' if side%2==0 else 'right',subject=subject,series=series,comparable=comparable)
  side+=1
  if not full and len(metrics)==2 and all(m['label'] not in ('Uchrashuvlar','Tur') for m in metrics):
   import copy
   for j,metric in enumerate(metrics):
    part=copy.deepcopy(c);part.visual['metrics']=[metric];part.visual['side']='left' if j==0 else 'right';result.append(part)
  else:result.append(c)
 return result


def speech_visuals(plan,block,cache):
 import json
 from pathlib import Path
 from .local_ai import enabled
 if not enabled():return
 try:rows=json.loads((Path(cache)/'ai-editor'/'speech-roles.json').read_text(encoding='utf-8'))
 except (OSError,ValueError):return
 protected={'ПРОГНОЗ','ТЕЛЕГРАМ','ПОДПИСКА','РАЗБОР МАТЧА','УСЛОВИЯ ПРОГНОЗА'}
 for row in rows:
  i=row['line']
  if not 0<=i<len(plan.lines) or row['role']!='analysis':continue
  line=plan.lines[i];heard=line.recognized.strip()
  if heard!=row['text'] or str(i) in block.card_overrides:continue
  if any(c.line==i and (c.title in protected or c.asset) for c in plan.cards):continue
  title=classify(heard);data=visual(heard,title)
  if not title or not data['metrics']:continue
  plan.cards=[c for c in plan.cards if c.line!=i]
  plan.cards.append(Card(line.start,line.end,title,data['source'],line=i,visual=data))
