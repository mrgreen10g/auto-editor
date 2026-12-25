"""Uzbek football only. Recover literal, fixture-local bets without a model call."""
from dataclasses import asdict
import re

from .football_evidence import speech_only
from .graphics import block_teams
from .uzbek import norm

_LABEL=r"\b(?:prognozim|tanlovim)(?:iz)?\b[ \t]*"
_CUE=re.compile(_LABEL+r"(?:[:：–—]|-(?!\d))?[ \t]*",re.I)
EXPLICIT=re.compile(_LABEL+r"[:：]",re.I)
_EMPTY=re.compile(r"уточнит|проверьте|не (?:найден|определ|распознан)|введите|"
                  r"\b(?:telegram\w*|obuna\w*|tanlamayman|olmayman|aniqlanmagan|topilmadi)\b")
_MARKET=re.compile(r"\b(?:[xх]2|1[xх]|12|[pп][12]|[xх]|durang\w*|[gq]'?alaba\w*|"
                   r"yuta\w*|yutqazma\w*|mag'?lub\w*|g'olib\w*|(?:chiq|o't|yeng|osh|och)adi|"
                   r"(?:ur|kirit)(?:adi|maydi)|go'?l\w*|fora\w*|total\w*|penalti\w*|kartochka\w*|burchak\w*|"
                   r"ko'p|kam|yuqori|past|btts|over|under|[io]?t[bm]|f[12]|"
                   r"побед\w*|ничья|тотал\w*|фора\w*|т[бм])\b|\d+\s*:\s*\d+")


def has_prediction(text,owner=None):
    """Labels, unresolved prompts and fixture names are not betting conditions."""
    s=norm(text or '').strip(' .!–—-:…')
    if not s or _EMPTY.search(s) or '?' in s:return False
    if owner:
        if s in {norm(v).strip() for v in (owner.title,*block_teams(owner.title))}:return False
    if re.fullmatch(r"(?:total|fora|jami gollar|gol|ставка|прогноз|тотал|фора)",s):return False
    if re.search(r"\b(?:va|yoki|tadan|dan|uchun)$",s):return False
    return bool(_MARKET.search(s))


def marked_pick(text,owner=None):
    """Read the entire choice after its marker, also across an editorial newline.

    Keep decimals, signs, qualifiers and both halves of a compound bet. Reject
    multiple different choices instead of assigning the last one to a fixture.
    """
    proposals=[]
    for m in _CUE.finditer(text):
        body=re.split(r"!|(?<!\d)\.|\.(?!\d)|\n\s*\n",text[m.end():],1)[0]
        if _CUE.search(body):return ''
        choice=' '.join(body.split()).strip(' *«»“”"')
        if len(choice)>160 or not has_prediction(choice,owner):continue
        if choice not in proposals:proposals.append(choice)
    return proposals[0] if len(proposals)==1 else ''


def scripted_pick(owner,lines):
    """Return None for ordinary scripts, or the single labelled selection.

    Read before splitting into lines for ASR. A colon and the bet can occupy
    separate lines, and the generic compact formatter drops some qualifiers.
    """
    markers=[i for i,line in enumerate(lines) if EXPLICIT.search(line)]
    if not markers:return None
    for i in reversed(markers):
        if str(i) in owner.card_overrides:return owner.card_overrides[str(i)]
    return marked_pick(owner.script,owner)


def _owner(project,plan,card,task=None):
    blocks={b.uid:b for b in project.blocks if b.kind=='analysis'}
    section=next((s for s in plan.sections if s['start']<=card.start<s['end']),{})
    if card.forecast_id:return blocks.get(card.forecast_id)
    uid=section.get('block_id') or (task or {}).get('block_id')
    if uid in blocks:return blocks[uid]
    if len(blocks)==1:return next(iter(blocks.values()))


def _prediction_text(plan,card,owner):
    """Use a script only inside its own analysis, including that owner's recap."""
    if not _CUE.search(card.text) and has_prediction(card.text,owner):return card.text
    choice=marked_pick(card.text,owner)
    if choice:return choice
    if not owner:return ''
    body=marked_pick(owner.script,owner)
    if body:return body
    # ASR may omit punctuation or start a new segment just after the marker.
    # Do not borrow the next match's selection, or a nearby promo or recap.
    if plan.sections:
        section=next((s for s in plan.sections if s.get('block_id')==owner.uid),None)
        if not section:return ''
        lo=section['line_start'];lines=plan.lines[lo:lo+section['line_count']]
    else:lines=plan.lines
    spoken=' '.join(l.recognized.strip() or ' '.join(w.get('word','').strip() for w in l.words)
                    for l in lines)
    return marked_pick(spoken,owner)


def resolve_picks(project,plan):
    """Accept real automatic selections and keep every missing bet reviewable."""
    if project.profile!='uz_football' or speech_only(plan.lines):return 0
    base={c['review_id']:c for c in (plan.edit_baseline or {}).get('cards',[]) if c.get('review_id')}
    tasks={t['id']:t for t in plan.review_items}
    accepted=0
    for card in plan.cards:
        if card.title!='ПРОГНОЗ' or card.asset:continue
        key=card.review_id
        if key not in base or base[key]!=asdict(card):continue
        task=tasks.get(key)
        if task and (task['status']!='pending' or task.get('manual_pending')):continue
        owner=_owner(project,plan,card,task)
        if owner and owner.card_overrides:
            from .alignment import split_script
            offset=next((s['line_start'] for s in plan.sections if s.get('block_id')==owner.uid),0)
            if str(card.line-offset) in owner.card_overrides:continue
            # A generated placeholder has no line index. Do not recover text
            # that the editor deliberately removed from the labelled cue.
            if owner.script.strip() and any(str(i) in owner.card_overrides and _CUE.search(s)
                                            for i,s in enumerate(split_script(owner.script))):continue
        text=_prediction_text(plan,card,owner)
        if text:
            if task:
                task.update(status='confirmed',auto=True,auto_reason='pick')
                accepted+=1
            if text!=card.text:
                if task:task['source_pick']=card.text
                card.text=text
                card.visual={}
            card.review_reason=''
        else:
            if not card.text.strip():card.text=(owner.title+' — ' if owner else '')+'уточните прогноз'
            card.review_reason='Текст ставки не найден. Укажите прогноз или удалите плашку.'
            if not task:
                section=next((s for s in plan.sections if s['start']<=card.start<s['end']),{})
                from .review import heard_context
                task=dict(id=key,block_id=section.get('block_id',owner.uid if owner else ''),
                          start=card.start,end=card.end,status='pending',script='',
                          recognized=heard_context(plan,card.start,card.end))
                plan.review_items.append(task)
            task['reason']=card.review_reason
        base[key].update(asdict(card))
    return accepted
