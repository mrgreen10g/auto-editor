"""Spoken Telegram mentions anywhere in an Uzbek episode, not just framing."""
import re
from .timeline import Card
from .uzbek import norm

def bind_promos(plan,project,block):
    asset=project.assets.get('telegram')
    if not asset or project.profile!='uz_football' or block.kind!='analysis':return
    for card in plan.cards:
        if card.title!='ТЕЛЕГРАМ' or card.asset or card.line<0 or card.review_id:continue
        if str(card.line) in block.card_overrides:continue
        annotation=block.speech_cards.get(str(card.line),{})
        if annotation.get('title')=='ТЕЛЕГРАМ' and card.text==annotation.get('text'):
            card.asset=asset


def ensure(plan,project):
    asset=project.assets.get('telegram','')
    if not project.profile.startswith('uz_') or not asset:return plan
    for i,line in enumerate(plan.lines):
        text=norm(line.recognized or line.text)
        if 'telegram' not in text:continue
        start,end=line.start,line.end
        if i and line.start-plan.lines[i-1].end<1:
            before=norm(plan.lines[i-1].recognized or plan.lines[i-1].text)
            if re.search(r"do.stlar|qo.shimcha",before) and re.search(r'tahlil|prognoz|youtube',before):start=plan.lines[i-1].start
        for following in plan.lines[i+1:]:
            value=norm(following.recognized or following.text)
            if following.start-end>1.5 or following.end-start>25 or not re.search(r'havola|tavsif|izoh|obuna|kanal',value):break
            end=following.end
        existing=[c for c in plan.cards if c.title=='ТЕЛЕГРАМ' and c.start<end and c.end>start]
        if existing:
            card=existing[0];card.start=min(card.start,start);card.end=max(card.end,end);card.line=-1
            plan.cards=[c for c in plan.cards if c not in existing[1:]]
        else:plan.cards.append(Card(start,end,'ТЕЛЕГРАМ','Telegram',-1,asset))
    return plan
