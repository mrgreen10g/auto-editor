"""Exercise desktop state transitions on Windows, including old project files."""
import base64
import copy
import json
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch, Mock
import tkinter as tk
from tkinter import ttk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hockey_editor.gui import App
from hockey_editor.model import Project, Block, Clip, MatchSource, EventRequest, EventSelection
from hockey_editor.timeline import Plan, Line, Card
from hockey_editor.goals import source_signature, Candidate


def check():
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda *exc: errors.append(str(exc[1]))
    app = App(root)
    assert app.project.profile=='uz_football'
    assert len(root._app_icons)==4
    from hockey_editor import ui
    assert app.ui_style.lookup('Primary.TButton','foreground')=='#352733'
    for profile,sport in [('uz_football','football'),('uz_combat','combat'),('uz_hockey','hockey'),('ru_cs','cs')]:
        app.project.profile=profile;app.refresh();root.update()
        assert app.sport_badge.key==sport
    app.project=Project();app.refresh();root.update()
    root.geometry('1100x760');root.update();time.sleep(.15);root.update()
    root.geometry('1220x860');root.update();time.sleep(.15);root.update()
    assert not errors,errors
    from PIL import ImageGrab
    root.update()
    snap=ImageGrab.grab(bbox=(root.winfo_rootx(),root.winfo_rooty(),root.winfo_rootx()+root.winfo_width(),root.winfo_rooty()+root.winfo_height()))
    import io
    data=io.BytesIO();snap.convert('RGB').save(data,format='JPEG',quality=85)
    print('SKIN_PREVIEW_START');print(base64.b64encode(data.getvalue()).decode());print('SKIN_PREVIEW_END')
    # Both themes must update open secondary windows as well as future windows.
    from hockey_editor.theme_surfaces import toggle
    secondary=tk.Toplevel(root);secondary.geometry('460x220')
    frame=ttk.Frame(secondary,padding=12);frame.pack(fill='both',expand=True)
    label=ttk.Label(frame,text='Проверка оформления');label.pack()
    sample=ttk.Button(frame,text='Сохранить');sample.pack()
    native=tk.Text(frame,height=2);native.pack()
    root.update()
    toggle(app);root.update();time.sleep(.2);root.update()
    assert ui.ACTIVE_THEME=='peach'
    assert secondary.cget('background')==ui.BG
    assert native.cget('background')==ui.WHITE
    future=tk.Toplevel(root);future.geometry('200x100');root.update()
    assert future.cget('background')==ui.BG
    future.destroy()
    assert root.tk.call(str(root._surfaces.buttons[str(sample)][2][0]),'get',0,0)==tuple(int(ui.BG[i:i+2],16) for i in (1,3,5))
    snap=ImageGrab.grab(bbox=(root.winfo_rootx(),root.winfo_rooty(),root.winfo_rootx()+root.winfo_width(),root.winfo_rooty()+root.winfo_height()))
    data=io.BytesIO();snap.convert('RGB').save(data,format='JPEG',quality=85)
    print('PEACH_PREVIEW_START');print(base64.b64encode(data.getvalue()).decode());print('PEACH_PREVIEW_END')
    toggle(app);root.update();secondary.destroy();root.update()
    assert ui.ACTIVE_THEME=='dark'
    from check_keyboard import check as check_keyboard
    check_keyboard(root)

    from hockey_editor.notification_ui import show as notification_settings
    notification_window=notification_settings(app);root.update()
    assert notification_window.winfo_ismapped()
    notification_window.tk.call(notification_window.protocol('WM_DELETE_WINDOW'));root.update()
    from hockey_editor.local_ai_ui import show as ai_settings
    ai_window=ai_settings(app);root.update()
    ai_window.geometry('650x540');root.update()
    def descendants(widget):
        return [c for child in widget.winfo_children() for c in [child,*descendants(child)]]
    ai_buttons=[c for c in descendants(ai_window) if isinstance(c,ttk.Button)]
    assert len(ai_buttons)==4
    for button in ai_buttons:
        assert button.winfo_ismapped()
        assert button.winfo_rooty()+button.winfo_height()<=ai_window.winfo_rooty()+ai_window.winfo_height()
    ai_window.tk.call(ai_window.protocol('WM_DELETE_WINDOW'));root.update()
    saved_project=app.project
    app.project=Project(profile='uz_football')
    ai_window=ai_settings(app);root.update()
    ai_window.geometry('650x540');root.update()
    ai_buttons=[c for c in descendants(ai_window) if isinstance(c,ttk.Button)]
    assert len(ai_buttons)==6
    controls={str(button.cget('text')):button for button in ai_buttons}
    assert 'Пересобрать план ИИ' in controls
    controls['Посмотреть план ИИ'].invoke();root.update()
    report=next(child for child in ai_window.winfo_children() if isinstance(child,tk.Toplevel))
    assert report.winfo_ismapped()
    report.destroy();root.update()
    for button in ai_buttons:
        assert button.winfo_ismapped()
        assert button.winfo_rooty()+button.winfo_height()<=ai_window.winfo_rooty()+ai_window.winfo_height()
    ai_window.tk.call(ai_window.protocol('WM_DELETE_WINDOW'));root.update()
    previous_ai_plan=app.plan
    app.plan=Plan(0,5,[[0,5]],[Line('Test',0,4,recognized='Test')],[],[],[],5)
    ai_window=ai_settings(app);root.update()
    controls={str(c.cget('text')):c for c in descendants(ai_window) if isinstance(c,ttk.Button)}
    assert 'Получить рекомендации' in controls and 'Пересобрать план ИИ' not in controls
    with patch('hockey_editor.football_advice.read_advice',return_value='Test advice'):
        controls['Посмотреть план ИИ'].invoke();root.update()
    report=next(child for child in ai_window.winfo_children() if isinstance(child,tk.Toplevel))
    assert any('Test advice' in c.get('1.0','end') for c in descendants(report) if isinstance(c,tk.Text))
    report.destroy()
    ai_window.tk.call(ai_window.protocol('WM_DELETE_WINDOW'));root.update()
    # Opt-in only. A trimmed timeline keeps its existing history and no
    # baseline is recreated, including after applying just one selected card.
    from hockey_editor.timeline_ui import TimelineEditor
    words="Jamoa himoyasida xatolar bor."
    block=Block('Atlas — Meridian',language='uz',sport='football')
    app.project=Project(profile='uz_football',blocks=[block])
    line=Line(words,0,4,recognized=words)
    line.direction=dict(role='analysis',requested='side',reason='speech')
    app.plan=Plan(0,5,[[0,5]],[line],[],[],[],5,
                  sections=[dict(kind='analysis',title=block.title,block_id=block.uid,start=0,end=5,line_start=0,line_count=1)])
    with patch.object(TimelineEditor,'build_preview'):
        topics=TimelineEditor(app)
        topics.window.geometry('920x650');root.update()
        buttons={str(b.cget('text')):b for b in topics.buttons}
        for name in ('Плашки ИИ','Применить к проекту'):
            assert buttons[name].winfo_ismapped()
        buttons['Плашки ИИ'].invoke();root.update()
        picker=next(c for c in topics.window.winfo_children() if isinstance(c,tk.Toplevel))
        listing=next(c for c in descendants(picker) if isinstance(c,tk.Listbox))
        assert listing.size()==1 and 'Himoyadagi xatolar' in listing.get(0)
        listing.selection_set(0);listing.event_generate('<<ListboxSelect>>');root.update()
        next(c for c in descendants(picker) if isinstance(c,ttk.Button) and c.cget('text')=='Добавить выбранные').invoke()
        assert len(topics.plan.cards)==1 and not app.plan.cards and not topics.plan.edit_baseline
        topics.undo();assert not topics.plan.cards
        topics.redo();assert len(topics.plan.cards)==1
        with patch('hockey_editor.timeline_ui.messagebox.askyesnocancel',return_value=False):
            topics.close()
    app.plan=previous_ai_plan
    app.project=saved_project
    def select_profile(profile):
        from hockey_editor.profiles import PROFILES
        language='uz' if profile.startswith('uz_') else 'ru'
        from hockey_editor.profiles import SPEAKER_GROUPS,group_for,group_profiles
        group=group_for(profile)
        app.speakerbox.current([key for key,_ in SPEAKER_GROUPS].index(group))
        app.profile_choices=group_profiles(group)
        app.profilebox['values']=[label for _,label in app.profile_choices]
        app.profilebox.current([key for key,_ in app.profile_choices].index(profile))
    # Actor selection survives refresh even when the underlying UZ format is unchanged.
    from hockey_editor.profiles import SPEAKER_GROUPS
    for group in ('said_long','said_shorts','uz_long'):
        app.speakerbox.current([key for key,_ in SPEAKER_GROUPS].index(group))
        app.switch_speaker();root.update();app.refresh();root.update()
        assert app.project.presenter==('said' if group.startswith('said_') else 'sardor')
        assert app.speakerbox.get()==dict(SPEAKER_GROUPS)[group]
    app.project=Project();app.refresh()
    out = ROOT / 'build'
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='hockey-ui-') as tmp:
        tmp = Path(tmp)
        host, clip = tmp / 'presenter.mp4', tmp / 'goal.mp4'
        host.touch()
        clip.touch()
        project = Project(host=str(host), blocks=[Block(title='Тестовый разбор', script='Начинаем разбор матча. Команда выходит вперёд 2:1. Теперь посмотрим статистику бросков.', clips=[Clip(str(clip), '2:1')])])
        path = tmp / 'project.hockeyproj'
        project.version = 1
        project.save(path)
        with patch('hockey_editor.gui.filedialog.askopenfilename', return_value=str(path)):
            app.load()
        root.update()
        app.collect()
        assert app.project.version == 7 and app.project.settings.zoom_max == 1.2
        assert app.project.settings.denoise and app.project.blocks[0].clips[0].phrase == '2:1'
        assert app.page == 'materials' and 'Разборов: 1' in app.readiness.get()
        initial_script = app.project.blocks[0].script
        app.add_block()
        app.title.set('Второй разбор')
        app.script.insert('1.0', 'Другой текст сценария для проверки переключения между разборами.')
        root.update()
        app.blockbox.current(0)
        app.switch_block()
        app.collect()
        assert app.project.blocks[0].script == initial_script
        assert app.project.blocks[1].title == 'Второй разбор'
        assert app.scope.get()=='Все разборы'
        first_id=app.project.blocks[0].uid
        app.move_block(1);assert app.project.blocks[1].uid==first_id
        app.move_block(-1);assert app.project.blocks[0].uid==first_id
        app.scope.set('Текущий разбор');app.collect()
        # Use an explicit plan only to exercise the UI controller; media tests cover real exports.
        plan = Plan(0, 12, [(0, 12)], [Line('Начинаем разбор матча.', 0, 3), Line('Команда выходит вперёд 2:1.', 3, 7), Line('Теперь посмотрим статистику бросков.', 7, 12, 1.0)], [], [Card(7, 12, 'СТАТИСТИКА', 'Броски: 32 — 36', 2)], [], 12)
        app.display_plan(plan)
        app.linetable.selection_set('2')
        with patch('hockey_editor.gui.simpledialog.askstring', return_value='Броски: 30 — 35') as ask:
            app.edit_card()
            assert ask.call_args.kwargs['initialvalue'] == 'Броски: 32 — 36'
        assert app.project.blocks[0].card_overrides['2'] == 'Броски: 30 — 35'
        app.show_page('review')
        app.primary.invoke()
        assert app.page == 'export'
        app.show_page('settings')
        app.noise.set('Мягко')
        root.update()
        assert app.plan is None and not app.linetable.get_children()
        app.collect()
        assert app.project.settings.noise_reduction == 6
        app.set_busy(True)
        app.set_busy(True)
        assert all(str(w.cget('state')) == 'disabled' for w in app.controls)
        app.show_page('downloads')
        root.update()
        assert app.pages['downloads'].winfo_viewable()
        before=len(app.downloads.rows);app.downloads.add();assert len(app.downloads.rows)==before+1
        for i,row in enumerate(app.downloads.rows):
            row['url'].set('https://www.youtube.com/watch?v=abcdefghijk');row['name'].set('queued-'+str(i));row['folder'].set(str(tmp))
        def fake_download(item,path,update,cancel):
            update(received=5,size=10,message='50%');path.write_bytes(b'test-video')
        with patch('hockey_editor.download_ui.youtube_download',side_effect=fake_download):
            app.downloads.start();deadline=time.monotonic()+10
            while app.downloads.running and time.monotonic()<deadline:root.update();time.sleep(.02)
        assert len(app.downloads.rows)==1
        assert all(app.downloads.rows[0][k].get()=='' for k in ('url','name','folder'))
        assert all(not w.winfo_ismapped() for w in app.project_header_widgets)
        assert not app.heading.winfo_ismapped()
        title=app.downloads.rows[0]['widgets'][1]
        root.clipboard_clear();root.clipboard_append('Team\nA\t—\u200b Team\u202e B')
        title.focus_force();title.event_generate('<<Paste>>');root.update()
        assert title.get()=='Team A — Team B',repr(title.get())
        title.delete(0,'end');title.insert(0,'ABC');title.icursor(1)
        root.clipboard_clear();root.clipboard_append('X\nY')
        title.event_generate('<<Paste>>');root.update()
        assert title.get()=='AX YBC',repr(title.get())
        title.delete(0,'end')
        for _ in range(6):app.downloads.add()
        root.update();y=app.downloads.add_button.winfo_rooty()
        app.downloads.scroller.canvas.yview_moveto(1);root.update()
        assert app.downloads.add_button.winfo_rooty()==y and app.downloads.add_button.winfo_viewable()
        for row in app.downloads.rows[1:]:app.downloads.remove(row)
        app.downloads.remove(app.downloads.rows[0]);assert len(app.downloads.rows)==1
        assert app.busy and (tmp/'queued-0.mp4').read_bytes()==b'test-video'
        app.show_page('settings');root.update()
        assert not app.services_panel.winfo_ismapped()
        app.services_toggle.invoke();root.update();assert app.services_panel.winfo_ismapped()
        app.services_toggle.invoke();root.update();assert not app.services_panel.winfo_ismapped()
        assert app.downloads_nav.winfo_rooty()<app.settings_nav.winfo_rooty()
        app.show_page('materials');root.update()
        assert all(w.winfo_ismapped() for w in app.project_header_widgets)
        app.set_busy(False)
        assert str(app.blockbox.cget('state')) == 'readonly'
        assert str(app.script.cget('state')) == 'normal'
        assert str(app.primary.cget('state')) == 'normal'
        # Exercise actual button -> worker -> queue -> review/export flow without rendering again.
        class FakeEngine:
            def __init__(self, project, *args):
                self.project = project
                assert project is not app.project
            def log(self,message):pass
            def check(self):pass
            def analyze(self):
                return copy.deepcopy(plan)
            def render(self, value, target):
                Path(target).touch()
                return Path(target)
        def drain():
            deadline = time.monotonic() + 5
            while app.busy and time.monotonic() < deadline:
                root.update()
                time.sleep(.02)
            assert not app.busy
            root.update()
        prepared=Mock();prepared.request.return_value='test-ready';prepared.status.return_value={'status':'ready'}
        with patch('hockey_editor.gui.Engine', FakeEngine), patch.object(app, 'cache_path', return_value=tmp / 'cache'), patch('hockey_editor.live_timeline.service',return_value=prepared), patch('hockey_editor.live_timeline.warm_sources'):
            app.start(False)
            drain()
            assert app.page == 'review' and app.plan is not None
            target = tmp / 'result.mp4'
            with patch('hockey_editor.gui.filedialog.asksaveasfilename', return_value=str(target)):
                app.start(True)
                drain()
            assert app.result == target and app.page == 'export'
            assert str(app.previewbutton.cget('state')) == 'normal'
            with patch('hockey_editor.gui.filedialog.asksaveasfilename',side_effect=AssertionError('remote dialog')):
                app.start(False,remote=True);drain()
                assert app.plan is not None
                assert app.mini.process.job['status']=='completed',app.mini.process.job
                app.mini.export.start(dict(revision=app.mini.revision(),request='mobile-gui-export',folder=str(tmp),name='mobile-gui.mp4'))
                drain()
                assert app.mini.export.job['status']=='completed'
                assert (tmp/'mobile-gui.mp4').is_file()
        app.script.insert('end', '\nЕщё одна фраза.')
        root.update()
        assert app.plan is None and app.result is None
        assert str(app.previewbutton.cget('state')) == 'disabled'
        # Multiple sources and the scan-result queue must preserve source identity.
        first = MatchSource(str(clip), 'СКА', 'Лада', 'Тест 1')
        second = MatchSource(str(host), 'СКА', 'Динамо', 'Тест 2')
        app.project.matches = [first, second]
        app.project.blocks[0].match_ids = [first.id, second.id]
        event = EventRequest(first.id, 'Команда выходит вперёд 2:1.', score=[2, 1],
                             selection=EventSelection('test', 2, 8, 5, source_signature(first)))
        app.refresh()
        assert len(app.matchtable.get_children()) == 2
        app.handle_match_job('goals', ([event], {}, []))
        assert 'Проверить' in app.primary.cget('text')
        assert len(app.eventtable.get_children()) == 1
        app.eventtable.selection_set('0')
        app.scans[first.id] = {'signature': source_signature(first), 'duration': 12,
                              'candidates': [vars(Candidate('test', [2,1], [1,1], 6, 1, 9, .7))]}
        app.edit_event()
        root.update()
        dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
        assert len(dialogs) == 1
        def descendants(widget):
            return [child for w in widget.winfo_children() for child in [w, *descendants(w)]]
        fields = [w.get() for w in descendants(dialogs[0]) if w.winfo_class() == 'TEntry']
        assert fields == ['00:02.00', '00:08.00', '00:05.00'], fields
        dialogs[0].destroy()
        app.skip_event()
        assert event.skipped
        app.project.blocks[1].match_ids = [first.id]
        assert app.project.blocks[1].match_ids[0] == app.project.blocks[0].match_ids[0]
        saved = tmp / 'v2.hockeyproj'
        app.project.save(saved)
        restored = Project.load(saved)
        assert len(restored.matches) == 2 and restored.blocks[0].events[0].skipped
        # Real timeline editing, rendered audiovisual preview, and retained export plan.
        from hockey_editor.timeline_ui import TimelineEditor
        from hockey_editor.timeline import Insert
        from hockey_editor.editing import saved_plan
        from hockey_editor.media import run
        run(['-y','-f','lavfi','-i','color=c=blue:s=320x180:r=30:d=12','-f','lavfi','-i','sine=f=220:r=16000:d=12',
             '-t','12','-c:v','libx264','-c:a','aac',host])
        run(['-y','-f','lavfi','-i','color=c=red:s=320x180:r=30:d=8','-c:v','libx264',clip])
        app.project=Project(host=str(host),blocks=[Block(title='СКА — Лада',script='Текст для проверки редактирования дорожки и предпросмотра.')])
        app.index=0;app.refresh()
        edited_plan=Plan(0,12,[(0,12)],[Line('Текст',0,12)],
            [Insert(str(clip),6,9,1,'Игра',source_min=.5,source_max=7)],
            [Card(0,5,'РАЗБОР МАТЧА','СКА — Лада'),Card(9,12,'ПРОГНОЗ','Лада\nФора (+2)')],[],12,0)
        app.display_plan(edited_plan);editor=TimelineEditor(app);root.update()
        def wait_preview():
            deadline=time.monotonic()+120
            while editor.preparing and time.monotonic()<deadline:root.update();time.sleep(.03)
            assert editor.preview_current,editor.status.get()

        assert editor.canvas.winfo_height()>=230
        assert editor.canvas.winfo_rooty()+editor.canvas.winfo_height()<editor.window.winfo_rooty()+editor.window.winfo_height()-25
        for widget in (editor.apply_button,editor.replace_button,editor.play_button,editor.seekbar):
            assert widget.winfo_ismapped()
            assert widget.winfo_rooty()+widget.winfo_height()<=editor.canvas.winfo_rooty()
        editor.select(('insert',0))
        for (var,_),value in zip(editor.fields,('5.5','8.5','1.5')):var.set(value)
        editor.edit();assert editor.plan.inserts[0].start==5.5
        editor.undo();assert editor.plan.inserts[0].start==6
        editor.redo();assert editor.plan.inserts[0].start==5.5
        editor.select(('card',1));editor.text.delete('1.0','end');editor.text.insert('1.0','Лада +2');editor.edit()
        editor.apply();assert saved_plan(app.project,0).cards[1].text=='Лада +2'
        with patch.object(app,'cache_path',return_value=tmp/'editor-cache'):
            editor.build_preview()
            deadline=time.monotonic()+120
            while (editor.busy or editor.preparing) and time.monotonic()<deadline:root.update();time.sleep(.03)
        assert not editor.busy and editor.preview_current,editor.status.get()
        editor.player.seek(1,True)
        deadline=time.monotonic()+8
        while editor.player.position<1.5 and time.monotonic()<deadline:root.update();time.sleep(.03)
        assert editor.player.image is not None and editor.player.position>=1.5
        editor.player.stop()
        editor.select(('card',1));editor.text.delete('1.0','end');editor.text.insert('1.0','Лада +2 · обновлено');editor.edit();wait_preview()
        editor.geometry_fields['offset_x'][0].set('35');editor.geometry_fields['scale'][0].set('0.8')
        editor.preview_card_edit();deadline=time.monotonic()+.4
        while time.monotonic()<deadline:root.update();time.sleep(.02)
        assert editor.live_plan.cards[1].offset_x==35 and editor.plan.cards[1].offset_x==0
        editor.edit();wait_preview();assert editor.plan.cards[1].scale==.8
        assert editor.preview_current  # text updates over the existing video
        before=editor.player.path
        editor.seek(7);editor.toggle_preview();root.update()
        assert editor.player.playing and editor.player.path==before
        editor.player.stop()
        paused_position=editor.player.position
        scale=editor.scale;editor.zoom(2);assert editor.scale>scale
        editor.fit_timeline();assert editor.offset+editor.plan.duration*editor.scale+25<=editor.canvas.winfo_width()+1
        snapshot=copy.deepcopy(editor.plan);depth=len(editor.history.undo_stack)
        editor.change(snapshot);assert editor.preview_current and len(editor.history.undo_stack)==depth
        changed=copy.deepcopy(editor.plan);changed.inserts[0].start+=.2
        editor.change(changed);assert not editor.preview_current
        editor.undo();wait_preview();assert editor.preview_current
        with patch.object(app,'cache_path',return_value=tmp/'editor-cache'):
            editor.build_preview()
            deadline=time.monotonic()+120
            while (editor.busy or editor.preparing) and time.monotonic()<deadline:root.update();time.sleep(.03)
        assert editor.preview_current and abs(editor.player.position-paused_position)<.04,(editor.status.get(),paused_position,editor.player.position)
        editor.apply();editor.scrub_start();editor.seekvar.set(3.25);editor.scrub_end();editor.toggle_preview()
        deadline=time.monotonic()+8
        while editor.player.position<3.5 and time.monotonic()<deadline:root.update();time.sleep(.03)
        assert 3.5<=editor.player.position<5,editor.player.position
        editor.player.stop()
        from PIL import ImageGrab
        bounds=(editor.window.winfo_rootx(),editor.window.winfo_rooty(),editor.window.winfo_rootx()+editor.window.winfo_width(),editor.window.winfo_rooty()+editor.window.winfo_height())
        ImageGrab.grab(bbox=bounds).convert('RGB').save(out/'gui-timeline.jpg',quality=80)
        data=base64.b64encode((out/'gui-timeline.jpg').read_bytes()).decode()
        print('TIMELINE_PREVIEW_START')
        for offset in range(0,len(data),4000):print(data[offset:offset+4000])
        print('TIMELINE_PREVIEW_END')
        editor.close()
        file=tmp/'edited.hockeyproj';app.project.save(file)
        loaded=Project.load(file);assert saved_plan(loaded,0).inserts[0].start==5.5
        # Shared episode editor, section navigation and local edit persistence.
        from hockey_editor.episode import combine,saved_episode
        app.project=Project(host=str(host),whole_episode=True,blocks=[
            Block(title='СКА — Лада',script='Текст первого разбора для проверки общего выпуска.'),
            Block(title='ЦСКА — Торпедо',script='Текст второго разбора для проверки общего выпуска.')])
        app.index=0;app.refresh()
        first_plan=Plan(0,6,[(0,6)],[Line('Первый',0,6)],[],[Card(0,3,'РАЗБОР МАТЧА','СКА — Лада',0)],[],6,0)
        second_plan=Plan(6,12,[(0,6)],[Line('Второй',0,6)],[],[Card(2,6,'ПРОГНОЗ','Торпедо +1,5',0)],[],6,0)
        combined=combine(app.project,[first_plan,second_plan]);app.display_plan(combined)
        app.linetable.selection_set('1')
        with patch('hockey_editor.gui.simpledialog.askstring',return_value='Торпедо +2'):app.edit_card()
        assert app.project.blocks[1].card_overrides['0']=='Торпедо +2'
        assert not app.project.blocks[0].card_overrides
        editor=TimelineEditor(app);root.update();editor.sectionbox.current(1);editor.jump_section()
        assert editor.cursor==6
        with patch.object(app,'cache_path',return_value=tmp/'episode-cache'):
            editor.build_preview();deadline=time.monotonic()+120
            while (editor.busy or editor.preparing) and time.monotonic()<deadline:root.update();time.sleep(.03)
        assert editor.preview_current,editor.status.get()
        from types import SimpleNamespace
        from hockey_editor.timeline_tools import speech_clips
        editor.fit_timeline();editor.tool.set('razor')
        def host_click(t):
            editor.down(SimpleNamespace(x=editor.offset+t*editor.scale-editor.canvas.canvasx(0),y=editor.host_y+25-editor.canvas.canvasy(0)))
        host_click(5);host_click(7)
        assert speech_clips(editor.plan)==[(0,5),(5,7),(7,12)]
        editor.tool.set('cursor');host_click(6);assert editor.selected==('host',1)
        editor.delete();assert editor.plan.duration==10 and editor.plan.video_cuts==[5]
        editor.undo();editor.undo();editor.undo();wait_preview()
        assert editor.plan.duration==12 and not editor.plan.video_cuts
        editor.apply();editor.close();assert len(saved_episode(app.project).sections)==2
        app.project.save(tmp/'episode.hockeyproj')
        assert len(saved_episode(Project.load(tmp/'episode.hockeyproj')).sections)==2
        # Global navigation and all-block event rows retain their true owner.
        first=MatchSource(str(clip),'СКА','Лада');second=MatchSource(str(host),'ЦСКА','Торпедо')
        app.project.matches=[first,second]
        event_a=EventRequest(first.id,'Первый эпизод',kind='play',selection=EventSelection('a',1,6,4,source_signature(first),True))
        event_b=EventRequest(second.id,'Второй эпизод',kind='play',selection=EventSelection('b',1,6,4,source_signature(second),True))
        for block,source,event in zip(app.project.blocks,[first,second],[event_a,event_b]):
            block.match_ids=[source.id];block.events=[event]
        app.refresh();app.display_plan(combined);app.show_page('review');app.reviewtabs.select(app.events_page)
        root.update();assert len(app.eventtable.get_children())==2
        app.eventtable.selection_set(app.event_row_id(1,0))
        assert app.selected_event() is event_b and app.selected_event_block() is app.project.blocks[1]
        app.scans[second.id]={'signature':source_signature(second),'candidates':[vars(Candidate('b',None,None,4,1,6,.9,kind='play'))]}
        app.edit_event();root.update()
        dialogs=[w for w in root.winfo_children() if isinstance(w,tk.Toplevel)]
        assert len(dialogs)==1
        combo=next(w for w in descendants(dialogs[0]) if w.winfo_class()=='TCombobox')
        assert len(combo.cget('values'))==1 and 'ЦСКА' in combo.get(),combo.get()
        next(w for w in descendants(dialogs[0]) if w.winfo_class()=='TButton' and w.cget('text')=='Использовать эпизод').invoke()
        assert app.project.blocks[0].events[0] is event_a and app.project.blocks[1].events[0].source_id==second.id
        app.display_plan(combined)
        for page in ('materials','review','settings','export'):
            app.show_page(page);app.reviewtabs.select(app.events_page)
            app.blockbox.current(1);app.switch_block();root.update()
            assert app.page==page and app.plan is not None and len(app.plan.sections)==2
            assert app.reviewtabs.select()==str(app.events_page)
            assert len(app.eventtable.get_children())==2
            for widget in (app.blockbox,app.scopebox):assert widget.winfo_ismapped()
            app.blockbox.current(0);app.switch_block()
        app.show_page('settings');assert len(app.logo_tabs.tabs())==2
        from PIL import Image
        logo=tmp/'team-logo.png';Image.new('RGB',(32,32),'red').save(logo)
        app.logo_tabs.select(1)
        with patch('hockey_editor.gui.filedialog.askopenfilename',return_value=str(logo)):
            app.choose_logo(1,app.logo_indices[1])
        assert app.project.team_logos['Торпедо']==str(logo) and 'Лада' not in app.project.team_logos
        app.clear_logo(1,app.logo_indices[1]);assert 'Торпедо' not in app.project.team_logos
        app.scope.set('Текущий разбор');root.update();assert len(app.eventtable.get_children())==1
        app.scope.set('Все разборы');root.update();assert len(app.eventtable.get_children())==2
        app.collect()
        # Small source timeline: real thumbnails, preview and draggable bounds.
        from hockey_editor.trim_ui import TrimDialog
        trimmed=[]
        trim=TrimDialog(root,str(clip),.5,7.5,1,7,6,lambda *v:trimmed.append(v))
        deadline=time.monotonic()+40
        while not trim.ready and time.monotonic()<deadline:root.update();time.sleep(.03)
        assert trim.ready,trim.status.get()
        trim.set_boundary('start',2);trim.set_boundary('end',6.5);trim.set_boundary('event',6.2)
        assert trim.values[0].get()=='00:02.00';trim.apply()
        assert trimmed==[(2,6.5,6.2)]
        # Multiple host sources and full-video dialog must save and survive reopening.
        previous=copy.deepcopy(app.project)
        app.edit_hosts();root.update()
        dialog=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
        with patch('hockey_editor.episode_ui.filedialog.askopenfilenames',return_value=[str(clip)]):
            next(w for w in descendants(dialog) if w.winfo_class()=='TButton' and w.cget('text')=='+ Добавить части').invoke()
        next(w for w in descendants(dialog) if w.winfo_class()=='TButton' and w.cget('text')=='Сохранить порядок').invoke()
        assert [Path(v).resolve() for v in app.project.host_paths()]==[host.resolve(),clip.resolve()]
        app.edit_framing();root.update()
        app.framing_fields['intro'].insert('1.0','Всем привет! Сегодня разбираем две встречи и начинаем выпуск.')
        app.framing_fields['outro'].insert('1.0','Итак, подведём итоги. Всем удачи и до встречи в следующем разборе!')
        for var in app.framing_assets.values():var.set(str(clip))
        app.framing_enabled.set(True)
        with patch('hockey_editor.episode_ui.kit_path',return_value=tmp/'kit.json'):app.apply_framing()
        root.update();assert app.project.full_video and app.project.whole_episode
        app.project.save(tmp/'full.hockeyproj')
        loaded=Project.load(tmp/'full.hockeyproj');assert loaded.hosts==[str(host.resolve()),str(clip.resolve())] and loaded.full_video
        assert loaded.assets['telegram']==str(clip.resolve()) and 'Всем привет' in loaded.intro.script
        app.edit_framing();root.update();assert 'Всем привет' in app.framing_fields['intro'].get('1.0','end');app.framing_window.destroy()
        app.project=previous;app.index=0;app.invalidate();app.refresh()
        # Add and reopen five RU analyses; logo controls must address the fifth.
        five_previous=copy.deepcopy(app.project)
        app.project=Project(host=str(host));app.index=0;app.scope.set('Все разборы');app.invalidate();app.refresh()
        for _ in range(4):app.add_block()
        titles=['Сибирь — Нефтехимик','Металлург — Спартак','Салават Юлаев — Ак Барс','Лада — Барыс','Сочи — ЦСКА']
        for b,title in zip(app.project.blocks,titles):b.title=title
        app.refresh();app.show_page('settings');root.update()
        assert len(app.logo_tabs.tabs())==5 and len(app.logo_select['values'])==5
        app.logo_select.current(4);app.logo_select.event_generate('<<ComboboxSelected>>');root.update()
        assert app.logo_tabs.select()==str(app.logo_frames[4])
        with patch.object(app,'choose_logo') as choose:
            next(w for w in descendants(app.logo_frames[4]) if w.winfo_class()=='TButton' and w.cget('text')=='Выбрать логотип').invoke()
            choose.assert_called_once_with(0,4)
        app.project.save(tmp/'five.hockeyproj');app.project=Project.load(tmp/'five.hockeyproj');app.refresh();root.update()
        assert len(app.project.blocks)==5 and app.project.blocks[-1].title=='Сочи — ЦСКА'
        app.project=five_previous;app.index=0;app.invalidate();app.refresh()
        # Screenshots contain synthetic data only, never user files or scripts.
        root.geometry(f'{min(1220, root.winfo_screenwidth()-60)}x{min(860, root.winfo_screenheight()-100)}+20+20')
        app.show_page('materials')
        root.update()
        from PIL import ImageGrab
        for key in ('materials', 'review', 'settings'):
            if key == 'review':
                app.display_plan(combined)
            app.show_page(key)
            root.update()
            root.lift()
            time.sleep(.15)
            bounds = (root.winfo_rootx(), root.winfo_rooty(), root.winfo_rootx() + root.winfo_width(), root.winfo_rooty() + root.winfo_height())
            ImageGrab.grab(bbox=bounds).convert('RGB').save(out / f'gui-{key}.jpg', quality=80)
        data = base64.b64encode((out / 'gui-materials.jpg').read_bytes()).decode()
        print('GUI_PREVIEW_START')
        for i in range(0, len(data), 4000): print(data[i:i+4000])
        print('GUI_PREVIEW_END')
        root.geometry('960x640')
        for key in ('materials', 'review', 'export', 'settings'):
            app.show_page(key)
            root.update()
            if key=='export':
                assert app.statsbutton.cget('text')=='Статистика'
                app.statsbutton.invoke();root.update()
                window=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel) and w.title()=='Статистика выпуска')
                assert window.winfo_ismapped()
                window.destroy();root.update()
            for widget in (app.primary, app.cancelbutton, app.heading, app.blockbox, app.scopebox):
                assert widget.winfo_ismapped(), (key, str(widget), root.geometry())
                assert widget.winfo_rootx() + widget.winfo_width() <= root.winfo_rootx() + root.winfo_width() + 1
                assert widget.winfo_rooty() + widget.winfo_height() <= root.winfo_rooty() + root.winfo_height() + 1
        select_profile('uz_football')
        with patch('hockey_editor.profiles.kit_path',return_value=tmp/'uz-kit.json'):app.switch_profile()
        root.update();assert app.project.profile=='uz_football' and not app.project.assets
        assert all(b.language=='uz' for b in [app.project.intro,*app.project.blocks,app.project.outro])
        assert app.find_events_button.cget('text')=='Найти игровые вставки'
        assert not app.score_region_button.winfo_ismapped()
        assert app.profilebox.winfo_ismapped()
        app.edit_framing();root.update();assert app.framing_times is not None
        app.framing_times.insert('1.0','00:02 00:30 Начало\n00:31 01:30 Первый\n01:31 02:30 Второй\n02:31 03:00 Итоги')
        for var in app.framing_assets.values():var.set(str(clip))
        with patch('hockey_editor.episode_ui.kit_path',return_value=tmp/'uz-kit.json'):app.apply_framing()
        root.update();assert '00:31 01:30' in app.project.recording_times
        app.edit_framing();root.update();assert '00:31 01:30' in app.framing_times.get('1.0','end');app.framing_window.destroy()
        app.project.save(tmp/'uz.hockeyproj');assert Project.load(tmp/'uz.hockeyproj').profile=='uz_football'
        select_profile('ru_hockey')
        with patch('hockey_editor.profiles.kit_path',return_value=tmp/'ru-kit.json'):app.switch_profile()
        root.update();assert app.project.profile=='ru_hockey'
        assert app.find_events_button.cget('text')=='Найти голы'
        # Russian Shorts share portrait output while retaining Russian analysis.
        select_profile('ru_hockey_shorts')
        with patch('hockey_editor.profiles.kit_path',return_value=tmp/'ru-short-kit.json'):app.switch_profile()
        root.update();app.collect()
        assert app.project.profile=='ru_hockey_shorts'
        app.effect_vars['subtitles'].set(True);app.collect();assert app.project.settings.subtitles
        app.effect_vars['subtitles'].set(False);app.collect();assert not app.project.settings.subtitles
        assert app.project.settings.width<app.project.settings.height
        assert all(b.language=='ru' for b in [app.project.intro,*app.project.blocks,app.project.outro])
        app.edit_framing();root.update()
        app.framing_fields['intro'].delete('1.0','end');app.framing_fields['outro'].delete('1.0','end')
        with patch('hockey_editor.episode_ui.kit_path',return_value=tmp/'ru-short-kit.json'):app.apply_framing()
        root.update();assert not app.project.intro.script and not app.project.outro.script
        app.project.save(tmp/'ru-shorts.hockeyproj')
        assert Project.load(tmp/'ru-shorts.hockeyproj').profile=='ru_hockey_shorts'
        # Both new templates are selectable and use the correct source controls.
        for profile,sport in [('ru_football_shorts','football'),('uz_combat_shorts','combat'),('ru_combat','combat'),('ru_combat_shorts','combat')]:
            select_profile(profile)
            with patch('hockey_editor.profiles.kit_path',return_value=tmp/(profile+'.json')):app.switch_profile()
            root.update();app.collect()
            assert app.project.profile==profile and (app.project.settings.width<app.project.settings.height)==profile.endswith('_shorts')
            assert all(b.sport==sport for b in [app.project.intro,*app.project.blocks,app.project.outro])
            if sport=='combat':
                assert not app.logos_panel.winfo_manager()
                assert app.find_events_button.cget('text')=='Найти эпизоды боя'
            app.project.save(tmp/(profile+'.hockeyproj'))
            assert Project.load(tmp/(profile+'.hockeyproj')).profile==profile
        # Review queue: edit timing/text, delete/undo and persist without another ASR run.
        from hockey_editor.review import attach,pending
        from hockey_editor.review_ui import ReviewDialog
        app.project=Project(host=str(host),blocks=[Block(title='Тест',script='Мой прогноз — победа команды. Спасибо за просмотр.')])
        app.index=0
        review_plan=Plan(0,12,[(0,12)],[Line('Мой прогноз — победа команды.',0,5,1,'Неуверенная речь','победа команды'),Line('Спасибо.',5,12)],[],[Card(0,5,'ПРОГНОЗ','Победа',0)],[],12)
        attach(review_plan,app.project.blocks[0],app.project)
        app.display_plan(review_plan)
        dialog=ReviewDialog(root,app.project,app.plan,tmp,app.display_plan);root.update()
        assert 200<=dialog.panes.sashpos(0)<=dialog.panes.winfo_width()-240
        # Phone RDP / short desktop: action buttons must never be below the window.
        button_style=ttk.Style(root);original_button_font=button_style.lookup('TButton','font')
        for size in ('1120x600','850x480','640x480','640x400'):
            if size=='640x400':button_style.configure('TButton',font=('Segoe UI',14))
            dialog.window.geometry(size);root.update()
            for button in dialog.action_buttons:
                assert button.winfo_ismapped(),(size,button.cget('text'))
                x=button.winfo_rootx()-dialog.window.winfo_rootx()
                y=button.winfo_rooty()-dialog.window.winfo_rooty()
                assert 0<=x and x+button.winfo_width()<=dialog.window.winfo_width(),(size,'horizontal',x)
                assert 0<=y and y+button.winfo_height()<=dialog.window.winfo_height(),(size,'vertical',y)
            dialog.details.canvas.yview_moveto(1);root.update()
            assert dialog.details.canvas.yview()[1]>.99
            assert all(b.winfo_ismapped() for b in dialog.action_buttons)
        button_style.configure('TButton',font=original_button_font)
        dialog.window.geometry('850x480');root.update()
        assert len(pending(dialog.plan))==1
        dialog.start.set('00:01');dialog.end.set('00:04');dialog.text.delete('1.0','end');dialog.text.insert('1.0','Победа команды')
        dialog.action_buttons[0].invoke();root.update();assert not pending(app.plan)
        assert app.plan.cards[0].start==1 and app.plan.cards[0].text=='Победа команды'
        dialog.show_all.set(True);dialog.refresh();root.update()
        dialog.action_buttons[1].invoke();root.update();assert not app.plan.cards
        dialog.action_buttons[3].invoke();root.update();assert app.plan.cards
        dialog.close();root.update()
        # Translation is a read-only snapshot of all three fields; no model download in UI CI.
        from hockey_editor.review_translation import show as translation_window
        before_translation=app.plan.to_dict()
        originals=('Salom, do‘stlar.','Arsenal hujum qiladi.','Total 2,5 dan kam.')
        translated=('Привет, друзья.','Арсенал атакует.','Тотал меньше 2,5.')
        with patch('hockey_editor.review_translation.installed',return_value=True),patch('hockey_editor.review_translation.translate',return_value=list(translated)):
            window=translation_window(root,originals,tmp)
            def descendants(widget):
                result=[]
                for child in widget.winfo_children():result.append(child);result.extend(descendants(child))
                return result
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                root.update()
                boxes=[v for v in descendants(window) if isinstance(v,tk.Text)]
                if len(boxes)==6 and boxes[-1].get('1.0','end').strip()==translated[-1]:break
                time.sleep(.05)
            assert len(boxes)==6
            assert [b.get('1.0','end').strip() for b in boxes]==[value for pair in zip(originals,translated) for value in pair]
            assert all(str(b.cget('state'))=='disabled' for b in boxes)
            assert app.plan.to_dict()==before_translation
            window.destroy();root.update()
        app.project.save(tmp/'review.hockeyproj')
        from hockey_editor.editing import saved_plan
        restored=saved_plan(Project.load(tmp/'review.hockeyproj'),0)
        assert restored and not pending(restored)
        # Unlimited Uzbek block creation must work through the actual UI too.
        app.project.profile='uz_football'
        for b in [app.project.intro,*app.project.blocks,app.project.outro]:b.language='uz'
        app.refresh()
        for _ in range(9):app.add_block()
        root.update();assert len(app.project.blocks)==10
        # Combat profile must not inherit football source limits or logo controls.
        select_profile('uz_combat')
        with patch('hockey_editor.profiles.kit_path',return_value=tmp/'combat-kit.json'):app.switch_profile()
        root.update();assert app.project.profile=='uz_combat'
        assert not app.logos_panel.winfo_manager()
        assert app.find_events_button.cget('text')=='Найти эпизоды боя'
        app.add_block();assert app.project.blocks[-1].sport=='combat'
        from hockey_editor.match_ui import SourceDialog
        source=MatchSource(str(host),'','',sport='combat')
        with patch.object(SourceDialog,'wait_window'):
            dialog=SourceDialog(root,source,['ALEKSANDR XALZOV','AZAMAT ESPAY'])
        dialog.filename.selection_range(0,5)
        assert dialog.filename.selection_present() and dialog.filename.get()==host.name
        dialog.fighter.set('ALEKSANDR XALZOV');assert dialog.validate()
        dialog.apply();assert dialog.result==['ALEKSANDR XALZOV','','']
        dialog.destroy();root.update()
        select_profile('ru_hockey')
        with patch('hockey_editor.profiles.kit_path',return_value=tmp/'ru-kit.json'):app.switch_profile()
        root.update();assert app.logos_panel.winfo_manager()
        # Shorts is a first-class portrait profile, including collection and saved projects.
        select_profile('uz_football_shorts')
        with patch('hockey_editor.profiles.kit_path',return_value=tmp/'shorts-kit.json'):app.switch_profile()
        root.update();app.collect()
        assert app.project.profile=='uz_football_shorts'
        assert (app.project.settings.width,app.project.settings.height)==(1080,1920)
        assert app.project.full_video and app.project.whole_episode
        app.project.save(tmp/'shorts.hockeyproj')
        assert Project.load(tmp/'shorts.hockeyproj').profile=='uz_football_shorts'
        select_profile('uz_hockey_shorts')
        with patch('hockey_editor.profiles.kit_path',return_value=tmp/'uz-hockey-shorts-kit.json'):app.switch_profile()
        root.update();app.collect()
        assert app.project.profile=='uz_hockey_shorts'
        assert (app.project.settings.width,app.project.settings.height)==(1080,1920)
        assert app.project.intro.language=='uz' and app.project.intro.sport=='hockey'
        app.project.save(tmp/'uz-hockey-shorts.hockeyproj')
        assert Project.load(tmp/'uz-hockey-shorts.hockeyproj').profile=='uz_hockey_shorts'
        select_profile('ru_hockey')
        with patch('hockey_editor.profiles.kit_path',return_value=tmp/'ru-kit.json'):app.switch_profile()
        app.collect();assert app.project.settings.width>app.project.settings.height
        select_profile('ru_football')
        with patch('hockey_editor.profiles.kit_path',return_value=tmp/'ru-football-kit.json'):app.switch_profile()
        root.update();app.collect()
        assert app.project.profile=='ru_football'
        assert all(b.language=='ru' and b.sport=='football' for b in app.project.blocks)
        assert app.speakerbox.get()=='Егор лонг'
        assert all(key.startswith('ru_') for key,_ in app.profile_choices)
        app.effect_vars['mirror_host'].set(True);app.collect()
        app.project.save(tmp/'mirrored-football.hockeyproj')
        assert Project.load(tmp/'mirrored-football.hockeyproj').settings.mirror_host
        for profile in ('ru_hockey_top5_shorts','ru_football_top5_shorts'):
            select_profile(profile)
            with patch('hockey_editor.profiles.kit_path',return_value=tmp/'top5-kit.json'):app.switch_profile()
            root.update();app.collect()
            assert app.project.profile==profile
            assert (app.project.settings.width,app.project.settings.height)==(1080,1920)
            assert app.project.full_video and app.project.whole_episode
            assert app.speakerbox.get()=='Егор шортс'
        select_profile('ru_hockey')
        with patch('hockey_editor.profiles.kit_path',return_value=tmp/'ru-kit.json'):app.switch_profile()
        # One-folder setup is reviewable and repeatable for different releases.
        release=tmp.resolve()/'release-one';release.mkdir()
        (release/'camera.MOV').touch()
        (release/'text.txt').write_text('Всем привет! Сегодня разбираем матч и переходим к разбору.\nАМУР — СПАРТАК\nАмур играет дома. Мой прогноз — тотал больше 4,5 шайб в матче.\nИтак, повторю выбор. Тотал больше. Подписывайтесь, до встречи!',encoding='utf-8')
        archive=release/'Амур — Спартак';archive.mkdir();(archive/'Амур - ЦСКА.mp4').touch()
        shorts=release/'shorts';shorts.mkdir();(shorts/'ignore.mp4').touch()
        previous=app.project.host
        with patch('hockey_editor.folder_ui.filedialog.askdirectory',return_value=str(release)):app.import_episode_folder()
        root.update();assert app.project.host==previous
        assert len(app.folder_import_draft.matches)==1
        app.folder_import_apply();root.update()
        assert app.project.host==str(release/'camera.MOV') and app.project.whole_episode
        assert app.project.matches[0].away=='ЦСКА' and app.project_path is None
        before=app.project.host
        with patch('hockey_editor.folder_ui.filedialog.askdirectory',return_value=str(release)):app.import_episode_folder()
        root.update();app.folder_import_window.destroy();assert app.project.host==before
        release2=tmp.resolve()/'release-two'
        import shutil
        shutil.copytree(release,release2)
        with patch('hockey_editor.folder_ui.filedialog.askdirectory',return_value=str(release2)):app.import_episode_folder()
        app.folder_import_apply();root.update();assert app.project.host==str(release2/'camera.MOV')
        # Numbered recordings are picked in numeric order directly in import.
        for name in ('10.mp4','2.mp4','1.mp4'):(release2/name).touch()
        with patch('hockey_editor.folder_ui.filedialog.askdirectory',return_value=str(release2)):app.import_episode_folder()
        root.update()
        assert [Path(r['path']).stem for r in app.folder_import_parts]==['1','2','10']
        plus=next(c for c in app.folder_import_window.winfo_children() if isinstance(c,ttk.Button) and c.cget('text').startswith('+'))
        plus.invoke();assert len(app.folder_import_parts)==4
        app.folder_import_window.destroy()
        # Permanent folder selection is inside the intro/outro dialog.
        materials=tmp.resolve()/'channel-assets';materials.mkdir()
        for name in ['Дисклеймер.mov','Telegram.mp4','Подписка.mov']:(materials/name).touch()
        app.edit_framing();root.update()
        with patch('hockey_editor.episode_ui.filedialog.askdirectory',return_value=str(materials)):app.choose_material_folder()
        assert app.framing_material_folder.get()==str(materials)
        assert Path(app.framing_assets['telegram'].get()).name=='Telegram.mp4'
        with patch('hockey_editor.episode_ui.kit_path',return_value=tmp/'folder-kit.json'):app.apply_framing()
        root.update();assert app.project.asset_folder==str(materials)
        from hockey_editor.material_folder import load_kit
        assert load_kit(tmp/'folder-kit.json')[0]==str(materials)
        app.project.save(tmp/'folder-project.hockeyproj')
        assert Project.load(tmp/'folder-project.hockeyproj').asset_folder==str(materials)
        # The portrait dialog stays responsive while detection is running.
        from hockey_editor.shorts_framing_ui import dialog as portrait_dialog
        from PIL import Image
        image=tmp/'portrait-source.jpg';Image.new('RGB',(640,360),'#203040').save(image)
        auto=dict(x=.5,y=.5,zoom=1.2,signature='gui-test',rotation=0,face_found=True)
        attempts=[0]
        def portrait_controls():
            attempts[0]+=1
            windows=[w for w in root.winfo_children() if isinstance(w,tk.Toplevel) and w.title().startswith('Кадрирование Shorts')]
            def walk(w):
                return [w]+[c for child in w.winfo_children() for c in walk(child)]
            for window in windows:
                children=walk(window)
                if any(hasattr(w,'photo') for w in children):
                    next(w for w in children if isinstance(w,ttk.Button) and w.cget('text')=='→').invoke()
                    next(w for w in children if isinstance(w,ttk.Button) and w.cget('text')=='Применить кадрирование').invoke()
                    return
                if attempts[0]>100:
                    errors.append('Portrait preview did not load');window.tk.call(window.protocol('WM_DELETE_WINDOW'));return
            root.after(100,portrait_controls)
        root.after(100,portrait_controls)
        with patch('hockey_editor.orientation.detect_rotation',return_value=0),patch('hockey_editor.shorts_framing.detect',return_value=(auto,image)):
            assert portrait_dialog(app,app.project.host)
        crop=app.project.host_framing[app.project.host]
        assert crop['approved'] and abs(crop['x']-.5)>.001
        assert not errors, errors
        app.close()
    (out / 'gui-check.json').write_text(json.dumps({'status': 'ok', 'checks': ['v1-project-compatibility', 'block-switching', 'card-editing', 'stale-plan-invalidation', 'busy-control-restoration', 'worker-queue-flow', 'compact-window-layout', 'multiple-source-review-flow', 'v2-project-roundtrip', 'review-retains-custom-trim','episode-editor-roundtrip','seek-after-edit-rebuild-save','source-visual-trim','persistent-block-navigation','all-block-events-own-source','per-block-logo-tabs','ordered-host-sources','full-video-dialog-roundtrip']}, indent=2), encoding='utf-8')
    print('Desktop workflow and layout checks passed.')


if __name__ == '__main__':
    import faulthandler
    faulthandler.dump_traceback_later(180,repeat=True)
    def unexpected_dialog(*args,**kwargs):raise AssertionError('Unexpected dialog: '+repr(args))
    with patch('tkinter.messagebox.showerror',side_effect=unexpected_dialog),patch('tkinter.messagebox.showinfo',side_effect=unexpected_dialog):
        check()
    faulthandler.cancel_dump_traceback_later()



