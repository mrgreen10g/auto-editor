"""Use spoken words as the clock. Never align a different episode by position."""
import re
from difflib import SequenceMatcher
from .team_names import normalize as norm

MISMATCH='Команды сценария не подтверждены в записи. Черновик собран только по речи. Проверьте файл сценария и границы разделов.'

def speech_only(lines):
    return any(l.review_reason==MISMATCH for l in lines)

def unrelated(project,segments):
    if project.profile!='uz_football' or not segments:return False
    from .graphics import block_teams
    teams=set(t for b in project.blocks for t in block_teams(b.title) if t)
    words=[w for s in segments for w in s.get('words',[])]
    if len(teams)<2 or len(words)<160 or words[-1]['end']<75:return False
    from .uz_speech import name_hits
    # Require positive evidence to use a script. One incidental opponent
    # in a list of results is not enough to validate a four-club episode.
    present=0
    for team in teams:
        hits=name_hits(team,words,teams)
        strong={i for i,j,score in hits if score>=.83}
        if len(strong)>=2 or len({i for i,j,_ in hits})>=4:present+=1
    return present<(2 if len(teams)>=4 else 1)

def speech_draft(project,segments,duration):
    from .uz_speech import make_lines,recap_cue,speech_key
    rows,_=make_lines(segments,0,duration,[],True)
    blocks=[project.intro,*project.blocks,project.outro]
    if len(rows)<len(blocks):raise ValueError(MISMATCH)
    # The divisions are editable navigation hints only. No script titles,
    # betting markets, team assets or numbers cross into the visible artwork.
    cuts=[0]
    for j in range(1,len(blocks)):
        goal=(min(47,duration*.15) if j==1 else duration-min(29,duration*.12)
              if j==len(blocks)-1 else duration*(j-1)/len(project.blocks))
        def cost(i):
            row=rows[i];s=norm(row['text'])
            cue=recap_cue(s) if j==len(blocks)-1 else re.match(r"^(birinchi|ikkinchi|uchinchi|keyingi|endi)\b",s)
            return abs(row['start']-goal)-(20 if cue else 0)
        cuts.append(min(range(cuts[-1]+1,len(rows)-len(blocks)+j+1),key=cost))
    cuts.append(len(rows));key=speech_key(project)
    for block,a,z in zip(blocks,cuts,cuts[1:]):
        block.asr_lines=rows[a:z]
        block.asr_lines[0]['review_reason']=MISMATCH
        block.speech_cards={};block.speech_key=key;block.events=[]
    return [rows[k]['start'] for k in cuts[:-1]]+[rows[-1]['end']]

def tokens(text):
    from .football_story import clean
    from .uz_language import search_text
    text=search_text(text)
    words=re.findall(r"[a-z']+|\d+(?::\d+)?",clean(text))
    return [w.strip("'") for w in words if len(w)>=4 or w.isdigit() or ':' in w or w=='gol']

def script_rows(script):
    return [(s,tokens(s)) for raw in script.splitlines() if (s:=raw.strip()) and len(s)<=300 and len(s.split())>=3]

def closest(heard,rows):
    """Retrieve a local quote for Qwen. No language model output is used as copy."""
    if not rows:return ''
    query=tokens(heard)
    if len(query)<2:return ''
    def roots(words):return {w[:5] for w in words}
    key=roots(query)
    best='';score=.34
    for raw,words in rows:
        other=roots(words);hits=key&other
        if not any(len(w)>=4 and not w.isdigit() for w in hits) or len(hits)<2:continue
        similarity=2*len(hits)/(len(other)+len(key))
        if similarity>score:best=raw;score=similarity
    return best

# Retain every qualifier. "mumkin emas" and "mumkin" have opposite
# meanings. Conditional endings can occur without a separate "agar".
QUALIFIERS=re.compile(
    r"\b(?:agar(?:da)?|emas|yo'q|mumkin|ehtimol|kerak|shart|majbur|zarur|kutiladi|"
    r"ochsa|ursa|kiritsa|chiqsa|o'tsa|bo'lsa|qozonsa|yutsa|qolsa|tushsa|qilsa|"
    r"(?:bo'lmay|olma|[a-z']+(?:magan|maydi|olma|madi|masa|maslik|mayotgan|mayapti|maymiz|mayman))[a-z']*)\b")


def evidence_focus(text,focus):
    if not isinstance(focus,str) or not 2<=len(focus.split())<=7 or focus not in text:return ''
    if re.search(r"\d|[?!]|telegram|obuna|hisobida|prognoz|tanlov",norm(focus)):return ''
    if not re.search(r"(?<!\w)"+re.escape(focus)+r"(?!\w)",text):return ''
    if QUALIFIERS.findall(norm(text))!=QUALIFIERS.findall(norm(focus)):return ''
    return focus

def reference_facts(heard,reference,kind,teams):
    """Recover a damaged unit only if the heard value and referent agree."""
    from .football_story import facts,matches,CAUTION,clean
    from .uz_football_facts import NO_LOSS,NO_WIN
    if not reference:return []
    s=clean(heard);src=clean(reference)
    if any(re.search(CAUTION+'|'+NO_LOSS+'|'+NO_WIN+r"|emas|yo'q|magan|bo'lma|\?",v) for v in (s,src)):return []
    names=lambda t:{name for _,_,name in matches(teams,t)}
    if names(reference)!=names(heard) or len(names(heard))>1:return []
    numbers=lambda t:sorted(re.findall(r'\d+(?::\d+)?',t))
    if numbers(s)!=numbers(src) or not numbers(s):return []
    values=facts(reference,kind)
    if not values or not all(m['value'] in numbers(s) for m in values):return []
    heard_values=facts(heard,kind)
    if any(m not in values for m in heard_values):return []
    if len(values)<=len(heard_values):return []
    words=tokens(heard);ref=tokens(reference)
    if SequenceMatcher(None,words,ref,autojunk=False).ratio()<.62:return []
    return values
