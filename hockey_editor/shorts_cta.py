"""Speech-timed invitation to the long video, never a fabricated betting pick."""
import re
from .timeline import Card,frame

TITLE='ПОЛНЫЙ РАЗБОР'

def is_invitation(text):
    from .uzbek import norm
    text=norm(text).replace('ё','е')
    if re.search(r"to.?liq tahlil",text):return True
    if re.search(r'batafsil tahlil qildim',text):return True
    return bool(re.search(r'прогноз\w*',text) and re.search(r'в\s+полн\w*\s+разбор\w*',text))

def is_pointer(text):
    from .uzbek import norm
    text=norm(text).replace('ё','е')
    if re.search(r'(?:sho.?rts?|rolik|video)\s+(?:[oa]stida(?:gi)?|sosida)',text) and re.search(r'video|bosing',text):return True
    return bool(re.search(r'(?:жми|нажми|переходи|смотри)',text) and re.search(r'видео\s+под\s+(?:этим\s+)?роликом',text))

def teaser(project):
    return project.profile.endswith('_shorts') and any(is_invitation(b.script) for b in [project.intro,*project.blocks,project.outro])

def cards(lines,duration,script=""):
    closing=is_pointer(script) and _analysis(script)
    result=[];used=set()
    for i,line in enumerate(lines):
        if i in used or not (is_invitation(line.text) or is_pointer(line.text) or (closing and (_analysis(line.text) or _watch(line.text)))):continue
        last=i
        while last+1<len(lines) and not is_pointer(lines[last].text) and lines[last+1].start-lines[last].end<=(8 if closing else 1.5) and (is_invitation(lines[last+1].text) or is_pointer(lines[last+1].text) or (closing and (_analysis(lines[last+1].text) or _watch(lines[last+1].text)))):
            last+=1
        start=frame(max(0,line.start))
        if closing and 'telegram' in line.text.lower():
            from .uzbek import norm
            spoken=line.words
            promo=max((j for j,w in enumerate(spoken) if 'telegram' in norm(w['word'])),default=-1)
            lead=next((w for w in spoken[promo+1:] if re.match(r'^(?:men|biz|jamoa|jangchi)',norm(w['word']).strip(' \"“”'))),None)
            if lead:start=frame(line.start+lead['start'])
            else:continue
        end=frame(min(duration,lines[last].end))
        if end-start<.15:continue
        reason='; '.join(dict.fromkeys(l.review_reason for l in lines[i:last+1] if l.review_reason))
        text=' '.join(l.text for l in lines[i:last+1])
        result.append(Card(start,end,TITLE,text,line=i if i==last else -1,review_reason=reason,visual={'kind':'longform_cta'}))
        used.update(range(i,last+1))
    return result

def image(card,path,language='ru'):
    from PIL import Image,ImageDraw
    from .graphics import font
    width,height=608,256;accent='#5ce9c9'
    im=Image.new('RGBA',(width,height));d=ImageDraw.Draw(im)
    d.rounded_rectangle((0,0,width-1,height-1),radius=24,fill=(8,23,32,250),outline=accent,width=3)
    d.rounded_rectangle((20,16,width-20,45),radius=12,fill='#203d49')
    d.text((width//2,30),('BARCHA PROGNOZLAR' if language=='uz' else 'ВСЕ ПРОГНОЗЫ'),anchor='mm',font=font(17,True),fill='#b8d3de')
    d.text((width//2,79),('TO‘LIQ TAHLILDA' if language=='uz' else 'В ПОЛНОМ РАЗБОРЕ'),anchor='mm',font=font(35,True),fill='white')
    d.rounded_rectangle((28,111,width-28,157),radius=12,fill=accent)
    d.text((width//2,134),('SHORTS OSTIDAGI VIDEONI BOSING' if language=='uz' else 'ЖМИ НА ВИДЕО ПОД РОЛИКОМ'),anchor='mm',font=font(24,True),fill='#08202b')
    # Vector arrows: no dependence on Windows symbol fonts.
    for x in (150,304,458):
        d.line((x,176,x,227),fill=accent,width=7)
        d.line((x-17,209,x,227,x+17,209),fill=accent,width=7,joint='curve')
    im.save(path)
    return 40,844


def outro_start(rows):
    """Only a final long-video invitation can absorb the adjacent Telegram promo."""
    pointers=[i for i,row in enumerate(rows) if is_pointer(row)]
    if not pointers:return None
    end=pointers[-1]
    if any(row.strip() for row in rows[end+1:]):return None
    start=end
    while start and (not rows[start-1].strip() or is_invitation(rows[start-1])):start-=1
    from .uzbek import norm
    j=start-1
    while j>=0 and not rows[j].strip():j-=1
    if j>=0 and re.search(r'havola.*(?:tavsif|obuna)',norm(rows[j])):
        k=j-1
        while k>=0 and not rows[k].strip():k-=1
        if k>=0 and 'telegram' in norm(rows[k]):start=k
    elif j>=0 and 'telegram' in norm(rows[j]):start=j
    return start


def _watch(text):
    from .uzbek import norm
    return bool(re.search(r"o.tib.*tomosha.*qil",norm(text)))


def _analysis(text):
    from .uzbek import norm
    t=norm(text)
    return bool(re.search(r'(?:ikkal|ikkita).*(?:uchrash|jang).*(?:tahl|analiz)|batafsil.*tahl|to.?liq.*tahl',t))


def spoken_outro_start(segments,floor,script):
    """An authored final CTA plus heard closing evidence anchors the outro.

    Music may damage Shorts/video in ASR. In that case require a final Telegram
    announcement, subsequent analysis reference and a spoken watch invitation.
    """
    from .uzbek import norm
    words=[w for s in segments for w in s.get('words',[]) if w['start']>floor]
    if not words:return None
    if is_pointer(script):
        promos=[i for i,w in enumerate(words) if 'telegram' in norm(w['word']) and words[-1]['end']-w['start']<45]
        for i in reversed(promos):
            tail=' '.join(w['word'] for w in words[i:])
            if _analysis(tail) and (is_pointer(tail) or _watch(tail)):
                for j in range(i,max(-1,i-10),-1):
                    if re.search(r'qo.*shimcha|qoshimcha',norm(words[j]['word'])):return words[j]['start']
                return words[i]['start']
    candidates=[]
    for i,w in enumerate(words):
        lead=norm(w['word']).strip(' .,!:;')
        if lead not in ('shu','shorts','short','men','jamoalarning','jangchilarning'):continue
        text=' '.join(x['word'] for x in words[i:i+30])
        if is_invitation(text) or is_pointer(text):candidates.append(i)
    pointer=next((i for i in reversed(candidates) if is_pointer(' '.join(x['word'] for x in words[i:i+30]))),None)
    if pointer is None:return None
    start=next((i for i in candidates if words[pointer]['start']-words[i]['start']<35),pointer)
    return words[start]['start']
