"""Convert model choices to a bounded, reversible timeline in output time."""
import copy
import hashlib
import re
from dataclasses import asdict
from .football_director import cue
from .football_motion import active,camera,fullscreen
from .timeline import Card,Insert,frame,format_time,norm
from .review import update_task_times

LOCKED={'ПРОГНОЗ','ТЕЛЕГРАМ','ПОДПИСКА','РАЗБОР МАТЧА','СМЕНА МАТЧА',
        'ИТОГИ ВЫПУСКА','УСЛОВИЯ ПРОГНОЗА','ОЖИДАЕМЫЙ СЧЁТ','КОЭФФИЦИЕНТЫ'}


def intersects(a,z,items,skip=None,margin=0):
    return any(x is not skip and a<x.end+margin and x.start<z+margin for x in items)


def description(c):
    v=c.visual
    metrics=' '.join(str(m['value'])+' '+m['label'] for m in v.get('metrics',[]))
    return ' '.join(filter(None,[v.get('layout',''),v.get('scene',''),v.get('subject',''),
                                  metrics or v.get('headline') or c.text]))[:108]


def footage(project,plan,part):
    """Only vetted play footage, with a unique, anchored mention in this section."""
    from .goals import source_signature
    block=part['block']
    if (project.settings.insert_frequency=='none' or project.settings.use_manual_clips
            or block.kind!='analysis' or part['isolated']):return {}
    sources={m.id:m for m in project.matches if m.id in block.match_ids and m.sport=='football'}
    result={}
    for event in block.events:
        s=event.selection
        source=sources.get(event.source_id)
        if not source or event.skipped or event.kind!='play' or not s or not s.accepted:continue
        if not 0<=s.source_start<=s.event_time<s.source_end or not 1<=s.source_end-s.source_start<=60:continue
        phrase=norm(event.phrase)
        if not phrase:continue
        ids=[i for i in part['ids'] if phrase in norm(plan.lines[i].recognized)]
        if len(ids)!=1:continue
        try:
            if source_signature(source)!=s.source_signature:continue
        except OSError:continue
        if any(c['path']==source.path and c['source_in']<s.source_end and
               s.source_start<c['source_in']+c['end']-c['start'] for c in plan.edit_baseline['inserts']):continue
        result[ids[0]]=(source.path,event)
    return result


def inputs(project,plan,parts):
    from .football_angles import duel
    baseline={b.get('review_id'):b for b in plan.edit_baseline['cards'] if b.get('review_id')}
    decisions={r['id'] for r in plan.review_items if r['status']!='pending'}
    missing=set(baseline)-{c.review_id for c in plan.cards}
    deleted=[baseline[k] for k in missing]
    cuts={i['label'] for i in plan.edit_baseline['inserts']}-{c.label for c in plan.inserts}
    rows={};clips={}
    for part in parts:
        clips.update(footage(project,plan,part))
        for index,i in enumerate(part['ids']):
            line=plan.lines[i]
            cards=[c for c in plan.cards if c.line==i]
            keep=(str(index) in part['block'].card_overrides or part['block'].kind!='analysis'
                  or any(b.get('line')==i or line.start<b['end'] and b['start']<line.end for b in deleted)
                  or any(norm(label) and norm(label) in norm(line.recognized) for label in cuts))
            paired=not keep and not part['isolated'] and len(cards)<=2 and duel(part['block'],line.recognized)
            merge=bool(paired and len(cards)==2 and all(c.visual.get('scene')=='comparison' and not c.review_reason and not any(t['id']==c.review_id for t in plan.review_items) for c in cards))
            for c in cards:
                v=c.visual
                if (c.asset or c.forecast_id or c.title in LOCKED or c.review_id in decisions
                    or baseline.get(c.review_id)!=asdict(c) or not active(c,'uz_football')
                    or any(v.get(k) for k in ('feature','results','recent'))
                    or v.get('scene')=='comparison' and not merge):
                    keep=True
            if (len(cards)>1 and not merge) or intersects(line.start,line.end,plan.inserts):keep=True
            if not cards and any(c.line!=i and c.start<=line.start and c.end>=line.end for c in plan.cards):keep=True
            rows[i]=dict(locked=keep,footage=i in clips and not keep,duel=bool(paired and not keep),paired=merge,
                         card=description(cards[0]) if cards else 'gap')
    return rows,clips


def place_clip(plan,part,line,clip,frequency,focus):
    if not clip or frequency=='none' or (frequency=='low' and len(plan.inserts)>=10):return False
    path,event=clip
    s=event.selection
    gap,maximum={'low':(15,3.5),'normal':(8,5),'high':(3,7)}[frequency]
    start=frame(max(cue(line,focus),part['start']+5))
    end=frame(min(line.end,part['end'],start+maximum,start+s.source_end-s.source_start))
    length=end-start
    if length<1 or intersects(start,end,plan.cards) or intersects(start,end,plan.inserts,margin=gap):return False
    offset=max(s.source_start,min(s.event_time-length*.5,s.source_end-length))
    if any(c.path==path and offset<c.source_in+c.end-c.start and c.source_in<offset+length for c in plan.inserts):return False
    insert=Insert(path,start,end,offset,event.phrase,s.context_label,s.source_start,s.source_end)
    plan.inserts.append(insert)
    plan.edit_baseline['inserts'].append(asdict(insert))
    return True


def addition(plan,part,i,action,focus,reference):
    """Re-use the broadcast renderer and numeric extraction. Qwen supplies no figures."""
    from .football_editorial import decorate
    from .football_evidence import reference_facts
    from .football_story import clean,CAUTION,matches,topic,facts
    from .graphics import block_teams
    from .uz_football_facts import visual,classify
    line=plan.lines[i];heard=line.recognized.strip()
    if re.search(r'telegram|prognoz|obuna|tanlov|\?',clean(heard)):return
    block=part['block']
    if part['isolated']:
        block=copy.copy(block);block.title='';block.script=''
    teams=[t for t in block_teams(block.title) if t]
    title=classify(heard) or 'TAHLIL'
    if len({m[2] for m in matches(teams,heard)})>1:return
    data=visual(heard,title)
    _,diagram=topic(heard,title,focus)
    has_figures=bool(facts(heard,title)) and not re.search(CAUTION,clean(heard))
    if not (has_figures or diagram or focus):return
    if not focus and not has_figures and re.search(CAUTION,clean(heard)):return
    start=frame(max(part['start'],line.start if has_figures else cue(line,focus)))
    end=frame(min(part['end'],line.end,start+(6.4 if action=='full' else 4.7)))
    if end-start<1.6 or intersects(start,end,plan.cards,margin=.05) or intersects(start,end,plan.inserts):return
    data.update(speech=heard,focus=focus,direction=action)
    result=decorate([Card(start,end,title,data['source'],line=i,visual=data)],block)
    if len(result)!=1:return
    c=result[0];v=c.visual
    v.update(layout='side',side='left')
    if v['scene']=='spotlight':v['scene']='fact'
    if not (v.get('metrics') or v.get('diagram') or v.get('series') or focus):return
    if not v.get('metrics') and not v.get('diagram') and focus:v['headline']=focus
    if reference and reference_facts(heard,reference,title,teams):
        # A proposed reference never authorises silent substitution.
        c.review_reason='В сценарии есть дополнительные показатели. Сверьте с записью.'
    if any(abs(c.start-other.start)<12 and (c.text==other.text or
        (not v.get('metrics') and other.visual.get('headline')==v['headline'])) for other in plan.cards):return
    c.review_id=hashlib.sha256((block.uid+'|director|'+line.review_id+'|'+heard).encode()).hexdigest()[:20]
    if any(b.get('review_id')==c.review_id for b in plan.edit_baseline['cards']):return
    if any(other.review_id==c.review_id for other in plan.cards):return
    c.review_reason=c.review_reason or line.review_reason
    plan.cards.append(c)
    return c


def styling(plan,c,action,focus,observation):
    v=c.visual
    if action=='side' and observation.get('left')!='occupied':
        if v['scene']!='pitch' and len(v.get('metrics',[]))<=3:
            v.update(layout='side',side='left')
            if v.get('scene')=='spotlight':v['scene']='fact'
    elif action=='full' and c.end-c.start>=2.05:
        if intersects(c.start,c.end,plan.cards,c) or intersects(c.start,c.end,plan.inserts):return
        if any(x!=c and fullscreen(x) and abs(x.start-c.start)<5 for x in plan.cards):return
        if v.get('metrics') or v.get('diagram') or v.get('formation') or v.get('series'):
            v.update(layout='full')
        elif focus:
            v.update(layout='full',scene='spotlight',headline=focus,focus=focus)


def flag(plan,part,line,card,reference):
    if any(t['id']==card.review_id for t in plan.review_items):return
    card.review_reason=card.review_reason or 'ИИ отметил возможное расхождение. Сверьте плашку и речь.'
    plan.review_items.append(dict(id=card.review_id,block_id=part['block'].uid,start=card.start,end=card.end,
        reason=card.review_reason,script=reference or line.text,recognized=line.recognized,status='pending'))


def duplicate(plan,card,earlier):
    if not card or card.review_reason or any(t['id']==card.review_id for t in plan.review_items):return False
    for other in plan.cards:
        if other.line!=earlier or not 0<card.start-other.start<20 or other.text!=card.text:continue
        if not active(other,'uz_football') or other.asset or other.title!=card.title:continue
        if all(card.visual.get(k)==other.visual.get(k) for k in
               ('subject','metrics','period','series','headline','diagram','formation')):return True
    return False


def disagreement(part,heard,reference):
    """Check selected semantic matches against the actual words independently."""
    if not reference:return False
    from .football_story import facts,matches
    from .graphics import block_teams
    teams=block_teams(part['title'])
    owners=lambda s:{name for _,_,name in matches(teams,s)}
    a,b=owners(heard),owners(reference)
    if a and b and a.isdisjoint(b):return True
    def measures(text):
        result={}
        for m in facts(text,'TAHLIL'):result.setdefault(m['label'],set()).add(m['value'])
        return result
    if a and b:
        from .football_scenes import owned_facts
        expected=owned_facts(teams,reference)
        actual=owned_facts(teams,heard)
        if any(k in expected and values-expected[k] for k,values in actual.items()):return True
    script=measures(reference)
    return any(k in script and v.isdisjoint(script[k]) for k,v in measures(heard).items())


def comparison(plan,part,i,base):
    from .football_angles import duel
    from .football_motion import VERSION
    from .uz_football_facts import visual
    from .timeline import Card
    line=plan.lines[i]
    if part['isolated']:return
    data=duel(part['block'],line.recognized)
    if not data:return
    existing=[c for c in plan.cards if c.line==i]
    if any(c.review_reason or c.asset or base.get(c.review_id)!=asdict(c) or
           any(t['id']==c.review_id for t in plan.review_items) for c in existing):return
    a=frame(max(part['start'],line.start))
    z=frame(min(part['end'],line.end,a+5.25))
    if z-a<2.6 or intersects(a,z,plan.inserts):return
    if any(c.line!=i and ((c.start<z and a<c.end) or (fullscreen(c) and abs(a-c.start)<5)) for c in plan.cards):return
    title='JAMOALAR TAQQOSLOVI'
    v=visual(line.recognized,title)
    v.update(design=VERSION,layout='full',scene='duel',feature='duel',metrics=[],subject='',
             teams=data['teams'],details=data,speech=line.recognized)
    key=hashlib.sha256((part['block'].uid+'|duel|'+str(i)+'|'+line.recognized).encode()).hexdigest()[:20]
    if key in base or any(c.review_id==key for c in plan.cards):return
    reason='Проверьте неточно распознанное число очков по сценарию.' if data.get('review') else line.review_reason
    card=Card(a,z,title,v['source'],line=i,visual=v,review_id=key,review_reason=reason)
    for old in existing:
        plan.cards.remove(old)
        plan.edit_baseline['cards'].remove(base[old.review_id])
    plan.cards.append(card)
    return card


def schedule(project,original,parts,options,clips,decisions,changes,vision):
    plan=copy.deepcopy(original)
    base={c.get('review_id'):c for c in plan.edit_baseline['cards']}
    touched={}
    for part in parts:
        for i in part['ids']:
            item=decisions.get(i)
            if not item:continue
            line=plan.lines[i];edit=changes.get(i,{})
            action=edit.get('show',item['show'])
            focus=edit.get('focus') or item['focus']
            ref=part['paragraphs'][item['ref']] if item['ref']>=0 else ''
            obs=vision.get(i,{})
            line.direction=info=dict(role=item['role'],requested=item['show'],focus=focus,
                reference=ref,review=edit.get('show',''),frame=obs.get('frame','unknown'))
            if item['role'] in ('false_start','service'):
                note='ИИ · '+format_time(line.start)+' · Возможна служебная речь или незаконченная фраза.'
                if note not in plan.warnings:plan.warnings.append(note)
            if obs.get('frame')!='medium' or obs.get('movement') in ('high','cut'):
                info['camera']='hold'
            if options[i]['locked'] or item['role']!='analysis':continue
            card=next((c for c in plan.cards if c.line==i),None)
            if disagreement(part,line.recognized,ref):
                info['review']=action='check'
            if (action=='compare' or (action=='full' and options[i].get('paired'))) and options[i].get('duel'):
                merged=comparison(plan,part,i,base)
                if merged:
                    info['added']=not card
                    info['compared']=True
                    touched[merged.review_id]=merged
                    if merged.review_reason:flag(plan,part,line,merged,ref)
                continue
            if options[i].get('paired'):continue
            if action=='duplicate':
                if not card:
                    # Do not let a mistaken duplicate label suppress a new fact.
                    action=item['show']
                elif duplicate(plan,card,edit['earlier']):
                    plan.cards.remove(card)
                    plan.edit_baseline['cards'].remove(base[card.review_id])
                    info['removed']=True
                if card:continue
            if action=='check':
                if card:
                    flag(plan,part,line,card,ref)
                    touched[card.review_id]=card
                else:
                    note='ИИ · '+format_time(line.start)+' · Сверьте речь со сценарием.'
                    if note not in plan.warnings:plan.warnings.append(note)
                continue
            if action=='hold' and card and card.visual.get('scene')=='fact' and not card.review_reason:
                # A clean shot can supersede an automatic text accent, never a
                # factual statistic, verified result, edited or reviewed cue.
                if (not any(card.visual.get(k) for k in ('metrics','formation','diagram','series'))
                        and card.review_id in base and not any(t['id']==card.review_id for t in plan.review_items)):
                    plan.cards.remove(card)
                    plan.edit_baseline['cards'].remove(base[card.review_id])
                    info['cleared']=True
            if action=='hold' or info.get('camera')=='hold':
                info['camera']='hold'
            elif action=='push' and project.settings.zoom:info['camera']='push'
            if action=='cutaway' and not card:
                info['inserted']=place_clip(plan,part,line,clips.get(i),project.settings.insert_frequency,focus)
            if action not in ('side','full'):continue
            if not card:
                if action=='side' and obs.get('left')=='occupied':continue
                card=addition(plan,part,i,action,focus,ref)
                if not card:continue
                info['added']=True
                if card.review_reason:flag(plan,part,line,card,ref)
            styling(plan,card,action,focus,obs)
            if info.get('added') or base.get(card.review_id)!=asdict(card):touched[card.review_id]=card
    plan.cards.sort(key=lambda c:c.start)
    plan.inserts.sort(key=lambda c:c.start)
    update_task_times(plan)
    return plan,touched


def commit(plan,touched):
    baseline={row.get('review_id'):row for row in plan.edit_baseline['cards']}
    for key,c in touched.items():
        if key in baseline:baseline[key].update(asdict(c))
        else:plan.edit_baseline['cards'].append(asdict(c))


def summary(plan,zoom):
    windows=camera(plan,'uz_football') if zoom else []
    result={}
    for i,line in enumerate(plan.lines):
        values=[description(c) for c in plan.cards if c.line==i or c.start<line.end and line.start<c.end]
        if intersects(line.start,line.end,plan.inserts):values.append('cutaway')
        if any(line.start<end and start<line.end for start,_,_,end in windows):values.append('push')
        if values:result[i]=' / '.join(values)[:182]
    return result
