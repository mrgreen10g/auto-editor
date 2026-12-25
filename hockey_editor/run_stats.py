"""Local, project-scoped elapsed times. A sample is system RAM, not process RSS."""
import hashlib
import json
import os
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from pathlib import Path
from .processing_cache import read_json, write_json
from . import __version__

_current = ContextVar('editor_run', default=None)
STAGES = (('goals','Подбор кадров'), ('cards','Поиск таймингов и плашек'),
          ('restore','Открытие сохранённой дорожки'), ('replan','Повторный анализ'),
          ('preview','Подготовка предпросмотра'), ('reopen','Предпросмотр при повторном открытии'),
          ('render','Рендер'))


def system_load():
    try:
        if os.name == 'nt':
            import ctypes
            m = (ctypes.c_ulong * 16)()
            m[0] = ctypes.sizeof(m)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return int(m[1])
        elif Path('/proc/meminfo').exists():
            fields = {a:int(b.split()[0]) for a,b in (s.split(':',1) for s in
                      Path('/proc/meminfo').read_text().splitlines())}
            return round(100*(1-fields['MemAvailable']/fields['MemTotal']),1)
    except (OSError,ValueError,KeyError,AttributeError,ZeroDivisionError):
        pass
    return None


def location(app):
    try:
        p = app.project
        blocks = p.blocks if p.whole_episode else [p.blocks[app.index]]
        # Keep legacy keys for projects without a separate voice track or bookends.
        hosts = p.host_paths()
        microphones = [p.microphones.get(path) for path in hosts]
        if not any(microphones):
            microphones = []
        if p.whole_episode:
            blocks = [*blocks, *(b for b in (p.intro,p.outro) if b.script)]
        sources = []
        for path in [*hosts, *microphones, *(m.path for m in p.matches)]:
            try:
                st = Path(path).stat() if path else None
            except OSError:
                st = None
            sources.append((path,st.st_size if st else None,st.st_mtime_ns if st else None))
        identity = [p.profile,p.presenter,p.whole_episode,sources,
                    [(b.uid,b.title,b.script) for b in blocks]]
        if microphones:
            identity.append(('voice',len(hosts)))
        digest = hashlib.sha256(json.dumps(identity, default=str).encode()).hexdigest()[:24]
        folder=app.cache_path()
        if not isinstance(folder,(str,Path)):return None
        return Path(folder)/'runs'/(digest+'.json')
    except (AttributeError,IndexError,TypeError,OSError):
        return None


def read(path):
    data = read_json(path,{}) if path else {}
    if not isinstance(data,dict):
        return {}
    return {k:v for k,v in data.items() if isinstance(v,dict) and
            isinstance(v.get('seconds'),(int,float)) and 0<=v['seconds']<1e8}


class Run:
    def __init__(self,path):
        self.path = path
        self.stages = read(path)
        self.fields = {}
        self.completed = set()
        self.started = None
        self.stop = threading.Event()
        self.peak = None

    def sample(self):
        value = system_load()
        if value is not None:
            self.peak = max(value,self.peak or 0)

    def monitor(self):
        while not self.stop.wait(.5):
            self.sample()

    def start(self):
        self.started = time.monotonic()
        self.sample()
        threading.Thread(target=self.monitor,daemon=True).start()

    def close(self):
        self.stop.set()

    def save(self,name,elapsed):
        self.sample()
        if name=='goals':
            self.stages = {}
        if name in ('cards','restore','replan'):
            for k in ('restore','reopen','render'):
                self.stages.pop(k,None)
            if name=='cards':
                self.stages.pop('replan',None)
                self.stages.pop('preview',None)
        if name=='preview' and 'preview' in self.stages and ('restore' in self.stages or 'replan' in self.stages):
            name='reopen'
        self.stages[name] = dict(seconds=elapsed,peak=self.peak,version=__version__,**self.fields)
        # One wall clock per click. Older measurements still describe the other
        # phases of this episode, even across a restart or an evening of review.
        if self.started is not None:
            self.completed.add(name)
            for row in self.stages.values():
                row.pop('last_run',None)
            self.stages[name]['last_run'] = dict(elapsed=time.monotonic()-self.started,
                                                 phases=sorted(self.completed))
        self.fields = {}
        self.peak = None
        if self.path:
            try:
                write_json(self.path,self.stages)
            except (OSError,TypeError,ValueError):
                pass

    @contextmanager
    def phase(self,name,engine=None):
        token = _current.set(self)
        started = time.monotonic()
        try:
            yield
        except BaseException:
            self.fields = {}
            raise
        else:
            if name=='cards' and getattr(engine,'restored',False):
                name = 'replan' if getattr(engine,'redo_director',False) else 'restore'
            self.save(name,time.monotonic()-started)
        finally:
            _current.reset(token)


def begin(app,stage):
    old = getattr(app,'run_stats',None)
    if old:
        old.close()
    app.run_stats = Run(location(app))
    app.run_stats.start()


def finish_goals(app):
    run = getattr(app,'run_stats',None)
    if run:
        run.save('goals',time.monotonic()-run.started)
        run.close()


def timed(name):
    """Nested timings are included in, never added to, the parent time."""
    def decorate(fn):
        @wraps(fn)
        def wrapper(*args,**kwargs):
            run = _current.get()
            if run is None or run.fields.get('_'+name):
                return fn(*args,**kwargs)
            started = time.monotonic()
            run.fields['_'+name] = True
            try:
                return fn(*args,**kwargs)
            finally:
                run.fields.pop('_'+name,None)
                run.fields[name] = run.fields.get(name,0)+time.monotonic()-started
        return wrapper
    return decorate


def note(**values):
    run = _current.get()
    if run is not None:
        run.fields.update(values)


def duration(seconds):
    if not isinstance(seconds,(int,float)) or not 0<=seconds<1e8:
        return 'нет замера'
    if seconds < 1:
        return '< 1 с'
    mins,secs = divmod(round(seconds),60)
    hours,mins = divmod(mins,60)
    return (f'{hours} ч ' if hours else '') + (f'{mins} мин ' if hours or mins else '') + f'{secs} с'


def peak_load(stages,phases):
    peaks = [v['peak'] for k,v in stages.items() if k in phases
             and isinstance(v.get('peak'),(int,float)) and 0<=v['peak']<=100]
    return f'{max(peaks):g}%' if peaks else 'нет замера'


def breakdown(analysis):
    from .football_outcomes import ACTIONS,REASONS
    rows=analysis.get('actions')
    if not isinstance(rows,dict) or not rows:return []
    lines=['','Решения ИИ по типам',
           'Всего / применено / адаптировано / уже было / на проверку / отказ']
    for key,label in ACTIONS.items():
        row=rows.get(key)
        if not isinstance(row,dict):continue
        counts=[row.get(k,0) for k in ('applied','adapted','kept','review','rejected')]
        if all(type(n) is int and n>=0 for n in counts):
            lines.append(label+'   '+' / '.join(map(str,[sum(counts),*counts])))
    reasons=analysis.get('reasons',{})
    if isinstance(reasons,dict) and reasons:
        lines.extend(['','Причины отказов'])
        for key,label in REASONS.items():
            n=reasons.get(key)
            if type(n) is int and n>0:lines.append(f'{label}   {n}')
    return lines


def report(stages):
    if not stages:
        return 'Пока нет замеров для этого выпуска.'
    lines = ['Auto Editor '+__version__]
    for key,label in (('replan' if 'replan' in stages else 'cards','Анализ'),('render','Рендер')):
        if key in stages:
            version=stages[key].get('version')
            lines.append(label+'   ·   '+(version if isinstance(version,str) and version else 'версия не записана'))
    last = next((s['last_run'] for s in stages.values() if isinstance(s.get('last_run'),dict)),{})
    phases = last.get('phases')
    if not isinstance(phases,list):
        phases = []
    if phases:
        lines.append('За последний запуск   '+duration(last.get('elapsed')))
        lines.append('Пик ОЗУ системы за запуск   '+peak_load(stages,phases))
        lines.append('')
    total = 0
    for k,title in STAGES:
        if k not in stages and k in ('restore','replan','reopen'):
            continue
        row = stages.get(k,{})
        total += row.get('seconds',0)
        earlier = '   · ранее' if row and phases and k not in phases else ''
        lines.append(title+'   '+duration(row.get('seconds'))+earlier)
        if k=='cards':
            if row.get('speech_cache'):
                lines.append('    Речь из кеша   '+duration(row.get('speech')))
            elif 'speech' in row:
                lines.append('    В том числе распознавание   '+duration(row['speech']))
            elif row:
                lines.append('    Распознавание речи отдельно не запускалось')
        if k in ('cards','replan'):
            for key,caption in [('speech_align','Привязка речи к разделам'),
                                ('footage_prep','Подготовка игровых фрагментов'),
                                ('host_prep','Подготовка записей ведущего'),
                                ('placement','Проверка размещения плашек в кадре')]:
                if key in row:lines.append('    В том числе '+caption+'   '+duration(row[key]))
        if 'ai' in row:
            lines.append('    В том числе ИИ   '+duration(row['ai']))
    lines.append('Сумма последних замеров по этапам   '+duration(total))
    if 'restore' in stages:
        lines.append('Использована сохранённая разметка. Поиск указан по последнему замеру.' if 'cards' in stages else 'Использована сохранённая разметка. Истории поиска пока нет.')
    lines.append('Пик ОЗУ системы по этапам   '+peak_load(stages,stages))
    stage = 'replan' if 'replan' in stages else 'cards'
    analysis = stages.get(stage,{})
    if 'ai_status' in analysis:
        earlier = ' · ранее' if phases and stage not in phases else ''
        lines.extend(['','Локальный ИИ · '+str(analysis['ai_status'])+earlier])
    if analysis.get('model') in ('small','balanced','quality'):
        from .ai_config import MODELS
        lines.append(MODELS[analysis['model']]['label']+'   ·   контекст '+str(analysis.get('context','—')))
        if 'football_mode' in analysis:
            from .ai_config import FOOTBALL_MODES
            name=FOOTBALL_MODES.get(analysis['football_mode'],'').split(' · ')[0]
            if name:lines.append('Режим монтажа   '+name)
        lines.append('Лимит времени ИИ на выпуск   '+duration(analysis.get('budget')))
    for key,total_key,label in (('eligible','lines_total','Подходящих реплик'),
                                ('selected','eligible','Выбрано для анализа'),
                                ('decided','selected','Реплик с решением'),
                                ('sections_seen','sections_total','Разделов с решением')):
        if key in analysis and total_key in analysis:
            lines.append(f'{label}   {analysis[key]} из {analysis[total_key]}')
    for key,label in (('calls','Запросы к модели'),('cached','Готовые ответы из кеша'),
                      ('missed','Без решения'),
                      ('failed','Ошибки запросов'),('timeouts','Истекло время ожидания ответа'),
                      ('timeout_seconds','Последний лимит ответа, с'),('invalid','Некорректных ответов'),
                      ('transport','Ошибок связи с моделью'),('recovered','Реплик восстановлено повтором'),
                      ('skipped','Пропущенные группы'),
                      ('nominated','Включено по выбору модели'),('evaluated','Обработано реплик'),('proposed','Предложено новых плашек'),
                      ('added','Добавлено плашек, включая полный экран'),
                      ('new_failed','Новых плашек не размещено'),('neutral','Оформлено темой без цифр'),
                      ('adjusted','Подогнано под свободное время'),('full','Новых полноэкранных сцен'),
                      ('features','Статистика оформлена диаграммой'),
                      ('picks_accepted','Автоматически принято прогнозов'),
                      ('fixtures_accepted','Автоматически принято представлений команд'),
                      ('review_kept','ИИ подтвердил по речи'),('review_removed','Снято после сверки с речью'),
                      ('review_pending','Информационных плашек осталось на проверке'),
                      ('comparisons','Добавлено сравнений'),('clips','Добавлено перебивок'),
                      ('zooms','Выполнено команд ИИ на наезд' if 'actions' in analysis else 'Перестроено интервалов наезда по старому подсчёту'),
                      ('unknown_frame','Крупность кадра не определена, реплик'),
                      ('frame_unread','Без замера кадра'),('face_missing','Лицо не найдено в кадре'),
                      ('yunet','Крупность определил резервный детектор YuNet'),
                      ('safety_holds','Защита кадра от наезда, реплик'),('shifted','Перестроено интервалов наезда'),
                      ('rejected','Отклонено действий всех типов')):
        if key=='nominated' and not analysis.get(key) and analysis.get('eligible')==analysis.get('selected'):
            continue
        if key=='evaluated' and 'decided' in analysis:
            continue
        if key in analysis:
            lines.append(label+'   '+str(analysis[key]))
    if 'zooms' in analysis and 'actions' not in analysis:
        lines.append('Старый отчёт. Команды на наезд и причины отказов отдельно не записаны.')
    lines.extend(breakdown(analysis))
    final = stages.get('render',stages.get('restore',analysis))
    if all(n in final for n in ('on_air','scenes','pushes','inserts')):
        lines.extend(['','В итоговом плане   '+str(final['on_air'])+' плашек, из них на весь экран   '+str(final['scenes']),
                      'Наездов   '+str(final['pushes'])+'   ·   Игровых вставок   '+str(final['inserts'])])
    return '\n'.join(lines)


def output(plan,project,*,windows=None):
    if _current.get() is None:return
    from .football_motion import camera,fullscreen
    try:
        if windows is None:
            # Preview of the export. Never style the editable project in place.
            from .football_outcomes import prepared
            plan=prepared(plan,project)
            windows=camera(plan,project.profile) if project.settings.zoom else []
            intro=next((m['end']-m['start'] for m in plan.media if m.get('kind')=='disclaimer'),0)
            windows=[w for w in windows if w[0]>=intro]
        note(on_air=len(plan.cards),scenes=sum(bool(fullscreen(c)) for c in plan.cards),
             pushes=len(windows),inserts=len(plan.inserts))
    except (AttributeError,TypeError,ValueError,KeyError):
        pass


def current(app):
    run = getattr(app,'run_stats',None)
    path = location(app)
    return run.stages if run and run.path==path else read(path)


def show(app):
    import tkinter as tk
    from tkinter import ttk
    from tkinter.scrolledtext import ScrolledText
    top = tk.Toplevel(app.root)
    top.title('Статистика выпуска')
    top.transient(app.root)
    top.geometry('590x560')
    ttk.Label(top,text='Статистика выпуска',font=('Segoe UI',15,'bold')).pack(anchor='w',padx=18,pady=14)
    box = ScrolledText(top,wrap='word',font=('Segoe UI',11),padx=14,pady=10,relief='flat',spacing3=4)
    box.pack(fill='both',expand=True,padx=16,pady=(0,12))
    box.insert('end',report(current(app)))
    box.configure(state='disabled')
    ttk.Button(top,text='Закрыть',command=top.destroy).pack(anchor='e',padx=16,pady=(0,12))
    top.bind('<Escape>',lambda e:top.destroy())
