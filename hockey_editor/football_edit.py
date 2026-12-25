"""Local multi-stage editor for both long Uzbek football formats."""
import copy
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from . import local_ai,run_stats,__version__
from .football_outcomes import impact,STATUS,REASONS,prepared
from .football_budget import BudgetSession,shortlist,cast
from .editing import validate_plan
from .football_planner import Reader,sections,outline,select,audit
from .football_schedule import inputs,schedule,summary,commit,intersects
from .football_vision import observe
from .football_review import resolve_known,verify,FIXTURES
from .media import Cancelled
from .processing_cache import write_json
from .timeline import format_time,frame


def match_predictions(reader,plan,parts,decisions):
    """Only retime a unique, confirmed semantic match. Never rewrite a tip."""
    from .review import semantic_conflict,update_task_times
    from .framing import forecast_text
    from .uz_forecasts import features
    base={c.get('review_id'):c for c in plan.edit_baseline['cards']}
    protected={t['id'] for t in plan.review_items if (t['status']!='pending' and t.get('auto_reason')!='pick') or t.get('manual_pending')}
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
                allow_request=not reader.fast or reader.session.calls<reader.config.get('requests',6))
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
    if project.profile!='uz_football':return plan
    if any(c.title in FIXTURES or c.title=='ПРОГНОЗ' for c in plan.cards):
        candidate=copy.deepcopy(plan)
        known=resolve_known(project,candidate)
        if candidate!=plan:plan=candidate
        run_stats.note(**known)
    if not project.settings.informative_cards:return plan
    if not local_ai.enabled():
        run_stats.note(ai_status='выключен')
        return plan
    return direct(engine,plan)


@run_stats.timed('ai')
def direct(engine,plan):
    project=engine.project
    log=engine.log;cancel=engine.cancel
    run_stats.note(ai_status='нет подходящих реплик',calls=0,cached=0)
    reader=session=None
    from .football_advice import protected,protect_intervals,save_advice
    original=plan
    advisory=protected(plan)
    if advisory:
        if not getattr(engine,'advice_only',False):
            log('ИИ · Нет исходной разметки для сравнения. Дорожка оставлена без изменений.')
            run_stats.note(ai_status='нет исходной разметки для сравнения')
            return plan
        log('ИИ · После обрезки подготовлю только рекомендации. Дорожка останется без изменений.')
        run_stats.note(advisory=True)
        plan=copy.deepcopy(original)
        plan.edit_baseline={'cards':[],'inserts':[]}
    try:
        if cancel.is_set():raise Cancelled()
        folder=Path(engine.cache)/'ai-editor'
        parts=sections(project,plan,engine.index)
        pending=not advisory and any(t['status']=='pending' for t in plan.review_items)
        can_plan=bool(parts and any(l.recognized.strip() for l in plan.lines))
        if not can_plan and not pending:
            log('ИИ · Нет распознанной речи для планирования.')
            return original
        log('ИИ · Читаю сценарий выпуска и проверяю кадры ведущего.')
        with BudgetSession(cancel,log,lines=len(plan.lines)) as session:
            reader=Reader(session,folder,session.config,cancel,log)
            run_stats.note(model=session.config['model'],context=session.config['context'],budget=session.config['seconds'],
                           football_mode=session.config.get('football_mode','fast'))
            # Resolve existing review tasks before spending the budget on
            # optional direction. Keep their slots locked even when removed.
            options,clips=inputs(project,plan,parts,advisory=advisory)
            if advisory:protect_intervals(plan,options)
            reader.fast=sum(len(p['ids']) for p in parts)>10
            existing={t['id'] for t in plan.review_items}
            reviewed={}
            if pending:
                candidate=copy.deepcopy(plan)
                reviewed=verify(reader,project,candidate,{})
                if reviewed['review_kept'] or reviewed['review_removed']:
                    validate_plan(candidate)
                    original=plan=candidate
                    run_stats.note(ai_status='проверка плашек')
                run_stats.note(**reviewed)
            if not can_plan:return original
            selected=shortlist(parts,plan,options,session.config)
            if not selected:
                log('ИИ · Нет свободных реплик для разметки.')
                return original
            if not (reviewed.get('review_kept') or reviewed.get('review_removed')):
                run_stats.note(ai_status='нет проверяемых решений')
            accents=(reader.fast and session.config.get('coverage',1)>1 and
                     any(options[i].get('feature') for i in selected))
            if reader.fast:
                overview=outline(reader,parts)
                if not accents:selected=cast(reader,parts,plan,options)
            log(f'ИИ · Для выбора сцен отобрано реплик {len(selected)} из {len(plan.lines)}.')

            with ThreadPoolExecutor(max_workers=1) as pool:
                images=pool.submit(observe,project,plan,folder,cancel,log,selected,min(reader.expires,time.monotonic()+25))
                if not reader.fast:overview=outline(reader,parts)
                try:vision=images.result()
                except Cancelled:raise
                except Exception as exc:
                    log('ИИ · Нет данных о крупности кадра. '+str(exc)[:108])
                    vision={}
            offered=options
            if reader.fast and session.config.get('coverage',1)>1:
                from .football_schedule import shot_options
                offered=shot_options(project,plan,parts,options,vision)
            anchors={}
            if accents:
                from .football_accents import choose_accents
                anchors=choose_accents(reader,parts,plan,offered)
            rows,choices=select(reader,parts,overview,plan,vision,offered)
            choices.update(anchors)
            if anchors:
                reader.stats.update(selected=len(anchors),decided=len(anchors))
                reader.stats['sections_total']=sum(bool(selected.intersection(p['ids'])) for p in parts)
                reader.stats['sections_seen']=sum(any(i in choices for i in p['ids']) for p in parts)
            total=len(rows)+len(anchors)
            if not choices:
                log('ИИ · Нет проверяемых решений. Сохранена базовая дорожка.')
                return original
            reader.check()
            log('ИИ · Собираю план графики, перебивок и наездов.')
            source=copy.deepcopy(plan)
            if not advisory:match_predictions(reader,source,parts,choices)
            if source.cards!=plan.cards:options,clips=inputs(project,source,parts)
            first,_=schedule(project,source,parts,options,clips,choices,{},vision)
            draft=summary(first,project.settings.zoom)
            log('ИИ · Повторно проверяю повторы, спорные места и пропуски в плане.')
            corrections=audit(reader,parts,source,rows,draft)
            result,touched=schedule(project,source,parts,options,clips,choices,corrections,vision)
            reader.check()
            if not advisory:
                for key,count in verify(reader,project,result,touched,skip=existing).items():
                    reviewed[key]=reviewed.get(key,0)+count
            reader.check()
        unseen=sum(i not in vision for i in choices)
        undetected=sum(i in vision and vision[i].get('frame','unknown')=='unknown' for i in choices)
        backup=sum(vision.get(i,{}).get('detector')=='yunet' for i in choices)
        run_stats.note(unknown_frame=unseen+undetected)
        if unseen:run_stats.note(frame_unread=unseen)
        if undetected:run_stats.note(face_missing=undetected)
        if backup:run_stats.note(yunet=backup)
        if touched and not advisory:
            from .football_tracking import track
            partial=copy.copy(result);partial.cards=list(touched.values())
            track(partial,project,cancel,log)
        commit(result,touched)
        validate_plan(result)
        final=summary(prepared(result,project),project.settings.zoom)
        measured=impact(plan,result,choices,corrections,project.settings.zoom,project)
        measured.update(reviewed)
        added=measured['added']
        links=sum(bool(l.direction.get('reference')) for l in result.lines)
        reader.check()
        counts=dict(reader.stats)
        recovered=bool(counts.get('recovered'))
        partial=bool(counts.get('skipped') or counts.get('failed',0)>int(recovered) or len(choices)<total)
        status='частичный анализ' if partial else ('ответы из кеша' if not session.calls else 'анализ завершён')
        if recovered and not partial:status='анализ завершён после повтора'
        if advisory:
            count=save_advice(engine.cache,project,original,result,choices)
            run_stats.note(ai_status=status,recommendations=count)
            log(f'ИИ · Рекомендаций после обрезки — {count}. Откройте «Посмотреть план ИИ».')
            return original
        run_stats.note(ai_status=status,**measured)
        log(f'ИИ · Разобрано реплик {len(choices)} из {total}, сопоставлено со сценарием {links}. '
            f'Новых плашек {added}, новых перебивок {len(result.inserts)-len(plan.inserts)}. '
            f'Проверено групп {counts.get("audit",0)}.')
        if partial:
            log('ИИ · Анализ частичный. Остальные фрагменты сохранили базовую разметку. '
                'Повторный запуск использует готовые ответы из кеша.')
        try:
            write_json(folder/'director.json',dict(version=__version__,mode=session.config.get('football_mode','fast'),stats=counts,impact=measured,frames=len(vision),overview=overview,
                        decisions=choices,review=corrections,draft=draft,final=final,
                        outcomes={i:{k:v for k,v in result.lines[i].direction.items()
                                     if k in ('action','outcome','reason','adjusted','neutral','safety_hold','focus_issue','verified','feature')}
                                  for i in choices}))
        except OSError as exc:log('Не удалось записать отчёт ИИ. '+str(exc)[:88])
        return result
    except Cancelled:raise
    except Exception as exc:
        if cancel.is_set():raise Cancelled() from exc
        run_stats.note(ai_status='сохранена базовая дорожка')
        log('ИИ · План оставлен без изменений. '+str(exc)[:192])
        return original
    finally:
        if reader is not None:
            coverage=('lines_total','eligible','selected','decided','missed','sections_total','sections_seen',
                      'timeouts','timeout_seconds','invalid','transport','recovered')
            run_stats.note(calls=session.calls,nominated=reader.stats['nominated'],cached=reader.stats['cached'],
                           failed=reader.stats['failed'],skipped=reader.stats['skipped'],
                           **{k:reader.stats[k] for k in coverage if k in reader.stats})
            if session.reason:run_stats.note(ai_status=session.reason)


def timeline_text(plan,zoom,project=None):
    if not plan or not any(l.direction for l in plan.lines):
        return 'В этом проекте ещё нет решений ИИ. Запустите анализ или откройте журнал обработки.'
    from .football_motion import camera,fullscreen
    if project:plan=prepared(plan,project)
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
            if c.visual.get('approved_topic'):kind='Тема выбрана вручную'
            names.append(kind+' · '+(c.visual.get('headline') or c.title))
        if intersects(line.start,line.end,plan.inserts):names.append('Игровая вставка')
        if any(line.start<end and start<line.end for start,_,_,end in windows):names.append('Наезд')
        output.append(format_time(line.start)+'   '+roles.get(d.get('role'),'Фраза')+'   ·   '+(' / '.join(names) or 'Ведущий'))
        output.append('Речь  —  '+line.recognized)
        if d.get('reference'):output.append('Сценарий  —  '+d['reference'])
        action='Предложение ИИ  —  '+actions.get(d.get('requested'),'')
        if d.get('review'):action+='   ·   Перепроверка  —  '+actions.get(d['review'],'')
        if d.get('feature'):action+='   ·   диаграмма'
        if d.get('verified')=='match':action+='   ·   речь подтверждает плашку'
        if d.get('verified')=='mismatch':action+='   ·   плашка снята после сверки с речью'
        if d.get('removed'):action+=' (повтор снят)'
        if d.get('cleared'):action+=' (оставлен ведущий)'
        if d.get('outcome') in STATUS:
            action+='   ·   '+STATUS[d['outcome']]
        if d.get('reason') in REASONS:action+='\n'+REASONS[d['reason']]
        if d.get('focus_issue'):action+='\nЦитата отклонена. '+d['focus_issue']
        if d.get('safety_hold'):action+='\nЗащита кадра исключила наезд.'
        output.append(action+'\n')
    return '\n'.join(output)
