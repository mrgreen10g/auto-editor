"""Local multi-stage editor for both long Uzbek football formats."""
import copy
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from . import local_ai,run_stats
from .football_budget import BudgetSession,shortlist,cast
from .editing import validate_plan
from .football_planner import Reader,sections,outline,select,audit
from .football_schedule import inputs,schedule,summary,commit,intersects
from .football_vision import observe
from .media import Cancelled
from .processing_cache import write_json
from .timeline import format_time,frame


def match_predictions(reader,plan,parts,decisions):
    """Only retime a unique, confirmed semantic match. Never rewrite a tip."""
    from .review import semantic_conflict,update_task_times
    from .framing import forecast_text
    from .uz_forecasts import features
    base={c.get('review_id'):c for c in plan.edit_baseline['cards']}
    protected={t['id'] for t in plan.review_items if t['status']!='pending'}
    for part in parts:
        b=part['block']
        if b.kind!='analysis' or part['isolated'] or b.card_overrides or not b.script.strip():continue
        if not all(i in decisions for i in part['ids'] if plan.lines[i].recognized.strip()):continue
        candidates=[i for i in part['ids'] if decisions.get(i,{}).get('role')=='prediction']
        cards=[c for c in plan.cards if c.title=='ПРОГНОЗ' and part['start']<=c.start<part['end']]
        if len(candidates)!=1 or len(cards)!=1:continue
        c=cards[0];i=candidates[0];line=plan.lines[i]
        if (c.line==i or c.review_id in protected or base.get(c.review_id)!=asdict(c)
                or c.forecast_id!=b.uid or not reader.check()):continue
        original=copy.copy(b);original.edit_plan=None
        reference=forecast_text(original);heard=line.recognized
        if not reference or reference!=c.text or semantic_conflict(reference,heard,'uz'):continue
        a,z=frame(line.start),frame(line.end)
        if not (1<=z-a<=6 and part['start']<=a and z<=part['end']):continue
        if intersects(a,z,plan.cards,c) or intersects(a,z,plan.inserts):continue
        left=features(reference);right=features(heard)
        if not any(left[k] for k in ('chance','value','winner','advance')):continue
        if any(left[k]!=right[k] for k in ('chance','value','direction','winner','advance')):continue
        reader.session.deadline=reader.expires
        try:
            verdict=local_ai.prediction_verdict(reader.folder,reader.session,
                dict(script=reference,recognized=heard),lambda:reader.session,reader.stats,
                allow_request=not reader.fast or reader.session.calls<6)
        except Exception:
            reader.check()
            continue
        if verdict.get('verdict')!='equivalent':continue
        c.start=a;c.end=z;c.line=i
        base[c.review_id].update(asdict(c))
        reader.log('ИИ · Прогноз привязан к произнесённой фразе в '+format_time(a)+'.')
    update_task_times(plan)


def enhance(engine,plan):
    project=engine.project
    if project.profile!='uz_football' or not project.settings.informative_cards:return plan
    if not local_ai.enabled():
        run_stats.note(ai_status='выключен')
        return plan
    return direct(engine,plan)


def impact(plan,result,choices,changes,zoom):
    """Count verified timeline changes. A suggestion that kept the same
    format is neither a new card nor a rejection."""
    from .football_motion import camera,fullscreen
    before=set(camera(plan,'uz_football')) if zoom else set()
    after=set(camera(result,'uz_football')) if zoom else set()
    metrics=dict(proposed=0,added=0,full=0,clips=len(result.inserts)-len(plan.inserts),
                 comparisons=0,rejected=0,evaluated=len(choices),
                 zooms=max(len(before-after),len(after-before)))
    for i,choice in choices.items():
        line=result.lines[i]
        action=changes.get(i,{}).get('show',choice['show'])
        old=[c for c in plan.cards if c.line==i]
        new=[c for c in result.cards if c.line==i]
        if choice['role']!='analysis':continue
        if not old and action in ('side','full','compare'):metrics['proposed']+=1
        if not old and new:metrics['added']+=len(new)
        if any(map(fullscreen,new)) and not any(map(fullscreen,old)):metrics['full']+=1
        info=line.direction
        if info.get('compared'):metrics['comparisons']+=1
        visible=any(a<line.end and line.start<d for a,_,_,d in after)
        accepted={'full':any(map(fullscreen,new)),'side':any(not fullscreen(c) for c in new),
            'compare':info.get('compared'),'cutaway':info.get('inserted'),'hold':not new and not visible,
            'push':visible and info.get('camera')=='push','duplicate':info.get('removed')}
        if action in accepted and not accepted[action]:metrics['rejected']+=1
    return metrics


@run_stats.timed('ai')
def direct(engine,plan):
    project=engine.project
    log=engine.log;cancel=engine.cancel
    run_stats.note(ai_status='нет подходящих реплик',calls=0,cached=0)
    reader=session=None
    if not all(key in plan.edit_baseline for key in ('cards','inserts')):
        log('ИИ · После ручных вырезок нет исходной разметки для сравнения. Дорожка оставлена без изменений.')
        return plan
    try:
        if cancel.is_set():raise Cancelled()
        folder=Path(engine.cache)/'ai-editor'
        parts=sections(project,plan,engine.index)
        if not parts or not any(l.recognized.strip() for l in plan.lines):
            log('ИИ · Нет распознанной речи для планирования.')
            return plan
        log('ИИ · Читаю сценарий выпуска и проверяю кадры ведущего.')
        with BudgetSession(cancel,log) as session:
            reader=Reader(session,folder,session.config,cancel,log)
            run_stats.note(model=session.config['model'],context=session.config['context'],budget=session.config['seconds'])
            options,clips=inputs(project,plan,parts)
            selected=shortlist(parts,plan,options,session.config)
            reader.fast=any(part.get('fast') for part in parts)
            if not selected:
                log('ИИ · Нет свободных реплик для разметки. Модель не запускалась.')
                return plan
            run_stats.note(ai_status='нет проверяемых решений')
            if reader.fast:
                overview=outline(reader,parts)
                selected=cast(reader,parts,plan,options)
            log(f'ИИ · Для выбора сцен отобрано реплик {len(selected)} из {len(plan.lines)}.')

            with ThreadPoolExecutor(max_workers=1) as pool:
                images=pool.submit(observe,project,plan,folder,cancel,log,selected,min(reader.expires,time.monotonic()+25))
                if not reader.fast:overview=outline(reader,parts)
                try:vision=images.result()
                except Cancelled:raise
                except Exception as exc:
                    log('ИИ · Нет данных о крупности кадра. '+str(exc)[:108])
                    vision={}
            rows,choices=select(reader,parts,overview,plan,vision,options)
            if not choices:
                log('ИИ · Нет проверяемых решений. Сохранена базовая дорожка.')
                return plan
            reader.check()
            log('ИИ · Собираю план графики, перебивок и наездов.')
            source=copy.deepcopy(plan)
            match_predictions(reader,source,parts,choices)
            if source.cards!=plan.cards:options,clips=inputs(project,source,parts)
            first,_=schedule(project,source,parts,options,clips,choices,{},vision)
            draft=summary(first,project.settings.zoom)
            log('ИИ · Повторно проверяю повторы, спорные места и пропуски в плане.')
            corrections=audit(reader,parts,source,rows,draft)
            result,touched=schedule(project,source,parts,options,clips,choices,corrections,vision)
            reader.check()
            # The batch audit already covers the relevant rows. Never start a
            # second queue of per-card model calls in the production pass.
            if not reader.fast and reader.check() and result.review_items:
                subset=copy.copy(result)
                subset.review_items=[t for t in result.review_items if t['status']=='pending'][:1]
                local_ai.annotate(subset,engine.cache,cancel,log,session=session,deadline=reader.expires)
            reader.check()
        if touched:
            from .football_tracking import track
            partial=copy.copy(result);partial.cards=list(touched.values())
            track(partial,project,cancel,log)
        commit(result,touched)
        validate_plan(result)
        final=summary(result,project.settings.zoom)
        measured=impact(plan,result,choices,corrections,project.settings.zoom)
        added=measured['added']
        links=sum(bool(l.direction.get('reference')) for l in result.lines)
        reader.check()
        counts=dict(reader.stats)
        partial=bool(counts.get('skipped') or counts.get('failed') or len(choices)<len(rows))
        status='частичный анализ' if partial else ('ответы из кеша' if not session.calls else 'анализ завершён')
        run_stats.note(ai_status=status,**measured)
        log(f'ИИ · Разобрано реплик {len(choices)} из {len(rows)}, сопоставлено со сценарием {links}. '
            f'Новых плашек {added}, новых перебивок {len(result.inserts)-len(plan.inserts)}. '
            f'Проверено групп {counts.get("audit",0)}.')
        if partial:
            log('ИИ · Анализ частичный. Остальные фрагменты сохранили базовую разметку. '
                'Повторный запуск использует готовые ответы из кеша.')
        try:
            write_json(folder/'director.json',dict(stats=counts,impact=measured,frames=len(vision),overview=overview,
                        decisions=choices,review=corrections,draft=draft,final=final))
        except OSError as exc:log('Не удалось записать отчёт ИИ. '+str(exc)[:88])
        return result
    except Cancelled:raise
    except Exception as exc:
        if cancel.is_set():raise Cancelled() from exc
        run_stats.note(ai_status='сохранена базовая дорожка')
        log('ИИ · План оставлен без изменений. '+str(exc)[:192])
        return plan
    finally:
        if reader is not None:
            coverage=('lines_total','eligible','selected','decided','missed','sections_total','sections_seen')
            run_stats.note(calls=session.calls,nominated=reader.stats['nominated'],cached=reader.stats['cached'],
                           failed=reader.stats['failed'],skipped=reader.stats['skipped'],
                           **{k:reader.stats[k] for k in coverage if k in reader.stats})
            if session.reason:run_stats.note(ai_status=session.reason)


def timeline_text(plan,zoom):
    if not plan or not any(l.direction for l in plan.lines):
        return 'В этом проекте ещё нет решений ИИ. Запустите анализ или откройте журнал обработки.'
    from .football_motion import camera,fullscreen
    windows=camera(plan,'uz_football') if zoom else []
    titles={s['line_start']:s['title'] for s in plan.sections if s.get('line_count')}
    roles=dict(analysis='Разбор',intro='Вступление',outro='Итоги',prediction='Прогноз',
               advertisement='Реклама',false_start='Незаконченная фраза',service='Служебная речь')
    actions=dict(side='плашка',compare='сравнение команд',full='полный экран',push='наезд',hold='общий план',
                 cutaway='перебивка',none='без акцента',check='сверить со сценарием',duplicate='возможный повтор')
    output=[]
    for i,line in enumerate(plan.lines):
        if i in titles:output.append('\n'+titles[i].upper()+'\n')
        d=line.direction
        if not d:continue
        names=[]
        for c in plan.cards:
            if not (c.start<line.end and line.start<c.end):continue
            kind='Полный экран' if fullscreen(c) else 'Плашка'
            names.append(kind+' · '+(c.visual.get('headline') or c.title))
        if intersects(line.start,line.end,plan.inserts):names.append('Игровая вставка')
        if any(line.start<end and start<line.end for start,_,_,end in windows):names.append('Наезд')
        output.append(format_time(line.start)+'   '+roles.get(d.get('role'),'Фраза')+'   ·   '+(' / '.join(names) or 'Ведущий'))
        output.append('Речь  —  '+line.recognized)
        if d.get('reference'):output.append('Сценарий  —  '+d['reference'])
        action='Предложение ИИ  —  '+actions.get(d.get('requested'),'')
        if d.get('review'):action+='   ·   Перепроверка  —  '+actions.get(d['review'],'')
        if d.get('removed'):action+=' (повтор снят)'
        if d.get('cleared'):action+=' (оставлен ведущий)'
        output.append(action+'\n')
    return '\n'.join(output)
