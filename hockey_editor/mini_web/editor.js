'use strict';
let editorMutating=0;
let editorState=null,editingItem=null,projectRows=[];
const settingLabels={rotate:'Поворот, градусы',auto_rotate:'Автоматический поворот',mirror_host:'Отзеркалить ведущего',use_manual_clips:'Ручные игровые клипы',allow_other_matches:'Разрешать архивные матчи',insert_frequency:'Частота вставок',zoom_max:'Максимальное приближение (1–1,4)',zoom:'Приближение',transitions:'Переходы',animate_cards:'Анимация плашек',informative_cards:'Инфографика · футбол и бои на РУ и УЗ',card_sound_volume:'Громкость инфографики, %',subtitles:'Субтитры',wobble:'Движение кадра',denoise:'Очищение голоса',noise_reduction:'Сила очищения (1–20)',cut_pauses:'Вырезать паузы',color:'Цветокоррекция',music_volume:'Громкость музыки, %',width:'Ширина видео',height:'Высота видео',fps:'Кадров в секунду'};
$('editTab').onclick=()=>guard(()=>switchPage('edit'));
async function refreshEditor(){editorState=await api('editor-state');$('editDuration').textContent=editorState.duration?'Длительность: '+timeText(editorState.duration):'Сначала определите тайминги. Сценарий и настройки можно исправить ниже.';$('editUndo').disabled=!editorState.undo||editorState.locked;$('editRedo').disabled=!editorState.redo||editorState.locked;
 newType.replaceChildren(...editorState.types.map(t=>new Option(t,t)));
 const selected=$('editSection').value;$('editSection').replaceChildren(new Option('Все разборы',''));for(const s of editorState.sections)$('editSection').add(new Option(s.title,s.block_id));$('editSection').value=selected;
 $('newTelegramAsset').replaceChildren();$('telegramAssetOptions').replaceChildren();for(const a of editorState.telegram_assets){$('newTelegramAsset').add(new Option(a.name,a.path));$('telegramAssetOptions').append(new Option(a.name,a.path));}if(editorState.telegram_default)$('newTelegramAsset').value=editorState.telegram_default;
 $('newInsertSource').replaceChildren();for(const s of editorState.matches)$('newInsertSource').add(new Option(s.title,s.id));
 $('editHistory').replaceChildren();for(const x of editorState.history)line($('editHistory'),new Date(x.time*1000).toLocaleString()+' · '+x.label);
 projectRows=editorState.blocks.map(x=>({...x}));renderProjectRows();$('projectTimes').value=editorState.recording_times;$('projectMusic').value=editorState.music;
 $('projectSettings').replaceChildren();for(const [key,value] of Object.entries(editorState.settings)){if(key==='music_db')continue;const label=line($('projectSettings'),settingLabels[key]||key,'label'),e=document.createElement(key==='insert_frequency'||key==='rotate'?'select':'input');e.dataset.setting=key;
 if(['music_volume','card_sound_volume'].includes(key)){e.type='range';e.min=0;e.max=100;e.step=1;e.value=value;const out=document.createElement('output');out.textContent=Math.round(value)+'%';e.oninput=()=>out.textContent=e.value+'%';label.append(out)}else if(typeof value==='boolean'){e.type='checkbox';e.checked=value;label.className='check'}else if(e.tagName==='SELECT'){for(const [v,t] of key==='insert_frequency'?[['none','Без вставок'],['low','Реже'],['normal','Обычно'],['high','Чаще']]:[[0,'0°'],[90,'90°'],[180,'180°'],[270,'270°']])e.add(new Option(t,v));e.value=value}else{e.type='number';e.step=typeof value==='number'&&!Number.isInteger(value)?'0.01':'1';e.value=value}label.append(e)}
 $('scoreBoxes').replaceChildren();for(const m of editorState.matches){const label=line($('scoreBoxes'),'Область табло · '+m.title+' (x1,y1,x2,y2; 0–1; пусто = авто)','label'),e=document.createElement('input');e.dataset.match=m.id;e.value=m.score_box?m.score_box.join(', '):'';label.append(e)}
 renderEditRows();$('editInspector').hidden=true;editingItem=null;timelineMode='';$('timelineMenu').hidden=true;syncEditorTimeline();renderLogos();if(!liveActive&&editorState.duration&&!previewPreparing){startLive().catch(errorNotice)}if(liveActive){if(editorState.duration)await refreshLive();else{stopLive();$('editVideo').pause();$('editVideo').hidden=true;previewRevision='';}}}
function renderProjectRows(){$('projectBlocks').replaceChildren();for(let i=0;i<projectRows.length;i++){const r=projectRows[i],box=document.createElement('div');box.className='block-editor';$('projectBlocks').append(box);line(box,r.kind==='intro'?'Начало':r.kind==='outro'?'Завершение':'Разбор','h3');const name=document.createElement('input');name.value=r.title;name.oninput=()=>r.title=name.value;box.append(name);const script=document.createElement('textarea');script.rows=4;script.value=r.script;script.oninput=()=>r.script=script.value;box.append(script);if(r.kind==='analysis'){for(const [n,t] of [[-1,'↑ Выше'],[1,'↓ Ниже']]){const b=document.createElement('button');b.textContent=t;b.disabled=projectRows[i+n]?.kind!=='analysis';b.onclick=()=>{[projectRows[i],projectRows[i+n]]=[projectRows[i+n],projectRows[i]];renderProjectRows()};box.append(b)}}}}
function renderEditRows(){if(!editorState)return;$('editRows').replaceChildren();const rows=editorState.items.filter(x=>(!$('editSection').value||x.block===$('editSection').value));for(const r of rows){const b=document.createElement('button');b.className='item';const title=line(b,timeText(r.start)+' → '+timeText(r.end)+' · '+r.title,'strong');line(b,r.text,'span');b.onclick=()=>selectEdit(r);$('editRows').append(b)}if(!rows.length)line($('editRows'),'В этом фильтре элементов нет.');}
$('editSection').onchange=renderEditRows;
function selectEdit(r,scroll=false){editingItem=r;$('cardGeometry').hidden=r.kind!=='card'||r.asset;$('cardX').value=r.offset_x||0;$('cardY').value=r.offset_y||0;$('cardScale').value=r.scale||1;$('editInspector').hidden=false;$('editHeading').textContent=r.title;$('editText').value=r.text;$('editStart').value=timeText(r.start);$('editEnd').value=timeText(r.end);$('editSource').value=timeText(r.source_in);$('editSourceLabel').hidden=r.kind!=='insert'&&!r.asset;$('editAssetLabel').hidden=r.title!=='ТЕЛЕГРАМ';$('editAsset').value=r.asset_path||'';$('editType').replaceChildren();for(const t of new Set([...editorState.types,r.title]))$('editType').add(new Option(t,t));$('editType').value=r.title;$('editType').disabled=r.kind!=='card'||r.asset||['СМЕНА МАТЧА','ИТОГИ ВЫПУСКА'].includes(r.title);$('editOwner').replaceChildren(new Option('Выберите разбор',''));for(const b of editorState.blocks.filter(b=>b.kind==='analysis'))$('editOwner').add(new Option(b.title,b.uid));$('editOwner').value=r.owner;$('editBounds').textContent=r.kind==='insert'?'Допустимый исходный фрагмент: '+timeText(r.source_min)+' — '+(r.source_max==null?'конец записи':timeText(r.source_max)):'Время на монтажной дорожке. Изменение ставки обновляет её повтор в итогах.';$('rangeStart').value=timeText(r.start);$('rangeEnd').value=timeText(r.end);drawTimeline();if(liveActive)drawLive();if(scroll)$('editInspector').scrollIntoView({block:'nearest'});}
async function editAction(data){editorMutating++;try{try{await api(data.image?'editor-logo-upload':'editor-action',{revision:editorState.revision,...data});}catch(error){await refreshEditor();throw error;}if(data.op==='cut'&&liveScene?.audio?.peaks){const a=Math.round(optionalTime(String(data.start))*10),b=Math.round(optionalTime(String(data.end))*10);liveScene.audio.peaks.splice(a,b-a);}$('editVideo').pause();$('liveAudio').pause();if(!liveActive){$('editVideo').hidden=true;previewRevision='';$('previewStatus').textContent='Дорожка изменена. Подготовьте новый предпросмотр.';}await refresh();await refreshEditor();notice('Изменение сохранено. Готовый MP4 обновится после нового рендера.');}finally{editorMutating--}}
$('saveEdit').onclick=()=>guard(async()=>{if(!editingItem)return;await editAction({op:'save',id:editingItem.id,start:readTime($('editStart').value),end:readTime($('editEnd').value),source_in:readTime($('editSource').value),asset:editingItem.title==='ТЕЛЕГРАМ'?$('editAsset').value:undefined,title:$('editType').value,owner:$('editOwner').value,text:$('editText').value,offset_x:Number($('cardX').value),offset_y:Number($('cardY').value),scale:Number($('cardScale').value)});});
$('deleteEdit').onclick=()=>guard(async()=>{if(editingItem&&confirm('Удалить этот элемент? Можно отменить через историю.'))await editAction({op:'delete',id:editingItem.id});});
$('editUndo').onclick=()=>guard(()=>editAction({op:'undo'}));$('editRedo').onclick=()=>guard(()=>editAction({op:'redo'}));
$('newTelegram').onclick=()=>guard(()=>editAction({op:'add-telegram',start:readTime($('rangeStart').value),end:readTime($('rangeEnd').value),asset:$('newTelegramAsset').value}));
const newType=document.createElement('select');newType.id='newCardType';$('newCard').before(newType);
let copiedElement=null;const copyButton=document.createElement('button');copyButton.textContent='Копировать элемент';const pasteButton=document.createElement('button');pasteButton.textContent='Вставить у курсора';$('newCard').after(copyButton,pasteButton);copyButton.onclick=()=>{if(editingItem&&['card','insert'].includes(editingItem.kind))copiedElement={id:editingItem.id,revision:editorState.revision};};pasteButton.onclick=()=>guard(async()=>{if(!copiedElement)throw Error('Сначала скопируйте элемент.');if(copiedElement.revision!==editorState.revision)throw Error('Монтаж изменён. Скопируйте элемент повторно.');await editAction({op:'duplicate',id:copiedElement.id,time:playhead});});
$('newCard').onclick=()=>guard(()=>editAction({op:'add',start:readTime($('rangeStart').value),end:readTime($('rangeEnd').value),text:'Новая плашка',title:newType.value,owner:editorState.sections.find(s=>s.start<=readTime($('rangeStart').value)&&s.end>readTime($('rangeStart').value))?.block_id||editorState.blocks.find(b=>b.kind==='analysis')?.uid}));
$('newInsert').onclick=()=>guard(()=>editAction({op:'add-insert',start:readTime($('rangeStart').value),end:readTime($('rangeEnd').value),source:$('newInsertSource').value,source_in:readTime($('newInsertIn').value)}));
$('cutRange').onclick=()=>guard(async()=>{if(confirm('Вырезать '+$('rangeStart').value+' — '+$('rangeEnd').value+'? Речь, вставки и плашки сдвинутся вместе. Исходные видео сохранятся.'))await editAction({op:'cut',start:readTime($('rangeStart').value),end:readTime($('rangeEnd').value)});});
let previewOffset=0,previewEnd=0,previewRevision='',previewPreparing=false,playhead=0;
async function previewRange(start,end){
 while(previewPreparing)await new Promise(r=>setTimeout(r,100));
 if(liveActive){stopLive();previewRevision='';}
 if(!Number.isFinite(start)||!Number.isFinite(end)||start<0||end>editorState.duration+.001||end-start<.15)throw Error('Выберите границы внутри выпуска, длиной не менее 0,15 секунды.');
 if(previewRevision===editorState.revision&&start>=previewOffset&&end<=previewEnd){seekTimeline(start);return}
 previewPreparing=true;let began=Date.now();$('fullPreview').disabled=$('rangePreview').disabled=true;
 try{const r=await api('prepare',{mode:'timeline',revision:editorState.revision,start,end});
 for(;;){await new Promise(r=>setTimeout(r,1500));const j=await api('job',{job:r.job});
 $('previewStatus').textContent='Собираю предпросмотр '+timeText(start)+' — '+timeText(end)+' · '+Math.round((Date.now()-began)/1000)+' с. Полный выпуск может готовиться несколько минут.';
 if(j.status==='error')throw Error(j.error);
 if(j.status==='ready'){const stream=await api('preview-stream',{job:r.job});previewOffset=j.offset;previewEnd=j.offset+j.duration;previewRevision=editorState.revision;
 $('editVideo').src=stream.url;$('editVideo').hidden=false;playhead=previewOffset;updatePlayhead();$('previewStatus').textContent='Готово: '+timeText(previewOffset)+' — '+timeText(previewEnd)+' · время ниже относится ко всему выпуску.';return}
 }}finally{previewPreparing=false;$('fullPreview').disabled=$('rangePreview').disabled=false}
}
$('fullPreview').onclick=()=>guard(()=>previewRange(0,editorState.duration));
$('rangePreview').onclick=()=>guard(()=>previewRange(readTime($('rangeStart').value),readTime($('rangeEnd').value)));
$('previewEdit').onclick=()=>guard(()=>previewRange(readTime($('editStart').value),readTime($('editEnd').value)));
$('editSpeed').onchange=()=>{const rate=Number($('editSpeed').value);$('editVideo').playbackRate=rate;$('liveAudio').playbackRate=rate};
$('editVideo').onloadedmetadata=()=>{$('editVideo').playbackRate=Number($('editSpeed').value);updatePlayhead()};
$('editVideo').ontimeupdate=()=>{if(liveActive)return;playhead=Math.min(editorState.duration,previewOffset+$('editVideo').currentTime);updatePlayhead()};
$('saveProjectEdits').onclick=()=>guard(async()=>{if(!confirm('Сохранить настройки? Изменения сценария, порядка и структуры потребуют повторного поиска таймингов.'))return;const settings={};for(const e of $('projectSettings').querySelectorAll('[data-setting]'))settings[e.dataset.setting]=typeof editorState.settings[e.dataset.setting]==='boolean'?e.checked:typeof editorState.settings[e.dataset.setting]==='number'?Number(e.value):e.value;const matches=[...$('scoreBoxes').querySelectorAll('input')].map(e=>({id:e.dataset.match,score_box:e.value.trim()?e.value.split(',').map(x=>Number(x.trim())):null}));await editAction({op:'project',blocks:projectRows,settings,matches,music:$('projectMusic').value,recording_times:$('projectTimes').value});});
async function musicBrowse(path=''){const r=await api('folders',{path});$('musicFiles').replaceChildren();if(r.path){fileAction($('musicFiles'),'↑ Выше',()=>musicBrowse(r.parent));const f=await api('editor-files',{path:r.path});for(const x of f.files)fileAction($('musicFiles'),'♪ '+x.name,async()=>{$('projectMusic').value=x.path;$('musicFiles').replaceChildren()});}for(const f of r.folders)fileAction($('musicFiles'),'📁 '+f.name,()=>musicBrowse(f.path));if(r.next!=null)line($('musicFiles'),'Показаны первые папки; уточните расположение на сервере.');}
$('chooseProjectMusic').onclick=()=>guard(()=>musicBrowse());
let montageTool='cursor';
function setMontageTool(value){montageTool=value;timelineMode='';$('cursorTool').classList.toggle('active',value==='cursor');$('razorTool').classList.toggle('active',value==='razor');$('montageTimeline').style.cursor=value==='razor'?'crosshair':'';}
$('cursorTool').onclick=()=>setMontageTool('cursor');$('razorTool').onclick=()=>setMontageTool('razor');
let timelineMode='',timelineEdge='right';
let timelineHits=[],timelineWidth=0,timelineScale=1,timelineDrag=null,dragPreview=null,logoTeam=null,logoPath='';
const frameTime=t=>Math.round(t*30)/30;
function optionalTime(value){try{return readTime(value)}catch(_){return NaN}}
function syncEditorTimeline(){playhead=Math.min(playhead,editorState.duration);$('timelineSeek').max=editorState.duration||1;if(optionalTime($('rangeEnd').value)>editorState.duration)$('rangeEnd').value=timeText(editorState.duration);if(!liveActive&&previewRevision&&previewRevision!==editorState.revision){$('editVideo').pause();$('editVideo').hidden=true;previewRevision=''}updatePlayhead();}
function updatePlayhead(){$('playheadTime').textContent=timeText(playhead);$('timelineSeek').value=playhead;drawTimeline();}
function seekTimeline(t){if(liveActive){seekLive(t);return}playhead=frameTime(Math.max(0,Math.min(editorState.duration,t)));const video=$('editVideo');video.pause();if(previewRevision===editorState.revision&&playhead>=previewOffset&&playhead<=previewEnd){video.currentTime=Math.max(0,Math.min(video.duration||Infinity,playhead-previewOffset));$('previewStatus').textContent='Позиция в выпуске: '+timeText(playhead);}else $('previewStatus').textContent='Курсор: '+timeText(playhead)+'. Здесь ещё нет превью — подготовьте весь выпуск или выбранный участок.';updatePlayhead();}
$('timelineSeek').oninput=()=>seekTimeline(Number($('timelineSeek').value));
$('frameBack').onclick=()=>seekTimeline(playhead-1/30);$('frameForward').onclick=()=>seekTimeline(playhead+1/30);
$('markStart').onclick=()=>{$('rangeStart').value=timeText(frameTime(playhead));drawTimeline()};
$('markEnd').onclick=()=>{$('rangeEnd').value=timeText(frameTime(playhead));drawTimeline()};
$('rangeStart').oninput=$('rangeEnd').oninput=drawTimeline;$('timelineZoom').oninput=drawTimeline;
window.addEventListener('resize',()=>{if(editorState&&!$('editorPanel').hidden)drawTimeline()});
function drawTimeline(){
 if(!editorState||$('editorPanel').hidden)return;const canvas=$('montageTimeline'),box=$('timelineScroll'),duration=editorState.duration||1;
 timelineWidth=Math.min(16000,Math.max(280,box.clientWidth)*Number($('timelineZoom').value));timelineScale=(timelineWidth-16)/duration;
 const packed=[],cards=editorState.items.filter(r=>r.kind==='card').sort((a,b)=>Number(a.id.split(':')[1])-Number(b.id.split(':')[1])),levels=[];
 for(let i=0;i<cards.length;i++)levels.push(Math.max(0,...cards.slice(0,i).map((r,j)=>r.start<cards[i].end&&r.end>cards[i].start?levels[j]+1:0)));
 const count=Math.max(0,...levels)+1;
 cards.forEach((item,i)=>packed.push({row:dragPreview?.id===item.id?dragPreview:item,y:30+(count-1-levels[i])*38}));
 let y=30+count*38;for(const item of editorState.items.filter(r=>r.kind==='insert'))packed.push({row:dragPreview?.id===item.id?dragPreview:item,y});y+=44;
 const hostY=y,edges=[0,...(editorState.video_cuts||[]).filter(t=>t>0&&t<duration),duration].sort((a,b)=>a-b);y+=76;
 const height=y+12,dpr=Math.min(window.devicePixelRatio||1,2);canvas.width=Math.ceil(timelineWidth*dpr);canvas.height=Math.ceil(height*dpr);canvas.style.width=timelineWidth+'px';canvas.style.height=height+'px';const c=canvas.getContext('2d');c.scale(dpr,dpr);c.fillStyle='#101c25';c.fillRect(0,0,timelineWidth,height);c.font='11px system-ui';
 const step=[.1,.2,.5,1,2,5,10,30,60,120,300,600].find(s=>s*timelineScale>=65)||600;
 for(let t=0;t<=duration;t+=step){let x=8+t*timelineScale;c.strokeStyle='#304955';c.beginPath();c.moveTo(x,22);c.lineTo(x,height);c.stroke();c.fillStyle='#9eb5c3';c.fillText(timeText(t),x+2,15);}
 const hostHits=[];
 for(let i=0;i<edges.length-1;i++){const a=edges[i],b=edges[i+1],x=8+a*timelineScale,w=(b-a)*timelineScale,row={id:'host:'+i,kind:'host',start:a,end:b};c.fillStyle=editingItem?.id===row.id?'#355873':'#263e54';c.fillRect(x+1,hostY,w-2,62);c.strokeStyle=editingItem?.id===row.id?'#fff':'#64819b';c.strokeRect(x+1,hostY,w-2,62);c.fillStyle='#eef5f8';if(w>50)c.fillText('Видео + звук · '+(i+1),x+6,hostY+15);hostHits.push({x,y:hostY,w,h:62,row});}
 if(liveActive&&liveScene?.audio?.peaks){const peaks=liveScene.audio.peaks,stride=Math.max(1,Math.round(peaks.length/Math.max(1,duration*timelineScale)));c.strokeStyle='#8ab8d4';c.beginPath();for(let i=0;i<peaks.length;i+=stride){const x=8+i/10*timelineScale,amplitude=Math.min(13,Math.max(...peaks.slice(i,i+stride))*24);c.moveTo(x,hostY+43-amplitude);c.lineTo(x,hostY+43+amplitude)}c.stroke();}
 for(const s of editorState.sections){c.strokeStyle='#9988c4';c.beginPath();c.moveTo(8+s.start*timelineScale,24);c.lineTo(8+s.start*timelineScale,y);c.stroke();}
 timelineHits=hostHits;for(const {row,y} of packed){const x=8+row.start*timelineScale,w=Math.max(3,(row.end-row.start)*timelineScale);c.fillStyle=row.kind==='card'?'#276859':'#364f83';c.fillRect(x,y,w,30);c.save();c.beginPath();c.rect(x+3,y,w-6,30);c.clip();c.fillStyle='#fff';c.fillText((row.kind==='card'?row.title:'Видео')+' · '+row.text,x+7,y+19);c.restore();if(editingItem?.id===row.id){c.strokeStyle='#55e1bc';c.lineWidth=2;c.strokeRect(x,y,w,30);if(timelineMode==='resize'){c.fillStyle='#55e1bc';c.fillRect(x,y,5,30);c.fillRect(x+w-5,y,5,30);}}timelineHits.push({x,y,w,h:30,row});}
 let a=optionalTime($('rangeStart').value),b=optionalTime($('rangeEnd').value);if(Number.isFinite(a)&&Number.isFinite(b)&&b>a){c.fillStyle='#ffb1aa24';c.fillRect(8+a*timelineScale,24,(b-a)*timelineScale,height-24);c.strokeStyle='#ffb1aa';for(const t of [a,b]){c.beginPath();c.moveTo(8+t*timelineScale,24);c.lineTo(8+t*timelineScale,height);c.stroke();}$('selectionDuration').textContent='Вырезка: '+timeText(a)+' — '+timeText(b)+' · '+timeText(b-a);}else $('selectionDuration').textContent='Поставьте начало и конец по текущему кадру.';
 c.strokeStyle='#fff';c.lineWidth=2;c.beginPath();c.moveTo(8+playhead*timelineScale,0);c.lineTo(8+playhead*timelineScale,height);c.stroke();positionTimelineMenu();
}
const timelineCanvas=$('montageTimeline');
function positionTimelineMenu(){
 const menu=$('timelineMenu');if(menu.hidden||!editingItem)return;
 const hit=timelineHits.find(h=>h.row.id===editingItem.id);if(!hit){menu.hidden=true;return}
 const r=timelineCanvas.getBoundingClientRect(),box=$('timelineScroll').getBoundingClientRect();
 const y=r.top+hit.y;if(y+hit.h<Math.max(0,box.top)||y>Math.min(window.innerHeight,box.bottom)){menu.hidden=true;return}
 const width=menu.offsetWidth||260,height=menu.offsetHeight||90;
 menu.style.left=Math.max(8,Math.min(window.innerWidth-width-8,r.left+hit.x+hit.w/2-width/2))+'px';
 menu.style.top=Math.max(8,Math.min(window.innerHeight-height-80,y-height-8<8?y+hit.h+8:y-height-8))+'px';
}
function timelineChoose(row){if(row.kind==='host'){timelineMode='';editingItem=row;$('editInspector').hidden=true;$('rangeStart').value=timeText(row.start);$('rangeEnd').value=timeText(row.end);$('timelineMenu').hidden=false;updateTimelineMode();return}if(editingItem?.id!==row.id)timelineMode='';selectEdit(row,false);$('timelineMenu').hidden=false;updateTimelineMode();}
function updateTimelineMode(){
 $('timelineSplit').hidden=false;
 $('timelineMove').hidden=$('timelineResize').hidden=editingItem?.kind==='host';
 $('layerUp').hidden=$('layerDown').hidden=editingItem?.kind!=='card';
 $('timelineMove').classList.toggle('active',timelineMode==='move');$('timelineResize').classList.toggle('active',timelineMode==='resize');
 $('timelineEdges').hidden=timelineMode!=='resize';$('timelineLeft').classList.toggle('active',timelineEdge==='left');$('timelineRight').classList.toggle('active',timelineEdge==='right');
 $('timelineModeHint').textContent=timelineMode==='move'?'Тяните плашку в любом месте':timelineMode==='resize'?'Выберите границу и тяните плашку':'Выберите действие';drawTimeline();
}
$('timelineMove').onclick=()=>{timelineMode='move';updateTimelineMode()};$('timelineResize').onclick=()=>{timelineMode='resize';updateTimelineMode()};
$('timelineLeft').onclick=()=>{timelineEdge='left';updateTimelineMode()};$('timelineRight').onclick=()=>{timelineEdge='right';updateTimelineMode()};
$('timelineMenuClose').onclick=()=>{$('timelineMenu').hidden=true};
window.addEventListener('scroll',positionTimelineMenu,true);
timelineCanvas.onpointerdown=e=>{const r=timelineCanvas.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top,hit=timelineHits.find(h=>x>=h.x-3&&x<=h.x+h.w+3&&y>=h.y&&y<=h.y+h.h);
 if(hit&&editingItem?.id===hit.row.id&&timelineMode){timelineDrag={id:e.pointerId,x,clientX:e.clientX,row:{...hit.row},mode:timelineMode==='move'?'move':timelineEdge,moved:false};e.preventDefault();}
 else timelineDrag={id:e.pointerId,x,clientX:e.clientX,hit,moved:false,scroll:$('timelineScroll').scrollLeft};timelineCanvas.setPointerCapture(e.pointerId);};
timelineCanvas.onpointermove=e=>{const d=timelineDrag;if(!d||d.id!==e.pointerId)return;if(Math.abs(e.clientX-d.clientX)>6)d.moved=true;if(!d.row){if(d.moved)$('timelineScroll').scrollLeft=d.scroll-(e.clientX-d.clientX);return}if(!d.moved)return;const delta=frameTime((e.clientX-d.clientX)/timelineScale),r={...d.row},len=r.end-r.start;
 if(d.mode==='move'){r.start=frameTime(Math.max(0,Math.min(editorState.duration-len,r.start+delta)));r.end=frameTime(r.start+len)}
 else if(d.mode==='left'){const lower=r.kind==='insert'?Math.max(0,r.start+r.source_min-r.source_in):0;r.start=frameTime(Math.max(lower,Math.min(r.end-.1666667,r.start+delta)));if(r.kind==='insert')r.source_in=frameTime(r.source_in+r.start-d.row.start)}
 else{const upper=r.kind==='insert'&&r.source_max!=null?Math.min(editorState.duration,r.start+r.source_max-r.source_in):editorState.duration;r.end=frameTime(Math.min(upper,Math.max(r.start+.1666667,r.end+delta)))}
 dragPreview=r;$('editStart').value=timeText(r.start);$('editEnd').value=timeText(r.end);$('editSource').value=timeText(r.source_in);drawTimeline();};
timelineCanvas.onpointerup=e=>{const d=timelineDrag;if(!d)return;timelineDrag=null;if(d.row&&d.moved&&dragPreview){const r=dragPreview;dragPreview=null;guard(async()=>{try{await editAction({op:'save',id:r.id,start:r.start,end:r.end,source_in:r.source_in,title:r.title,owner:r.owner,text:r.text})}catch(error){await refreshEditor();throw error}});}else if(!d.moved){if(d.hit&&montageTool==='razor'){const [kind,index]=d.hit.row.id.split(':');guard(()=>editAction({op:'razor',kind,index:Number(index),time:frameTime((d.x-8)/timelineScale)}));}else if(d.hit)timelineChoose(d.hit.row);else if(d.row)timelineChoose(d.row);else{$('timelineMenu').hidden=true;seekTimeline((d.x-8)/timelineScale)}}drawTimeline();};
timelineCanvas.onpointercancel=()=>{timelineDrag=null;dragPreview=null;drawTimeline()};
let logoUploadChoosing=false,logoSearchTimer=null,logoSearchSequence=0;
function renderLogos(){const rows=editorState.logos||[],selected=$('logoUploadTeam').value;
 $('logoCount').textContent=rows.filter(x=>x.available).length+' из '+rows.length;$('logoFolder').textContent=editorState.logo_folder||'Папка не выбрана';$('logoRows').replaceChildren();$('logoUploadTeam').replaceChildren();
 for(const r of rows){$('logoUploadTeam').add(new Option(r.team,r.team));const box=line($('logoRows'),'','div');line(box,r.team+' · '+(r.available?'✓ применяется':r.path?'Файл не найден':'Нет логотипа'),'strong');if(r.path)line(box,r.path,'small');
 const b=line(box,'Найти в папке','button');b.onclick=()=>guard(()=>{logoTeam=r.team;logoUploadChoosing=false;return logoBrowse(editorState.logo_folder||'')});
 const upload=line(box,'Загрузить новый','button');upload.onclick=()=>{$('logoUploadTeam').value=r.team;$('logoUploadName').value=r.team;$('logoUploadPanel').open=true;$('logoUploadPanel').scrollIntoView({block:'center'})};
 if(r.path){const clear=line(box,'Убрать','button');clear.onclick=()=>guard(()=>editAction({op:'logos',team:r.team,path:''}));}}
 if(rows.some(r=>r.team===selected))$('logoUploadTeam').value=selected;if(!$('logoUploadFolder').value)$('logoUploadFolder').value=editorState.logo_folder||'';
 if(!$('logoUploadName').value)$('logoUploadName').value=$('logoUploadTeam').value;
}
async function searchLogoFiles(){const seq=++logoSearchSequence,path=logoPath,team=logoTeam;if(!path||!team){$('logoSearchResults').replaceChildren();$('logoSearchStatus').textContent='';return}
 $('logoSearchStatus').textContent='Ищу файлы…';const f=await api('editor-files',{path,kind:'logo',query:$('logoSearch').value});if(seq!==logoSearchSequence||path!==logoPath||team!==logoTeam)return;
 $('logoSearchResults').replaceChildren();$('logoSearchStatus').textContent=f.total?'Найдено: '+f.total+(f.total>300?' · показаны первые 300, уточните поиск':''):'Подходящих файлов нет. Измените поиск или выберите другую папку.';
 for(const x of f.files)fileAction($('logoSearchResults'),x.name,async()=>{await editAction({op:'logos',team,path:x.path});$('logoBrowser').hidden=true});
}
async function logoBrowse(path='',offset=0){const r=await api('folders',{path,offset});logoPath=r.path;$('logoBrowser').hidden=false;$('logoBrowsePath').textContent=(logoTeam?'Логотип: '+logoTeam+' · ':'')+r.path;
 if(!offset){$('logoFiles').replaceChildren();$('logoSearchResults').replaceChildren()}
 $('useLogoFolder').hidden=!!logoTeam||!r.path;$('useLogoFolder').textContent=logoUploadChoosing?'Сохранять новые логотипы сюда':'Применить эту папку';$('logoSearchLabel').hidden=!logoTeam||!r.path;
 if(!offset&&r.path)fileAction($('logoFiles'),'↑ Выше',()=>logoBrowse(r.parent));
 for(const f of r.folders)fileAction($('logoFiles'),'📁 '+f.name,()=>logoBrowse(f.path));if(r.next!=null)fileAction($('logoFiles'),'Ещё папки',()=>logoBrowse(r.path,r.next));
 if(!offset)await searchLogoFiles();$('logoBrowser').scrollIntoView({block:'nearest'});
}
$('logoSearch').oninput=()=>{clearTimeout(logoSearchTimer);logoSearchTimer=setTimeout(()=>searchLogoFiles().catch(errorNotice),250)};
$('chooseLogoFolder').onclick=()=>guard(()=>{logoTeam=null;logoUploadChoosing=false;return logoBrowse()});
$('chooseUploadLogoFolder').onclick=()=>guard(()=>{logoTeam=null;logoUploadChoosing=true;return logoBrowse($('logoUploadFolder').value||'')});
$('useLogoFolder').onclick=()=>guard(async()=>{if(logoUploadChoosing)$('logoUploadFolder').value=logoPath;else await editAction({op:'logos',folder:logoPath});$('logoBrowser').hidden=true});
$('uploadLogo').onclick=()=>guard(async()=>{const file=$('logoUploadFile').files[0];if(!file)throw Error('Выберите изображение с устройства.');if(file.size>8*1024*1024)throw Error('Логотип должен быть не больше 8 МБ.');if(!$('logoUploadFolder').value)throw Error('Выберите папку сохранения на сервере.');if(!$('logoUploadTeam').value)throw Error('Выберите команду выпуска.');
 $('logoUploadStatus').textContent='Загружаю и проверяю изображение…';try{const image=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(Error('Не удалось прочитать файл.'));reader.readAsDataURL(file)});
 await editAction({op:'logos',team:$('logoUploadTeam').value,upload_folder:$('logoUploadFolder').value,file_name:$('logoUploadName').value,image});$('logoUploadFile').value='';$('logoUploadStatus').textContent='Сохранено в выбранную папку и применено к команде.';
 }catch(error){$('logoUploadStatus').textContent='Не загружено: '+error.message;throw error}});
$('backToTimeline').onclick=()=>{$('timelineScroll').scrollIntoView({block:'center'})};

$('timelineSplit').onclick=()=>guard(()=>{const [kind,index]=editingItem.id.split(':');return editAction({op:'razor',kind,index:Number(index),time:playhead})});
$('timelineDelete').onclick=()=>guard(()=>editingItem.kind==='host'?editAction({op:'cut',start:editingItem.start,end:editingItem.end}):editAction({op:'delete',id:editingItem.id}));
$('layerUp').onclick=()=>guard(()=>editAction({op:'layer',id:editingItem.id,direction:'up'}));$('layerDown').onclick=()=>guard(()=>editAction({op:'layer',id:editingItem.id,direction:'down'}));
