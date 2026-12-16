"""Guided native Windows workspace. Rendering stays on a worker thread."""
import copy
import json
import hashlib
import os
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from .model import Project, Block, Clip
from .match_ui import MatchMixin
from .goals import unresolved
from .event_search import needs_search
from .engine import Engine
from .episode import EpisodeEngine,saved_episode
from .media import Cancelled
from . import __version__, run_stats
from . import ui

VIDEO = [('Видео', '*.mp4 *.mov *.mkv *.avi *.webm'), ('Все файлы', '*.*')]


def open_file(path):
    if os.name == 'nt':
        os.startfile(str(path))
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', str(path)])
    else:
        subprocess.Popen(['xdg-open', str(path)])


from .episode_ui import EpisodeMixin,kit_path

class App(EpisodeMixin,MatchMixin):
    def __init__(self, root):
        self.root = root
        from .keyboard import install
        install(root)
        root.title(f'Auto Editor {__version__}')
        from .desktop_art import install_icon
        install_icon(root)
        w, h = min(1220, root.winfo_screenwidth() - 60), min(860, root.winfo_screenheight() - 100)
        root.geometry(f'{w}x{h}')
        root.minsize(min(960, w), min(640, h))
        root.configure(bg=ui.BG)
        self.project = Project()
        from .profiles import apply_profile
        apply_profile(self.project,'uz_football')
        from .preferences import restore_folder
        restore_folder(self.project)
        try:
            from .material_folder import load_kit
            self.project.asset_folder,self.project.assets=load_kit(kit_path(self.project.profile,self.project.presenter))
        except (OSError,ValueError):pass
        self.project_path = None
        self.scans = {}
        self.legacy_project = False
        self.index = 0
        self.plan = self.result = None
        self.jobs = queue.Queue()
        from .notifications import Notifier
        self.notifier=Notifier(lambda message:self.jobs.put(('notification_log',message)))
        self.auto_timing_ready=False
        self.cancel = threading.Event()
        self.busy = False
        self.worker = None
        self.controls = []
        self.page = 'materials'
        self.refreshing = False
        self.poll_id = None
        self.stage = None
        self.host = tk.StringVar()
        self.music = tk.StringVar()
        self.scope = tk.StringVar(value="Текущий разбор")
        self.title = tk.StringVar(value='Новый разбор')
        self.status = tk.StringVar(value='Добавьте запись ведущего и сценарий — таймкоды найдём автоматически.')
        self.project_label = tk.StringVar(value='Проект не сохранён')
        self.readiness = tk.StringVar()
        self.review_summary = tk.StringVar(value='Сначала определите тайминги на шаге «Материалы».')
        self.review_note = tk.StringVar(value='Здесь появятся фразы сценария и время их показа.')
        self.export_summary = tk.StringVar()
        self.output_label = tk.StringVar(value='Готовый ролик появится здесь после экспорта.')
        self.ui_style = ui.theme(root)
        self.build_shell()
        self.build_materials()
        self.build_review()
        self.build_export()
        self.build_settings()
        from .download_ui import Downloads
        self.downloads=Downloads(self)
        self.build_footer()
        self.refresh()
        for var in [self.host, self.music, self.scope, self.title, self.rotate, self.noise,
                    self.level, self.resolution, self.allow_other, self.use_manual, self.frequency, *self.effect_vars.values()]:
            var.trace_add('write', self.changed)
        self.script.bind('<<Modified>>', self.script_changed)
        self.root.bind_all('<MouseWheel>', self.scroll_page, add='+')
        self.root.bind_all('<Button-4>', self.scroll_page, add='+')
        self.root.bind_all('<Button-5>', self.scroll_page, add='+')
        root.bind('<Control-s>', lambda _: self.save() if not self.busy else None)
        root.bind('<Control-o>', lambda _: self.load() if not self.busy else None)
        self.show_page('materials')
        from .mini_bridge import Bridge
        self.mini=Bridge(self)
        try:self.mini.configure()
        except ValueError as error:self.log_lines.append(str(error))
        self.poll_id = root.after(100, self.poll)
        root.protocol('WM_DELETE_WINDOW', self.close)

    def build_shell(self):
        rail = tk.Frame(self.root, bg=ui.NAV, width=210)
        rail.pack(side='left', fill='y')
        rail.pack_propagate(False)
        brand = tk.Frame(rail, bg=ui.NAV)
        brand.pack(fill='x', padx=22, pady=(28, 22))
        logo = tk.Canvas(brand, width=36, height=36, bg=ui.NAV, highlightthickness=0)
        logo.pack(anchor='w', pady=(0, 14))
        from .desktop_art import logo as logo_image
        from PIL import ImageTk
        self.brand_icon=ImageTk.PhotoImage(logo_image(36),master=self.root)
        logo.create_image(18,18,image=self.brand_icon)
        tk.Label(brand, text='AUTO\nEDITOR', bg=ui.NAV, fg='white',
                 font=('Segoe UI', 15, 'bold'), justify='left').pack(anchor='w')
        tk.Label(brand, text=f'Версия {__version__}  /  Windows', bg=ui.NAV, fg=ui.NAV_MUTED,
                 font=('Segoe UI', 9)).pack(anchor='w', pady=(8, 0))
        tk.Label(rail, text='ВАШ ВЫПУСК', bg=ui.NAV, fg=ui.NAV_MUTED,
                 font=('Segoe UI', 8, 'bold')).pack(anchor='w', padx=22, pady=(6, 12))
        self.nav = {}
        for key, title in [('materials', '1   Материалы'), ('review', '2   Проверка'), ('export', '3   Экспорт')]:
            b = ttk.Button(rail, text=title, command=lambda k=key: self.show_page(k),style='Nav.TButton',cursor='hand2')
            b.pack(fill='x', padx=10, pady=3)
            self.nav[key] = b
        bottom = tk.Frame(rail, bg=ui.NAV)
        bottom.pack(side='bottom', fill='x', padx=20, pady=24)
        self.settings_nav = tk.Button(bottom, text='Оформление и звук', command=lambda: self.show_page('settings'),
                                      bg=ui.NAV, fg='white', activebackground=ui.PALE, activeforeground='white',
                                      bd=0, anchor='w', pady=10, cursor='hand2', font=('Segoe UI', 10))
        self.settings_nav.pack(fill='x')
        self.downloads_nav=tk.Button(bottom,text='YouTube · скачивание',command=lambda:self.show_page('downloads'),bg=ui.NAV,fg='white',activebackground=ui.PALE,activeforeground='white',bd=0,anchor='w',pady=10,cursor='hand2',font=('Segoe UI',10))
        self.downloads_nav.pack(fill='x',before=self.settings_nav)
        tk.Frame(bottom, bg=ui.LINE, height=1).pack(fill='x', pady=12)
        tk.Label(bottom, text='Всё на вашем компьютере', bg=ui.NAV, fg=ui.NAV_MUTED,
                 font=('Segoe UI', 8)).pack(anchor='w')
        tk.Label(bottom, textvariable=self.project_label, bg=ui.NAV, fg=ui.NAV_MUTED,
                 font=('Segoe UI', 8), wraplength=165, justify='left').pack(anchor='w', pady=(6, 0))
        from .desktop_art import SportBadge
        self.sport_badge=SportBadge(rail)
        main = ttk.Frame(self.root, padding=(22, 12, 18, 10))
        main.pack(side='left', fill='both', expand=True)
        bar = ttk.Frame(main)
        bar.pack(fill='x', pady=(0, 10))
        ttk.Label(bar, text='РАБОЧАЯ ОБЛАСТЬ', style='Muted.TLabel', font=('Segoe UI', 9, 'bold')).pack(side='left')
        from .theme_surfaces import theme_switch
        self.theme_button=theme_switch(bar,self)
        for label, cmd in [('Сохранить проект', self.save), ('Открыть проект', self.load), ('Новый', self.new)]:
            self.button(bar, label, cmd).pack(side='right', padx=(8, 0))
        profilebar=ttk.Frame(main);profilebar.pack(fill='x',pady=(0,8))
        ttk.Label(profilebar,text='Шаблон ведущего',style='Muted.TLabel').pack(side='left',padx=(0,8))
        from .profiles import SPEAKER_GROUPS
        self.speakerbox=ttk.Combobox(profilebar,values=[label for _,label in SPEAKER_GROUPS],state='readonly',width=20)
        self.speakerbox.pack(side='left',padx=(0,8));self.controls.append(self.speakerbox)
        self.speakerbox.bind('<<ComboboxSelected>>',self.switch_speaker)
        self.profilebox=ttk.Combobox(profilebar,state='readonly',width=28)
        self.profilebox.pack(side='left');self.controls.append(self.profilebox)
        self.format_badge=ttk.Label(profilebar,text='16:9',padding=(8,0),foreground=ui.TEAL,font=('Segoe UI',10,'bold'))
        self.format_badge.pack(side='left',padx=(8,0))
        self.profilebox.bind('<<ComboboxSelected>>',self.switch_profile)
        ui.Tooltip(self.profilebox,'Язык речи и плашек, вид спорта и отдельные материалы канала. Футбол: очные и архивные встречи для каждого разбора.')
        context=ttk.Frame(main);context.pack(fill='x',pady=(0,12))
        ttk.Label(context,text='Разбор',style='Muted.TLabel').pack(side='left',padx=(0,8))
        self.blockbox=ttk.Combobox(context,state='readonly',width=25)
        self.blockbox.pack(side='left',fill='x',expand=True);self.controls.append(self.blockbox)
        self.blockbox.bind('<<ComboboxSelected>>',self.switch_block)
        ttk.Label(context,text='Режим',style='Muted.TLabel').pack(side='left',padx=(12,8))
        self.scopebox=ttk.Combobox(context,textvariable=self.scope,values=['Текущий разбор','Все разборы'],state='readonly',width=20)
        self.scopebox.pack(side='left');self.controls.append(self.scopebox)
        ui.Tooltip(self.scopebox,'Определяет поиск эпизодов, анализ речи, общий список и экспорт. В режиме «Все разборы» каждый блок использует свои матчи.')
        self.project_header_widgets=[bar,profilebar,context]
        self.heading = ttk.Label(main, style='Heading.TLabel')
        self.heading.pack(anchor='w')
        self.subtitle = ttk.Label(main, style='Muted.TLabel', wraplength=800)
        self.subtitle.pack(fill='x', pady=(4, 10))
        self.subtitle.bind('<Configure>', lambda e: self.subtitle.configure(wraplength=max(200, e.width)))
        self.deck = ttk.Frame(main)
        self.deck.pack(fill='both', expand=True)
        self.deck.rowconfigure(0, weight=1)
        self.deck.columnconfigure(0, weight=1)
        self.pages = {}
        self.footer = ttk.Frame(main)
        self.footer.pack(side='bottom', fill='x', pady=(12, 0), before=self.deck)
        from .desktop_art import GradientShell
        self.gradient_shell=GradientShell(self.root,main,[bar,profilebar,context,self.heading,self.subtitle,self.footer])

    def scrollable(self, key):
        page = ui.ScrollPage(self.deck)
        page.grid(row=0, column=0, sticky='nsew')
        self.pages[key] = page
        return page.content

    def build_materials(self):
        page = self.scrollable('materials')
        self.button(page,'Импортировать папку выпуска…',self.import_episode_folder,'Primary.TButton').pack(anchor='w',padx=8,pady=(0,12))
        block = ttk.Frame(page)
        block.pack(fill='x', pady=(0, 14))
        self.button(block, '+ Разбор', self.add_block).pack(side='left', padx=8)
        self.button(block, 'Удалить', self.delete_block).pack(side='left')
        self.button(block, '↑', lambda:self.move_block(-1)).pack(side='left',padx=(8,2))
        self.button(block, '↓', lambda:self.move_block(1)).pack(side='left')
        ttk.Label(page,text='Добавляйте разборы в порядке речи. У каждого — свой сценарий и исходные матчи.',style='Muted.TLabel',wraplength=700).pack(anchor='w',pady=(0,12))
        presenter = ui.card(page, 'Запись ведущего', 'Можно весь выпуск до 30 минут. Нужны изображение и голос.', '01')
        self.pathrow(presenter, self.host, self.choose_host, 'Выбрать видео')
        self.host_hint = ttk.Label(presenter, style='CardMuted.TLabel', wraplength=650)
        self.host_hint.pack(anchor='w', pady=(8, 0))
        self.button(presenter,'Записи ведущего и микрофон · добавить / изменить порядок',self.edit_hosts).pack(anchor='w',pady=(8,0))
        self.button(presenter,'Восстановить ссылки',self.relink_media).pack(anchor='w',pady=(6,0))
        framing=ui.card(page,'Начало и завершение','Дисклеймер, представление команд, Telegram, итоги и подписка.')
        self.button(framing,'Настроить полный выпуск…',self.edit_framing).pack(anchor='w')
        self.button(framing,'Границы разделов…',lambda:__import__('hockey_editor.boundary_ui',fromlist=['open_boundaries']).open_boundaries(self)).pack(anchor='w')
        self.framing_hint=ttk.Label(framing,style='CardMuted.TLabel',wraplength=650);self.framing_hint.pack(anchor='w',pady=(8,0))
        script = ui.card(page, 'Сценарий разбора', 'Вставьте текст так, как его произносит ведущий. Таймкоды не нужны.', '02')
        row = ttk.Frame(script, style='Card.TFrame')
        row.pack(fill='x', pady=(0, 10))
        ttk.Label(row, text='Название матча', style='CardMuted.TLabel').pack(side='left', padx=(0, 12))
        entry = ttk.Entry(row, textvariable=self.title)
        entry.pack(side='left', fill='x', expand=True)
        self.controls.append(entry)
        field = ttk.Frame(script, style='Card.TFrame')
        field.pack(fill='both', expand=True)
        self.script = tk.Text(field, height=7, wrap='word', font=('Segoe UI', 11), undo=True,
                              bg=ui.WHITE, fg=ui.INK, insertbackground=ui.TEAL,
                              relief='flat', highlightthickness=1, highlightbackground=ui.LINE,
                              highlightcolor=ui.TEAL, padx=12, pady=10, spacing1=3, spacing3=3)
        sb = ttk.Scrollbar(field, command=self.script.yview)
        self.script.configure(yscrollcommand=sb.set)
        self.script.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')
        self.controls.append(self.script)
        self.build_match_materials(page)
        self.manual_panel = ttk.Frame(page)
        clips = ui.card(self.manual_panel, 'Готовые вставки · необязательно', 'Уже вырезанные фрагменты можно добавить вручную. Их фразы не участвуют в поиске голов.', '04')
        self.clip_hint = ttk.Label(clips, style='CardMuted.TLabel')
        self.clip_hint.pack(anchor='w', pady=(0, 8))
        self.cliptable = ui.table(clips, [('file', 'Фрагмент', 280), ('phrase', 'Привязка к словам ведущего', 350)], 4)
        self.cliptable.bind('<Double-1>', lambda _: self.edit_clip() if not self.busy else None)
        actions = ttk.Frame(clips, style='Card.TFrame')
        actions.pack(fill='x', pady=(12, 0))
        self.button(actions, '+ Добавить вставки', self.add_clips).pack(side='left')
        for label, cmd in [('Привязка', self.edit_clip), ('Посмотреть', self.preview_clip), ('Убрать', self.remove_clip)]:
            self.button(actions, label, cmd).pack(side='left', padx=(8, 0))
        ttk.Label(page, text='Начните с одной записи. Затем можно добавить остальные встречи этого разбора.',
                  style='Muted.TLabel', wraplength=650).pack(anchor='w', pady=(0, 4))

    def build_review(self):
        page = ttk.Frame(self.deck, padding=(0, 0, 14, 0))
        page.grid(row=0, column=0, sticky='nsew')
        self.pages['review'] = page
        summary = ui.card(page, 'Результат анализа')
        ttk.Label(summary, textvariable=self.review_summary, style='CardTitle.TLabel').pack(anchor='w')
        self.warning_label = ttk.Label(summary, textvariable=self.review_note, style='CardMuted.TLabel', wraplength=720)
        self.warning_label.pack(fill='x', pady=(8, 0))
        self.warning_label.bind('<Configure>', lambda e: self.warning_label.configure(wraplength=max(200, e.width)))
        self.reviewtabs = ttk.Notebook(page)
        self.reviewtabs.pack(fill='both', expand=True)
        self.events_page = ttk.Frame(self.reviewtabs, padding=8)
        timing_page = ttk.Frame(self.reviewtabs, padding=8)
        self.reviewtabs.add(self.events_page, text='Игровые эпизоды')
        self.reviewtabs.add(timing_page, text='Речь и плашки')
        self.build_event_review(self.events_page)
        page = timing_page
        self.linetable = ui.table(page, [('time', 'Время', 125), ('text', 'Фраза сценария · двойной щелчок редактирует плашку', 570)], 8)
        self.linetable.bind('<Double-1>', lambda _: self.edit_card() if not self.busy else None)
        row = ttk.Frame(page)
        row.pack(side='bottom', fill='x', pady=(12, 6), before=self.linetable.master)
        self.button(row, 'Изменить плашку', self.edit_card).pack(side='left')
        self.button(row, 'Повторить анализ', lambda: self.start(False)).pack(side='left', padx=8)
        self.button(row, 'Подробности', self.details).pack(side='right')
        actions=ttk.Frame(summary,style='Card.TFrame');actions.pack(fill='x',pady=(8,0))
        self.button(actions, 'Проверить спорные плашки', self.open_speech_review, 'Primary.TButton').pack(side='left')
        self.button(actions, 'Открыть монтажную дорожку', self.open_timeline).pack(side='left',padx=(8,0))
        ttk.Label(page, text='Дважды нажмите на фразу, чтобы изменить плашку. Пустой текст отключает её.',
                  style='Muted.TLabel', wraplength=700).pack(anchor='w')

    def build_export(self):
        page = self.scrollable('export')
        summary = ui.card(page, 'Ваш ролик')
        ttk.Label(summary, textvariable=self.export_summary, style='Card.TLabel', wraplength=680,
                  font=('Segoe UI', 12), justify='left').pack(anchor='w')
        self.button(summary, 'Настроить оформление и звук', lambda: self.show_page('settings')).pack(anchor='w', pady=(16, 0))
        result = ui.card(page, 'Готовый файл', 'Программа спросит, куда сохранить MP4. Исходники останутся на месте.')
        label = ttk.Label(result, textvariable=self.output_label, style='CardMuted.TLabel', wraplength=640)
        label.pack(fill='x')
        label.bind('<Configure>', lambda e: label.configure(wraplength=max(200, e.width)))
        row = ttk.Frame(result, style='Card.TFrame')
        row.pack(fill='x', pady=(16, 0))
        self.previewbutton = ttk.Button(row, text='Открыть результат', command=self.preview, state='disabled')
        self.previewbutton.pack(side='left')
        self.folderbutton = ttk.Button(row, text='Показать в папке', command=self.result_folder, state='disabled')
        self.folderbutton.pack(side='left', padx=8)
        self.statsbutton = ttk.Button(row, text='Статистика', command=lambda:run_stats.show(self))
        self.statsbutton.pack(side='left')
        from .drive_ui import show_upload
        ttk.Button(result,text='Отправить на Google Диск…',command=lambda:show_upload(self)).pack(anchor='w',pady=(12,0))
        ttk.Label(page, text='Режим «Все разборы» соединяет блоки в один MP4 с переходами. Вступление и заключение добавим на следующем этапе.',
                  style='Muted.TLabel', wraplength=700).pack(anchor='w')

    def build_settings(self):
        page = self.scrollable('settings')
        from .performance import LABELS,mode,save
        performance_panel=ttk.Frame(page)
        def toggle_performance():
            if performance_panel.winfo_manager():performance_panel.pack_forget();performance_button.configure(text='▶ Производительность')
            else:performance_panel.pack(fill='x',after=performance_button);performance_button.configure(text='▼ Производительность')
        performance_button=ttk.Button(page,text='▶ Производительность',command=toggle_performance)
        performance_button.pack(anchor='w',pady=(0,8))
        machine=ui.card(performance_panel,'Производительность','Режим этого компьютера. Применяется к следующим операциям; качество видео и точность поиска не меняются.')
        choice=tk.StringVar(value=LABELS[mode()])
        selector=ttk.Combobox(machine,textvariable=choice,values=list(LABELS.values()),state='readonly')
        selector.pack(fill='x')
        selector.bind('<<ComboboxSelected>>',lambda event:save(next(k for k,v in LABELS.items() if v==choice.get())))
        self.controls.append(selector)
        extra=ttk.Frame(page);extra.pack(fill='x',pady=(0,12))
        services=ttk.Frame(extra)
        def toggle_services():
            if services.winfo_manager():services.pack_forget();service_button.configure(text='▶ Telegram, Google Диск и ИИ')
            else:services.pack(fill='x');service_button.configure(text='▼ Telegram, Google Диск и ИИ')
        service_button=ttk.Button(extra,text='▶ Telegram, Google Диск и ИИ',command=toggle_services);service_button.pack(anchor='w')
        from .notification_ui import show as notification_settings
        from .drive_ui import show as drive_settings
        from .local_ai_ui import show as local_ai_settings
        self.button(services,'Telegram · уведомления',lambda:notification_settings(self)).pack(anchor='w',pady=4)
        self.button(services,'Google Диск · аккаунт и папки',lambda:drive_settings(self)).pack(anchor='w',pady=4)
        self.button(services,'Локальный ИИ',lambda:local_ai_settings(self)).pack(anchor='w',pady=4)
        self.services_panel=services;self.services_toggle=service_button
        saved=ui.card(page,'Мои настройки','Сохранённые настройки доступны для всех шаблонов ведущего.')
        self.presetbox=ttk.Combobox(saved,state='readonly');self.presetbox.pack(fill='x')
        row=ttk.Frame(saved);row.pack(fill='x',pady=6)
        self.button(row,'Сохранить как шаблон',self.save_settings_preset).pack(side='left')
        self.button(row,'Применить шаблон',self.load_settings_preset).pack(side='left',padx=6)
        self.button(row,'Удалить шаблон',self.delete_settings_preset).pack(side='left')
        look = ui.card(page, 'Изображение и динамика', 'Проверенные настройки уже включены. Их можно менять для конкретного выпуска.')
        self.rotate = tk.StringVar(value='Автоматически')
        self.option(look, 'Поворот ведущего', self.rotate, ['Автоматически', 'Без поворота', '90°', '180°', '270°'])
        from .shorts_framing_ui import show as framing_ui
        self.button(look,'Кадрирование Shorts · положение спикера',lambda:framing_ui(self,force=True) if not self.busy else None).pack(anchor='w',pady=6)
        self.effect_vars = {}
        for key, label in [('mirror_host', 'Отзеркалить ведущего по горизонтали'),
                           ('zoom', 'Плавные наезды 100% → 120% с промежутками'),
                           ('transitions', 'Мягкие переходы к игре и обратно'),
                           ('animate_cards', 'Анимация плашек и статистики'),
                           ('informative_cards', 'Инфографика · футбол и бои на РУ и УЗ'),
                           ('wobble', 'Лёгкое покачивание плашек'),
                           ('cut_pauses', 'Сокращать паузы и повторные неудачные дубли'),
                           ('color', 'Лёгкая цветокоррекция'),
                           ('subtitles', 'Субтитры · РУ и УЗ шортсы')]:
            var = tk.BooleanVar(value=key not in ('subtitles','mirror_host'))
            self.effect_vars[key] = var
            widget = ttk.Checkbutton(look, text=label, variable=var)
            widget.pack(anchor='w', pady=2)
            self.controls.append(widget)
        sound = ui.card(page, 'Голос и музыка', 'Очистка уменьшает фоновый шум, музыка автоматически приглушается под речь.')
        self.noise = tk.StringVar(value='Обычно')
        self.level = tk.DoubleVar(value=25)
        self.music_percent_label=tk.StringVar(value='25%')
        self.resolution = tk.StringVar(value='720p')
        self.option(sound, 'Очистка голоса', self.noise, ['Выключено', 'Мягко', 'Обычно', 'Сильнее'])
        ttk.Label(sound, text='Музыка · необязательно', style='CardMuted.TLabel').pack(anchor='w', pady=(12, 6))
        self.pathrow(sound, self.music, self.choose_music, 'Выбрать музыку')
        row = ttk.Frame(sound, style='Card.TFrame')
        row.pack(fill='x', pady=(6, 12))
        self.button(row, 'Убрать музыку', lambda: self.music.set('')).pack(side='right')
        ttk.Label(sound,text='Громкость музыки · 0% — выключена').pack(anchor='w')
        ttk.Label(sound,textvariable=self.music_percent_label).pack(anchor='w')
        slider=ttk.Scale(sound,from_=0,to=100,variable=self.level,command=lambda v:self.music_percent_label.set(f'{round(float(v))}%'))
        slider.pack(fill='x');self.controls.append(slider)
        self.card_sound=tk.DoubleVar(value=20)
        ttk.Label(sound,text='Звук инфографики · 0% — выключен').pack(anchor='w',pady=(12,0))
        self.card_sound_label=tk.StringVar(value='20%')
        ttk.Label(sound,textvariable=self.card_sound_label).pack(anchor='w')
        slider=ttk.Scale(sound,from_=0,to=100,variable=self.card_sound,command=lambda v:self.card_sound_label.set(f'{round(float(v))}%'))
        slider.pack(fill='x');self.controls.append(slider)
        logos = ui.card(page, 'Карточка матча', 'Логотипы команд выбираются отдельно. PNG, JPEG или WebP автоматически вписываются в карточку; детали размытого оригинала не восстанавливаются.')
        self.logos_panel=logos.master
        self.logo_folder_label=tk.StringVar()
        ttk.Label(logos,textvariable=self.logo_folder_label,wraplength=660).pack(anchor='w')
        row=ttk.Frame(logos);row.pack(fill='x',pady=6)
        self.button(row,'Папка логотипов…',self.choose_logo_folder).pack(side='left')
        self.button(row,'Подобрать из папки',self.scan_logos).pack(side='left',padx=6)
        self.logo_select=ttk.Combobox(logos,state='readonly');self.logo_select.pack(fill='x',pady=(0,8))
        self.logo_select.bind('<<ComboboxSelected>>',lambda _e:self.logo_tabs.select(self.logo_frames[self.logo_select.current()]))
        self.logo_tabs=ttk.Notebook(logos);self.logo_tabs.pack(fill='x')
        self.logo_tabs.bind('<<NotebookTabChanged>>',lambda _e:self.sync_logo_selector())
        self.logo_frames=[];self.logo_rows=[];self.logo_indices=[]
        self.ensure_logo_panels(1)
        self.logo_labels=self.logo_rows[0]
        options = ui.card(page, 'Подбор игровых сцен', 'Голы сохраняют приоритет. Резервные кадры берутся только из игровых сцен. Источник замены виден в редакторе.')
        self.frequency=tk.StringVar(value='Обычно')
        self.option(options,'Частота обычных игровых вставок',self.frequency,['Без вставок','Реже','Обычно','Чаще'])
        ttk.Label(options,text='Реже — максимум 10 игровых вставок на весь выпуск. Количество плашек не ограничивается.',style='CardMuted.TLabel',wraplength=660).pack(anchor='w',pady=5)
        self.allow_other = tk.BooleanVar(value=True)
        self.use_manual = tk.BooleanVar(value=False)
        for label, var in [('Разрешить архивные кадры из других матчей', self.allow_other), ('Показывать и использовать готовые вставки (старые проекты)', self.use_manual)]:
            widget=ttk.Checkbutton(options,text=label,variable=var);widget.pack(anchor='w',pady=3);self.controls.append(widget)
        quality = ui.card(page, 'Качество экспорта')
        self.option(quality, 'Размер видео', self.resolution, ['720p', '1080p'])
        ttk.Label(quality, text='MP4 · 30 кадров/с. Для быстрой первой проверки подойдёт 720p.',
                  style='CardMuted.TLabel').pack(anchor='w', pady=(6, 0))

    def build_footer(self):
        ttk.Separator(self.footer).pack(fill='x', pady=(0, 12))
        row = ttk.Frame(self.footer)
        row.pack(fill='x')
        row.columnconfigure(0, weight=1)
        self.ready_label = ttk.Label(row, textvariable=self.readiness, style='Muted.TLabel', wraplength=330, width=1)
        self.ready_label.grid(row=0, column=0, sticky='ew', padx=(0, 10))
        self.ready_label.bind('<Configure>', lambda e: self.ready_label.configure(wraplength=max(100, e.width)))
        self.primary = self.button(row, 'Определить тайминги →', self.primary_action, 'Primary.TButton')
        self.primary.grid(row=0, column=2, sticky='e')
        self.cancelbutton = ttk.Button(row, text='Отменить', command=self.cancel.set, state='disabled')
        self.cancelbutton.grid(row=0, column=1, padx=(0, 10))
        self.progress = ttk.Progressbar(self.footer, mode='indeterminate')
        self.progress.pack(fill='x', pady=(12, 8))
        status = ttk.Frame(self.footer)
        status.pack(fill='x')
        label = ttk.Label(status, textvariable=self.status, style='Muted.TLabel', wraplength=650)
        label.pack(side='left', fill='x', expand=True)
        label.bind('<Configure>', lambda e: label.configure(wraplength=max(100, e.width)))
        ttk.Button(status, text='Журнал', command=self.details).pack(side='right', padx=(10, 0))
        self.log_lines = []

    def button(self, parent, label, command, style='TButton'):
        widget = ttk.Button(parent, text=label, command=command, style=style)
        self.controls.append(widget)
        help_text=ui.BUTTON_HELP.get(getattr(command,'__name__',''))
        if help_text: ui.Tooltip(widget,help_text)
        return widget

    def pathrow(self, parent, var, choose, label):
        row = ttk.Frame(parent, style='Card.TFrame')
        row.pack(fill='x')
        entry = ttk.Entry(row, textvariable=var)
        entry.pack(side='left', fill='x', expand=True, padx=(0, 10))
        self.controls.append(entry)
        self.button(row, label, choose).pack(side='right')

    def option(self, parent, label, var, values):
        row = ttk.Frame(parent, style='Card.TFrame')
        row.pack(fill='x', pady=5)
        ttk.Label(row, text=label, style='Card.TLabel', width=25).pack(side='left')
        combo = ttk.Combobox(row, textvariable=var, values=values, state='readonly', width=22)
        combo.pack(side='left')
        self.controls.append(combo)

    def scroll_page(self, event):
        page = self.pages.get(self.page)
        if not hasattr(page,'scroll'):
            return
        # Text fields and tables retain their own wheel behaviour. Dialogs are independent.
        if event.widget.winfo_toplevel() != self.root or event.widget.winfo_class() in ('Text', 'Treeview', 'TCombobox'):
            return
        delta = -1 if getattr(event, 'num', 0) == 4 else 1 if getattr(event, 'num', 0) == 5 else (-1 if event.delta > 0 else 1)
        page.scroll(delta * 3)

    def show_page(self, key):
        self.page = key
        if key=='downloads':
            for widget in self.project_header_widgets+[self.heading,self.subtitle]:widget.pack_forget()
        elif not self.heading.winfo_manager():
            for widget,pady in zip(self.project_header_widgets,[(0,18),(0,8),(0,12)]):widget.pack(fill='x',pady=pady,before=self.deck)
            self.heading.pack(anchor='w',before=self.deck)
            self.subtitle.pack(fill='x',pady=(6,18),before=self.deck)
        if key=='downloads':self.footer.pack_forget()
        elif not self.footer.winfo_manager():self.footer.pack(side='bottom',fill='x',pady=(12,0),before=self.deck)
        self.pages[key].tkraise()
        headings = {
            'downloads': ('Скачать видео с YouTube', 'Добавьте ссылки, названия и папки. Можно продолжать монтаж.'),
            'materials': ('Подготовим разбор', 'Добавьте исходники. Дальше программа сопоставит сценарий с голосом.'),
            'review': ('Проверим совпадения', 'Посмотрите разметку и поправьте информационные плашки, если нужно.'),
            'export': ('Соберём готовый ролик', 'Выберите оформление и сохраните результат в MP4.'),
            'settings': ('Оформление и звук', 'Настройки применяются при следующей сборке видео.')}
        title, sub = headings[key]
        self.heading.configure(text=title)
        self.subtitle.configure(text=sub)
        for name, button in self.nav.items():
            button.configure(style='ActiveNav.TButton' if name==key else 'Nav.TButton')
        self.downloads_nav.configure(fg=ui.TEAL if key=='downloads' else 'white')
        self.settings_nav.configure(fg=ui.TEAL if key == 'settings' else 'white')
        self.gradient_shell.schedule()
        self.update_summary()

    def selected_indices(self):
        return list(range(len(self.project.blocks))) if self.scope.get()=='Все разборы' else [self.index]

    def restore_plan(self):
        from .editing import saved_plan
        restored=saved_episode(self.project) if self.project.whole_episode else saved_plan(self.project,self.index)
        if restored:self.display_plan(restored)

    def primary_action(self):
        if self.busy:return
        self.collect()
        if self.page=='settings':return self.show_page('export' if self.plan else 'materials')
        for i in self.selected_indices():
            b=self.project.blocks[i]
            if self.frequency.get()!='Без вставок' and needs_search(b,self.project.matches,self.use_manual.get()):
                return self.search_matches()
        for i in self.selected_indices():
            b=self.project.blocks[i]
            if self.frequency.get()!='Без вставок' and unresolved(b):
                self.index=i;self.refresh();self.show_page('review');self.reviewtabs.select(self.events_page)
                self.eventtable.selection_set(self.event_row_id(i,b.events.index(unresolved(b)[0])));return self.edit_event()
        if self.page=='review' and self.plan:self.show_page('export')
        else:self.start(self.page=='export')

    def choose_host(self):
        path = filedialog.askopenfilename(title='Видео ведущего', filetypes=VIDEO)
        if path:
            if self.project.hosts:self.project.hosts[0]=path
            self.host.set(path)

    def choose_music(self):
        path = filedialog.askopenfilename(title='Музыка', filetypes=[('Звук', '*.mp3 *.wav *.m4a *.aac *.flac'), ('Все файлы', '*.*')])
        if path:
            self.music.set(path)

    def script_changed(self, _=None):
        if self.script.edit_modified():
            self.script.edit_modified(False)
            if not self.refreshing and not self.busy:
                self.project.blocks[self.index].events = []
                self.refresh_events()
            self.changed()

    def changed(self, *_):
        if self.refreshing or self.busy:
            return
        self.sync_manual_panel()
        self.invalidate()
        self.refresh_events()
        self.update_summary()

    def invalidate(self):
        had_plan = self.plan is not None
        self.plan = None
        self.linetable.delete(*self.linetable.get_children())
        self.review_summary.set('Материалы изменились — определите тайминги заново.' if had_plan else 'Сначала определите тайминги на шаге «Материалы».')
        self.review_note.set('Повторный анализ использует сохранённую разметку речи, если сценарий и запись не изменились.')
        self.result = None
        self.output_label.set('Готовый ролик появится здесь после экспорта.')
        self.previewbutton.configure(state='disabled')
        self.folderbutton.configure(state='disabled')

    def collect(self):
        p = self.project
        p.whole_episode = self.scope.get()=='Все разборы'
        p.host = self.host.get().strip()
        if p.hosts:p.hosts[0]=p.host
        p.music = self.music.get().strip()
        block = p.blocks[self.index]
        block.title = self.title.get().strip() or 'Разбор'
        block.script = self.script.get('1.0', 'end').strip()
        for key, var in self.effect_vars.items():
            setattr(p.settings, key, var.get())
        p.settings.auto_rotate = self.rotate.get() == 'Автоматически'
        p.settings.use_manual_clips = self.use_manual.get()
        p.settings.allow_other_matches = self.allow_other.get()
        p.settings.insert_frequency = {'Без вставок':'none','Реже':'low','Обычно':'normal','Чаще':'high'}[self.frequency.get()]
        p.settings.rotate = {'Автоматически': 0, 'Без поворота': 0, '90°': 90, '180°': 180, '270°': 270}[self.rotate.get()]
        p.settings.zoom_max = 1.20
        p.settings.denoise = self.noise.get() != 'Выключено'
        p.settings.noise_reduction = {'Выключено': 10, 'Мягко': 6, 'Обычно': 10, 'Сильнее': 14}[self.noise.get()]
        p.settings.music_volume = float(round(self.level.get()))
        p.settings.card_sound_volume = float(round(self.card_sound.get()))
        p.settings.width, p.settings.height = (1920, 1080) if self.resolution.get() == '1080p' else (1280, 720)
        if p.profile.endswith('_shorts'):p.settings.width,p.settings.height=p.settings.height,p.settings.width
        from .logos import assign
        assign(p)

    def refresh(self):
        self.refreshing = True
        p = self.project
        self.sport_badge.set(p.profile)
        self.format_badge.configure(text='9:16' if p.profile.endswith('_shorts') else '16:9')
        from .profiles import PROFILES
        language='uz' if p.profile.startswith('uz_') else 'ru'
        from .profiles import SPEAKER_GROUPS,group_for,group_profiles
        group=group_for(p.profile,p.presenter)
        self.speakerbox.current([key for key,_ in SPEAKER_GROUPS].index(group))
        self.profile_choices=group_profiles(group)
        self.profilebox['values']=[label for _,label in self.profile_choices]
        self.profilebox.current([key for key,_ in self.profile_choices].index(p.profile))
        block = p.blocks[self.index]
        self.scope.set("Все разборы" if p.whole_episode else "Текущий разбор")
        self.host.set(p.host)
        self.music.set(p.music)
        self.title.set(block.title)
        self.blockbox['values'] = [f'{x.top5_rank} место · {x.title}' if x.top5_rank else f'{i+1}. {x.title}' for i,x in enumerate(p.blocks)]
        self.blockbox.current(self.index)
        self.script.delete('1.0', 'end')
        self.script.insert('1.0', block.script)
        self.script.edit_modified(False)
        self.cliptable.delete(*self.cliptable.get_children())
        for i, clip in enumerate(block.clips):
            self.cliptable.insert('', 'end', iid=str(i), values=(Path(clip.path).name, clip.phrase), tags=('stripe',) if i % 2 else ())
        self.rotate.set('Автоматически' if p.settings.auto_rotate else {0: 'Без поворота', 90: '90°', 180: '180°', 270: '270°'}[p.settings.rotate])
        self.use_manual.set(p.settings.use_manual_clips)
        self.allow_other.set(p.settings.allow_other_matches)
        self.frequency.set({'none':'Без вставок','low':'Реже','normal':'Обычно','high':'Чаще'}[p.settings.insert_frequency])
        self.sync_manual_panel()
        for key, var in self.effect_vars.items():
            var.set(getattr(p.settings, key))
        self.noise.set('Выключено' if not p.settings.denoise else 'Мягко' if p.settings.noise_reduction < 8 else 'Сильнее' if p.settings.noise_reduction > 12 else 'Обычно')
        self.card_sound.set(p.settings.card_sound_volume)
        self.card_sound_label.set(f'{round(p.settings.card_sound_volume)}%')
        self.level.set(p.settings.music_volume)
        self.music_percent_label.set(f'{round(p.settings.music_volume)}%')
        self.resolution.set('1080p' if max(p.settings.width,p.settings.height) == 1920 else '720p')
        from .preferences import presets
        self.presetbox.configure(values=sorted(presets(p.profile)))
        if self.presetbox.get() not in presets(p.profile):self.presetbox.set('')
        self.logo_folder_label.set(p.logo_folder or 'Папка логотипов не выбрана')
        self.project_label.set(Path(self.project_path).name if self.project_path else 'Проект не сохранён')
        self.refresh_matches()
        self.refreshing = False
        self.update_summary()

    def update_summary(self):
        if self.page=='downloads':return
        script = self.script.get('1.0', 'end').strip()
        host = self.host.get().strip()
        clips = self.project.blocks[self.index].clips if self.use_manual.get() else []
        self.framing_hint.configure(text='Включено · полный выпуск с началом и завершением' if self.project.full_video else 'Выключено · собираются только выбранные разборы')
        self.host_hint.configure(text=Path(host).name if host and Path(host).is_file() else 'Выберите файл с компьютера.' if not host else 'Файл не найден. Выберите запись заново.')
        if len(self.project.host_paths())>1:self.host_hint.configure(text=f'Частей записи: {len(self.project.host_paths())}. Порядок — в окне «Части записи».')
        self.clip_hint.configure(text=f'Добавлено фрагментов: {len(clips)}. Двойной щелчок — изменить привязку.' if clips else 'Пока нет вставок. Без них в кадре останется ведущий.')
        missing = []
        if not host or not Path(host).is_file():
            missing.append('запись ведущего')
        if len(script) < 30:
            missing.append('сценарий')
        if any(not Path(c.path).is_file() for c in clips):
            missing.append('файлы вставок')
        if self.music.get().strip() and not Path(self.music.get().strip()).is_file():
            missing.append('файл музыки')
        self.readiness.set('Нужно добавить: ' + ', '.join(missing) if missing else 'Материалы готовы  ·  ' + str(len(clips)) + ' вставки')
        self.refresh_logo_tabs()
        duration = ui.timecode(self.plan.duration) if self.plan else 'определится после анализа'
        effects = []
        if self.effect_vars['zoom'].get():
            effects.append('наезды до 120%')
        if self.noise.get() != 'Выключено':
            effects.append('очистка голоса')
        if self.effect_vars['transitions'].get():
            effects.append('переходы')
        heading=('Весь выпуск · '+str(len(self.project.blocks))+' разбора\n'+' → '.join(b.title for b in self.project.blocks)) if self.scope.get()=='Все разборы' else self.title.get().strip() or 'Новый разбор'
        self.export_summary.set(f'{heading}\n\nДлительность: {duration}\nMP4  ·  {self.resolution.get()}  ·  30 кадров/с\n\n' + ', '.join(effects).capitalize())
        labels = {'materials': 'Определить тайминги →', 'review': 'Перейти к экспорту →' if self.plan else 'Определить тайминги →',
                  'export': 'Собрать MP4', 'settings': 'Готово · вернуться'}
        selected=[self.project.blocks[i] for i in self.selected_indices()]
        pending=0 if self.frequency.get()=='Без вставок' else sum(len(unresolved(b)) for b in selected)
        unsearched=self.frequency.get()!='Без вставок' and any(needs_search(b,self.project.matches,self.use_manual.get()) for b in selected)
        if not missing:self.readiness.set(f'Разборов: {len(selected)} · Эпизодов для проверки: {pending}')
        if self.page!='settings':
            if unsearched:labels[self.page]='Найти голы →'
            elif pending:labels[self.page]='Проверить эпизоды →'
            elif self.page=='export' and self.scope.get()=='Все разборы':labels[self.page]='Собрать весь выпуск'
        self.primary.configure(text='Идёт обработка…' if self.busy else labels[self.page])

    def switch_block(self, _=None):
        tab=self.reviewtabs.select()
        idx = self.blockbox.current()
        self.collect()
        self.index = idx
        # Navigation within the episode is not a montage change.
        shared=saved_episode(self.project) if self.project.whole_episode else None
        if not shared:self.invalidate()
        self.refresh()
        if shared:
            self.plan=shared
        else:self.restore_plan()
        self.reviewtabs.select(tab)

    def add_block(self):
        self.collect()
        self.project.whole_episode=True
        self.project.blocks.append(Block(title=f'Разбор {len(self.project.blocks) + 1}',language='uz' if self.project.profile.startswith('uz_') else 'ru',sport='combat' if self.project.profile.startswith(('uz_combat','ru_combat')) else 'football' if 'football' in self.project.profile else 'cs' if self.project.profile=='ru_cs' else 'hockey'))
        self.index = len(self.project.blocks) - 1
        self.invalidate()
        self.refresh()

    def move_block(self,direction):
        target=self.index+direction
        if not 0<=target<len(self.project.blocks):return
        self.collect();blocks=self.project.blocks
        blocks[self.index],blocks[target]=blocks[target],blocks[self.index]
        self.index=target;self.invalidate();self.refresh()

    def delete_block(self):
        if len(self.project.blocks) == 1:
            return messagebox.showinfo('Разбор', 'В проекте должен остаться хотя бы один разбор.')
        if messagebox.askyesno('Удалить разбор', 'Убрать выбранный разбор из проекта? Видео на диске останется.'):
            del self.project.blocks[self.index]
            self.index = 0
            self.invalidate()
            self.refresh()

    def add_clips(self):
        self.collect()
        for path in filedialog.askopenfilenames(title='Готовые игровые вставки', filetypes=VIDEO):
            name = Path(path).stem
            nums = re.search(r'(\d+)[_:](\d+)(?:$|[^\d])', name)
            phrase = (nums[1] + ':' + nums[2]) if nums else simpledialog.askstring('Привязка к речи', f'{Path(path).name}\nКакие слова из сценария сопровождает вставка?')
            script = self.project.blocks[self.index].script
            if 'equaliz' in name.lower():
                phrase = next((line.strip() for line in script.splitlines() if 'сравн' in line.lower()), phrase)
            elif 'overtime' in name.lower():
                phrase = next((line.strip() for line in script.splitlines() if 'овертайм' in line.lower() and any(w in line.lower() for w in ('затем', 'решил', 'победный'))), phrase)
            if phrase:
                self.project.blocks[self.index].clips.append(Clip(path, phrase))
        self.invalidate()
        self.refresh()

    def selected_clip(self):
        sel = self.cliptable.selection()
        if not sel:
            self.status.set('Сначала выберите строку с игровой вставкой.')
            return None
        return self.project.blocks[self.index].clips[int(sel[0])]

    def edit_clip(self):
        if self.busy:
            return
        clip = self.selected_clip()
        if clip is None:
            return
        self.collect()
        value = simpledialog.askstring('Привязка к речи', 'Слова из сценария или счёт:', initialvalue=clip.phrase)
        if value:
            clip.phrase = value
            self.invalidate()
            self.refresh()

    def preview_clip(self):
        clip = self.selected_clip()
        if clip:
            try:
                open_file(clip.path)
            except Exception as e:
                messagebox.showerror('Просмотр', str(e))

    def remove_clip(self):
        sel = self.cliptable.selection()
        if sel:
            self.collect()
            for index in sorted((int(x) for x in sel), reverse=True):
                del self.project.blocks[self.index].clips[index]
            self.invalidate()
            self.refresh()
        else:
            self.status.set('Выберите вставку, которую нужно убрать.')

    def edit_card(self):
        if self.busy:
            return
        sel = self.linetable.selection()
        if not sel or self.plan is None:
            self.status.set('Выберите фразу в таблице после определения таймингов.')
            return
        i = int(sel[0])
        self.collect()
        block = self.project.blocks[self.index]
        default = next((c.text for c in self.plan.cards if c.line == i), '')
        local_i=i
        if self.plan.sections:
            section=next(s for s in self.plan.sections if s['line_start']<=i<s['line_start']+s['line_count'])
            from .episode import assembly_project
            block=next(b for b in assembly_project(self.project).blocks if b.uid==section['block_id']);local_i=i-section['line_start']
        linked=next((c for c in self.plan.cards if c.line==i and c.asset),None)
        if linked:
            self.status.set('Это видео '+linked.title+'. Его файл меняется в настройках начала и завершения; длительность привязана к речи.');return
        text = block.card_overrides.get(str(local_i), default)
        value = simpledialog.askstring('Плашка', 'Текст плашки. Оставьте пустым, чтобы отключить:', initialvalue=text)
        if value is not None:
            block.card_overrides[str(local_i)] = value
            from .timeline import Card
            from .editing import store_plan
            existing=next((c for c in self.plan.cards if c.line==i),None)
            if existing:
                if value.strip():
                    existing.text=value
                    if existing.forecast_id:
                        for other in self.plan.cards:
                            if other.forecast_id==existing.forecast_id:other.text=value
                else:self.plan.cards.remove(existing)
            elif value.strip():
                line=self.plan.lines[i];self.plan.cards.append(Card(line.start,line.end,'ИНФОРМАЦИЯ',value,i))
            store_plan(self.project,self.index,self.plan)
            self.result = None
            self.previewbutton.configure(state='disabled')
            self.folderbutton.configure(state='disabled')
            self.output_label.set('Текст плашки изменён. Соберите MP4, чтобы увидеть обновление.')
            self.status.set('Плашка сохранена в проекте. Изменение применится при экспорте.')

    def sync_manual_panel(self):
        if self.use_manual.get(): self.manual_panel.pack(fill='x', pady=(8,0))
        else: self.manual_panel.pack_forget()

    def ensure_logo_panels(self,count):
        while len(self.logo_frames)<count:
            slot=len(self.logo_frames)
            panel=ttk.Frame(self.logo_tabs,padding=8);self.logo_frames.append(panel);labels=[]
            for side in range(2):
                row=ttk.Frame(panel);row.pack(fill='x',pady=5)
                label=ttk.Label(row,width=29);label.pack(side='left');labels.append(label)
                self.button(row,'Выбрать логотип',lambda slot=slot,side=side:self.choose_logo(side,self.logo_indices[slot])).pack(side='left',padx=6)
                self.button(row,'Убрать',lambda slot=slot,side=side:self.clear_logo(side,self.logo_indices[slot])).pack(side='left')
            self.logo_rows.append(labels)

    def sync_logo_selector(self):
        selected=self.logo_tabs.select()
        for slot in range(len(self.logo_indices)):
            if str(self.logo_frames[slot])==selected:self.logo_select.current(slot);break

    def refresh_logo_tabs(self):
        if self.project.profile.startswith(('uz_combat','ru_combat')):
            self.logos_panel.pack_forget();return
        if not self.logos_panel.winfo_manager():self.logos_panel.pack(fill='x',pady=8)
        from .graphics import block_teams
        indices=self.selected_indices()
        self.ensure_logo_panels(len(indices))
        old=self.logo_tabs.select()
        self.logo_indices=indices
        self.logo_select.configure(values=[f'{idx+1}. {self.project.blocks[idx].title}' for idx in indices])
        wanted=[str(self.logo_frames[i]) for i in range(len(indices))]
        for tab in self.logo_tabs.tabs():
            if tab not in wanted:self.logo_tabs.forget(tab)
        for slot,idx in enumerate(indices):
            title=self.title.get() if idx==self.index else self.project.blocks[idx].title
            self.logo_tabs.add(self.logo_frames[slot],text=title if len(indices)<=2 or len(title)<=18 else title[:18]+"…")
            for label,name in zip(self.logo_rows[slot],block_teams(title)):
                label.configure(text=(name or 'Команда')+(' · выбран' if self.project.team_logos.get(name) else ' · без логотипа'))
        if old in self.logo_tabs.tabs():self.logo_tabs.select(old)
        self.sync_logo_selector()

    def save_settings_preset(self):
        if self.busy:return
        self.collect()
        name=simpledialog.askstring('Шаблон настроек','Название, например «РУ · сильная очистка»:',parent=self.root)
        if not name:return
        try:
            from .preferences import save_preset,presets
            if name.strip() in presets(self.project.profile) and not messagebox.askyesno('Шаблон','Заменить настройки этого шаблона?',parent=self.root):return
            save_preset(self.project,name);self.refresh();self.presetbox.set(name.strip())
            self.status.set('Шаблон настроек сохранён.')
        except (OSError,ValueError) as e:messagebox.showerror('Шаблон',str(e),parent=self.root)

    def delete_settings_preset(self):
        if self.busy:return
        name=self.presetbox.get()
        if not name:return messagebox.showinfo('Шаблон','Выберите сохранённый шаблон.',parent=self.root)
        if not messagebox.askyesno('Удалить шаблон',f'Удалить «{name}» из сохранённых настроек? Настройки текущего проекта останутся прежними.',parent=self.root):return
        try:
            from .preferences import delete_preset
            delete_preset(self.project.profile,name);self.presetbox.set('');self.refresh()
            self.status.set('Шаблон удалён.')
        except (OSError,ValueError) as error:messagebox.showerror('Шаблон',str(error),parent=self.root)

    def load_settings_preset(self):
        if self.busy:return
        self.collect()
        try:
            from .preferences import apply_preset
            warnings=apply_preset(self.project,self.presetbox.get())
            self.invalidate();self.refresh()
            self.status.set('Шаблон применён.'+(' '+ ' '.join(warnings) if warnings else ''))
        except (OSError,ValueError) as e:messagebox.showerror('Шаблон',str(e),parent=self.root)

    def choose_logo_folder(self):
        if self.busy:return
        folder=filedialog.askdirectory(title='Папка: имя файла = название команды',initialdir=self.project.logo_folder or None)
        if not folder:return
        self.project.logo_folder=folder
        try:
            from .preferences import remember_folder
            remember_folder(self.project)
        except OSError as e:messagebox.showerror('Папка логотипов',str(e),parent=self.root)
        self.scan_logos()

    def scan_logos(self):
        if self.busy:return
        self.collect()
        from .logos import assign
        warnings=assign(self.project)
        self.refresh_logo_tabs();self.logo_folder_label.set(self.project.logo_folder)
        self.result=None
        self.status.set(' '.join(warnings) or 'Логотипы подобраны по именам файлов. Ручной выбор сохранён.')

    def choose_logo(self, index, block_index=None):
        from .graphics import block_teams
        from PIL import Image
        self.collect(); block_index=self.index if block_index is None else block_index
        name=block_teams(self.project.blocks[block_index].title)[index]
        if not name: return messagebox.showinfo('Команды','Укажите название разбора в виде «Команда — Команда».')
        path=filedialog.askopenfilename(title='Логотип: '+name,filetypes=[('Логотип','*.png *.jpg *.jpeg *.webp')])
        if not path: return
        try:
            with Image.open(path) as image: image.verify()
            self.project.team_logos[name]=path
            self.invalidate();self.update_summary()
        except Exception as e: messagebox.showerror('Логотип',str(e))

    def clear_logo(self, index, block_index=None):
        from .graphics import block_teams
        self.collect();block_index=self.index if block_index is None else block_index
        name=block_teams(self.project.blocks[block_index].title)[index]
        if self.project.logo_folder:self.project.team_logos[name]=''
        else:self.project.team_logos.pop(name,None)
        self.invalidate();self.update_summary()

    def import_long_matches(self):
        if self.busy:return
        self.collect()
        if self.project.profile not in ('uz_football_shorts','uz_hockey_shorts'):
            return messagebox.showinfo('Матчи из лонга','Выберите шаблон «Футбол · УЗ Shorts» или «Хоккей · УЗ Shorts» и загрузите сценарий шортса.',parent=self.root)
        path=filedialog.askopenfilename(parent=self.root,title='Проект лонга с найденными эпизодами',filetypes=[('Проект','*.hockeyproj')])
        if not path:return
        try:
            from .shorts import import_archives
            count,notes=import_archives(self.project,Project.load(path))
            self.scans.clear();self.invalidate();self.refresh()
            messagebox.showinfo('Матчи из лонга',f'Перенесено проверенных эпизодов: {count}.\n'+'\n'.join(notes),parent=self.root)
        except (OSError,ValueError) as e:messagebox.showerror('Матчи из лонга',str(e),parent=self.root)

    def switch_profile(self,event=None):
        if self.busy:return
        profile=self.profile_choices[self.profilebox.current()][0]
        from .profiles import SPEAKER_GROUPS,presenter_for
        group=SPEAKER_GROUPS[self.speakerbox.current()][0]
        presenter=presenter_for(profile,'said' if group.startswith('said_') else '')
        self.collect()
        if profile==self.project.profile and presenter==presenter_for(profile,self.project.presenter):
            self.refresh()
            return
        from .profiles import apply_profile,has_edits
        if profile!=self.project.profile and has_edits(self.project):
            if event is not None:
                if not messagebox.askokcancel('Смена шаблона',
                        'В новом шаблоне разметка будет другой. Сохраните текущий проект перед переходом. '
                        'При отмене шаблон останется прежним.',parent=self.root) or not self.save():
                    self.refresh()
                    return
            self.project_path=None
            self.legacy_project=False
            self.project_label.set('Новый проект')
        apply_profile(self.project,profile,presenter)
        from .preferences import restore_folder
        restore_folder(self.project)
        self.scans.clear();self.invalidate();self.refresh()

    def switch_speaker(self,event=None):
        if self.busy:return
        from .profiles import PROFILES
        from .profiles import SPEAKER_GROUPS,group_profiles
        self.profile_choices=group_profiles(SPEAKER_GROUPS[self.speakerbox.current()][0])
        self.profilebox['values']=[label for _,label in self.profile_choices]
        self.profilebox.current(0)
        self.switch_profile(event)

    def new(self):
        if not messagebox.askyesno('Новый проект', 'Создать новый проект? Несохранённые изменения текущего проекта будут потеряны.'):
            return
        self.project = Project()
        from .profiles import apply_profile
        apply_profile(self.project,'uz_football')
        from .preferences import restore_folder
        restore_folder(self.project)
        from .material_folder import load_kit
        self.project.asset_folder,self.project.assets=load_kit(kit_path(self.project.profile,self.project.presenter))
        self.scans.clear()
        self.index = 0
        self.project_path = None
        self.invalidate()
        self.refresh()
        self.show_page('materials')

    def open_speech_review(self):
        if self.busy or self.plan is None:return
        from .review_ui import ReviewDialog
        def apply(plan):
            self.display_plan(plan)
            self.result=None
            if self.project_path:
                try:self.project.save(self.project_path)
                except OSError as error:messagebox.showerror('Сохранение проверки',str(error))
        ReviewDialog(self.root,self.project,self.plan,self.cache_path(),apply)

    def open_timeline(self):
        if self.busy:return
        if self.plan is None:
            return messagebox.showinfo('Монтажная дорожка','Сначала найдите игровые эпизоды и определите тайминги речи.')
        self.collect()
        from .timeline_ui import TimelineEditor
        TimelineEditor(self)

    def relink_media(self):
        if self.busy:return
        folder=filedialog.askdirectory(title='Папка с исходными видео и музыкой')
        if not folder:return
        self.collect();root=Path(folder);files={}
        for path in root.rglob('*'):
            if path.is_file():files.setdefault(path.name.casefold(),[]).append(path)
        count=0;missing=[]
        def replace(path):
            nonlocal count
            if not path or Path(path).is_file():return path
            choices=files.get(Path(path).name.casefold(),[])
            if len(choices)==1:count+=1;return str(choices[0].resolve())
            missing.append(Path(path).name);return path
        self.project.host=replace(self.project.host);self.project.music=replace(self.project.music)
        self.project.hosts=[replace(p) for p in self.project.hosts]
        self.project.microphones={replace(k):replace(v) for k,v in self.project.microphones.items()}
        self.project.host_framing={replace(k):v for k,v in self.project.host_framing.items()}
        self.project.assets={k:replace(v) for k,v in self.project.assets.items()}
        for m in self.project.matches:m.path=replace(m.path)
        for b in self.project.blocks:
            for c in b.clips:c.path=replace(c.path)
        self.project.team_logos={n:replace(p) for n,p in self.project.team_logos.items()}
        self.scans={};self.invalidate();self.refresh()
        self.status.set(f'Восстановлено ссылок: {count}. '+('Не найдены или неоднозначны: '+', '.join(missing) if missing else 'Повторите поиск голов и определение таймингов.'))

    def load(self):
        path = filedialog.askopenfilename(filetypes=[('Проект монтажа', '*.hockeyproj')])
        if not path:
            return
        try:
            self.project = Project.load(path)
            self.legacy_project = json.loads(Path(path).read_text(encoding='utf-8')).get('version',1) < 6
            self.scans = {}
            self.index = 0
            self.project_path = path
            self.invalidate()
            self.refresh()
            self.show_page('materials')
            self.status.set('Проект открыт. Проверьте материалы и нажмите «Определить тайминги».')
            missing=[p for p in self.project.host_paths()+list(self.project.microphones.values())+list(self.project.assets.values())+[self.project.music]+[m.path for m in self.project.matches] if p and not Path(p).is_file()]
            if missing:
                self.status.set(f'Не найдены исходники: {len(missing)}. Проект хранит ссылки на видео. Нажмите «Восстановить ссылки».')
                messagebox.showinfo('Не найдены исходные видео','Проект хранит пути к видео, а не копии самих файлов.\n\nНе найдены:\n'+'\n'.join(Path(p).name for p in missing)+'\n\nНажмите «Восстановить ссылки» и выберите папку с исходниками.')
            else:
                self.restore_plan()
        except Exception as e:
            messagebox.showerror('Не удалось открыть проект', str(e))

    def save(self):
        self.collect()
        path = filedialog.asksaveasfilename(defaultextension='.hockeyproj', initialfile=(Path(self.project_path).stem+'-0.6.hockeyproj' if self.legacy_project else Path(self.project_path).name) if self.project_path else 'Мой выпуск.hockeyproj', filetypes=[('Проект монтажа', '*.hockeyproj')])
        if path:
            try:
                self.project.save(path)
                self.project_path = path
                self.legacy_project = False
                self.project_label.set(Path(path).name)
                self.status.set('Проект сохранён: ' + str(path))
                return True
            except Exception as e:
                messagebox.showerror('Сохранение', str(e))

    def cache_path(self):
        seed = self.project.host + '\n' + ('episode' if self.project.whole_episode else self.project.blocks[self.index].title)
        key = hashlib.sha256(seed.encode()).hexdigest()[:16]
        base = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / '.cache'))) / 'HockeyAutoEditor' / 'Cache'
        return base / key

    def open_cache(self):
        try:
            self.collect()
            path = self.cache_path()
            path.mkdir(parents=True, exist_ok=True)
            open_file(path)
        except Exception as e:
            messagebox.showerror('Папка', str(e))

    def details(self):
        dialog = tk.Toplevel(self.root)
        dialog.title('Подробности обработки')
        dialog.geometry('780x440')
        dialog.transient(self.root)
        box = tk.Text(dialog, wrap='word', font=('Consolas', 10), bg=ui.WHITE, fg=ui.INK, padx=16, pady=16)
        box.pack(fill='both', expand=True, padx=14, pady=14)
        messages = self.log_lines + (['\nПроверка разметки:'] + self.plan.warnings if self.plan and self.plan.warnings else [])
        box.insert('1.0', '\n'.join(messages) or 'Обработка ещё не запускалась.')
        box.configure(state='disabled')
        ttk.Button(dialog, text='Открыть папку разметки', command=self.open_cache).pack(side='left', padx=14, pady=(0, 14))
        ttk.Button(dialog, text='Закрыть', command=dialog.destroy).pack(side='right', padx=14, pady=(0, 14))

    def set_busy(self, state):
        if state == self.busy:
            return
        self.busy = state
        for widget in self.controls:
            if state:
                widget._oldstate = str(widget.cget('state'))
                widget.configure(state='disabled')
            else:
                widget.configure(state=getattr(widget, '_oldstate', 'normal'))
        self.cancelbutton.configure(state='normal' if state else 'disabled')
        if state:
            self.progress.configure(mode='indeterminate', value=0)
            self.progress.start(15)
        else:
            self.progress.stop()
            self.progress.configure(mode='determinate', value=100 if self.result else 0)
        self.update_summary()

    def start(self, render, target=None, remote=False, replan=False):
        if self.busy:
            if remote:raise ValueError('Уже идёт обработка.')
            return
        self.collect()
        try:
            for i in self.selected_indices():
                try:self.project.validate(i)
                except ValueError as error:raise ValueError(self.project.blocks[i].title+": "+str(error)) from error
        except Exception as e:
            if remote:raise ValueError(str(e)) from e
            self.show_page('materials')
            from .notifications import emit
            emit(self,'error','Нельзя запустить тайминги или рендер: проверьте материалы выпуска на сервере.')
            return messagebox.showerror('Проверьте материалы', str(e))
        if remote:
            from .shorts_framing import pending as pending_framing
            if pending_framing(self.project):raise ValueError('Проверьте кадрирование Shorts перед запуском.')
        if self.project.profile.endswith('_shorts') and not remote:
            from .shorts_framing_ui import show as framing_ui
            if not framing_ui(self):return
        if render and not remote:
            target = filedialog.asksaveasfilename(title='Готовый ролик — новое имя файла', defaultextension='.mp4', initialfile='Мой выпуск.mp4' if self.project.whole_episode else 'Мой разбор.mp4', filetypes=[('Видео MP4', '*.mp4')])
            if not target:
                return
            if Path(target).exists():
                return messagebox.showinfo('Выберите новое имя', 'Чтобы сохранить предыдущий результат, укажите новое имя MP4.')
        if remote and render and (not target or Path(target).exists()):raise ValueError('Выберите новое имя файла.')
        self.remote_render=remote
        self.invalidate()
        self.log_lines = []
        self.cancel.clear()
        self.stage = 'render' if render else 'analyze'
        from .notifications import begin
        begin(self,self.stage)
        self.show_page('export' if render else 'review')
        self.review_summary.set('Ищем фразы в записи ведущего…')
        self.status.set('Начинаю обработку. Можно остановить её кнопкой «Отменить».')
        self.set_busy(True)
        # Snapshot prevents any navigation or future UI addition from mutating an active job.
        engine_class=EpisodeEngine if self.project.whole_episode else Engine
        engine = engine_class(copy.deepcopy(self.project), self.index, self.cache_path(), self.cancel,
                        lambda msg: self.jobs.put(('log', msg)))

        engine.redo_director=replan
        from .live_timeline import service
        preparation=service(self)
        warm_stop=threading.Event()
        def warm():
            from .live_timeline import warm_sources
            try:warm_sources(engine.project,preparation.root,self.cancel,warm_stop)
            except Exception:pass  # Actual preparation reports actionable errors below.
        threading.Thread(target=warm,daemon=True).start()
        stats=self.run_stats
        def work():
            try:
                with stats.phase('cards',engine):
                    plan = engine.analyze()
                    run_stats.output(plan,engine.project)
                warm_stop.set()
                engine.log('Тайминги найдены. Завершаю готовый предпросмотр перед открытием монтажа…')
                preview_started=time.monotonic()
                key=preparation.request(engine.project,plan,retry=True)
                last=''
                while True:
                    engine.check();state=preparation.status(key)
                    if state['status']=='ready':break
                    if state['status']=='error':raise ValueError('Предпросмотр: '+state['message'])
                    if state.get('message')!=last:last=state.get('message','');engine.log(last)
                    self.cancel.wait(.1)
                stats.save('preview',time.monotonic()-preview_started)
                self.jobs.put(('uz_project',copy.deepcopy(engine.project)))
                self.jobs.put(('plan', plan))
                from .review import pending
                from .goals import unresolved
                if render and engine.project.settings.insert_frequency!='none' and engine.project.profile.startswith(('uz_combat','ru_combat')) and any(unresolved(b) for b in engine.project.blocks):
                    self.jobs.put(('footage_review_required',None))
                elif render and pending(plan):
                    self.jobs.put(('review_required',None))
                elif render:
                    with stats.phase('render'):
                        result=engine.render(plan,target)
                        run_stats.output(plan,engine.project)
                    self.jobs.put(('result',result))
            except Cancelled:
                self.jobs.put(('cancelled',None))
                self.jobs.put(('log', 'Отменено. Можно изменить настройки и повторить.'))
            except Exception as e:
                from .alignment import BoundaryReviewRequired
                self.jobs.put(('boundary_required' if isinstance(e,BoundaryReviewRequired) else 'error', str(e)))
            finally:
                stats.close()
                warm_stop.set()
                self.jobs.put(('done', None))

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def display_plan(self, plan):
        self.plan = plan
        from .review import update_task_times
        update_task_times(plan)
        from .editing import store_plan
        store_plan(self.project,self.index,plan)
        self.reviewtabs.select(1)
        self.linetable.delete(*self.linetable.get_children())
        for i, line in enumerate(plan.lines):
            check = line.agreement > .8
            self.linetable.insert('', 'end', iid=str(i), values=(f'{ui.timecode(line.start)}–{ui.timecode(line.end)}', line.text),
                                  tags=('stripe',) if i % 2 else ())
        uncertain = sum(line.agreement > .8 for line in plan.lines)
        self.review_summary.set((f'{len(plan.sections)} разделов · ' if plan.sections else '')+f'{ui.timecode(plan.duration)}  ·  {len(plan.lines)} фраз  ·  {len(plan.inserts)} вставки')
        if plan.warnings:
            self.review_note.set('Обратите внимание: ' + plan.warnings[0] + (f' Ещё замечаний: {len(plan.warnings) - 1}. Откройте «Подробности».' if len(plan.warnings) > 1 else ''))
        elif uncertain:
            self.review_note.set(f'Автоматические тайминги: замечаний {uncertain}. Подробности — в журнале. Двойной щелчок редактирует текст плашки.')
        else:
            self.review_note.set('Неустойчивых совпадений не обнаружено. После экспорта проверьте речь и игровые моменты в ролике.')
        from .review import pending
        count=len(pending(plan))
        if count:self.review_note.set(f'Анализ завершён. Плашки сохранены; нужно проверить: {count}. Нажмите «Проверить спорные плашки».')
        self.update_summary()
        from .live_timeline import schedule
        self.live_request=schedule(self)

    def poll(self):
        if hasattr(self,'mini'):self.mini.drain()
        try:
            while True:
                kind, value = self.jobs.get_nowait()
                if hasattr(self,'mini'):self.mini.export.event(kind,value)
                if hasattr(self,'mini') and kind!='done':self.mini.process.event(kind,value)
                if self.handle_match_job(kind, value):
                    continue
                if kind == 'log':
                    self.status.set(value)
                    self.log_lines.append(value)
                    progress = re.search(r'(?:Подготовка ведущего|Экспорт|Кадры|Поиск голов): (\d+)%', value)
                    if progress:
                        self.progress.stop()
                        self.progress.configure(mode='determinate', value=int(progress[1]))
                    elif self.busy:
                        self.progress.stop()
                        self.progress.configure(mode='indeterminate')
                        self.progress.start(15)
                elif kind=='uz_project':
                    self.project=value;self.refresh()
                elif kind == 'plan':
                    self.display_plan(value)
                    from .notifications import emit
                    from .review import pending
                    count=len(pending(value))
                    emit(self,'attention' if count else 'cards',f'Тайминги и плашки готовы. Требуют проверки: {count}.'+(' Можно запустить рендер на сервере.' if not count and self.stage=='analyze' else ''))
                elif kind=='footage_review_required':
                    from .notifications import emit
                    emit(self,'attention','Нужна проверка боевых вставок. Рендер не запущен.')
                    self.stage='footage_review_required'
                    self.status.set('Дорожка готова. Просмотрите боевые вставки или выберите «Оставить ведущего».')
                elif kind=='review_required':
                    self.stage='review_required'
                    self.status.set('Черновая дорожка готова. Проверьте спорные плашки перед экспортом.')
                elif kind == 'result':
                    from .notifications import emit
                    emit(self,'render','Рендер завершён. Файл на сервере: '+Path(value).name)
                    self.result = Path(value)
                    self.output_label.set(str(value))
                    self.previewbutton.configure(state='normal')
                    self.folderbutton.configure(state='normal')
                    self.show_page('export')
                    self.status.set('Готово! Нажмите «Открыть результат», чтобы посмотреть ролик.')
                elif kind == 'boundary_required':
                    self.boundary_reason=value;self.stage='boundary_required';self.auto_timing_ready=False
                    self.log_lines.append(value);self.status.set('Подтвердите границы разделов, затем продолжите.')
                elif kind == 'error':
                    from .notifications import emit
                    self.auto_timing_ready=False
                    emit(self,'error','Этап не завершён. Требуется участие: откройте журнал на сервере. Исходники сохранены.')
                    self.log_lines.append(value)
                    if not getattr(self,'remote_render',False):messagebox.showerror('Обработка не завершена', value + '\n\nКнопка «Журнал» открывает подробности.')
                    self.status.set('Обработка не завершена. Исходники сохранены.')
                elif kind=='notification_log':
                    self.log_lines.append(value)
                elif kind=='cancelled':
                    from .notifications import emit
                    self.auto_timing_ready=False;emit(self,'cancelled','Обработка отменена.')
                elif kind == 'done':
                    if getattr(self,'run_stats',None):self.run_stats.close()
                    self.set_busy(False)
                    if self.plan is None and self.stage in ('analyze', 'render'):
                        self.review_summary.set('Анализ не завершён. Проверьте журнал и повторите.')
                    elif self.stage=='footage_review_required':
                        self.show_page('review');self.reviewtabs.select(self.events_page)
                    elif self.stage=='boundary_required':
                        if not getattr(self,'remote_render',False):
                            from .boundary_ui import open_boundaries
                            self.root.after_idle(lambda:open_boundaries(self,self.boundary_reason))
                    elif self.stage=='review_required':
                        self.show_page('review')
                        if not getattr(self,'remote_render',False):self.root.after_idle(self.open_speech_review)
                    elif self.stage == 'analyze':
                        self.show_page('review')
                    self.remote_render=False
                    if hasattr(self,'mini'):self.mini.process.event('done',None)
                    if self.stage=='goals':
                        from .notifications import continue_timing
                        continue_timing(self)
        except queue.Empty:
            pass
        if not self.busy and getattr(self,'live_request',None):
            job=self.live_preparation.status(self.live_request)
            if job['status']=='working':self.status.set(job.get('message','Подготовка предпросмотра…'))
            elif job['status'] in ('ready','error'):
                self.status.set('Живой предпросмотр готов. Откройте монтажную дорожку.' if job['status']=='ready' else 'Предпросмотр: '+job.get('message','ошибка подготовки'))
                self.live_request=None
        self.poll_id = self.root.after(100, self.poll)

    def preview(self):
        if self.result and Path(self.result).exists():
            try:
                open_file(self.result)
            except Exception as e:
                messagebox.showerror('Просмотр', str(e))

    def result_folder(self):
        if self.result:
            try:
                open_file(Path(self.result).parent)
            except Exception as e:
                messagebox.showerror('Папка результата', str(e))

    def close(self):
        if hasattr(self,'downloads') and self.downloads.running:
            if messagebox.askyesno('Идёт скачивание','Остановить скачивание? После остановки закройте окно повторно.'):self.downloads.cancel.set()
            return
        if self.busy:
            if messagebox.askyesno('Идёт обработка', 'Отменить обработку? После остановки можно закрыть окно.'):
                self.cancel.set()
            return
        if self.poll_id:
            self.root.after_cancel(self.poll_id)
        if hasattr(self,'mini'):self.mini.close()
        if hasattr(self,'live_preparation'):self.live_preparation.cancel.set()
        self.root.destroy()


def launch():
    root = tk.Tk()
    App(root)
    root.mainloop()






