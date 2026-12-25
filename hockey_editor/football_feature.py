"""Optional director charts for statistics confirmed in the same spoken phrase.

The model selects full-screen treatment. Neither the title nor a value is
generated. The preview and export read the original, checked card metrics.
"""
from dataclasses import asdict
import re

from .football_motion import active,fullscreen
from .football_story import CAUTION,DISPUTED,FORM,GF,GA,GAMES,clean,facts,matches
from .graphics import block_teams

OPTIONS={'form':'full: match results by category','goals':'full: goals scored vs conceded'}


def chart_kind(metrics):
    if not 2<=len(metrics)<=3:return ''
    labels={m.get('label') for m in metrics}
    if len(labels)!=len(metrics):return ''
    if not all(re.fullmatch(r'[0-9]{1,3}',str(m.get('value',''))) for m in metrics):return ''
    if labels=={GF,GA}:return 'goals'
    return 'form' if labels.issubset(FORM) else ''


def evidence(text,teams,expected,subject):
    # A leading "but" introduces the next statistic. A contrast within
    # a sentence may instead separate two different sets of results.
    normalized=re.sub(r'^(?:lekin|ammo|biroq)\b[, ]*','',clean(text))
    if re.search(CAUTION+'|'+DISPUTED,normalized):return
    values={}
    for metric in facts(text,'TAHLIL'):
        label=metric['label']
        if label in values:return
        values[label]=metric['value']
    if any(values.get(k)!=v for k,v in expected.items()):return
    games=values.get(GAMES)
    if games and set(expected).issubset(FORM):
        # A script total can contradict an otherwise plausible breakdown
        # even when ASR missed the total. Verify each source independently.
        count=sum(map(int,expected.values()))
        if not games.isdigit() or count>int(games) or (len(expected)==3 and count!=int(games)):return
    owners={m[2] for m in matches(teams,text)}
    if len(owners)>1 or (owners and subject and subject not in owners):return
    return owners,games


def verified(part,line,visual):
    metrics=visual.get('metrics',[])
    kind=chart_kind(metrics)
    if not kind or not line.recognized.strip():return ''
    if re.search(r'[.;!\n]\s*\w',line.recognized):return ''
    script=part['block'].script
    teams=block_teams(part['block'].title)
    subject=visual.get('subject','')
    expected={m['label']:str(m['value']) for m in metrics}
    spoken=evidence(line.recognized,teams,expected,subject)
    if not spoken:return ''
    owners,games=spoken
    if subject and subject not in owners:return ''
    period=re.findall(r'\d+',visual.get('period',''))
    if period and period!=[games]:return ''
    # A single sentence must witness every number that would appear.
    # Do not fill missing categories, even when the script names them.
    for sentence in re.split(r'[.;!\n]+',script):
        if not sentence.strip():continue
        row=evidence(sentence,teams,expected,subject)
        if not row:continue
        named,total=row
        if owners and named and named!=owners:continue
        if games and total!=games:continue
        return kind
    return ''


def candidate(plan,part,i,card,*,styled=False):
    if (part.get('isolated') or part['block'].kind!='analysis' or i not in part['ids']
            or str(part['ids'].index(i)) in part['block'].card_overrides):return ''
    line=plan.lines[i]
    if (card.line!=i or not card.review_id or card.asset or card.forecast_id
            or line.review_reason or card.review_reason or card.end-card.start<2.6
            or not active(card,'uz_football') or card.visual.get('scene') not in ('form','numbers')
            or any(card.visual.get(k) for k in ('director_feature','feature','series','results','recent','diagram','formation'))
            or any(r['id']==card.review_id for r in plan.review_items)):return ''
    # The scheduler can have just changed layout to full. Nothing else
    # about the original card (including position or text) may change.
    baseline=next((x for x in plan.edit_baseline.get('cards',[]) if x.get('review_id')==card.review_id),None)
    if not baseline or not baseline.get('visual'):return ''
    current=asdict(card)
    if styled and baseline['visual'].get('layout')=='side':
        current['visual']['layout']='side'
    if baseline!=current:return ''
    if any(x is not card and card.start<x.end and x.start<card.end for x in plan.cards+plan.inserts):return ''
    if baseline['visual'].get('layout')=='side' and any(
            c is not card and fullscreen(c) and abs(c.start-card.start)<5 for c in plan.cards):return ''
    return verified(part,line,card.visual)


def offer(plan,part,i):
    """Describe a feasible chart without allowing the model to supply data."""
    cards=[c for c in plan.cards if c.line==i]
    if len(cards)!=1:return ''
    return OPTIONS.get(candidate(plan,part,i,cards[0]),'')


def apply_feature(plan,part,i,card):
    """Upgrade an authorised full-screen shot only after the final checks."""
    if not fullscreen(card):return False
    kind=candidate(plan,part,i,card,styled=True)
    if not kind:return False
    card.visual['director_feature']=kind
    return True


def render(im,v,p):
    """Independent bars share one absolute scale, never a fictional timeline."""
    from PIL import ImageDraw
    from .football_art import ease,slash,label,_crest,PAPER,MINT,GOLD,COLORS,LABELS
    d=ImageDraw.Draw(im)
    form=v['director_feature']=='form'
    title='O‘YIN NATIJALARI' if form else 'HUJUM VA HIMOYA'
    name=v.get('subject','')
    progress=min(1,ease(p))
    left=round(80-(1-progress)*60)
    slash(d,left,69,18,28,GOLD,8)
    label(d,(left+32,83),title if name else 'FUTBOL   /   TAHLIL',25,MINT,650)
    label(d,(left,152),(name or title).upper(),60,PAPER,960)
    if v.get('period'):label(d,(1195,83),v['period'].upper(),22,PAPER,408,'rm')
    _crest(im,v,0,1130,156,92)
    d.line((80,221,1200,221),fill='#367175',width=2)

    counts={m['label']:int(m['value']) for m in v['metrics']}
    rows=[key for key in (FORM if form else (GF,GA)) if key in counts]
    unit={GF:'URILGAN GOL',GA:'O‘TKAZILGAN GOL'} if not form else LABELS
    scale=max(1,*counts.values())
    step=402/len(rows)
    for i,key in enumerate(rows):
        z=min(1,ease(p,.05+i*.10,.51))
        if z<=0:continue
        y=round(233+(i+.5)*step+(1-z)*25)
        count=counts[key]
        color=COLORS[key]
        label(d,(84,y),unit[key],30,PAPER,292)
        label(d,(1188,y),str(count),round(66+24*z),color,150,'rm')
        # Render the filled portion only. Empty slots could be mistaken
        # for additional losses or draws for incomplete match records.
        x=402
        width=604
        d.line((x,y+34,x+width,y+34),fill='#347575',width=2)
        if scale<=24:
            cell=width/scale
            for j in range(count):
                fraction=min(1,max(0,z*count-j))
                w=round((cell-min(7,cell*.17))*fraction)
                if w>2:slash(d,round(x+j*cell),y-23,w,46,color,min(10,w//3))
        else:
            w=round(width*z*count/scale)
            if w:slash(d,x,y-23,w,46,color,min(10,w//3))
    return im
