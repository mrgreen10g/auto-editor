"""Review a trimmed timeline without reconstituting deleted automatic elements."""
import hashlib
import json
from pathlib import Path
from .football_outcomes import ACTIONS,REASONS
from .football_schedule import intersects,free_slot
from .processing_cache import read_json,write_json
from .timeline import format_time,norm


def protected(plan):
    return plan is not None and not all(k in plan.edit_baseline for k in ('cards','inserts'))


def analyze_snapshot(project,index,cache,plan,cancel,log):
    """Invoked from the settings worker. No rerun of alignment, preview or export."""
    from .engine import Engine
    from .football_edit import enhance
    from . import run_stats
    if not protected(plan):return
    engine=Engine(project,index,cache,cancel,log)
    engine.advice_only=True
    run=run_stats.Run(None)
    with run.phase('replan'):
        enhance(engine,plan)
    row=run.stages['replan']
    if 'recommendations' not in row:
        log('Рекомендации не обновлены. '+row.get('ai_status',''))
        return
    path=report_path(cache,project,plan)
    data=read_json(path,{})
    if isinstance(data,dict) and data.get('text'):
        data['stats']=row
        write_json(path,data)


def report_path(cache,project,plan):
    # A cached suggestion cannot follow a ripple edit, change of source or new script.
    content=[project.profile,project.presenter,project.host_paths(),project.settings.zoom,
             [(b.uid,b.title,b.script,b.card_overrides) for b in project.blocks],plan.to_dict()]
    key=hashlib.sha256(json.dumps(content,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return Path(cache)/'ai-editor'/('advice-'+key+'.json')


def read_advice(cache,project,plan):
    if not protected(plan):return ''
    data=read_json(report_path(cache,project,plan),{})
    if isinstance(data,dict) and isinstance(data.get('text'),str):
        from .run_stats import duration
        row=data.get('stats',{})
        if not isinstance(row,dict) or 'recommendations' not in row:return data['text']
        return (f"Auto Editor {data.get('version','')}   ·   {duration(row.get('seconds'))}\n"
                f"Режим рекомендаций. Подготовлено {row['recommendations']}   ·   запросов {row.get('calls',0)}"
                f"   ·   из кеша {row.get('cached',0)}   ·   {row.get('ai_status','')}\n\n"+data['text'])
    return previous_topics(project,plan)


def topic_candidates(project,plan):
    # Recheck only old requests for a side card, in the *current* timebase.
    # Do not recreate an editable baseline or return a raw model quotation.
    import copy
    from .football_planner import sections
    from .football_schedule import inputs,addition,disagreement
    if (not protected(plan) or not plan.sections or project.profile!='uz_football'
            or not project.settings.informative_cards):return []
    scratch=copy.deepcopy(plan)
    scratch.edit_baseline={'cards':[],'inserts':[]}
    parts=sections(project,scratch,0)
    options,_=inputs(project,scratch,parts,advisory=True)
    protect_intervals(scratch,options)
    rows=[]
    for part in parts:
        for i in part['ids']:
            line=scratch.lines[i]
            d=line.direction
            if (options[i]['locked'] or d.get('role')!='analysis' or d.get('requested')!='side'
                    or d.get('review') or d.get('added') or d.get('focus') or d.get('removed')
                    or d.get('reason') in ('left','locked','removed','conflict')
                    or disagreement(part,line.recognized,d.get('reference',''))):continue
            line.direction={}
            c=addition(scratch,part,i,'side','','')
            if not c:continue
            if not line.direction.get('neutral') or c.review_reason:
                scratch.cards.remove(c)
                continue
            # The original video may be offline after trimming. Keep the
            # title below the usual face area without decoding in the UI.
            c.visual['anchor_y']=460
            rows.append(c)
    return rows


def topic_label(card):
    return format_time(card.start)+' – '+format_time(card.end)+'   '+card.visual['headline']


def previous_topics(project,plan):
    rows=[topic_label(c) for c in topic_candidates(project,plan)]
    if not rows:return ''
    return ('Темы по сохранённым решениям ИИ · без нового запроса\n'
            'Проверьте свободное место слева. Дорожка не изменена.\n\n'+'\n'.join(rows))


def with_topics(project,plan,selected):
    """Explicit opt-in. Rebuild safe cards on the current timebase, never from report text."""
    import copy
    available={c.review_id:c for c in topic_candidates(project,plan)}
    keys={c.review_id for c in selected}
    if not keys or len(keys)!=len(selected) or any(available.get(c.review_id)!=c for c in selected):
        raise ValueError('Предложения изменились. Откройте список заново.')
    result=copy.deepcopy(plan)
    for key in keys:
        c=available[key]
        c.visual['approved_topic']=True
        result.cards.append(c)
    result.cards.sort(key=lambda c:c.start)
    return result


def protect_intervals(plan,options):
    """No original baseline exists. Consider only intact speech in open space."""
    for i,option in options.items():
        line=plan.lines[i]
        a,z=line.start,line.end
        if (norm(line.text)!=norm(line.recognized) or line.review_reason
                or any(a<=t<=z for t in plan.video_cuts)
                or any(r['start']<z and a<r['end'] for r in plan.review_items)
                or intersects(a,z,plan.cards) or not free_slot(plan,a,z,4.7)):
            option['locked']=True
        option.update(footage=False,duel=False,paired=False)


def save_advice(cache,project,original,result,choices):
    from . import __version__
    rows=[]
    for i in sorted(choices):
        line=result.lines[i]
        d=line.direction
        if d.get('role')!='analysis':continue
        action=d.get('action',d.get('requested'))
        outcome=d.get('outcome')
        if action in ('none','hold') or outcome not in ('applied','adapted','review'):continue
        title='Сверить со сценарием' if outcome=='review' else ACTIONS.get(action,'')
        card=next((c for c in result.cards if c.line==i and d.get('added')),None)
        stamp=format_time(line.start)
        if card:
            from .football_motion import fullscreen
            title=ACTIONS['full' if fullscreen(card) else 'side']+' · '+(card.visual.get('headline') or card.title)
            stamp=format_time(card.start)+' – '+format_time(card.end)
        if d.get('reason') in REASONS:title+='\n'+REASONS[d['reason']]
        rows.append(stamp+'   '+title+'\n'+line.recognized)
    header='Рекомендации после ручной обрезки · без изменения монтажа'
    text=header+'\n\n'+('\n\n'.join(rows) if rows else 'Нет новых рекомендаций для свободных реплик.')
    write_json(report_path(cache,project,original),dict(version=__version__,text=text,count=len(rows)))
    return len(rows)
