"""Local AI installation, resource configuration and a measured smoke test."""
import os,queue,threading,time
import tkinter as tk
from tkinter import ttk
from . import local_ai,preferences,ai_config,ui
from .ai_download import diagnostic


def show(app):
    w=tk.Toplevel(app.root);w.title('Локальный ИИ · модели и диагностика');w.geometry('760x620');w.minsize(650,540);w.transient(app.root)
    shell=ttk.Frame(w);shell.pack(fill='both',expand=True)
    canvas=tk.Canvas(shell,bg=ui.BG,highlightthickness=0);canvas.pack(side='left',fill='both',expand=True)
    scrollbar=ttk.Scrollbar(shell,command=canvas.yview);scrollbar.pack(side='right',fill='y');canvas.configure(yscrollcommand=scrollbar.set)
    body=ttk.Frame(canvas,padding=16);item=canvas.create_window(0,0,anchor='nw',window=body)
    body.bind('<Configure>',lambda _:canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>',lambda e:canvas.itemconfigure(item,width=e.width))
    footer=ttk.Frame(w,padding=(16,0,16,12));footer.pack(side='bottom',fill='x',before=shell)
    ttk.Label(body,text='Локальный ИИ для РУ и УЗ выпусков',font=('Segoe UI',12,'bold')).pack(anchor='w',pady=(0,10))
    config=ai_config.configuration();memory=local_ai.free_memory();cpus=os.cpu_count() or 2
    recommended=ai_config.recommendation(memory,cpus)
    if not preferences.read().get('local_ai'):config['model']=recommended
    ttk.Label(body,text=f"CPU: {cpus} потоков · свободная ОЗУ: "+(f'{memory/1024**3:.1f} ГБ' if memory is not None else 'не определена')+f"\nРекомендация по памяти: {ai_config.MODELS[recommended]['label']}. Скорость проверяется на этом сервере.",wraplength=700).pack(anchor='w')
    row=ttk.Frame(body);row.pack(fill='x',pady=12)
    ttk.Label(row,text='Модель').grid(row=0,column=0,sticky='w')
    choices=list(ai_config.MODELS);model=ttk.Combobox(row,state='readonly',values=[ai_config.MODELS[k]['label'] for k in choices],width=42);model.current(choices.index(config['model']));model.grid(row=0,column=1,sticky='ew',padx=8)
    fields={}
    for i,(key,label,lo,hi) in enumerate([('threads','CPU-потоки',1,min(32,cpus)),('context','Контекст модели',2048,8192),('tasks','Фраз за проход',1,200),('seconds','Лимит прохода, секунд',30,3600)],1):
        ttk.Label(row,text=label).grid(row=i,column=0,sticky='w',pady=3)
        var=tk.StringVar(value=str(config[key]));fields[key]=var
        ttk.Spinbox(row,from_=lo,to=hi,textvariable=var,width=12).grid(row=i,column=1,sticky='w',padx=8)
    row.columnconfigure(1,weight=1)
    ttk.Label(body,text='После установки анализ работает без интернета и оплаты API.\nЭтот этап: перепроверка спорных фраз. ИИ не меняет факты, тайминги и решения пользователя.\nВстроенная установка использует CPU; перед запуском проверяется свободная память.',wraplength=700).pack(anchor='w')
    active=tk.BooleanVar(value=local_ai.enabled())
    ttk.Checkbutton(body,text='Перепроверять спорный текст после разметки',variable=active).pack(pady=10,anchor='w')
    status=tk.StringVar(value='Выбранная модель установлена.' if local_ai.ready() else 'Выбранная модель ещё не установлена.')
    ttk.Label(body,textvariable=status,wraplength=700).pack(fill='x',pady=8)
    messages=queue.Queue();cancel=threading.Event();state={'busy':False,'closed':False}
    def save():
        if state['busy']:return False
        try:
            value={k:int(v.get()) for k,v in fields.items()};value['model']=choices[model.current()]
            for key,lo,hi in [('threads',1,min(32,cpus)),('context',2048,8192),('tasks',1,200),('seconds',30,3600)]:
                if not lo<=value[key]<=hi:raise ValueError(f'{key}: допустимо от {lo} до {hi}.')
            ai_config.save(value);data=preferences.read();data['local_ai_enabled']=active.get();preferences.write(data)
            status.set('Настройки сохранены. '+('Модель установлена.' if local_ai.ready() else 'Установите выбранную модель.'));return True
        except (ValueError,TypeError) as e:status.set('Проверьте настройки: '+str(e));return False
    def start(kind):
        if state['busy']:return
        if app.busy:status.set('Дождитесь завершения анализа или рендера.');return
        if not save():return
        state['busy']=True;cancel.clear();app.set_busy(True)
        def worker():
            try:
                if kind=='install':local_ai.install(cancel,messages.put)
                else:
                    begin=time.monotonic()
                    with local_ai.Session(cancel) as session:
                        loaded=time.monotonic();messages.put(f'Модель загружена за {loaded-begin:.1f} с. Проверяю РУ и УЗ фразы…')
                        samples=[dict(script='Команда не проиграет.',recognized='Команда не проиграет.',reason='Проверка РУ'),dict(script='Nasaf mag‘lub bo‘lmaydi.',recognized='Nasaf yutqazmaydi.',reason='Проверка УЗ')]
                        for sample in samples:
                            start=time.monotonic();result=session.judge(sample);messages.put(f"{sample['reason']}: {time.monotonic()-start:.1f} с. {result['reason']}")
                    messages.put(f'Проверка запуска завершена за {time.monotonic()-begin:.1f} с. Это тест работы модели, а не гарантия точности на всех выпусках.')
            except Exception as e:messages.put(diagnostic(e))
            finally:messages.put(None)
        threading.Thread(target=worker,daemon=True).start()
    buttons=ttk.Frame(footer);buttons.pack(fill='x',pady=8)
    for label,fn in [('Сохранить настройки',save),('Установить модель',lambda:start('install')),('Проверить РУ и УЗ',lambda:start('test'))]:ttk.Button(buttons,text=label,command=fn).pack(side='left',padx=(0,5))
    ttk.Button(footer,text='Остановить',command=cancel.set).pack(anchor='w')
    def poll():
        try:
            while True:
                item=messages.get_nowait()
                if item is None:state['busy']=False;app.set_busy(False)
                elif not state['closed']:status.set(item)
        except queue.Empty:pass
        if state['closed'] and not state['busy']:return
        app.root.after(150,poll)
    def close():state['closed']=True;cancel.set();w.destroy()
    w.protocol('WM_DELETE_WINDOW',close);poll();return w
