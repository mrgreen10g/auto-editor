"""Spoken two-team metrics and conditional tactical sequences."""
import re
from .football_story import CAUTION,clean,facts,PTS,GF,GA,RANK,WIN,LOSS,DRAW,OPENING,FORWARD,DISPUTED
from .graphics import block_teams

UNIT = {PTS:'OCHKO',GF:'GOL',GA:'O‘TKAZILGAN GOL',RANK:'O‘RIN',WIN:'G‘ALABA',
        LOSS:'MAG‘LUBIYAT',DRAW:'DURANG'}


def pair(text,teams):
    # For arithmetic comparisons require literal owners. Aliases alone can
    # refer to a third club, e.g. in a meeting from a different competition.
    from .uzbek import norm
    s = norm(text)
    if len(teams)!=2 or not all(teams) or re.search(CAUTION+r"|tanlov|prognoz|qarshi|ko'proq|kamroq|[?]",s):
        return
    bounds = []
    for name in teams:
        hits = list(re.finditer(r'(?<!\w)'+re.escape(norm(name))+r"(?:ning|da)?(?!\w)",s))
        if len(hits)!=1:
            return
        bounds.append((hits[0].start(),hits[0].end(),name))
    left,right = sorted(bounds)
    if left[1]>=right[0]:
        return
    measures = []
    for a,z in ((left[1],right[0]),(right[1],len(s))):
        clause = s[a:z].strip(' –,.:—-')
        counts = facts(clause,'TAHLIL')
        if len(counts)!=1 or counts[0]['label'] not in UNIT:
            return
        m = counts[0]
        if not m['value'].isdigit() or int(m['value'])>300:
            return
        # Avoid attributing a distant number or an opponent's result.
        if not re.match(r"^(?:(?:esa|hozir|jami|hisobida|aktivida|bor|bilan)\s+){0,3}"+re.escape(m['value'])+r"\b",clean(clause)):
            return
        measures.append(m)
    unit = measures[0]['label']
    if measures[1]['label']!=unit or unit==RANK and measures[0]['value']==measures[1]['value']:
        return
    return dict(teams=[left[2],right[2]],values=[int(m['value']) for m in measures],unit=UNIT[unit])


def corroborate(heard,teams,script):
    """One damaged tens word may create a review task, never silent arithmetic."""
    from .uzbek import number,norm
    s=clean(heard)
    if (len(teams)!=2 or not all(teams) or len(re.findall(r"\bochko\b",s))!=2
            or re.search(CAUTION+r"|tanlov|prognoz|qarshi|ko'proq|kamroq|[?]",s)):
        return
    spoken={}
    for name in teams:
        pattern=r"(?<!\w)"+re.escape(norm(name))+r"(?:da|ning)?\s+(?:esa\s+)?([a-z']{4,15}|\d{1,3})\s+ochko\b"
        hits=re.findall(pattern,s)
        if len(hits)!=1:return
        spoken[name]=hits[0]
    if sum(value.isdigit() for value in spoken.values())!=1:return
    references=[pair(line,teams) for line in script.splitlines() if 'ochko' in norm(line)]
    rows=[r for r in references if r and r['unit']=='OCHKO']
    if not rows:return
    expected=dict(zip(rows[0]['teams'],rows[0]['values']))
    if any(dict(zip(r['teams'],r['values']))!=expected for r in rows):return
    for name,word in spoken.items():
        value=expected[name]
        if word.isdigit():
            if int(word)!=value:return
        else:
            if value not in range(10,100,10):return
            canonical=norm(number(value))
            if len(canonical)!=len(word) or sum(a!=b for a,b in zip(canonical,word))!=1:return
    return dict(rows[0],review=True)


def duel(block,heard):
    teams = block_teams(block.title)
    data = pair(heard,teams)
    if not data:
        return corroborate(heard,teams,block.script)
    if data['unit'] in (UNIT[PTS],UNIT[RANK]):
        from .football_scenes import standings,table_conflict
        if table_conflict(standings(block.script,teams),heard):return
    # Speech-only coverage is possible. If a matching comparison is written,
    # verify club ownership, not just the unordered set of numbers.
    for sentence in block.script.splitlines():
        other = pair(sentence,teams)
        if other and data['unit']==other['unit'] and dict(zip(data['teams'],data['values']))!=dict(zip(other['teams'],other['values'])):
            return
    return data


def scenario(text):
    """Both the premise and the consequence must be present in spoken words."""
    s = clean(text)
    if re.search(r"telegram|obuna|tanlov|prognoz|\?|emas|yo'q|ochilmay|bo'lmay|qoldirmay|olmay|ishonmay|qilmay|bo'lmagan|\d+:\d+",s):
        return
    # A conditional and its consequence must share one spoken sentence.
    # Never join separate subtitle lines or reinterpret "even if" as a cause.
    if not re.search(DISPUTED,s) and not re.search(r"\d|sa ham\b",s) and len(text.strip().splitlines())==1:
        if re.search(OPENING+r"[^.!?;]{1,80}?"+FORWARD,s):
            return dict(mode='response',first='Birinchi gol',second='Hujumga o‘tish')
        # Even if the ordinal is missing, a conditional goal and the
        # subsequent push can stand alone. Do not recover a rank from script.
        if re.search(r"\bgol(?:ni)? (?:ursa|kiritsa|uradigan bo'lsa)\b[^.!?;]{1,80}?"+FORWARD,s):
            return dict(mode='response',first='Gol urilsa',second='Hujumga o‘tish')
        if re.search(r"\b(?:oldinga chiqsa|hujumga o'tsa)\b[^.!?;]{1,70}?"
                     r"\bbo'sh (?:joy|zona|hudud)(?:lar)? (?:qoladi|ochiladi|paydo bo'ladi)\b",s):
            return dict(mode='vacancy',first='Hujumga o‘tish',second='Bo‘sh hudud')
    if re.search(r"(?:erta gol|1[- ]?inchi gol\w* erta|birinchi gol\w* erta|gol\w* erta).{0,95}ochil",s):
        return dict(mode='early',first='Erta gol',second='Ochiq o‘yin')
    if re.search(r"bo'sh (?:hudud|zona|joy).{0,105}(?:qarshi hujum|kontrataka)",s):
        return dict(mode='space',first='Bo‘sh hudud',second='Qarshi hujum')
    if re.search(r"(?:himoya\w*|orqada)\b.{0,65}(?:ixcham|zich|tartib).{0,95}(?:qarshi hujum|kontrataka)",s):
        return dict(mode='block',first='Zich himoya',second='Qarshi hujum')


def scoring(text,teams):
    """Distinguish a round number from actual games played, e.g. after postponements."""
    s=clean(text)
    if re.search(CAUTION+r"|o'tkaz|tanlov|prognoz|gol urmagan|ura olma|raqib|kamida|taxminan|\?",s):
        return
    m=re.search(r"(?<![\d.,])\b(\d{1,2}) (?:ta )?(turdan (?:keyin|so'ng)|uchrashuv)\s+(\d{1,3}) (?:ta )?gol (?:urgan|urdi|kiritdi|kiritgan)\b",s)
    if not m or not 1<=int(m[1])<=80 or not 1<=int(m[3])<=100:
        return
    if len(re.findall(r"\d+",s))!=2:
        return
    from .football_story import matches
    owners=matches(teams,text)
    if len(owners)>1:return
    return dict(team=owners[0][2] if owners else '',rounds=m[2]!='uchrashuv',
                period=int(m[1]),goals=int(m[3]))


def frequency(text,teams):
    """Count matches, never goals. No derived streak or invented match order."""
    from .uzbek import norm
    s=clean(text).strip(' .!')
    for team in teams:
        if not team:continue
        m=re.fullmatch(re.escape(norm(team))+r" (?:so'nggi|oxirgi) (\d{1,2}) (?:ta )?uchrashuv "
            r"(\d{1,2}) ?tasida (gol o'tkazmadi|darvozasini daxlsiz saqladi|gol urdi|gol kiritdi)",s)
        if not m:continue
        period,count=map(int,m.groups()[:2])
        if 1<=count<=period<=38:
            return dict(team=team,period=period,count=count,scored=m[3] in ('gol urdi','gol kiritdi'))
