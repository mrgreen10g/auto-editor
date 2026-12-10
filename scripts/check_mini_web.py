"""Mobile browser -> authenticated HTTP -> editor transaction and real previews."""
import copy,json,sys,tempfile,threading,time,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from test_mini_app import app_fixture,signed,TOKEN,OWNER
from hockey_editor.mini_bridge import Bridge
from hockey_editor.mini_server import Gateway
from hockey_editor.media import run
from hockey_editor.model import MatchSource,EventRequest,EventSelection
from hockey_editor.goals import source_signature
from playwright.sync_api import sync_playwright,expect

def check():
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);app=app_fixture(root)
        app.project.blocks[0].script+=' В этом матче команда уверенно сыграла в атаке.'
        from hockey_editor.timeline import Insert
        app.plan.inserts=[Insert(app.project.host,2,3,0,'Тестовый игровой фрагмент')]
        run(['-y','-f','lavfi','-i','color=c=0x248875:s=640x360:r=24:d=8','-f','lavfi','-i','sine=frequency=440:duration=8','-c:v','libx264','-preset','ultrafast','-c:a','aac','-shortest',app.project.host])
        # Exercise the vertical compositor too, without changing the live project.
        from hockey_editor.mini_preview import snapshot,render
        from hockey_editor.media import probe
        portrait=copy.deepcopy(app.project);portrait.profile='uz_hockey_shorts'
        portrait.settings.width=720;portrait.settings.height=1280;portrait.blocks[0].language='uz'
        spec=snapshot(portrait,app.plan,0,app.plan.review_items[0],app.plan.cards[0],{})
        info=probe(render(spec,root,'portrait-context')['file'])
        assert (info['width'],info['height'])==(360,640) and info['audio']
        source=MatchSource(app.project.host,'СКА','Лада');app.project.matches=[source];block=app.project.blocks[0];block.match_ids=[source.id]
        block.events=[EventRequest(source.id,'Команда забила три гола.',selection=EventSelection('test',1,4,2,source_signature(source),False))]
        bridge=Bridge(app);gateway=Gateway(bridge,dict(token=TOKEN,chat_id=OWNER,mini_url='https://test.ts.net'),port=0)
        base='http://127.0.0.1:'+str(gateway.server.server_address[1]);gateway.config['mini_url']=base
        stop=threading.Event()
        def pump():
            while not stop.wait(.01):bridge.drain()
        thread=threading.Thread(target=pump,daemon=True);thread.start()
        try:
            with sync_playwright() as p:
                # Windows' bundled test Chromium lacks H.264/AAC. The runner's
                # stock Chrome exercises the same MP4 codecs used by phones.
                browser=p.chromium.launch(headless=True,**({'channel':'chrome'} if sys.platform=='win32' else {'executable_path':shutil.which('chromium')} if shutil.which('chromium') else {}))
                page=browser.new_page(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
                def click(selector):
                    page.locator('body[data-busy="false"]').wait_for(timeout=60000)
                    page.locator(selector).click()
                    page.locator('body[data-busy="false"]').wait_for(timeout=60000)
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                script='window.Telegram={WebApp:{initData:'+json.dumps(signed())+',ready(){},expand(){},isVersionAtLeast(){return true},disableVerticalSwipes(){window.swipesDisabled=true},requestFullscreen(){window.fullscreenRequested=true},onEvent(){}}};'
                page.route('https://telegram.org/js/telegram-web-app.js',lambda r:r.fulfill(content_type='text/javascript',body=script))
                page.goto(base+'?view=cards');page.locator('.item').first.wait_for();assert page.evaluate('swipesDisabled && fullscreenRequested')
                page.locator('#blockFilter').select_option(block.uid)
                page.locator('#typeFilter').select_option(label='Статистика')
                assert page.locator('#items .item').count()==1
                click('.item >> nth=0')
                page.locator('#approve').wait_for();box=page.locator('#approve').bounding_box();assert box['y']+box['height']<=844
                click('#context');page.locator('#video').wait_for(state='visible',timeout=60000)
                context_files=list((root/'mobile-previews').glob('*.mp4'));assert context_files
                from hockey_editor.media import probe
                info=probe(context_files[0]);assert info['video'] and info['audio'] and 4.8<info['duration']<5.2
                assert app.plan.cards[0].start==1 and app.plan.duration==8
                click('#timingDetails summary');click('#art');page.locator('#image').wait_for(state='visible',timeout=60000)
                click('#voice');page.locator('#audio').wait_for(state='visible',timeout=60000)
                page.locator('#text').fill('Четыре гола');click('#approve')
                page.locator('#list').wait_for(state='visible');expect(page.locator('#undo')).to_be_enabled()
                assert app.plan.cards[0].text=='Четыре гола';assert app.project_path.is_file()
                click('#undo');page.locator('.item').first.wait_for();click('.item >> nth=0')
                page.locator('#approve').wait_for(state='visible');page.set_viewport_size({'width':844,'height':390});box=page.locator('#approve').bounding_box();assert box['y']+box['height']<=390
                page.set_viewport_size({'width':390,'height':844})
                (ROOT/'build').mkdir(exist_ok=True);page.screenshot(path=str(ROOT/'build/gui-mini-card.jpg'),full_page=True)
                click('#back');click('#clips');expect(page.locator('#clips')).to_have_class('active');click('#items .item >> nth=0')
                expect(page.locator('#clipFields')).to_be_visible()
                click('#preview');page.locator('#video').wait_for(state='visible',timeout=60000)
                page.screenshot(path=str(ROOT/'build/gui-mini-clip.jpg'),full_page=True)
                click('#approve');page.locator('#list').wait_for(state='visible')
                assert app.project.blocks[0].events[0].selection.accepted
                click('#processTab');click('#openBoundaries');expect(page.locator('#boundaryDialog')).to_be_visible();click('#closeBoundaries')
                assert not app.project.recording_times
                # A separate timing launch must work without an output filename/dialog.
                page.on('dialog',lambda dialog:dialog.accept())
                timing_calls=[]
                def timing_start(render,remote=False):
                    assert not render and remote;timing_calls.append(True);app.stage='analyze'
                    from hockey_editor.timeline import Plan
                    app.plan=Plan(0,8,[(0,8)],[],[],[],[],8)
                    bridge.process.begin('analyze');bridge.process.event('plan',None);bridge.process.event('done',None)
                app.start=timing_start
                click('#processTab');expect(page.locator('#findTimings')).to_be_enabled()
                expect(page.locator('#primaryAction')).to_have_text('Найти тайминги и плашки')
                click('#primaryAction');assert timing_calls==[True]
                expect(page.locator('#processState')).to_have_text('Этап завершён')
                page.screenshot(path=str(ROOT/'build/gui-mini-process.jpg'),full_page=True)
                # Browser output-folder picker -> authenticated start -> real MP4 -> status.
                app.cancel=threading.Event()
                def render_start(render,target=None,remote=False):
                    assert render and remote
                    app.busy=True
                    def worker():
                        try:
                            run(['-y','-i',app.project.host,'-t','1','-c:v','libx264','-preset','ultrafast','-c:a','aac',target],app.cancel)
                            bridge.export.event('result',target)
                        except Exception as error:bridge.export.event('error',str(error))
                        finally:app.busy=False
                    threading.Thread(target=worker,daemon=True).start()
                app.start=render_start
                click('#exportTab');page.locator('#outputFolder').wait_for()
                click('#browseFolder');page.locator('#useFolder').wait_for()
                click('#useFolder');page.locator('#outputName').fill('Mobile export.mp4')
                click('#startExport')
                expect(page.locator('#exportState')).to_have_text('Видео готово',timeout=60000)
                assert (root/'Mobile export.mp4').stat().st_size>1000
                click('#watchResult');page.locator('#resultVideo').wait_for(state='visible')
                # Real authenticated range playback, without fetching the whole MP4 into a blob.
                video=page.locator('#resultVideo')
                # Mobile browsers may defer preload until playback is requested.
                video.evaluate('(v) => { v.play().catch(() => {}); }')
                deadline=time.monotonic()+30
                while time.monotonic()<deadline:
                    media=video.evaluate('(v) => ({ready:v.readyState,error:v.error?.message,network:v.networkState})')
                    if media['ready']>=1 or media.get('error'):break
                    page.wait_for_timeout(100)
                assert media['ready']>=1,media
                duration=video.evaluate('(v) => v.duration');assert .8<duration<1.2
                page.locator('#resultSpeed').select_option('1.5');assert video.evaluate('(v)=>v.playbackRate')==1.5
                video.evaluate('(v) => {v.currentTime=0.5}')
                expect(page.locator('#driveChoice')).to_have_value('ru_long')
                assert len(bridge.results.records())==1
                page.screenshot(path=str(ROOT/'build/gui-mini-export.jpg'),full_page=True)
                # Create a release entirely through the mobile UI and upload a real MP4.
                from hockey_editor.mobile_inputs import Inputs
                bridge.inputs=Inputs(bridge,root/'draft-index.json')
                app.restore_plan=lambda:None;app.status.set=lambda value:None
                original_host=app.project.host
                click('#inputTab')
                expect(page.locator('#inputSpeaker option')).to_have_text(['Сардор лонг','Сардор шортс','Саид лонг','Саид шортс','Егор лонг','Егор шортс'])
                page.locator('#inputSpeaker').select_option('said_long')
                assert page.locator('#inputProfile option').evaluate_all('(xs)=>xs.map(x=>x.value)')==['uz_football','uz_combat','uz_hockey']
                page.locator('#inputSpeaker').select_option('said_shorts')
                assert page.locator('#inputProfile option').evaluate_all('(xs)=>xs.map(x=>x.value)')==['uz_football_shorts','uz_combat_shorts','uz_hockey_shorts']
                page.locator('#inputSpeaker').select_option('ru_long')
                expect(page.locator('#inputProfile option').first).to_have_attribute('value','ru_football')
                page.locator('#inputProfile').select_option('ru_hockey')
                click('#chooseInputParent')
                # Navigate via the authenticated picker to the fixture's parent.
                mobile_folder=root/'Телефон выпуск';mobile_folder.mkdir();page.locator('#inputParent').evaluate('(e,p)=>{e.value=p}',str(mobile_folder))
                click('#inputCloseBrowser');click('#chooseInputParent');click('#inputUseFolder')
                click('#createDraft')
                from test_folder_import import SCRIPT
                page.locator('#inputScript').fill(SCRIPT);click('#parseInput')
                assert page.locator('#inputBlocks input').count()==2
                click('#saveTitles')
                page.locator('#draftSettings').locator('..').locator('summary').click()
                page.locator('[data-draft-setting=mirror_host]').select_option('true')
                page.locator('[data-draft-setting=subtitles]').select_option('true')
                page.locator('[data-draft-setting=insert_frequency]').select_option('high')
                click('#saveInputSettings')
                second_host=root/'second-host.mp4'
                run(['-y','-i',original_host,'-map','0','-c','copy','-metadata','title=Second part',second_host],threading.Event())
                for i,path in enumerate([original_host,str(second_host)]):
                    if i:click('#addPresenterPart')
                    with page.expect_file_chooser() as chooser:
                        page.locator('#presenterRows select').nth(i).select_option('@device')
                    chooser.value.set_files(path)
                    page.wait_for_function('() => !deviceBusy && document.body.dataset.busy === "false"',timeout=60000)
                    expect(page.locator('#presenterRows select').nth(i)).not_to_have_value('')
                expect(page.locator('#presenterRows > div')).to_have_count(2)
                click('#presenterRows > div:nth-child(2) button[aria-label="Передвинуть часть выше"]')
                expect(page.locator('#presenterRows select').first.locator('option:checked')).to_have_text('second-host.mp4')
                page.locator('#presenterMicrophone').select_option('@server')
                page.locator('#materialBrowser').wait_for(state='visible')
                assert page.locator('#materialBrowser').evaluate('(e)=>e.previousElementSibling.contains(document.getElementById("presenterMicrophone"))')
                page.evaluate('(p)=>browseMaterial(p)',str(Path(original_host).parent))
                page.locator('#materialFiles button').filter(has_text=Path(original_host).name).first.click()
                page.wait_for_function('() => document.body.dataset.busy === "false"')
                expect(page.locator('#presenterMicrophone')).to_have_value(str(Path(original_host).resolve()))
                expect(page.locator('#inputFiles')).to_contain_text('Микрофон')
                click('[data-step="summary"]');expect(page.locator('#activateInput')).to_be_enabled()
                page.screenshot(path=str(ROOT/'build/gui-mini-create.jpg'),full_page=True)
                click('#activateInput');expect(page.locator('#processPanel')).to_be_visible()
                assert Path(app.project_path).name=='Выпуск.hockeyproj'
                assert len(app.project.blocks)==2 and Path(app.project.host).is_file()
                assert app.project.full_video and app.project.whole_episode
                assert app.project.settings.mirror_host and app.project.settings.subtitles
                assert app.project.settings.insert_frequency=='high'
                assert all(app.project.microphones.get(h)==str(Path(original_host).resolve()) for h in app.project.hosts)
                assert len(app.project.hosts)==2 and Path(app.project.hosts[0]).read_bytes()==second_host.read_bytes()
                # Mobile montage: readable times, edit type, persisted undo/redo.
                app.plan=copy.deepcopy(bridge.editor.app.plan) if bridge.editor.app.plan else None
                from hockey_editor.timeline import Plan,Card,Line
                app.plan=Plan(0,8,[(0,8)],[Line('Тестовая речь',0,8)],[],[Card(1,4,'СТАТИСТИКА','Три гола')],[],8)
                kit=root/'telegram-kit';kit.mkdir();tg=kit/'telegram.mp4';tg.write_bytes(Path(original_host).read_bytes())
                app.project.asset_folder=str(kit);app.project.assets['telegram']=str(tg)
                click('#editTab');expect(page.locator('#editRows .item')).to_have_count(1)
                page.wait_for_function("() => liveActive && !previewPreparing",timeout=90000)
                original_cards=copy.deepcopy(app.plan.cards)
                from hockey_editor.uz_football_facts import visual,editorial
                from hockey_editor.model import Block
                text="Portugaliya ketma-ket 5 g'alaba qozongan."
                motion=Card(0,4,'JAMOA FORMASI',text,visual=visual(text,'JAMOA FORMASI'))
                app.plan.cards=editorial([motion],Block(title='Portugaliya — Uels'))
                old_profile=app.project.profile;app.project.profile='uz_football'
                page.evaluate('refreshEditor()');page.wait_for_function("()=>liveActive && [...liveImages.values()].some(a=>a.motion)",timeout=90000)
                assert page.evaluate("[...liveImages.values()].some(a=>a.motion&&a.image.width===a.width*2&&a.image.height===a.height*1.5)")
                page.evaluate('seekLive(1.0);drawLive()')
                app.plan.cards=original_cards;app.project.profile=old_profile
                page.evaluate('refreshEditor()');page.wait_for_function("()=>liveActive&&!previewPreparing",timeout=90000)
                click('#elementList > summary');page.get_by_text('Добавить Telegram-вставку',exact=True).click()
                page.locator('#rangeStart').fill('00:05.00');page.locator('#rangeEnd').fill('00:05.80');click('#newTelegram')
                assert app.plan.cards[-1].title=='ТЕЛЕГРАМ' and app.plan.cards[-1].asset==str(tg.resolve())
                click('#editUndo');assert len(app.plan.cards)==1
                page.locator('#newCardType').select_option('ВАЖНЫЙ ФАКТ')
                page.locator('#rangeStart').fill('00:05.00');page.locator('#rangeEnd').fill('00:06.00');click('#newCard')
                assert app.plan.cards[-1].title=='ВАЖНЫЙ ФАКТ'
                click('#editUndo');assert len(app.plan.cards)==1
                page.evaluate("selectEdit(editorState.items.find(x=>x.kind==='card'));seekTimeline(4)")
                page.get_by_role('button',name='Копировать элемент',exact=True).click()
                page.get_by_role('button',name='Вставить у курсора',exact=True).click()
                page.wait_for_function("()=>!editorMutating && editorState.items.filter(x=>x.kind==='card').length===2")
                assert app.plan.cards[-1].start==4
                click('#editUndo');assert len(app.plan.cards)==1
                page.locator('#elementList').evaluate('(e)=>e.open=false')
                click('#elementList > summary');click('#editRows .item');page.locator('#editType').select_option('ВОПРОС ЗРИТЕЛЮ');page.locator('#editText').fill('Кто победит?');page.locator('#editStart').fill('00:01.50');click('#saveEdit')
                assert app.plan.cards[0].title=='ВОПРОС ЗРИТЕЛЮ' and app.plan.cards[0].start==1.5
                click('#editUndo');assert app.plan.cards[0].title=='СТАТИСТИКА'
                click('#editRedo');assert app.plan.cards[0].title=='ВОПРОС ЗРИТЕЛЮ'
                page.locator('#rangeStart').fill('00:02.00');page.locator('#rangeEnd').fill('00:03.00');click('#cutRange');assert app.plan.duration==7
                click('#rangePreview')
                assert not page.locator('#errorDialog').is_visible(), (page.locator('#errorText').inner_text(),app.log_lines,errors)
                page.locator('#editVideo').wait_for(state='visible',timeout=60000)
                page.wait_for_function("() => document.getElementById('editVideo').readyState>=2")
                assert page.evaluate('previewOffset')==2
                page.evaluate('seekTimeline(2.5)');click('#markStart');expect(page.locator('#rangeStart')).to_have_value('00:02.50')
                click('#fullPreview');page.wait_for_function("() => previewOffset===0 && previewEnd===7 && !previewPreparing",timeout=90000)
                page.wait_for_function("() => document.getElementById('editVideo').readyState>=2")
                page.evaluate('seekTimeline(4)');click('#frameForward');click('#markEnd');expect(page.locator('#rangeEnd')).to_have_value('00:04.03')
                expect(page.locator('#editKind')).to_have_count(0)
                page.locator('#rangeStart').fill('x');page.locator('#rangeStart').fill('00:02.50')
                page.locator('#elementList').evaluate('(e)=>e.open=false')
                page.locator('#timelineZoom').evaluate('(e)=>e.value=8');page.locator('#timelineZoom').dispatch_event('input')
                assert page.evaluate('timelineWidth')>390
                page.evaluate("selectEdit(editorState.items[0]);document.getElementById('timelineScroll').scrollLeft=timelineHits.find(h=>h.row.id===editorState.items[0].id).x-40")
                click('#backToTimeline')
                page.evaluate("timelineChoose(editorState.items[0])");click('#timelineResize');click('#timelineLeft')
                point=page.evaluate("(()=>{const h=timelineHits.find(h=>h.row.id===editorState.items[0].id),r=timelineCanvas.getBoundingClientRect();return {x:r.left+h.x+2,y:r.top+h.y+15,dx:timelineScale/5}})()")
                before=app.plan.cards[0].start
                page.mouse.move(point['x'],point['y']);page.mouse.down();page.mouse.move(point['x']+point['dx'],point['y'],steps=5);page.mouse.up()
                try:page.wait_for_function('() => editingItem===null')
                except Exception:
                    print('Timeline state:',page.evaluate("({point:playhead,selected:editingItem,drag:timelineDrag,preview:dragPreview,error:document.getElementById('errorText').textContent})"))
                    page.screenshot(path=str(ROOT/'build/gui-mini-editor.jpg'),full_page=True)
                    raise
                assert abs(app.plan.cards[0].start-before-.2)<.034
                click('#editUndo')
                page.locator('#rangeStart').focus();page.locator('#editDuration').click();assert page.evaluate("document.activeElement.id")!='rangeStart'
                page.screenshot(path=str(ROOT/'build/gui-mini-editor.jpg'),full_page=True)
                # A tiny card moves as a whole even when grabbed near its edge.
                page.evaluate("editAction({op:'add',start:5,end:5.2,text:'Короткая плашка'})")
                page.locator('#timelineZoom').evaluate('(e)=>e.value=1');page.locator('#timelineZoom').dispatch_event('input')
                click('#backToTimeline') if page.locator('#backToTimeline').is_visible() else page.locator('#timelineScroll').scroll_into_view_if_needed()
                point=page.evaluate("(()=>{const h=timelineHits.find(h=>h.row.text==='Короткая плашка'),r=timelineCanvas.getBoundingClientRect();return {x:r.left+h.x+1,y:r.top+h.y+15,dx:timelineScale*.3}})()")
                scroll=page.evaluate('window.scrollY');page.mouse.click(point['x'],point['y'])
                assert abs(page.evaluate('window.scrollY')-scroll)<2
                expect(page.locator('#timelineMenu')).to_be_visible();click('#timelineMove')
                page.mouse.move(point['x'],point['y']);page.mouse.down();page.mouse.move(point['x']+point['dx'],point['y'],steps=5);page.mouse.up()
                page.wait_for_function('() => editingItem===null')
                short=next(c for c in app.plan.cards if c.text=='Короткая плашка')
                assert abs(short.start-5.3)<.034 and abs(short.end-short.start-.2)<.034
                click('#editUndo');click('#editUndo')
                # Device logo upload, named storage and manual lookup despite alias mismatch.
                from PIL import Image
                logo_folder=root/'logos';logo_folder.mkdir();logo_input=root/'upload-logo.jpg';Image.new('RGB',(40,40),'blue').save(logo_input)
                click('#logoEditor > summary');click('#logoUploadPanel > summary');click('#chooseUploadLogoFolder')
                page.evaluate('(p)=>logoBrowse(p)',str(logo_folder));click('#useLogoFolder')
                page.locator('#logoUploadName').fill('Для ручного выбора');page.locator('#logoUploadFile').set_input_files(str(logo_input));click('#uploadLogo')
                assert (logo_folder/'Для ручного выбора.png').is_file()
                expect(page.locator('#logoUploadStatus')).to_contain_text('применено')
                click('#logoRows > div:nth-child(2) button:first-of-type')
                page.locator('#logoSearch').fill('ручного');expect(page.locator('#logoSearchResults button')).to_have_count(1)
                click('#logoSearchResults button');assert sum(Path(v).resolve()==(logo_folder/'Для ручного выбора.png').resolve() for v in app.project.team_logos.values() if v)==2
                # Errors stay in view even when the page is scrolled down.
                page.locator('#rangeEnd').fill('99:00.00');click('#cutRange');expect(page.locator('#errorDialog')).to_be_visible();click('#closeError')
                # The alternate path imports existing server files without uploading.
                # Live card edits reuse the exact video bed; final plan persists geometry.
                click('#livePreview');page.wait_for_function("() => liveActive && !previewPreparing",timeout=90000);assert page.evaluate('liveActive'), (page.locator('#errorText').inner_text(),app.log_lines,errors)
                page.wait_for_function("() => liveActive && !previewPreparing",timeout=90000)
                page.evaluate("seekTimeline(2)")
                page.wait_for_function("() => liveImages.size>0",timeout=15000)
                bed_src=page.locator('#editVideo').get_attribute('src')
                jobs_before=len(bridge.jobs)
                page.evaluate("selectEdit(editorState.items.find(x=>x.kind==='card'&&!x.asset))")
                page.locator('#editText').fill('Живой текст без пересборки');page.locator('#cardX').fill('60')
                page.locator('#cardScale').evaluate('(e)=>e.value=0.8');page.locator('#cardScale').dispatch_event('input');click('#saveEdit')
                page.wait_for_function("() => liveActive && previewRevision===editorState.revision")
                assert page.locator('#editVideo').get_attribute('src')==bed_src and len(bridge.jobs)==jobs_before
                assert app.plan.cards[0].offset_x==60 and app.plan.cards[0].scale==.8
                page.evaluate("seekTimeline(2)");page.wait_for_function("() => liveImages.size>0",timeout=15000)
                page.screenshot(path=str(ROOT/'build/gui-mini-live.jpg'),full_page=True)
                click('#editUndo');assert app.plan.cards[0].offset_x==0
                assert page.locator('#editVideo').get_attribute('src')==bed_src
                # Actual source playback and ripple edit, without a new timeline MP4.
                expect(page.locator('#liveStage')).to_be_visible()
                page.wait_for_function("() => document.getElementById('liveAudio').readyState>=2")
                page.evaluate("async()=>{seekTimeline(2);await document.getElementById('liveAudio').play()}")
                page.wait_for_function("() => playhead>2.3",timeout=15000)
                page.evaluate("document.getElementById('liveAudio').pause()")
                cached={f.name:f.stat().st_mtime_ns for f in (root/'live-sources').glob('*.mp4')}
                before_duration=app.plan.duration
                before_cuts=list(app.plan.video_cuts)
                click('#razorTool')
                def click_host(t):
                    page.locator('#timelineScroll').scroll_into_view_if_needed()
                    point=page.evaluate("t=>({x:8+t*timelineScale,y:timelineHits.find(h=>h.row.kind==='host').y+28})",t)
                    page.locator('#montageTimeline').click(position=point)
                click_host(.3);page.wait_for_function("n=>editorState.video_cuts.length===n&&!editorMutating",arg=len(before_cuts)+1)
                click_host(.7);page.wait_for_function("n=>editorState.video_cuts.length===n&&!editorMutating",arg=len(before_cuts)+2)
                click('#cursorTool');click_host(.5)
                assert page.evaluate('editingItem.id')=='host:1'
                click('#timelineDelete')
                page.wait_for_function("() => !previewPreparing && liveScene.duration===editorState.duration")
                assert abs(app.plan.duration-before_duration+.4)<.034
                assert cached=={f.name:f.stat().st_mtime_ns for f in (root/'live-sources').glob('*.mp4')}
                assert abs(page.evaluate("liveScene.host[1].source_in")-.7)<.034
                click('#editUndo');assert abs(app.plan.duration-before_duration)<.034
                click('#editUndo');click('#editUndo');assert app.plan.video_cuts==before_cuts
                assert not errors,errors
                from test_folder_import import setup
                existing=root/'existing';existing.mkdir();existing_host,_=setup(existing);shutil.copy2(original_host,existing_host)
                click('#inputTab');page.locator('#draftChoice').select_option('');click('#inputSteps [data-step="setup"]')
                click('#serverImportPanel summary');page.locator('#serverFolder').evaluate('(e,p)=>{e.value=p}',str(existing))
                click('#scanServerFolder')
                assert not page.locator('#errorDialog').is_visible(), (page.locator('#errorText').inner_text(),page.evaluate('({draftId,presenterRoot,presenterMic,inputStep})'))
                expect(page.locator('#presenterMicrophone')).to_be_visible();expect(page.locator('#presenterMicrophone')).to_have_value('');click('#openServerScript');expect(page.locator('#serverScriptText')).to_have_value(SCRIPT);click('#saveServerScript')
                expect(page.locator('#inputSummary')).to_contain_text('АМУР')
                expect(page.locator('#activateInput')).to_be_enabled()
                source=existing/'text.txt';source.write_text(SCRIPT.replace('Амур играет дома.','Амур играет дома. Свежая правка сценария.'),encoding='utf-8')
                click('#inputSteps [data-step="script"]');click('#reloadServerScript')
                expect(page.locator('#scriptRefreshStatus')).to_contain_text('разборов: 2')
                assert 'Свежая правка сценария' in page.locator('#inputScript').input_value()
                assert 'Свежая правка сценария' in bridge.inputs.load(page.evaluate('draftId'))['blocks'][0]['script']
                extra=existing/'СКА — ЛАДА';extra.mkdir();(extra/'СКА — Лада.mp4').write_bytes(b'archive')
                edited=page.locator('#inputScript').input_value().replace('Итак, повторю','СКА — ЛАДА\nСКА играет дома. Мой прогноз — победа СКА.\nИтак, повторю')
                page.locator('#inputScript').fill(edited);click('#parseInput')
                expect(page.locator('#scriptRefreshStatus')).to_contain_text('разборов: 3')
                updated=bridge.inputs.load(page.evaluate('draftId'))
                assert list(bridge.inputs.summary(updated)['counts'].values())==[1,1,1]
                # Portrait review can save inside an outer guarded action (no UI deadlock).
                app.project.profile='ru_combat_shorts';app.project.settings.width=720;app.project.settings.height=1280
                click('#processTab')
                details=page.locator('#processPanel details:has(#framePresenter)')
                if not details.evaluate('(e)=>e.open'):click('#processPanel details:has(#framePresenter) > summary')
                page.locator('#framePresenter').click()
                expect(page.locator('#portraitDialog')).to_be_visible()
                page.wait_for_function("() => !document.getElementById('portraitSave').disabled || document.getElementById('errorDialog').open",timeout=60000)
                assert not page.locator('#errorDialog').is_visible(), (page.locator('#errorText').inner_text(),errors)
                expect(page.locator('#portraitSave')).to_be_enabled()
                page.locator('#portraitX').evaluate("(e)=>{e.value='0.65';e.dispatchEvent(new Event('input'))}")
                page.locator('#portraitZoom').evaluate("(e)=>{e.value='1.2';e.dispatchEvent(new Event('input'))}")
                page.locator('#portraitSave').click()
                page.locator('body[data-busy="false"]').wait_for(timeout=60000)
                expect(page.locator('#portraitDialog')).not_to_be_visible()
                assert app.project.host_framing[app.project.host]['approved']
                assert app.project.host_framing[app.project.host]['x']==.65
                assert app.project.host_framing[app.project.host]['zoom']==1.2
                click('#inputTab');page.locator('#draftChoice').select_option('');click('#inputSteps [data-step="setup"]')
                page.locator('#inputSpeaker').select_option('said_long')
                said_folder=root/'Саид';said_folder.mkdir()
                page.locator('#inputParent').evaluate('(e,p)=>{e.value=p}',str(said_folder))
                click('#createDraft')
                said_id=page.evaluate('draftId');assert bridge.inputs.load(said_id)['presenter']=='said'
                page.evaluate("draftLoaded='';refreshInputs()")
                expect(page.locator('#inputSpeaker')).to_have_value('said_long')
                expect(page.locator('#inputProfile')).to_have_value('uz_football')
                assert not errors,errors
                browser.close()
        finally:stop.set();gateway.close()
    print('Mobile review, clip preview, audio, card image, persistence and undo: OK')

if __name__=='__main__':check()
