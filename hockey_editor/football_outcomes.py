"""Measure the last scheduled action per line against the actual presentation."""
import copy
from collections import Counter
from .football_motion import arrange,camera,fullscreen

ACTIONS={'side':'Боковая плашка','full':'Полный экран','compare':'Сравнение',
         'cutaway':'Перебивка','push':'Наезд','hold':'Общий план',
         'duplicate':'Снять повтор','check':'Проверка','none':'Без акцента'}
STATUS={'applied':'применено','kept':'уже было','rejected':'отклонено',
        'adapted':'адаптировано','review':'на проверку'}
REASONS={
    'locked':'Ручная правка, защищённый элемент или занятый интервал',
    'left':'Слева нет места для текста',
    'speech':'Нет подтверждённого факта или допустимой цитаты',
    'numbers':'Цифры неоднозначны или не подтверждены',
    'subject':'В речи несколько команд без надёжной привязки данных',
    'promo':'Реклама, вопрос или прогноз',
    'space':'Недостаточно свободного времени внутри реплики',
    'repeat':'Такой акцент уже есть рядом',
    'removed':'Эта плашка уже была в монтажном плане',
    'speech_mismatch':'Содержание плашки не подтверждено речью',
    'conflict':'Расхождение со сценарием',
    'camera':'Крупность или движение кадра исключает наезд',
    'disabled':'Наезды отключены',
    'zoom_space':'Для наезда нет свободного интервала',
    'format':'Текущая графика не допускает такой формат',
    'clip':'Нет подходящего свободного игрового фрагмента',
    'compare':'Сравнение не подтверждено или нет места',
    'hold':'На реплике осталась графика или наезд',
    'duplicate':'Повтор не подтверждён',
    'topic':'По словам ведущего выбрана тема без спорных чисел',
    'shortened':'Плашка помещена в свободную часть реплики',
    'full_space':'Нет места для полного экрана, оставлена боковая плашка',
}


def prepared(plan,project):
    """Match the export order, without copying ASR words and review history."""
    from .insert_limit import apply
    result=copy.copy(plan)
    result.cards=list(plan.cards)
    return arrange(apply(result,project.settings.insert_frequency),project)


def cards_by_line(plan):
    """Manual edits detach cards. Only trust the same ID while speech still overlaps."""
    mapping={}
    baseline={b['review_id']:b.get('line') for b in (plan.edit_baseline or {}).get('cards',[])
              if b.get('review_id')}
    for c in plan.cards:
        i=c.line
        if i==-1:
            i=baseline.get(c.review_id)
            if type(i) is not int or not 0<=i<len(plan.lines):continue
            line=plan.lines[i]
            if c.start>=line.end or c.end<=line.start:continue
        mapping.setdefault(i,[]).append(c)
    return mapping


def impact(plan,result,choices,changes,zoom,project=None):
    old=prepared(plan,project) if project else plan
    new=prepared(result,project) if project else result
    original=cards_by_line(old)
    scheduled=cards_by_line(new)
    placed=set()
    before=set(camera(old,'uz_football')) if zoom else set()
    after=set(camera(new,'uz_football',placed=placed)) if zoom else set()
    rows={}
    reasons=Counter()
    metrics=dict(proposed=0,added=0,full=0,clips=len(new.inserts)-len(old.inserts),
                 features=0,comparisons=0,rejected=0,evaluated=len(choices),zooms=0,
                 shifted=max(len(before-after),len(after-before)),safety_holds=0,
                 new_failed=0,neutral=0,adjusted=0,actions=rows)
    for i,choice in choices.items():
        line=new.lines[i]
        info=line.direction
        if info.get('safety_hold'):metrics['safety_holds']+=1
        if choice['role']!='analysis':continue
        action=info.get('effective') or changes.get(i,{}).get('show',choice['show'])
        prior=original.get(i,[])
        cards=scheduled.get(i,[])
        proposal=not prior and action in ('side','full','compare')
        metrics['proposed']+=int(proposal)
        if not prior:metrics['added']+=len(cards)
        if any(map(fullscreen,cards)) and not any(map(fullscreen,prior)):metrics['full']+=1
        if info.get('compared') and cards:metrics['comparisons']+=1
        chart=info.get('feature') and any(fullscreen(c) and c.visual.get('director_feature') for c in cards)
        if chart:metrics['features']+=1
        if info.get('neutral'):metrics['neutral']+=1
        if info.get('adjusted'):metrics['adjusted']+=1
        if action=='none':continue
        reason=info.get('reason','')
        state='rejected'
        if info.get('verified')=='mismatch':
            reason='speech_mismatch'
        elif action=='check' or info.get('review')=='check':
            state='kept' if info.get('verified')=='match' else 'review'
        elif action in ('side','full'):
            def matches(items):
                return any(fullscreen(c)==(action=='full') for c in items)
            if chart:state='applied'
            elif matches(prior) and matches(cards):state='kept'
            elif matches(cards):state='adapted' if info.get('neutral') or info.get('adjusted') else 'applied'
            elif cards and not prior:
                state='adapted'
                reason=reason or 'full_space'
            else:reason=reason or 'format'
        elif action=='push':
            if i in placed and info.get('camera')=='push':
                metrics['zooms']+=1
                state='applied'
            else:reason=reason or ('disabled' if not zoom else 'camera' if info.get('safety_hold') else 'zoom_space')
        elif action=='hold':
            if not cards and not any(a<line.end and line.start<d for a,_,_,d in after):
                state='applied' if prior or any(a<line.end and line.start<d for a,_,_,d in before) else 'kept'
            else:reason=reason or 'hold'
        elif action in ('compare','cutaway','duplicate'):
            key,fail={'compare':('compared','compare'),'cutaway':('inserted','clip'),
                      'duplicate':('removed','duplicate')}[action]
            if info.get(key):state='applied'
            else:reason=reason or fail
        if state=='rejected':
            metrics['rejected']+=1
            reasons[reason]+=1
        if proposal and not cards:metrics['new_failed']+=1
        info.update(outcome=state,action=action)
        if reason and state not in ('kept','applied'):info['reason']=reason
        else:info.pop('reason',None)
        counts=rows.setdefault(action,dict.fromkeys(STATUS,0))
        counts[state]+=1
    metrics['reasons']=dict(reasons)
    return metrics
