"""Recoverable speech drafts and durable review decisions in timeline coordinates.

Only speech ambiguity enters this module. File, decoder and plan validation errors
remain errors. Estimated intervals are always marked; they never claim ASR proof.
"""
import copy
import hashlib
import json
import re
from difflib import SequenceMatcher
from dataclasses import asdict, replace
import numpy as np
from .timeline import Line, Card, Plan, frame, map_time


def draft_alignment(blocks, segments, duration, reason):
    from .alignment import split_script
    from .framing import prepared_script
    from .ru_speech import tokens
    from .uzbek import norm, spoken_uz
    def tokenize(text, language):
        if language=='ru':return tokens(text,cs=bool(blocks and blocks[0].sport=='cs'))
        return re.findall(r"[a-z0-9']+",spoken_uz(norm(text)))
    language=blocks[0].language
    if blocks[0].language=='ru' and len(blocks)>1 and blocks[0].kind=='intro':
        from .speech_boundaries import first_analysis_start,slice_segments
        boundary=first_analysis_start(blocks,segments)
        if boundary:
            left=draft_alignment(blocks[:1],slice_segments(segments,0,boundary),boundary,reason)
            shifted=copy.deepcopy(slice_segments(segments,boundary,float('inf')))
            for item in shifted:
                item['start']-=boundary;item['end']-=boundary
                for w in item['words']:w['start']-=boundary;w['end']-=boundary
            right=draft_alignment(blocks[1:],shifted,duration-boundary,reason)
            for lines,_ in right.values():
                for line in lines:line.start+=boundary;line.end+=boundary
            return {**left,**right}
    words=[w for s in segments for w in s.get('words',[]) if w['end']>w['start']]
    rows=[];script=[];source=[];stamps=[]
    for block in blocks:
        clean=copy.copy(block);clean.asr_lines=[]
        for index,text in enumerate(split_script(prepared_script(clean))):
            ts=tokenize(text,language) or ['?'];lo=len(script);script.extend(ts)
            rows.append((block,index,text,lo,len(script)))
    source_words=words
    if language=='ru':
        from .ru_speech import speech_word_units
        source_words=speech_word_units(words,cs=bool(blocks and blocks[0].sport=="cs"))
    for w in source_words:
        ts=tokenize(w['word'],language)
        for k,t in enumerate(ts):
            source.append(t);stamps.append((w['start']+(w['end']-w['start'])*k/len(ts),w['start']+(w['end']-w['start'])*(k+1)/len(ts)))
    mapping={}
    for a,b,n in SequenceMatcher(None,script,source,autojunk=False).get_matching_blocks():
        for k in range(n):mapping[a+k]=b+k
    # Reserve at least six frames per row. No speech is removed in this draft.
    if duration<=0:raise ValueError('Исходник не содержит времени для разметки.')
    gap=min(.2,duration/max(1,len(rows)))
    keys=sorted(mapping);times=[stamps[mapping[k]][0] for k in keys]
    starts=[]
    for i,(_,_,_,lo,hi) in enumerate(rows):
        guess=float(np.interp(lo,keys,times)) if keys else duration*lo/max(1,len(script))
        if i==0 and not any(k in mapping for k in range(lo,min(hi,lo+2))):guess=0.
        starts.append(min(duration-(len(rows)-i)*gap,max(starts[-1]+gap if starts else 0,guess)))
    tail=duration
    if rows and keys and words:
        last_lo,last_hi=rows[-1][3:]
        matched=[k for k in range(last_lo,last_hi) if k in mapping]
        if len(matched)>=.7*(last_hi-last_lo) and matched and mapping[matched[-1]]>=len(source)-3:
            tail=min(duration,max(starts[-1]+gap,words[-1]['end']+.15))
    starts.append(tail)
    result={b.uid:([],[]) for b in blocks}
    global_weak=len(mapping)<.55*max(1,len(script))
    for i,(b,index,text,lo,hi) in enumerate(rows):
        coverage=sum(k in mapping for k in range(lo,hi))/max(1,hi-lo)
        anchored=any(k in mapping for k in range(lo,min(hi,lo+2)))
        next_anchor=i+1==len(rows) or any(k in mapping for k in range(rows[i+1][3],min(rows[i+1][4],rows[i+1][3]+2)))
        # An abbreviated Uzbek script must not invalidate an independently
        # matched sentence elsewhere. Keep local boundary checks mandatory.
        uncertain=coverage<.7 or not anchored or not next_anchor
        message=('Нет надёжного совпадения. '+reason) if uncertain else ''
        heard=' '.join(w['word'].strip() for w in words if starts[i]<=w['start']<starts[i+1])
        result[b.uid][0].append(Line(text,starts[i],starts[i+1],1. if uncertain else 0.,message,heard,f'{b.uid}:line:{index}'))
    for lines,warnings in result.values():warnings.append('Черновые тайминги: речь сохранена полностью; плашки требуют ручной проверки.')
    return result


def fallback_cards(project, block, lines, duration, reason):
    """Retain scripted overlays even when team/market/CTA matching is ambiguous."""
    from .framing import forecast_text, pair_matches, optional_subscription
    from .card_text import classify_card,summarize_card
    from .uzbek import classify,mentions,norm
    if block.sport=='hockey' and block.language=='uz':
        from .uz_hockey import classify
        from .hockey_names import pair_in as mentions
    from .media import probe
    owners=[b for b in project.blocks if b.kind=='analysis']
    cards=[];seen=set()
    for i,line in enumerate(lines):
        low=norm(line.text);title,body=classify(line.text) if block.language=='uz' else (classify_card(line.text),'')
        if block.sport=='cs':
            from .cs import classify as cs_classify
            title,body=cs_classify(line.text)
        if title and not body:body=summarize_card(title,line.text)
        pairs=[b for b in owners if (mentions(b.title,line.text) if block.language=='uz' else pair_matches(line.text,b))]
        if block.kind=='intro' and pairs and not project.profile.endswith('_shorts'):
            for b in pairs:
                cards.append(Card(line.start,line.end,'РАЗБОР МАТЧА',b.title,i,review_reason=reason));seen.add(b.uid)
            continue
        if block.kind=='outro' and pairs and ('комментари' not in low and 'izoh' not in low):
            for b in pairs:
                cards.append(Card(line.start,line.end,'ПРОГНОЗ',forecast_text(b) or line.text,i,forecast_id=b.uid,review_reason=reason));seen.add(b.uid)
            continue
        if 'телеграм' in low or 'telegram' in low:
            asset=project.assets.get('telegram','')
            if asset:cards.append(Card(line.start,line.end,'ТЕЛЕГРАМ','Telegram',i,asset,review_reason=reason))
            continue
        if re.search(r'подписывай|ставьте\s+лайк|obuna|layk',low):
            asset=project.assets.get('subscribe','')
            if asset:
                cards.append(Card(line.start,frame(line.start+probe(asset)['duration']),'ПОДПИСКА','Подписка',i,asset,review_reason=reason))
            continue
        if title:cards.append(Card(line.start,line.end,title,body or line.text,i,review_reason=reason))
    if block.kind in ('intro','outro'):
        for k,b in enumerate(owners):
            if b.uid in seen:continue
            if block.kind=='intro' and (project.profile.endswith('_shorts') or not expected_intro_pair(block,b)):continue
            # Keep every expected overlay, but never describe this slot as confirmed.
            start=max(0,min(duration-.2,duration*k/max(1,len(owners))))
            end=min(duration,start+max(.2,min(4,duration/max(1,len(owners)))))
            title='ПРОГНОЗ' if block.kind=='outro' else 'РАЗБОР МАТЧА'
            text=(forecast_text(b) or b.title+' — уточните прогноз') if block.kind=='outro' else b.title
            cards.append(Card(start,end,title,text,forecast_id=b.uid if block.kind=='outro' else '',review_reason='Фраза не найдена: предложено предварительное время. '+reason))
    return optional_subscription(cards,duration)


def input_key(project, block):
    from .host_media import identity
    data=[project.profile,[identity(p) for p in project.host_paths()],block.uid,block.script,project.recording_times]
    if project.profile.startswith(('uz_combat','ru_combat')):data.extend([block.title,block.forecast,block.featured_pairs])
    return hashlib.sha256(json.dumps(data,ensure_ascii=False).encode()).hexdigest()


def attach(plan, block, project):
    """Create stable, persistent tasks after all automatic overlay generation."""
    plan.input_key=input_key(project,block)
    # A sentence can collapse into a removed pause. Keep its selected fact
    # reviewable instead of letting a two-frame card block the whole export.
    for card in plan.cards:
        if card.end-card.start < .15:
            card.start=frame(max(0,min(card.start,plan.duration-min(1.5,plan.duration))))
            card.end=frame(min(plan.duration,card.start+1.5))
            card.review_reason='Фраза попала в вырезанную паузу. Проверьте время плашки.'
    counts={}
    from .framing import forecast_text
    from .shorts_cta import teaser
    optional_forecast=(project.profile.endswith('_shorts') and (teaser(project) or not forecast_text(block)))
    if project.profile=='uz_football':
        from .football_evidence import speech_only
        optional_forecast=speech_only(plan.lines)
    if block.kind=='analysis' and not optional_forecast and not block.top5_rank and '_top5_' not in project.profile and not (block.sport=='combat' and not forecast_text(block)) and not any(c.title=='ПРОГНОЗ' for c in plan.cards):
        from .framing import forecast_text
        text=forecast_text(block) or block.title+' — уточните прогноз'
        a=max(0,plan.duration-5)
        plan.cards.append(Card(a,plan.duration,'ПРОГНОЗ',text,forecast_id=block.uid,review_reason='Основной прогноз не найден уверенно. Плашка сохранена для проверки.'))
    if block.language=='uz' and not project.profile.endswith('_shorts'):
        from .card_schedule import exclusive
        plan.cards,omitted=exclusive(plan.cards)
        if omitted:plan.warnings.append(f'Убрано пересекающихся автоматических плашек: {len(omitted)}. Приоритет у ставок и представления пар.')
    for i,line in enumerate(plan.lines):
        if not line.review_id:line.review_id=f'{block.uid}:line:{i}'
        annotation=block.speech_cards.get(str(i),{})
        if annotation.get('needs_review') and not line.review_reason:line.review_reason=annotation.get('review_reason','Слова или принадлежность плашки определены неуверенно.')
        if line.agreement>.8 and not line.review_reason:line.review_reason='Неуверенная привязка фразы к записи.'
    for card in plan.cards:
        if card.title=='ПРОГНОЗ' and block.kind=='analysis':card.forecast_id=block.uid
        line=plan.lines[card.line] if 0<=card.line<len(plan.lines) else None
        seed=f'{block.uid}:{card.title}:{card.forecast_id}:{line.review_id if line else card.text}'
        count=counts.get(seed,0);counts[seed]=count+1
        if not card.review_id:card.review_id=hashlib.sha256((seed+str(count)).encode()).hexdigest()[:20]
        reason=card.review_reason or (line.review_reason if line else '')
        if block.sport=='combat':
            from .combat_cards import confidence
            # A script/ASR mismatch is not a request for subtitles. Assess only
            # selected facts, against their own audible evidence.
            if line is not None:
                reason=confidence(card,line,block,project)
                card.review_reason=reason
        if reason:
            card.review_reason=reason
            plan.review_items.append(dict(id=card.review_id,block_id=block.uid,start=card.start,end=card.end,
                reason=reason,script=script_context(block,card,line),recognized=heard_context(plan,card.start,card.end,line),status='pending'))
    plan.edit_baseline={'cards':[asdict(c) for c in plan.cards],'inserts':[asdict(c) for c in plan.inserts]}
    return plan


def heard_context(plan,start,end,line=None):
    """Only actual ASR evidence; include neighboring speech for review context."""
    rows=[x for x in plan.lines if x.end>start-1.5 and x.start<end+1.5]
    values=[]
    for row in rows:
        value=row.recognized.strip() or ' '.join(w['word'].strip() for w in row.words)
        if value and (not values or value!=values[-1]):values.append(value)
    return ' '.join(values) or (line.recognized if line else '')


def require_approval(project,plan,index):
    from .goals import unresolved
    blocks=project.blocks if project.whole_episode else [project.blocks[index]]
    if pending(plan):
        raise ValueError('Перед экспортом подтвердите спорные фразы и плашки.')
    if project.settings.insert_frequency!='none' and any(unresolved(b) for b in blocks):
        raise ValueError('Перед экспортом подтвердите игровые вставки или оставьте ведущего.')


def pending(plan):return [x for x in plan.review_items if x['status']=='pending']


def source_time(plan,t):
    from .episode import source_time as convert
    return convert(plan,t)


def output_time(plan,t):return frame(map_time(t-plan.source_start,plan.keep))


def preserve_edits(previous,plan):
    """Rebase actual user deltas onto regenerated timing; don't overwrite new ASR.

    The media/script fingerprint must agree. Unplaceable edits stay in a pending
    task with their old values, rather than being silently discarded.
    """
    if not previous:return plan
    old=Plan.from_dict(copy.deepcopy(previous))
    if not old.input_key or old.input_key!=plan.input_key or not old.edit_baseline:return plan
    baseline={c['review_id']:c for c in old.edit_baseline.get('cards',[])}
    # A model rejection removes the automatic card from the baseline. If a
    # person then explicitly deletes it, its saved copy is the comparison key.
    for task in old.review_items:
        if task['status']=='deleted' and not task.get('auto') and task.get('deleted_card'):
            baseline.setdefault(task['id'],task['deleted_card'])
    current={c.review_id:c for c in old.cards}
    deleted=set(baseline)-set(current)
    def same_card(old,new):
        return old and all(old.get(k,'')==getattr(new,k) for k in ('title','text','forecast_id'))
    applied_deleted={c.review_id for c in plan.cards if c.review_id in deleted and same_card(baseline.get(c.review_id),c)}
    plan.cards=[c for c in plan.cards if c.review_id not in applied_deleted]
    fresh={c.review_id:c for c in plan.cards}
    for ident,card in current.items():
        authored=('start','end','title','text','asset','source_in','forecast_id')
        # Confirming a card may clear its line/review metadata. That is not a
        # manual timing edit and must not freeze an obsolete automatic boundary.
        if ident in baseline and all(getattr(card,k)==baseline[ident].get(k,getattr(card,k)) for k in authored):continue
        changed=copy.deepcopy(card)
        changed.start=output_time(plan,source_time(old,card.start));changed.end=output_time(plan,source_time(old,card.end))
        if changed.end-changed.start<.15:
            changed.start=max(0,min(changed.start,plan.duration-.2));changed.end=min(plan.duration,changed.start+.2)
            changed.review_reason='Ручная правка попала в изменённую паузу. Проверьте время.'
        # Line is an ASR index, not a stable reference across realignment.
        changed.line=-1
        if ident in fresh:plan.cards[plan.cards.index(fresh[ident])]=changed
        else:
            if ':legacy:' in ident:
                equivalent=next((c for c in plan.cards if c.title==changed.title and (c.forecast_id==changed.forecast_id if changed.forecast_id else c.text==changed.text)),None)
                if equivalent:plan.cards.remove(equivalent)
            plan.cards.append(changed)
    # Preserve manual insert choices and trims using their source-time anchors.
    def clip_key(c):
        return (c['path'],c.get('source_min',0),c.get('source_max'),c['label'] if c.get('source_max') is None else '')
    before={clip_key(c):c for c in old.edit_baseline.get('inserts',[])}
    after={clip_key(asdict(c)):c for c in old.inserts}
    deleted_clips=set(before)-set(after)
    plan.inserts=[c for c in plan.inserts if clip_key(asdict(c)) not in deleted_clips]
    for key,item in after.items():
        if key in before and asdict(item)==before[key]:continue
        c=copy.deepcopy(item);c.start=output_time(plan,source_time(old,item.start));c.end=output_time(plan,source_time(old,item.end))
        if c.end-c.start<.15:continue
        plan.inserts=[v for v in plan.inserts if clip_key(asdict(v))!=key]
        plan.inserts.append(c)
    # A fresh automatic pass must reassess the evidence. Only a human
    # decision survives fresh alignment as a confirmation/deletion.
    old_tasks={x['id']:x for x in old.review_items if not x.get('auto')}
    ids={x['id'] for x in plan.review_items}
    for item in plan.review_items:
        prior=old_tasks.get(item['id'])
        card=next((c for c in plan.cards if c.review_id==item['id']),None)
        authored=current.get(item['id'])
        compatible=card is not None and (item['id'] not in baseline or same_card(baseline.get(item['id']),card)
                     or (authored is not None and same_card(asdict(authored),card)))
        if prior and compatible:
            if prior.get('manual_pending'):item.update(status='pending',manual_pending=True)
            elif prior['status']!='pending':item['status']=prior['status']
        if item['id'] in applied_deleted:item['status']='deleted'
    current_ids={c.review_id for c in plan.cards}
    for ident,item in old_tasks.items():
        # Resolved decisions remain history; obsolete automatic doubts do not
        # resurrect review tasks after successful re-alignment.
        if ident not in ids and (item['status']!='pending' or ident in current_ids):plan.review_items.append(copy.deepcopy(item))
    return plan


def update_task_times(plan):
    cards={c.review_id:c for c in plan.cards}
    for item in plan.review_items:
        card=cards.get(item['id'])
        if card:item['start'],item['end']=card.start,card.end
        elif item['status']!='deleted':item['status']='deleted'


def resolve(plan,ident,status,*,text=None,start=None,end=None,owner=None):
    if status not in ('confirmed','deleted','pending'):raise ValueError('Неизвестное решение проверки.')
    result=copy.deepcopy(plan)
    task=next(x for x in result.review_items if x['id']==ident)
    card=next((c for c in result.cards if c.review_id==ident),None)
    if 'source_pick' in task:
        # A fresh alignment starts with the original placeholder. Once a person
        # acts on its replacement, keep that choice as a delta from the source.
        original=task.pop('source_pick')
        for item in result.edit_baseline.get('cards',[]):
            if item.get('review_id')==ident:item['text']=original
    if status=='deleted':
        if card:task['deleted_card']=asdict(card);result.cards.remove(card)
    else:
        if card is None and task.get('deleted_card'):
            card=Card(**task['deleted_card']);result.cards.append(card)
        if card is None:raise ValueError('Плашка удалена на дорожке; добавьте её заново при необходимости.')
        if text is not None:card.text=text
        if start is not None:card.start=frame(start)
        if end is not None:card.end=frame(end)
        if card.title=='ПРОГНОЗ' and owner=='':raise ValueError('Выберите матч для прогноза.')
        if owner is not None:card.forecast_id=owner
        # Explicit manual timing overrides the automatic Telegram-to-line lock.
        card.line=-1
        if owner and text is not None:
            for other in result.cards:
                if other.forecast_id==owner:other.text=text
    task.pop('auto',None)
    task.pop('auto_reason',None)
    task.pop('verdict',None)
    if status=='pending':task['manual_pending']=True
    else:task.pop('manual_pending',None)
    task['status']=status;update_task_times(result)
    from .editing import validate_plan
    validate_plan(result)
    return result


def framing_draft(project,block,lines,duration):
    from .framing import framing_cards
    from .alignment import SpeechIssue
    try:cards,warnings=framing_cards(project,block,lines,duration)
    except SpeechIssue as error:
        cards,warnings=fallback_cards(project,block,lines,duration,str(error))
    # The ASR path may succeed while omitting a scripted CTA or recap. Keep a
    # provisional card for each expected event rather than silently dropping it.
    if block.kind=='intro' and not project.profile.endswith('_shorts'):
        owners=[b for b in project.blocks if b.kind=='analysis']
        for k,b in enumerate(owners):
            if not expected_intro_pair(block,b):continue
            if any(c.title=='РАЗБОР МАТЧА' and c.text==b.title for c in cards):continue
            a=min(max(0,duration-.2),duration*k/max(1,len(owners)))
            cards.append(Card(a,min(duration,a+3),'РАЗБОР МАТЧА',b.title,review_reason='Пара не найдена во вступлении. Проверьте предварительную плашку или удалите её.'))
    if block.language=='uz' and block.sport!='combat':
        from .framing import forecast_text
        from .uzbek import norm
        if block.kind=='outro':
            owners=[b for b in project.blocks if b.kind=='analysis']
            for k,b in enumerate(owners):
                if any(c.forecast_id==b.uid for c in cards):continue
                a=min(max(0,duration-.2),duration*k/max(1,len(owners)))
                cards.append(Card(a,min(duration,a+3),'ПРОГНОЗ',forecast_text(b) or b.title+' — уточните прогноз',forecast_id=b.uid,review_reason='Повтор ставки не найден уверенно. Предварительное время.'))
        if project.assets.get('telegram') and 'telegram' in norm(block.script) and not any(c.title=='ТЕЛЕГРАМ' for c in cards):
            a=max(0,duration-5)
            cards.append(Card(a,duration,'ТЕЛЕГРАМ','Telegram',asset=project.assets.get('telegram',''),review_reason='Призыв Telegram есть в сценарии, но не найден в речи. Проверьте или удалите плашку.'))
    return cards,warnings


def shifted_metadata(plan,offset,line_offset=0):
    tasks=copy.deepcopy(plan.review_items);base=copy.deepcopy(plan.edit_baseline)
    for item in tasks:
        item['start']=frame(item['start']+offset);item['end']=frame(item['end']+offset)
        if item.get('deleted_card'):
            item['deleted_card']['start']=frame(item['deleted_card']['start']+offset)
            item['deleted_card']['end']=frame(item['deleted_card']['end']+offset)
    for kind in ('cards','inserts'):
        for item in base.get(kind,[]):
            item['start']=frame(item['start']+offset);item['end']=frame(item['end']+offset)
            if kind=='cards' and item.get('line',-1)>=0:item['line']+=line_offset
    return tasks,base


def section_metadata(plan,part,section):
    offset=section['start'];uid=section['block_id']
    tasks,base=shifted_metadata(plan,-offset,-section['line_start'])
    part.review_items=[x for x in tasks if x['block_id']==uid]
    # Includes deleted cards in the baseline, so deletions survive realignment.
    part.edit_baseline={name:[x for x in values if -.035<=x['start'] and x['end']<=part.duration+.035] for name,values in base.items()}


def semantic_conflict(script,heard,language='ru'):
    if not heard:return ''
    if language=='uz':
        from .uz_forecasts import features
        a,b=features(script),features(heard)
        keys=('chance','value','direction')
    else:
        from .ru_speech import tokens
        def features(text):
            t=' '.join(tokens(text))
            direction='under' if re.search(r'тотал.{0,30}меньше',t) else 'over' if re.search(r'тотал.{0,30}больше',t) else None
            value=None
            if 'тотал' in t:
                tail=t[t.index('тотал'):]
                for number,word in enumerate(['ноль','один','два','три','четыре','пять','шесть','семь','восемь','девять']):
                    if re.search(r'\b'+word+r'\b',tail):value=number+(.5 if 'полови' in tail else 0);break
            chance=next((v for v,pattern in [('1x',r'\b1\s*[xх]\b'),('x2',r'\b[xх]\s*2\b')] if re.search(pattern,text.lower())),None)
            return dict(direction=direction,value=value,chance=chance)
        a,b=features(script),features(heard);keys=('direction','value','chance')
    if any(a[k] is not None and b[k] is not None and a[k]!=b[k] for k in keys):
        return 'В распознавании и сценарии различаются условия ставки. Прослушайте и явно выберите правильный текст.'
    return ''


def retain_legacy_edits(project):
    """Treat a valid pre-review saved timeline as authored; never silently reset it."""
    from .editing import project_edit_key
    from .episode import assembly_project
    runtime=assembly_project(project) if project.whole_episode else project
    for i,b in enumerate(runtime.blocks):
        old=b.edit_plan
        if old and not old.get('input_key') and b.edit_key==project_edit_key(runtime,i):
            old['input_key']=input_key(project,b)
            old['edit_baseline']={'cards':[],'inserts':[]}
            for j,c in enumerate(old.get('cards',[])):
                c.setdefault('review_id',f'{b.uid}:legacy:{j}')


def script_context(block,card,line):
    if line and line.text.strip():return line.text
    if block.language!='uz':return card.text
    if not block.script.strip():return ''
    from .alignment import split_script
    rows=split_script(block.script)
    return max(rows,key=lambda text:SequenceMatcher(None,text.casefold(),card.text.casefold()).ratio()) if rows else card.text


def describe_card(card,task,project,plan):
    block=next((b for b in [project.intro,*project.blocks,project.outro] if b.uid==task.get('block_id')),None)
    section=next((s for s in plan.sections if s['start']<=task['start']<s['end']),None)
    kind=section.get('kind') if section else block.kind if block else 'analysis'
    where={'intro':'Вступление','outro':'Повтор ставок','analysis':'Разбор'}.get(kind,kind)
    if kind=='outro' and '_top5_' in project.profile:where='Завершение'
    if block and kind=='analysis':where+=' · '+block.title
    if card is None:return 'Удалённая плашка',where
    if project.profile.endswith('_shorts'):
        if card.title in {f'{i} МЕСТО' for i in range(1,6)}:return 'Место в рейтинге',where+' · над головой'
        if card.asset:return card.title.capitalize()+' · видео-вставка',where+(' · полный экран' if card.title=='ТЕЛЕГРАМ' else ' · верхняя половина')
        if card.title=='РАЗБОР МАТЧА':return 'Представление пары',where+' · над головой'
        return ('Ставка' if card.title=='ПРОГНОЗ' else card.title.capitalize()),where+' · на уровне груди'
    if card.asset:return card.title.capitalize()+' · видео-вставка',where+' · анимация'
    if card.title=='РАЗБОР МАТЧА':return ('Представление пары' if kind=='intro' else 'Пара разбора'),where+' · внизу по центру'
    if card.title=='ПРОГНОЗ':return 'Ставка',where+' · внизу по центру'
    if card.title in ('СМЕНА МАТЧА','ИТОГИ ВЫПУСКА'):return 'Переход',where+' · полный экран'
    bottom=not project.profile.startswith(('uz_combat','ru_combat')) and card.title=='СОСТАВ КОМАНДЫ' and len(card.text)>85
    return card.title.capitalize(),where+(' · внизу' if bottom else ' · вверху слева')


def remove_old_subtitles(value):
    """Only remove proven generated prose cards; custom edits remain authored."""
    if not value:return False
    base=value.get('edit_baseline',{}).get('cards',[]);live={c.get('review_id'):c for c in value.get('cards',[])}
    removed=set()
    for old in base:
        ident=old.get('review_id');card=live.get(ident)
        if not ident or card is None:continue
        if any(card.get(k)!=old.get(k) for k in ('text','title','asset','forecast_id')):continue
        i=old.get('line',-1);lines=value.get('lines',[])
        if old.get('title')=='ТЕЛЕГРАМ' and not old.get('asset'):removed.add(ident)
        if old.get('title')!='ИНФОРМАЦИЯ' or not 0<=i<len(lines):continue
        line=lines[i]
        if not line.get('review_reason') or old.get('text')!=line['text']:continue
        from .card_text import classify_card
        from .uzbek import classify
        if not classify_card(line['text']) and not classify(line['text'])[0]:removed.add(ident)
    if not removed:return False
    value['cards']=[c for c in value['cards'] if c.get('review_id') not in removed]
    value['edit_baseline']['cards']=[c for c in base if c.get('review_id') not in removed]
    value['review_items']=[t for t in value.get('review_items',[]) if t['id'] not in removed]
    value.setdefault('warnings',[]).append(f'Удалены автоматические плашки обычной речи: {len(removed)}. Ручные тексты сохранены.')
    return True


def migrate_project(project):
    if project.profile.startswith(('uz_combat','ru_combat')):return
    from .episode import episode_key
    try:valid=bool(project.episode_plan and project.episode_key==episode_key(project))
    except OSError:valid=False
    changed=remove_old_subtitles(project.episode_plan)
    for b in [project.intro,*project.blocks,project.outro]:changed=remove_old_subtitles(b.edit_plan) or changed
    if changed and valid:project.episode_key=episode_key(project)


def expected_intro_pair(intro,owner):
    if intro.sport=='combat':return True
    if intro.language=='uz' and intro.sport=='hockey':
        from .hockey_names import mentioned
        return bool(set(mentioned(owner.title)) & set(mentioned(intro.script)))
    if intro.language=='uz':
        from .uzbek import mentions
        return mentions(owner.title,intro.script)
    from .graphics import block_teams
    from .event_rules import team_position
    names=block_teams(owner.title)
    return any(n and team_position(n,intro.script,names) is not None for n in names)

