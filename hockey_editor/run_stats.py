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
        sources = []
        for path in [*p.host_paths(), *(m.path for m in p.matches)]:
            try:
                st = Path(path).stat() if path else None
            except OSError:
                st = None
            sources.append((path,st.st_size if st else None,st.st_mtime_ns if st else None))
        identity = [p.profile,p.presenter,p.whole_episode,sources,
                    [(b.uid,b.title,b.script) for b in blocks]]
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
        self.stages[name] = dict(seconds=elapsed,peak=self.peak,**self.fields)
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
    if seconds is None:
        return 'нет замера'
    if seconds < 1:
        return '< 1 с'
    mins,secs = divmod(round(seconds),60)
    hours,mins = divmod(mins,60)
    return (f'{hours} ч ' if hours else '') + (f'{mins} мин ' if hours or mins else '') + f'{secs} с'


def report(stages):
    if not stages:
        return 'Пока нет замеров для этого выпуска.'
    lines = []
    total = 0
    for k,title in STAGES:
        if k not in stages and k in ('restore','replan','reopen'):
            continue
        row = stages.get(k,{})
        total += row.get('seconds',0)
        lines.append(title+'   '+duration(row.get('seconds')))
        if k=='cards':
            if row.get('speech_cache'):
                lines.append('    Речь из кеша   '+duration(row.get('speech')))
            elif 'speech' in row:
                lines.append('    В том числе распознавание   '+duration(row['speech']))
            elif row:
                lines.append('    Распознавание речи отдельно не запускалось')
        if 'ai' in row:
            lines.append('    В том числе ИИ   '+duration(row['ai']))
    lines.append('Всего по измеренным этапам   '+duration(total))
    if 'restore' in stages:
        lines.append('Использована сохранённая разметка. Поиск указан по последнему замеру.' if 'cards' in stages else 'Использована сохранённая разметка. Истории поиска пока нет.')
    peaks = [s['peak'] for s in stages.values() if isinstance(s.get('peak'),(int,float))]
    lines.append('Пик ОЗУ системы   '+(f'{max(peaks):g}%' if peaks else 'нет замера'))
    analysis = stages.get('replan',stages.get('cards',{}))
    if 'ai_status' in analysis:
        lines.extend(['','Локальный ИИ · '+str(analysis['ai_status'])])
    if analysis.get('model') in ('small','balanced','quality'):
        from .ai_config import MODELS
        lines.append(MODELS[analysis['model']]['label']+'   ·   контекст '+str(analysis.get('context','—')))
        lines.append('Лимит запросов на выпуск   '+duration(analysis.get('budget')))
    for key,label in (('calls','Запросы к модели'),('cached','Готовые ответы из кеша'),
                      ('failed','Ошибки запросов'),('skipped','Пропущенные группы'),
                      ('nominated','Реплики в отборе модели'),('evaluated','Обработано реплик'),('proposed','Предложено новых плашек'),
                      ('added','Добавлено плашек, включая полный экран'),('full','Новых полноэкранных сцен'),
                      ('comparisons','Добавлено сравнений'),('clips','Добавлено перебивок'),
                      ('zooms','Изменено наездов'),('rejected','Отклонено предложений')):
        if key in analysis:
            lines.append(label+'   '+str(analysis[key]))
    final = stages.get('render',analysis)
    if 'on_air' in final:
        lines.extend(['','В итоговом плане   '+str(final['on_air'])+' плашек, из них на весь экран   '+str(final['scenes']),
                      'Наездов   '+str(final['pushes'])+'   ·   Игровых вставок   '+str(final['inserts'])])
    return '\n'.join(lines)


def output(plan,project):
    from .football_motion import camera,fullscreen
    try:
        from .football_motion import styled
        cards=[styled(c,project) for c in plan.cards] if project.profile=='uz_football' else plan.cards
        note(on_air=len(cards),scenes=sum(bool(fullscreen(c)) for c in cards),
             pushes=len(camera(plan,project.profile)) if project.settings.zoom else 0,
             inserts=len(plan.inserts))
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
