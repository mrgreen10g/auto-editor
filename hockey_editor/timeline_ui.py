"""Editable video/card lanes, undo/redo and a rendered in-app audiovisual preview."""
import copy
import json
import queue
import threading
import uuid
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox,simpledialog
from . import ui
from .editing import EditHistory,store_plan
from .timeline import Insert,Card,frame,format_time,parse_time
from .live_player import LivePlayer, captions
from .engine import Engine
from .episode import EpisodeEngine
from .media import run,Cancelled
from .goals import scan_root,source_signature


class TimelineEditor:
    def __init__(self,app):
        self.app=app;self.history=EditHistory(app.plan)
        self.project=copy.deepcopy(app.project);self.index=app.index
        self.live_plan=None;self.built_key=None
        self.selected=None;self.scrubbing=False;self.cursor=0.;self.drag=None;self.dirty=False
        self.busy=False;self.closing=False;self.closed=False;self.preview_current=False
        self.cancel=threading.Event();self.jobs=queue.Queue();self.worker=None
        self.window=tk.Toplevel(app.root);w=self.window
        w.title('Монтажная дорожка · Auto Editor')
        w.geometry(f'{min(1180,w.winfo_screenwidth()-50)}x{min(900,w.winfo_screenheight()-80)}')
        w.minsize(920,650);w.configure(bg=ui.BG);w.transient(app.root)
        w.protocol('WM_DELETE_WINDOW',self.close)
        self.status=tk.StringVar(value='Выберите элемент. Перетаскивайте середину для сдвига, края — для обрезки.')
        ttk.Style(w).configure('Timeline.TButton',padding=(6,4),font=('Segoe UI',9,'bold'))
        w.columnconfigure(0,weight=1);w.rowconfigure(1,weight=1,minsize=110)
        top=ttk.Frame(w,padding=10);top.grid(row=0,column=0,sticky='ew')
        self.buttons=[]
        def button(parent,text,command):
            b=ttk.Button(parent,text=text,command=command,style='Timeline.TButton');b.pack(side='left',padx=3);self.buttons.append(b);return b
        button(top,'↶ Отменить',self.undo);button(top,'↷ Повторить',self.redo)
        button(top,'+ Игра',lambda:self.pick_clip(True));button(top,'+ Плашка',self.add_card);button(top,'+ Telegram',self.add_telegram)
        button(top,'Удалить',self.delete)
        button(top,'Проверка речи',self.review_speech)
        self.build_button=button(top,'Повторить подготовку',self.build_preview)

        upper=ttk.Frame(w,padding=(12,0));upper.grid(row=1,column=0,sticky='nsew')
        left=ttk.Frame(upper);left.pack(side='left',fill='both',expand=True)
        self.screen=ttk.Label(left,text='Здесь появится видео со звуком, переходами и плашками.\nИсходники готовятся автоматически.',anchor='center')
        self.screen.pack(fill='both',expand=True)
        self.player=LivePlayer(self.screen,self.position_changed,lambda e:self.status.set('Предпросмотр: '+e))
        from .live_cards import LiveCards
        self.overlays=LiveCards(self.project,self.app.cache_path()/'live-cards')
        self.player.frame_transform=lambda image,t:captions(self.overlays.compose(image,t,self.live_plan or self.plan),t,getattr(self.player,'scene',{}).get('captions',[]))
        playbar=ttk.Frame(left);playbar.pack(fill='x')
        self.play_button=ttk.Button(playbar,text='▶ / ❚❚',command=self.toggle_preview);self.play_button.pack(side='left')
        speed=ttk.Combobox(playbar,values=['1×','1.25×','1.5×','1.75×','2×'],width=6,state='readonly');speed.set('1×');speed.pack(side='left',padx=4)
        speed.bind('<<ComboboxSelected>>',lambda _:self.player.set_speed(speed.get().rstrip('×')))
        self.seekvar=tk.DoubleVar()
        self.seekbar=ttk.Scale(playbar,from_=0,to=self.plan.duration,variable=self.seekvar)
        self.seekbar.pack(side='left',fill='x',expand=True,padx=8)
        self.seekbar.bind('<ButtonPress-1>',self.scrub_start)
        self.seekbar.bind('<ButtonRelease-1>',lambda _:self.window.after_idle(self.scrub_end))
        self.clock=ttk.Label(playbar,text='00:00');self.clock.pack(side='right')
        self.range_start=tk.StringVar(value='00:00.00');self.range_end=tk.StringVar(value='00:00.00')
        cuts=ttk.Frame(left);cuts.pack(fill='x',pady=4)
        for title,var in [('I · Начало',self.range_start),('O · Конец',self.range_end)]:
            ttk.Button(cuts,text=title,command=lambda v=var:self.mark_range(v),width=10).pack(side='left')
            ttk.Entry(cuts,textvariable=var,width=10).pack(side='left',padx=3)
        actions=ttk.Frame(left);actions.pack(fill='x',pady=(0,4))
        ttk.Button(actions,text='✂ Вырезать участок',command=self.cut_selection).pack(side='left',padx=3)
        ttk.Button(actions,text='Разделить вставку',command=self.split_insert).pack(side='left')
        # Reserve controls before allocating the resizable video surface.
        for control in (self.screen,playbar,cuts,actions):control.pack_forget()
        actions.pack(side='bottom',fill='x',pady=(0,4))
        cuts.pack(side='bottom',fill='x',pady=4)
        playbar.pack(side='bottom',fill='x')
        self.screen.pack(fill='both',expand=True)

        inspector_shell=ttk.Frame(upper,padding=(14,0,0,0),width=260)
        inspector_shell.pack(side='right',fill='y');inspector_shell.pack_propagate(False)
        inspector_actions=ttk.Frame(inspector_shell);inspector_actions.pack(side='bottom',fill='x',pady=(6,0))
        inspector_scroll=ttk.Scrollbar(inspector_shell,orient='vertical');inspector_scroll.pack(side='right',fill='y')
        inspector_canvas=tk.Canvas(inspector_shell,bg=ui.BG,highlightthickness=0,yscrollcommand=inspector_scroll.set,width=240)
        inspector_canvas.pack(side='left',fill='both',expand=True);inspector_scroll.configure(command=inspector_canvas.yview)
        inspector=ttk.Frame(inspector_canvas)
        inspector_id=inspector_canvas.create_window((0,0),window=inspector,anchor='nw')
        inspector.bind('<Configure>',lambda _:inspector_canvas.configure(scrollregion=inspector_canvas.bbox('all')))
        inspector_canvas.bind('<Configure>',lambda e:inspector_canvas.itemconfigure(inspector_id,width=e.width))
        def scroll_inspector(event):
            if event.x_root>=inspector_shell.winfo_rootx():
                inspector_canvas.yview_scroll(-int(event.delta/120),'units');return 'break'
        w.bind('<MouseWheel>',scroll_inspector,add='+')
        ttk.Label(inspector,text='Выбранный элемент',style='CardTitle.TLabel').pack(anchor='w',pady=8)
        self.kind=tk.StringVar(value='Не выбран');ttk.Label(inspector,textvariable=self.kind,wraplength=240).pack(anchor='w')
        self.fields=[]
        for text in ('Начало на дорожке · ММ:СС.сс','Конец на дорожке · ММ:СС.сс','Начало в исходнике · ММ:СС.сс'):
            ttk.Label(inspector,text=text).pack(anchor='w',pady=(8,2))
            var=tk.StringVar();entry=ttk.Entry(inspector,textvariable=var);entry.pack(fill='x');self.fields.append((var,entry))
        ttk.Label(inspector,text='Текст плашки / подпись в редакторе').pack(anchor='w',pady=(8,2))
        self.text=tk.Text(inspector,height=4,wrap='word',font=('Segoe UI',10));self.text.pack(fill='x')
        self.geometry_fields={}
        for name,label,default in [('offset_x','Сдвиг плашки по X',0),('offset_y','Сдвиг плашки по Y',0),('scale','Размер плашки (0,25–2)',1)]:
            ttk.Label(inspector,text=label).pack(anchor='w',pady=(6,2))
            var=tk.StringVar(value=str(default));entry=ttk.Entry(inspector,textvariable=var);entry.pack(fill='x')
            entry.bind('<KeyRelease>',self.preview_card_edit);self.geometry_fields[name]=(var,entry)
        self.text.bind('<KeyRelease>',self.preview_card_edit)
        self.apply_button=ttk.Button(inspector_actions,text='Применить правку',command=self.edit);self.apply_button.pack(fill='x',pady=(0,4));self.buttons.append(self.apply_button)
        self.replace_button=ttk.Button(inspector_actions,text='Заменить игровой момент',command=self.pick_clip)
        self.replace_button.pack(fill='x');self.buttons.append(self.replace_button)
        stacking=ttk.Frame(inspector_actions);stacking.pack(fill='x',pady=4)
        ttk.Button(stacking,text='Плашка выше',command=lambda:self.move_layer(1),style='Timeline.TButton').pack(side='left')
        ttk.Button(stacking,text='Плашка ниже',command=lambda:self.move_layer(-1),style='Timeline.TButton').pack(side='left')
        ttk.Label(inspector,text='Речь остаётся синхронной. Изменяются игровые вставки и плашки. Правки сохраняются в проекте.',wraplength=240,style='Muted.TLabel').pack(anchor='w',pady=10)
        if self.plan.sections:
            jump=ttk.Frame(w,padding=(12,4));jump.grid(row=2,column=0,sticky='ew')
            ttk.Label(jump,text='Перейти к разделу:').pack(side='left',padx=(0,8))
            self.sectionbox=ttk.Combobox(jump,state='readonly',values=[s['title'] for s in self.plan.sections],width=42)
            self.sectionbox.pack(side='left');self.sectionbox.current(0)
            self.sectionbox.bind('<<ComboboxSelected>>',lambda _:self.jump_section())
        area=ttk.Frame(w,padding=(12,8));area.grid(row=3,column=0,sticky='ew')
        zoom=ttk.Frame(area);zoom.pack(fill='x')
        self.tool=tk.StringVar(value='cursor')
        for value,label in [('cursor','↖ Курсор · V'),('razor','✂ Бритва · C')]:
            ttk.Radiobutton(zoom,text=label,variable=self.tool,value=value,command=lambda:self.canvas.configure(cursor='crosshair' if self.tool.get()=='razor' else '')).pack(side='left',padx=4)
        ttk.Label(zoom,text='Масштаб').pack(side='left')
        ttk.Button(zoom,text='−',command=lambda:self.zoom(.5)).pack(side='left',padx=5)
        ttk.Button(zoom,text='+',command=lambda:self.zoom(2)).pack(side='left')
        ttk.Button(zoom,text='Весь выпуск',command=self.fit_timeline).pack(side='left',padx=5)
        self.canvas=tk.Canvas(area,height=235,bg='#142334',highlightthickness=0)
        vertical=ttk.Scrollbar(area,orient='vertical',command=self.canvas.yview);vertical.pack(side='right',fill='y')
        self.canvas.configure(yscrollcommand=vertical.set)
        self.canvas.pack(fill='x')
        bar=ttk.Scrollbar(area,orient='horizontal',command=lambda *args:(self.canvas.xview(*args),self.draw()));bar.pack(fill='x');self.canvas.configure(xscrollcommand=bar.set)
        self.scale=max(7,min(24,1000/self.plan.duration));self.offset=95
        self.canvas.bind('<Control-MouseWheel>',lambda e:self.zoom(1.3 if e.delta>0 else 1/1.3,e.x))
        self.canvas.bind('<Button-1>',self.down);self.canvas.bind('<B1-Motion>',self.motion);self.canvas.bind('<ButtonRelease-1>',self.up)
        bottom=ttk.Frame(w,padding=(12,0,12,10));bottom.grid(row=4,column=0,sticky='ew')
        from .football_advice import protected
        topics=(self.project.profile=='uz_football' and self.project.settings.informative_cards
                and protected(self.plan) and any(l.direction.get('requested')=='side' for l in self.plan.lines))
        label=ttk.Label(bottom,textvariable=self.status,wraplength=550 if topics else 720,style='Muted.TLabel')
        label.pack(side='left',fill='x',expand=True)
        if topics:button(bottom,'Плашки ИИ',self.add_topics)
        button(bottom,'Применить к проекту',self.apply)
        self.draw();self.poll_id=w.after(80,self.poll);w.grab_set()
        w.bind('<KeyPress>',self.shortcut,add='+')
        self.canvas.bind('<MouseWheel>',lambda e:(self.canvas.xview_scroll(-int(e.delta/120)*3,'units'),'break')[-1])
        self.preview_job=None;self.loaded_job=None;self.preparing=False
        self.build_preview()

    @property
    def plan(self):return self.history.plan

    def draw(self,plan=None):
        from .timeline_tools import speech_clips,card_lanes
        plan=plan or self.plan;c=self.canvas;c.delete('all')
        lanes=card_lanes(plan);count=max(lanes,default=0)+1
        game_y=30+count*40;host_y=game_y+44;height=host_y+76
        width=self.offset+plan.duration*self.scale+25;c.configure(scrollregion=(0,0,width,height))
        step=next((v for v in (1,2,5,10,30,60,120,300,600) if v*self.scale>=55),600)
        for t in range(0,int(plan.duration)+1,step):
            x=self.offset+t*self.scale;c.create_line(x,24,x,height,fill='#304359')
            c.create_text(x,11,text=ui.timecode(t),fill='#a9bbce',font=('Segoe UI',8))
        for lane in range(count):c.create_text(6,45+lane*40,text=f'Плашки {count-lane}',fill='#dce7f1',anchor='w')
        c.create_text(6,game_y+15,text='Вставки',fill='#dce7f1',anchor='w')
        c.create_text(6,host_y+16,text='Видео + звук',fill='#dce7f1',anchor='w')
        for i,(a,b) in enumerate(speech_clips(plan)):
            x1=self.offset+a*self.scale;x2=self.offset+b*self.scale;tag=f'host:{i}'
            selected=self.selected==('host',i)
            c.create_rectangle(x1+1,host_y,x2-1,host_y+62,fill='#355873' if selected else '#263e54',outline='#fff' if selected else '#64819b',width=2 if selected else 1,tags=(tag,))
            c.create_text(x1+6,host_y+12,text=f'Клип {i+1} · '+format_time(b-a) if x2-x1>90 else str(i+1),fill='#dce7f1',anchor='w',tags=(tag,))
        peaks=getattr(self,'waveform',[])
        if peaks:
            stride=max(1,round(len(peaks)/max(1,plan.duration*self.scale)))
            for i in range(0,min(len(peaks),round(plan.duration*10)),stride):
                x=self.offset+i/10*self.scale;amplitude=min(14,max(peaks[i:i+stride])*27)
                c.create_line(x,host_y+43-amplitude,x,host_y+43+amplitude,fill='#9cc6da',tags=('wave',))
        for section in plan.sections:
            x=self.offset+section['start']*self.scale;c.create_line(x,24,x,height,fill='#9988c4',dash=(3,3))
            c.create_text(x+4,host_y+70,text=section['title'],anchor='w',fill='#bfb0e2',font=('Segoe UI',8))
        for name,items,color in [('insert',plan.inserts,'#237e86'),('card',plan.cards,'#98702f')]:
            for i,item in enumerate(items):
                y=game_y if name=='insert' else 30+(count-1-lanes[i])*40
                x1=self.offset+item.start*self.scale;x2=self.offset+item.end*self.scale
                tag=f'{name}:{i}';selected=self.selected==(name,i)
                c.create_rectangle(x1,y,x2,y+30,fill=color,outline='#fff' if selected else '#c6a674',width=2 if selected else 1,tags=(tag,))
                text=item.label if name=='insert' else ('TG · ' if item.asset else '')+item.text
                room=max(0,int((x2-x1-8)/7))
                c.create_text(x1+4,y+15,text=text.replace('\n',' ')[:room],anchor='w',fill='white',font=('Segoe UI',8),tags=(tag,))
                if selected:
                    for x in (x1+3,x2-3):c.create_line(x,y+5,x,y+25,fill='white',width=2,tags=(tag,))
        try:
            a=parse_time(self.range_start.get());b=parse_time(self.range_end.get())
            if b>a:c.create_rectangle(self.offset+a*self.scale,host_y,self.offset+b*self.scale,host_y+62,outline='#ffb1aa',width=2)
        except ValueError:pass
        self.host_y=host_y
        x=self.offset+self.cursor*self.scale;c.create_line(x,20,x,height,fill='#fa7373',width=2,tags=('cursor',))

    def zoom(self,factor,x=None):
        x=self.canvas.winfo_width()/2 if x is None else x
        anchor=(self.canvas.canvasx(x)-self.offset)/self.scale
        self.scale=max(.15,min(240,self.scale*factor));self.draw()
        width=self.offset+self.plan.duration*self.scale+25
        self.canvas.xview_moveto(max(0,(self.offset+anchor*self.scale-x)/width))
        return 'break'

    def fit_timeline(self):
        self.scale=max(.15,(self.canvas.winfo_width()-self.offset-25)/self.plan.duration)
        self.draw();self.canvas.xview_moveto(0)

    def item(self,plan=None):
        if self.selected is None or self.selected[0]=='host':return None
        name,i=self.selected;items=(plan or self.plan).inserts if name=='insert' else (plan or self.plan).cards
        return items[i] if i<len(items) else None

    def select(self,selected):
        self.live_plan=None;self.selected=selected;item=self.item()
        self.text.delete('1.0','end')
        if item:
            self.kind.set(('Игра · '+Path(item.path).name) if selected[0]=='insert' else item.title)
            for (var,_),value in zip(self.fields,(item.start,item.end,getattr(item,'source_in',0))):var.set(format_time(value))
            for name,(var,entry) in self.geometry_fields.items():
                var.set(str(getattr(item,name,1 if name=='scale' else 0)));entry.configure(state='normal' if selected[0]=='card' and not item.asset else 'disabled')
            self.text.insert('1.0',item.label if selected[0]=='insert' else item.text)
            self.fields[2][1].configure(state='normal' if selected[0]=='insert' else 'disabled')
            if getattr(item,'context_label',''):self.status.set(item.context_label+' · только в редакторе, не в видео')
        elif selected and selected[0]=='host':
            from .timeline_tools import speech_clips
            spans=speech_clips(self.plan)
            if selected[1]<len(spans):
                a,b=spans[selected[1]];self.kind.set(f'Основная запись · клип {selected[1]+1}')
                self.range_start.set(format_time(a));self.range_end.set(format_time(b))
                self.status.set('Delete — удалить выбранный клип со сдвигом дорожек. Бритва C — поставить разрез.')
        else:self.kind.set('Не выбран')
        self.draw()

    def position_changed(self,t):
        if self.scrubbing:return
        self.cursor=t;self.seekvar.set(t);self.clock.configure(text=ui.timecode(t));self.draw()

    def seek(self,t):
        self.cursor=max(0,min(self.plan.duration,t));self.position_changed(self.cursor)
        if self.preview_current:self.player.seek(self.cursor)
        else:self.status.set('Готовятся исходники или звук. Предпросмотр обновится автоматически.')

    def toggle_preview(self):
        if self.busy:return
        if not self.preview_current:
            self.status.set('Предпросмотр обновляется автоматически. Дождитесь подготовки звука и исходников.');return
        self.player.toggle()

    def scrub_start(self,event=None):
        self.scrubbing=True;self.player.stop()

    def scrub_end(self):
        self.scrubbing=False;self.seek(self.seekvar.get())

    def jump_section(self):
        s=self.plan.sections[self.sectionbox.current()];self.seek(s['start'])
        self.canvas.xview_moveto(max(0,(s['start']*self.scale)/(self.offset+self.plan.duration*self.scale+25)))

    def section_at(self,t):
        return next((s for s in self.plan.sections if s['start']<=t<s['end']),None)

    def down(self,event):
        if self.busy:return
        from .timeline_tools import speech_clips,split
        x=self.canvas.canvasx(event.x);y=self.canvas.canvasy(event.y);t=frame(max(0,min(self.plan.duration,(x-self.offset)/self.scale)))
        tags=self.canvas.gettags('current');tag=next((v for v in tags if v.startswith(('insert:','card:','host:'))),None)
        if self.host_y<=y<=self.host_y+62:
            index=next((i for i,(a,b) in enumerate(speech_clips(self.plan)) if a<=t<b),None)
            tag=f'host:{index}' if index is not None else None
        if not tag:self.seek(t);return
        name,index=tag.split(':');index=int(index)
        if self.tool.get()=='razor':
            try:
                self.selected=None;self.change(split(self.plan,name,index,t));self.cursor=t;self.draw()
            except ValueError as e:self.status.set(str(e))
            return
        self.select((name,index))
        if name=='host':self.seek(t);return
        item=self.item();lo=self.offset+item.start*self.scale;hi=self.offset+item.end*self.scale
        mode='left' if abs(x-lo)<7 else 'right' if abs(x-hi)<7 else 'move'
        self.drag=(x,mode,copy.deepcopy(self.plan))

    def dragged(self,x):
        initial,mode,original=self.drag;plan=copy.deepcopy(original);item=self.item(plan)
        delta=frame((x-initial)/self.scale)
        if not delta:return plan
        if mode=='move':
            delta=max(-item.start,min(delta,plan.duration-item.end));item.start+=delta;item.end+=delta
        elif mode=='left':
            delta=max(-item.start,min(delta,item.end-item.start-.2));item.start+=delta
            if self.selected[0]=='insert':item.source_in+=delta
        else:item.end=frame(max(item.start+.2,min(plan.duration,item.end+delta)))
        if delta and self.selected[0]=='card' and item.title=='ТЕЛЕГРАМ':item.line=-1
        return plan

    def motion(self,event):
        if self.drag and not self.busy:
            if event.x<20:self.canvas.xview_scroll(-1,'units')
            elif event.x>self.canvas.winfo_width()-20:self.canvas.xview_scroll(1,'units')
            self.live_plan=self.dragged(self.canvas.canvasx(event.x));self.draw(self.live_plan)
            if self.preview_current and self.selected[0]=='card' and not self.item().asset:self.player.redraw()

    def up(self,event):
        if self.drag and not self.busy:
            plan=self.dragged(self.canvas.canvasx(event.x));self.drag=None;self.live_plan=None;self.change(plan)

    def change(self,plan):
        if plan.to_dict()==self.plan.to_dict():self.player.redraw();return True
        try:
            # Forecast text edits are shared with the recap in both directions.
            before_by_id={c.review_id:c for c in self.plan.cards if c.review_id}
            for after in plan.cards:
                before=before_by_id.get(after.review_id)
                if before and after.forecast_id and before.text!=after.text:
                    for other in plan.cards:
                        if other.forecast_id==after.forecast_id:other.text=after.text
            from .review import update_task_times
            update_task_times(plan)
            self.history.replace(plan)
        except Exception as error:
            self.status.set(str(error));self.draw();self.player.redraw();return False
        self.dirty=True
        self.update_preview_state()
        self.select(self.selected);return True

    def preview_card_edit(self,event=None):
        if self.busy or not self.preview_current or not self.selected or self.selected[0]!='card' or self.item().asset:return
        if getattr(self,'card_edit_after',None):self.window.after_cancel(self.card_edit_after)
        def show():
            self.card_edit_after=None
            if self.closed or not self.selected or self.selected[0]!='card' or self.item().asset:return
            plan=copy.deepcopy(self.plan);item=self.item(plan)
            try:
                for name,(var,_) in self.geometry_fields.items():setattr(item,name,float(var.get().replace(',','.')))
                item.text=self.text.get('1.0','end').strip()
                from .editing import validate_plan
                validate_plan(plan,check_files=False)
            except ValueError:return
            self.live_plan=plan;self.player.redraw()
        self.card_edit_after=self.window.after(250,show)

    def edit(self):
        if self.busy or self.item() is None:return
        plan=copy.deepcopy(self.plan);item=self.item(plan)
        try:
            start,end,source=[parse_time(var.get()) for var,_ in self.fields]
            item.start=frame(start);item.end=frame(end)
            text=self.text.get('1.0','end').strip()
            if self.selected[0]=='insert':
                if source!=parse_time(format_time(item.source_in)):item.source_in=source
                item.label=text
            else:
                item.text=text
                if not item.asset:
                    for name,(var,_) in self.geometry_fields.items():setattr(item,name,float(var.get().replace(',','.')))
                if item.title=='ТЕЛЕГРАМ':item.line=-1
            self.live_plan=None;self.change(plan)
        except ValueError as error:self.status.set('Проверьте числа и текст: '+str(error))

    def delete(self):
        if self.busy or not self.selected:return
        if self.selected[0]=='host':
            from .timeline_tools import speech_clips
            a,b=speech_clips(self.plan)[self.selected[1]]
            self.range_start.set(format_time(a));self.range_end.set(format_time(b));self.cut_selection();return
        plan=copy.deepcopy(self.plan);name,i=self.selected
        (plan.inserts if name=='insert' else plan.cards).pop(i);self.selected=None;self.change(plan)

    def undo(self):
        if not self.busy and self.history.undo():self.after_history()
    def redo(self):
        if not self.busy and self.history.redo():self.after_history()
    def after_history(self):
        self.selected=None;self.dirty=True;self.update_preview_state();self.select(None)

    def update_preview_state(self):
        self.seekbar.configure(to=self.plan.duration)
        self.cursor=min(self.cursor,max(0,self.plan.duration-1/30))
        self.build_preview()

    def mark_range(self,var):
        var.set(format_time(self.cursor));self.draw()

    def cut_selection(self):
        try:
            from .mobile_editing import cut_range
            a=parse_time(self.range_start.get());b=parse_time(self.range_end.get())
            plan=cut_range(self.plan,a,b)
            self.selected=None;self.cursor=min(a,plan.duration-1/30)
            peaks=getattr(self,'waveform',[])
            if self.change(plan):
                if not self.preview_current:self.waveform=peaks[:round(a*10)]+peaks[round(b*10):]
                self.range_start.set(format_time(self.cursor));self.range_end.set(format_time(self.cursor));self.draw()
        except Exception as e:self.status.set(str(e))

    def split_insert(self):
        if not self.selected or self.selected[0]!='insert':
            self.status.set('Выберите вставку и поставьте курсор внутри неё.');return
        plan=copy.deepcopy(self.plan);v=self.item(plan);t=frame(self.cursor)
        if not v.start+.15<=t<=v.end-.15:
            self.status.set('По обе стороны разреза должно остаться хотя бы 0,15 секунды.');return
        right=copy.deepcopy(v);right.source_in+=t-v.start;right.start=t;v.end=t
        plan.inserts.insert(self.selected[1]+1,right);self.change(plan)

    def shortcut(self,event):
        if isinstance(event.widget,(tk.Text,tk.Entry,ttk.Entry,ttk.Combobox,tk.Spinbox,ttk.Spinbox)):return
        code=event.keycode;key=event.keysym.lower();ctrl=bool(event.state&4)
        if ctrl and (key=='z' or code==90):self.undo()
        elif ctrl and (key=='c' or code==67):
            if self.selected and self.selected[0] in ('card','insert'):self.clipboard=(self.selected[0],copy.deepcopy(self.item()));self.status.set('Элемент скопирован. Поставьте курсор и нажмите Ctrl+V.')
        elif ctrl and (key=='v' or code==86):
            if getattr(self,'clipboard',None):
                try:
                    from .timeline_clipboard import paste
                    self.change(paste(self.plan,*self.clipboard,self.cursor))
                except ValueError as e:self.status.set(str(e))
        elif ctrl and (key=='y' or code==89):self.redo()
        elif not ctrl and (key=='c' or code==67):self.tool.set('razor');self.canvas.configure(cursor='crosshair')
        elif not ctrl and (key=='v' or code==86):self.tool.set('cursor');self.canvas.configure(cursor='')
        elif key=='space':self.toggle_preview()
        elif key in ('left','right'):self.seek(self.cursor+(-1 if key=='left' else 1)*(1 if event.state&1 else 1/30))
        elif key=='i' or code==73:self.mark_range(self.range_start)
        elif key=='o' or code==79:self.mark_range(self.range_end)
        elif key=='delete':
            if self.selected:self.delete()
            else:self.cut_selection()
        else:return
        return 'break'

    def review_speech(self):
        if self.busy:return
        from .review_ui import ReviewDialog
        def apply(plan):
            self.change(plan)
            self.apply()
        ReviewDialog(self.window,self.project,self.plan,self.app.cache_path(),apply)

    def move_layer(self,direction):
        if not self.selected or self.selected[0]!='card':return
        from .timeline_tools import reorder
        plan,index=reorder(self.plan,self.selected[1],direction);self.selected=('card',index);self.change(plan)

    def add_telegram(self):
        from .mobile_telegram import choices,validate
        from tkinter import filedialog
        from .media import probe
        default,files=choices(self.project)
        w=tk.Toplevel(self.window);w.title('Telegram-вставка');w.transient(self.window);w.grab_set()
        selected=tk.StringVar(value=default)
        ttk.Label(w,text='Запись Telegram из постоянных материалов').pack(anchor='w',padx=12,pady=8)
        box=ttk.Combobox(w,textvariable=selected,values=[r['path'] for r in files],width=65);box.pack(fill='x',padx=12)
        def browse():
            path=filedialog.askopenfilename(parent=w,title='Видео Telegram',filetypes=[('Видео','*.mp4 *.mov *.webm *.mkv')])
            if path:selected.set(path)
        ttk.Button(w,text='Выбрать файл…',command=browse).pack(anchor='w',padx=12,pady=6)
        a=tk.StringVar(value=format_time(self.cursor));b=tk.StringVar(value=format_time(min(self.plan.duration,self.cursor+5)))
        for label,var in [('Начало на дорожке',a),('Конец на дорожке',b)]:
            ttk.Label(w,text=label).pack(anchor='w',padx=12);ttk.Entry(w,textvariable=var).pack(fill='x',padx=12,pady=4)
        def add():
            try:
                card=Card(frame(parse_time(a.get())),frame(parse_time(b.get())),'ТЕЛЕГРАМ','Telegram',-1,selected.get());validate(card)
                plan=copy.deepcopy(self.plan);plan.cards.append(card);self.selected=('card',len(plan.cards)-1)
                if self.change(plan):w.destroy();self.window.grab_set()
            except Exception as e:messagebox.showerror('Telegram',str(e),parent=w)
        ttk.Button(w,text='Добавить',command=add).pack(pady=12)

    def add_topics(self):
        if self.busy:return
        from .football_advice import topic_candidates,topic_label,with_topics
        cards=topic_candidates(self.project,self.plan)
        if not cards:
            self.status.set('В сохранённых решениях нет свободных мест для новых тематических плашек.')
            return
        w=tk.Toplevel(self.window)
        w.title('Плашки ИИ');w.transient(self.window);w.grab_set()
        ttk.Label(w,text='Выберите темы. Проверьте, что слева в кадре есть место.').pack(padx=16,pady=12)
        row=ttk.Frame(w);row.pack(fill='both',expand=True,padx=16)
        box=tk.Listbox(row,selectmode='multiple',exportselection=False,width=62,height=min(12,len(cards)))
        scroll=ttk.Scrollbar(row,command=box.yview)
        box.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y');box.pack(side='left',fill='both',expand=True)
        for card in cards:box.insert('end',topic_label(card))
        def close():
            w.destroy()
            self.window.grab_set()
        def add():
            if self.busy or not box.curselection():return
            chosen=[cards[i] for i in box.curselection()]
            try:
                new=with_topics(self.project,self.plan,chosen)
            except ValueError as exc:
                messagebox.showwarning('Плашки ИИ',str(exc),parent=w)
                return
            previous=self.selected
            self.selected=('card',next(i for i,c in enumerate(new.cards) if c.review_id==chosen[0].review_id))
            if not self.change(new):
                self.selected=previous
                messagebox.showwarning('Плашки ИИ',self.status.get(),parent=w)
                return
            close()
            self.seek(chosen[0].start)
            self.status.set(f'Добавлено плашек в редакторе — {len(chosen)}. Проверьте и нажмите «Применить к проекту».')
        footer=ttk.Frame(w);footer.pack(pady=12)
        add_button=ttk.Button(footer,text='Добавить выбранные',command=add,state='disabled')
        add_button.pack(side='left',padx=4)
        ttk.Button(footer,text='Отмена',command=close).pack(side='left',padx=4)
        box.bind('<<ListboxSelect>>',lambda _:add_button.configure(state='normal' if box.curselection() else 'disabled'))
        w.protocol('WM_DELETE_WINDOW',close)
        w.bind('<Escape>',lambda _:close())

    def add_card(self):
        if self.busy:return
        from .mobile_editing import CARD_TYPES
        w=tk.Toplevel(self.window);w.title('Новая плашка');w.transient(self.window);w.grab_set()
        ttk.Label(w,text='Тип плашки').pack(padx=16,pady=8)
        kind=ttk.Combobox(w,values=CARD_TYPES,state='readonly',width=35);kind.current(0);kind.pack(padx=16)
        text=tk.Text(w,height=6,width=45);text.pack(padx=16,pady=8)
        def add():
            value=text.get('1.0','end').strip()
            if not value:return
            plan=copy.deepcopy(self.plan);start=min(self.cursor,max(0,plan.duration-.3))
            section=self.section_at(start);limit=section['end'] if section else plan.duration
            owner=section['block_id'] if section else self.project.blocks[self.index].uid
            plan.cards.append(Card(start,min(start+5,limit),kind.get(),value,forecast_id=owner if kind.get()=='ПРОГНОЗ' else '',review_id=uuid.uuid4().hex))
            self.selected=('card',len(plan.cards)-1)
            if self.change(plan):w.destroy();self.window.grab_set()
        ttk.Button(w,text='Добавить',command=add).pack(pady=12)

    def pick_clip(self,add=False):
        if self.busy:return
        if not add and (not self.selected or self.selected[0]!='insert'):
            self.status.set('Выберите игровую вставку на дорожке или нажмите «+ Игра».');return
        section=self.section_at(self.cursor if add else self.item().start)
        if section and section.get('kind') in ('intro','outro','disclaimer'):
            self.status.set('Игровые вставки доступны в разделах с разборами.');return
        block=next((b for b in self.project.blocks if section and b.uid==section['block_id']),self.project.blocks[self.index])
        sources=[m for m in self.project.matches if m.id in block.match_ids and Path(m.path).is_file()]
        choices=[]
        for source in sources:
            data=self.app.scans.get(source.id)
            if not data:
                signature=source_signature(source);path=scan_root()/signature[:24]/'goals.json'
                if path.exists():data=json.loads(path.read_text(encoding='utf-8'))
            for c in (data or {}).get('candidates',[]):
                if c['end']-c['start']>=.5:choices.append((source,c))
        if not choices:
            self.status.set('Сначала выполните «Найти голы» в исходных матчах, затем откройте дорожку.');return
        dialog=tk.Toplevel(self.window);dialog.title('Выбрать игровой момент');dialog.geometry('820x460');dialog.transient(self.window);dialog.grab_set()
        table=ui.table(dialog,[('source','Матч',270),('score','Счёт / игра',140),('time','В исходнике',150)],12)
        for i,(source,c) in enumerate(choices):
            score=':'.join(map(str,c['score'])) if c.get('score') else 'Игра'
            table.insert('','end',iid=str(i),values=(source.title,score,f'{ui.timecode(c["start"])}–{ui.timecode(c["end"])}'))
        def use():
            if not table.selection():return
            source,c=choices[int(table.selection()[0])];plan=copy.deepcopy(self.plan)
            if add:
                start=frame(self.cursor);end=min(section["end"] if section else plan.duration,start+5)
                following=[v.start for v in plan.inserts if v.start>=start]
                if following:end=min(end,min(following))
            else:old=self.item();start,end=old.start,old.end
            end=min(end,start+c['end']-c['start'])
            length=end-start;source_in=max(c['start'],min(c['time']-length*.6,c['end']-length))
            clip=Insert(source.path,start,frame(end),source_in,source.title,'',c['start'],c['end'])
            if add:plan.inserts.append(clip);self.selected=None
            else:plan.inserts[self.selected[1]]=clip
            if self.change(plan):dialog.destroy();self.window.grab_set()
        ttk.Button(dialog,text='Использовать',command=use).pack(pady=12)
        table.bind('<Double-1>',lambda _:use())
        dialog.protocol('WM_DELETE_WINDOW',lambda:(dialog.destroy(),self.window.grab_set()))

    def apply(self):
        if self.busy:return
        try:
            store_plan(self.app.project,self.index,self.plan)
            self.app.display_plan(copy.deepcopy(self.plan));self.app.result=None
            self.app.previewbutton.configure(state='disabled');self.app.folderbutton.configure(state='disabled')
            self.app.output_label.set('Монтажная дорожка изменена. Экспорт создаст новый ролик.')
            self.dirty=False;self.status.set('Дорожка применена. Сохраните проект через Ctrl+S в основном окне.')
        except Exception as error:messagebox.showerror('Дорожка',str(error),parent=self.window)

    def build_preview(self):
        from .live_timeline import service
        self.player.stop()
        try:
            self.preparation=service(self.app)
            self.preview_job=self.preparation.request(self.project,self.plan,retry=True)
            job=self.preparation.status(self.preview_job)
            if job['status']=='ready':
                self.preparing=False;self.preview_current=True;self.waveform=job['scene']['audio'].get('peaks',[])
                self.player.load_scene(job['scene'],self.cursor);self.draw();return
            self.preparing=True;self.preview_current=False
            self.status.set('Предпросмотр обновляется автоматически; готовые исходники используются повторно.')
        except Exception as e:
            self.preparing=False;self.status.set('Предпросмотр: '+str(e))

    def poll(self):
        if self.closed:return
        if self.preparing:
            job=self.preparation.status(self.preview_job)
            self.status.set(job.get('message','Подготовка предпросмотра…'))
            if job['status']=='ready':
                self.preparing=False;self.preview_current=True;self.loaded_job=self.preview_job
                self.waveform=job['scene']['audio'].get('peaks',[])
                self.player.load_scene(job['scene'],self.cursor);self.draw()
                self.status.set('Живой монтаж · Space: просмотр · I / O: границы · стрелки: кадр · Shift + стрелки: секунда')
            elif job['status']=='error':self.preparing=False
            elif job['status']=='superseded':self.build_preview()
        self.poll_id=self.window.after(80,self.poll)

    def close(self):
        if self.busy:
            self.closing=True;self.cancel.set();self.status.set('Останавливаю подготовку предпросмотра…');return
        if self.dirty:
            answer=messagebox.askyesnocancel('Правки дорожки','Применить правки к проекту перед закрытием?',parent=self.window)
            if answer is None:return
            if answer:self.apply()
        self.closed=True;self.player.close();self.window.after_cancel(self.poll_id);self.window.grab_release();self.window.destroy()


