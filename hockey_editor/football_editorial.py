"""Presentation must not be a second, destructive fact-selection pass."""
import copy
import re

REVISION = 3


def concise(source, limit=110):
    """Extract a short intact sentence/clause, never rewrite its numbers/negation.

    An ellipsis is explicit when a long ASR sentence cannot fit. Its complete
    evidence remains in Card.text; the caller adds a review task in this case.
    """
    from .uz_football_facts import classify
    text=' '.join(source.split()).strip()
    text=re.sub(r"^(?:Demak|Demek|Eng qizig'i|Qizig'i|Bundan tashqari)[,:]?\s+",'',text,flags=re.I)
    if len(text)<=limit:return text,False
    sentences=re.split(r'(?<=[.!;])\s+',text)
    candidates=[s for s in sentences if classify(s) and len(s)<=limit]
    if candidates:return candidates[0],False
    # Do not sever a condition from its consequence at a comma.
    if not re.search(r'\bagar\b|mumkin|ehtimol|emas|yo.q',text,re.I):
        candidates=[s.strip(' ,') for s in re.split(r',\s+|\s+ammo\s+|\s+lekin\s+',text)
                    if classify(s) and 20<=len(s.strip())<=limit]
        if candidates:return candidates[0],False
    return text[:limit-1].rsplit(' ',1)[0].rstrip(' ,')+'…',True


def decorate(cards,block,lines=None,fixtures=()):
    from .football_motion import VERSION
    from .graphics import block_teams
    from .football_story import (facts,clean,collect,topic,matches,CAUTION,FORM,
        GF,GA,GAMES,WIN,LOSS,DRAW,PTS,RANK)
    teams=[t for t in block_teams(block.title) if t]
    if block.kind!='analysis' and fixtures:teams=list(dict.fromkeys(t for name in fixtures for t in block_teams(name) if t))
    if lines is not None:cards=collect(block,lines,cards)
    result=[];last_full=-100
    for original in sorted(cards,key=lambda c:c.start):
        if (original.asset or original.visual.get('sport')!='football'
                or original.visual.get('source')!=original.text):
            result.append(original);continue
        c=copy.deepcopy(original);data=c.visual;source=c.text
        # Always parse intact speech when available. Pre-normalised digits lose
        # ordinals and can collapse multiword Uzbek numbers.
        raw=lines[c.line].text if lines is not None and 0<=c.line<len(lines) else source
        if data.get('speech'):raw=data['speech']
        t=clean(raw);hypothetical=bool(re.search(CAUTION,t))
        summary,clipped=concise(source)
        headline,diagram=topic(raw,c.title,data.get('focus',''))
        owners=matches(teams,raw)
        owner=''
        if len(owners)==1:
            a,z,name=owners[0]
            if not re.match(r'\s+qarshi',raw[z:].lower()) and (
                    a<15 or re.search(r"\b(?:demak|endi|demek)\b",t[:a])
                    or re.match(r"\s+esa\b",raw[z:].lower())):owner=name
        metrics=facts(raw,c.title)
        if not metrics and not hypothetical and raw!=source and not re.search(r"olma|urmagan|emas|bekor",t):
            metrics=facts(source,c.title)
        series=None
        if not hypothetical:
            run=re.search(r"ketma.ket\s+(\d+)\s*(?:ta\s*)?(g.alaba|mag.lubiyat)",t)
            if run and not re.search(r"qozonma|olma|emas",t):
                series=dict(count=int(run[1]),result='W' if run[2].startswith('g') else 'L')
        data.update(design=VERSION,editor_revision=REVISION,layout='side',side='right',
                    subject=owner,summary=summary,headline=headline,series=series,
                    diagram=diagram,metrics=metrics,period='',scene='fact')
        if len(owners)>2:
            metrics=[];data.update(metrics=[],series=None);series=None
            c.review_reason=c.review_reason or 'Упомянуты несколько матчей. Проверьте принадлежность чисел.'
        if len(owners)==2 and metrics and not all(m['label']=='Hisob' for m in metrics):
            a,b=owners
            left_text=raw[a[0]:b[0]];right_text=raw[b[0]:]
            if re.search(r"o.rin",right_text) and re.search(r"(?:inchi|nchi)\W*$",left_text):
                left_text=left_text.rstrip(' ,“–—')+' o‘rin'
            left=facts(left_text,c.title);right=facts(right_text,c.title)
            common={m['label'] for m in left}&{m['label'] for m in right}
            # Two clubs cannot occupy the same table position. A dropped tens
            # word is common in speech. Keep corroborated points separately.
            if RANK in common and [m['value'] for m in left if m['label']==RANK]==[m['value'] for m in right if m['label']==RANK]:
                common.discard(RANK)
                c.review_reason=c.review_reason or 'У двух команд распознано одно и то же место. Позиции скрыты до проверки.'
            common-= {GAMES,'Daqiqa','Tur','Hisob','Ochkolar farqi'}
            two_topics=(block.kind!='analysis' and len(left)>=2 and len(right)>=2
                        and not any(m['label']==RANK for m in left+right))
            if (common or two_topics) and not hypothetical and not data.get('results'):
                for side,team,values in [('left',a[2],left),('right',b[2],right)]:
                    item=copy.deepcopy(c)
                    shown=values if two_topics else [m for m in values if m['label'] in common]
                    item.visual.update(side=side,subject=team,metrics=shown[:3],scene='comparison',series=None)
                    result.append(item)
                continue
            metrics=[];data.update(metrics=[],series=None);series=None
            c.review_reason=c.review_reason or 'Несколько команд и разные показатели. Проверьте разделение статистики.'
        if clipped and not metrics:
            c.review_reason=c.review_reason or 'Длинная фраза. Проверьте краткий заголовок по исходному тексту.'
        if hypothetical:data.update(metrics=[],series=None,formation=[]);metrics=[]
        if re.search(r"o.zaro",t):data['period']='O‘ZARO BAHSLAR'
        if diagram and hypothetical:data['period']='EHTIMOLIY SSENARIY'
        games=next((m for m in metrics if m['label']==GAMES),None)
        if games and len(metrics)>1:
            prefix='SO‘NGGI ' if re.search('so.ng|oxirgi',t) else ''
            data['period']=(data['period']+'  ·  ' if data['period'] else '')+prefix+games['value']+' O‘YIN'
            metrics=[m for m in metrics if m['label']!=GAMES];data['metrics']=metrics
        if data.get('results'):
            data.update(subject=data['run_team'],scene='results',metrics=[],period='',series=None)
        elif data.get('formation') or (diagram and not metrics):data['scene']='pitch'
        elif series or any(m['label'] in FORM for m in metrics):data['scene']='form'
        elif any(m['label']=='Hisob' for m in metrics):data['scene']='score'
        elif metrics:data['scene']='numbers'
        if len({m['label'] for m in metrics})!=len(metrics) and not data.get('results'):
            data.update(metrics=[],scene='fact',series=None)
            c.review_reason=c.review_reason or 'В речи несколько значений одного показателя. Проверьте контекст.'
        labels={m['label'] for m in data['metrics']}
        data['comparable']=bool({GF,GA}<=labels or len(labels.intersection(FORM))>=2)
        strong=(data['scene']=='results' or data.get('formation') or data['comparable']
                or len(labels)>=3 or series and series['count']>=4 or {PTS,RANK}<=labels)
        if (strong or data['scene']=='pitch' and diagram) and c.end-c.start>=2.05 and c.start-last_full>=(7 if strong else 14):
            data['layout']='full';last_full=c.start
        if data['scene']=='form' and len(labels.intersection(FORM))==2 and re.search(r"\d+ ta \w+ va \d+ ta",t) and not games:
            # Missing pole of a three-outcome record: do not normalize two values to 100%.
            data['comparable']=False
        if lines is not None and not data.get('metrics') and data['scene']=='fact' and not data.get('series'):
            # No generic duplicate title over the presenter. Retain the timed
            # evidence in plan.lines, including the complete text for editing.
            if (headline.casefold()==c.title.casefold() or headline=='Safardagi o‘yin') and len(lines)>8:continue
        if lines is not None and len(lines)>8:
            c.end=min(c.end,c.start+(6.4 if data['layout']=='full' else 4.7))
            if data['scene']=='fact' and any(0<=c.start-x.start<14 and x.visual.get('headline')==headline for x in result):continue
        result.append(c)
    return result


def restore(plan,project,block=None):
    """Rebuild only automatic information from already timed speech, once.

    This operates in the edited output timebase: no re-ASR, no changed cuts,
    inserts or audio. Baseline deltas protect manual edits AND deleted cards.
    Unknown legacy cards are retained rather than assumed to be automatic.
    """
    if project.profile!='uz_football' or not project.settings.informative_cards or plan.football_cards_revision>=REVISION:return plan
    if not plan.lines or not plan.sections and block is None:return plan
    from dataclasses import asdict
    from .uz_football_facts import enrich
    from .card_schedule import exclusive
    from .timeline import frame
    import hashlib
    blocks={b.uid:b for b in [project.intro,*project.blocks,project.outro]}
    sections=plan.sections or [dict(block_id=block.uid,line_start=0,line_count=len(plan.lines))]
    eligible={i for s in sections if s.get('kind')!='disclaimer' and (block and not plan.sections or s['block_id'] in blocks)
              for i in range(s['line_start'],min(len(plan.lines),s['line_start']+s['line_count']))}
    if not eligible:return plan
    baseline=plan.edit_baseline.setdefault('cards',[])
    old={x.get('review_id'):x for x in baseline if x.get('review_id')}
    current={x.review_id:x for x in plan.cards if x.review_id}
    blocked={x.get('line',-1) for key,x in old.items() if key not in current}
    blocked.update(c.line for c in plan.cards if c.line>=0 and old.get(c.review_id)!=asdict(c))
    retained=[];replaced=set()
    for c in plan.cards:
        base=old.get(c.review_id)
        if c.line in eligible and c.line not in blocked and base and base==asdict(c) and c.visual.get('sport')=='football' and c.visual.get('source')==c.text:
            replaced.add(c.review_id)
        else:
            retained.append(c)
            if c.line>=0:blocked.add(c.line)
    generated=[]
    for section in sections:
        b=block if block and not plan.sections else blocks.get(section['block_id'])
        if not b or section.get('kind')=='disclaimer':continue
        offset=section['line_start'];lines=copy.deepcopy(plan.lines[offset:offset+section['line_count']])
        for i,line in enumerate(lines):
            if offset+i in blocked:line.text=''
        fixtures=[blk.title for blk in project.blocks if blk.kind=='analysis']
        for c in decorate(enrich(b,lines,[]),b,lines,fixtures):
            c.line+=offset
            ident=plan.lines[c.line].review_id or str(c.line)
            c.review_id=hashlib.sha256(f'football-v3:{b.uid}:{ident}:{c.visual.get("side")}'.encode()).hexdigest()[:20]
            # Existing user cards always win their intervals; never trim/reorder them.
            spans=[(c.start,c.end)]
            for busy in retained:
                remaining=[]
                for lo,hi in spans:
                    if busy.start>=hi or busy.end<=lo:remaining.append((lo,hi))
                    else:
                        if busy.start-lo>=.5:remaining.append((lo,busy.start))
                        if hi-busy.end>=.5:remaining.append((busy.end,hi))
                spans=remaining
            if not spans:continue
            c.start,c.end=map(frame,max(spans,key=lambda x:x[1]-x[0]))
            generated.append(c)
    generated,_=exclusive(generated)
    plan.cards=sorted(retained+generated,key=lambda c:c.start)
    plan.edit_baseline['cards']=[x for x in baseline if x.get('review_id') not in replaced]+[asdict(c) for c in generated]
    plan.review_items=[x for x in plan.review_items if x['id'] not in replaced]
    for c in generated:
        line=plan.lines[c.line];reason=c.review_reason or line.review_reason
        if reason:
            plan.review_items.append(dict(id=c.review_id,block_id=next((s['block_id'] for s in sections if s['line_start']<=c.line<s['line_start']+s['line_count']),''),
                start=c.start,end=c.end,reason=reason,script=c.text,recognized=line.recognized or line.text,status='pending'))
    plan.football_cards_revision=REVISION
    plan.warnings.append(f'Восстановлены информационные плашки из сохранённой речи: {len(generated)}. Ручные правки и вырезки сохранены.')
    return plan
