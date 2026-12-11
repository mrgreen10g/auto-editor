"""Presentation must not be a second, destructive fact-selection pass."""
import copy
import re

REVISION = 2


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


def decorate(cards,block):
    from .football_motion import VERSION
    from .graphics import block_teams
    from .team_names import football_positions
    from .uz_football_facts import norm
    teams=[t for t in block_teams(block.title) if t]
    result=[];side=0;last_full=-100
    for original in sorted(cards,key=lambda c:c.start):
        if not original.visual or original.visual.get('sport')!='football' or original.asset:
            result.append(original);continue
        if original.visual.get('source')!=original.text:
            result.append(original);continue  # User-edited text is not stale evidence.
        c=copy.deepcopy(original);data=c.visual;source=data['source']
        owners=[t for t in teams if football_positions(t,source,teams)]
        summary,clipped=concise(source)
        # A mention is not an owner ("against Liverpool"). Never inherit the
        # previous team's identity into a new sentence, particularly after ASR gaps.
        owner=''
        if len(owners)==1:
            hits=football_positions(owners[0],source,teams)
            a,z=hits[0]
            if a<14 and not re.match(r'\s+qarshi',norm(source[z:])):owner=owners[0]
        metrics=data.get('metrics',[])
        ambiguous=len(owners)>1 and metrics and not all(m['label']=='Hisob' for m in metrics)
        # Mixed-team prose stays as a compact source statement. A chart assigning
        # every number to both clubs would be false. Do not delete the whole card.
        if ambiguous:
            data['metrics']=[];metrics=[]
            c.review_reason=c.review_reason or 'В одной фразе несколько команд: сохранена краткая цитата. Проверьте разделение статистики.'
        if clipped:
            c.review_reason=c.review_reason or 'Длинная распознанная фраза сокращена многоточием. Уточните краткую формулировку; исходный текст сохранён.'
        # Hypothetical statements are never rendered as actual results, including
        # the ordinal/series extractors that run after the basic metric parser.
        hypothetical=bool(re.search(r'\bagar\b|mumkin|ehtimol|kutil|degani emas',norm(source)))
        if hypothetical:data['metrics']=[];metrics=[]
        series=re.search(r"ketma.ket\s+(\d+)\s*(?:ta\s*)?(g.alaba|mag.lubiyat)",norm(source))
        series=(dict(count=int(series[1]),result='W' if series[2].startswith('g') else 'L')
                if series and not hypothetical and not ambiguous else None)
        comparable=bool(owner) and len(metrics)==2 and (all('goll' in m['label'].lower() for m in metrics)
                   or all(m['label'] in ('G‘alabalar','Mag‘lubiyatlar','Duranglar') for m in metrics))
        full=bool((comparable or data.get('formation') or len(metrics)>=3
                   or series and series['count']>=4) and c.end-c.start>=3 and c.start-last_full>=25)
        if full:last_full=c.start
        data.update(design=VERSION,editor_revision=REVISION,layout='full' if full else 'side',
                    side='left' if side%2==0 else 'right',subject=owner,
                    summary=summary,headline=summary,series=series,comparable=comparable)
        side+=1
        # Keep a sample size and its result together. Split independent metrics
        # into opposite sides only when their shared ownership is explicit.
        if not full and owner and len(metrics)==2 and all(m['label'] not in ('Uchrashuvlar','Tur','Daqiqa','Hisob') for m in metrics):
            for j,metric in enumerate(metrics):
                part=copy.deepcopy(c);part.visual['metrics']=[metric];part.visual['side']='left' if j==0 else 'right';result.append(part)
        else:result.append(c)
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
        for c in decorate(enrich(b,lines,[]),b):
            c.line+=offset
            ident=plan.lines[c.line].review_id or str(c.line)
            c.review_id=hashlib.sha256(f'football-v2:{b.uid}:{ident}:{c.visual.get("side")}'.encode()).hexdigest()[:20]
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
