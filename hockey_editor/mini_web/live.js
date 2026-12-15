'use strict';
// Text/logo composition over a reusable video bed. All artwork comes from the
// export renderer; only geometry, scheduling and animation run in the browser.
let liveActive=false,liveScene=null,liveKey='',liveEpoch=0,liveImages=new Map(),livePending=new Set(),liveRetry=new Map(),liveDrag=null,liveHits=[],liveTextTimer;
const liveCanvas=$('liveCanvas');
function clearLiveImages(){for(const a of liveImages.values())URL.revokeObjectURL(a.url);liveImages.clear();livePending.clear();liveRetry.clear();}
function stopLive(){$('liveAudio').pause();$('liveAudio').hidden=true;$('liveStage').classList.remove('live');clearSourcePlayers();liveActive=false;liveScene=null;liveEpoch++;clearLiveImages();liveCanvas.hidden=true;$('liveMove').hidden=true;liveCanvas.classList.remove('moving');$('liveMove').textContent='Двигать плашки на видео';}
async function fetchLiveArt(card,text){
 const epoch=liveEpoch,revision=editorState.revision,k=card.id;
 if(livePending.has(k)||(liveRetry.get(k)||0)>Date.now())return;livePending.add(k);
 try{const r=await api('live-art',{revision,id:k,...(text===undefined?{}:{text})});if(epoch!==liveEpoch||revision!==editorState.revision)return;
 const bytes=Uint8Array.from(atob(r.image),c=>c.charCodeAt(0)),url=URL.createObjectURL(new Blob([bytes],{type:'image/png'}));
 const image=new Image();image.src=url;await image.decode();if(epoch!==liveEpoch){URL.revokeObjectURL(url);return}
 const old=liveImages.get(k);if(old)URL.revokeObjectURL(old.url);liveImages.set(k,{...r,image,url});while(liveImages.size>64){const oldest=liveImages.keys().next().value;URL.revokeObjectURL(liveImages.get(oldest).url);liveImages.delete(oldest)}drawLive();
 }catch(error){liveRetry.set(k,Date.now()+5000);if(epoch===liveEpoch)$('liveStatus').textContent='Плашка не загружена: '+error.message;}
 finally{if(epoch===liveEpoch)livePending.delete(k)}
}
async function refreshLive(){await startLive();}
async function startLive(retry=false){
 if(previewPreparing)return;
 previewPreparing=true;$('livePreview').disabled=true;
 const revision=editorState.revision,position=playhead;
 $('liveAudio').pause();bufferingResume=false;
 try{
 let scene;
 for(;;){scene=await api('live-scene',{revision,retry});retry=false;
  if(editorState.revision!==revision)return;
  if(scene.status==='error')throw Error(scene.message);
  if(scene.status==='ready')break;
  $('previewStatus').textContent=scene.message||'Исходники готовятся автоматически…';
  await new Promise(r=>setTimeout(r,700));
 }
 const previousAudio=liveScene?.audio?.id;
 liveScene=scene;liveKey=scene.key;liveActive=true;liveEpoch++;clearLiveImages();
 previewOffset=0;previewEnd=scene.duration;previewRevision=revision;playhead=Math.min(position,scene.duration-1/30);
 const audio=$('liveAudio');
 if(previousAudio!==scene.audio.id||!audio.src){const stream=await api('live-source',{revision,key:scene.key,id:scene.audio.id});audio.src=stream.url;}
 audio.hidden=false;audio.playbackRate=Number($('editSpeed').value);
 if(audio.readyState)audio.currentTime=playhead;else audio.addEventListener('loadedmetadata',()=>{audio.currentTime=playhead},{once:true});
 $('editVideo').pause();$('editVideo').hidden=true;liveCanvas.hidden=false;$('liveMove').hidden=false;
 $('liveStage').classList.add('live');$('liveStage').style.aspectRatio=scene.width+'/'+scene.height;$('liveStage').style.width='min(100%, '+(48*scene.width/scene.height)+'dvh)';
 $('previewStatus').textContent='Живой монтаж · исходники используются повторно. Вырезки и вставки обновляются без сборки видео.';
 $('liveStatus').textContent='Звук задаёт общие тайминги; при загрузке кадра воспроизведение приостанавливается, чтобы сохранить синхронизацию.';
 updatePlayhead();drawLive();
 }catch(error){if(editorMutating||editorState.revision!==revision)return;throw error;}finally{previewPreparing=false;$('livePreview').disabled=false;if(editorState.revision!==revision&&editorState.duration)setTimeout(()=>startLive().catch(errorNotice),0)}
}
$('livePreview').onclick=()=>guard(()=>startLive(true));
$('liveMove').onclick=()=>{liveCanvas.classList.toggle('moving');$('liveMove').textContent=liveCanvas.classList.contains('moving')?'Закончить перемещение':'Двигать плашки на видео'};
function liveCardDraft(card){
 let c={...card};if(dragPreview?.id===c.id)c={...c,start:dragPreview.start,end:dragPreview.end};
 if(editingItem?.id===c.id&&!$('editInspector').hidden){
  for(const [field,id] of [['offset_x','cardX'],['offset_y','cardY'],['scale','cardScale']]){const v=Number($(id).value);if(Number.isFinite(v))c[field]=v;}
  const a=optionalTime($('editStart').value),b=optionalTime($('editEnd').value);if(Number.isFinite(a)&&Number.isFinite(b)&&b>a){c.start=a;c.end=b}
 }
 return c;
}
function drawLive(){
 if(!liveActive||!liveScene||$('editorPanel').hidden)return;
 const t=liveTime(),s=liveScene.settings;
 const w=liveScene.width,h=liveScene.height;liveCanvas.width=w;liveCanvas.height=h;const ctx=liveCanvas.getContext('2d');liveHits=[];liveAssets=[];drawSources(ctx,t,w,h);let assetCursor=0;
 const paintAssetsBefore=index=>{while(assetCursor<liveAssets.length&&liveAssets[assetCursor].index<index){const a=liveAssets[assetCursor++];if(!liveScene.cards.some(v=>v.visual?.design==='football-motion-1'&&v.visual?.layout==='full'&&v.visual.source===liveCardDraft(v).text&&v.start<=t&&t<v.end))ctx.drawImage(a.canvas,0,0)}};
 for(const row of liveScene.cards){paintAssetsBefore(row.index);const c=liveCardDraft(row);if(!(c.start<=t&&t<c.end))continue;if(c.visual?.layout!=='full'&&liveScene.cards.some(v=>v.visual?.design==='football-motion-1'&&v.visual?.layout==='full'&&v.visual.source===liveCardDraft(v).text&&v.start<=t&&t<v.end))continue;
 if(c.title==='РАЗБОР МАТЧА'&&liveScene.games.some(([a,b])=>a<=t&&t<=b))continue;
 const art=liveImages.get(c.id);if(!art){if(livePending.size<3)fetchLiveArt(row);continue}
 const scale=Math.max(.25,Math.min(2,c.scale||1));let x=art.x+(c.offset_x||0),y=art.y+(c.offset_y||0);const iw=Math.round(art.width*scale),ih=Math.round(art.height*scale);
 const elapsed=t-c.start,left=c.end-t,edge=Math.min(.25,(c.end-c.start)/3),divider=['СМЕНА МАТЧА','ИТОГИ ВЫПУСКА'].includes(c.title)||c.visual?.layout==='full',animate=(divider?s.transitions:s.animate_cards)&&c.title!=='ПОДПИСКА';
 if(h>w&&c.title!=='РАЗБОР МАТЧА'){for(const [a,b] of liveScene.panels){if(a<=t&&t<b){const e=Math.min(.35,(b-a)/3),amount=s.transitions?(1-Math.cos(Math.PI*Math.min(1,(t-a)/e,(b-t)/e)))/2:1;y+=(Math.min(1130-ih,y+70)-y)*amount;break}}}
 let rotation=0;if(!art.motion&&s.wobble&&!divider&&c.title!=='ПОДПИСКА'){rotation=.00349*Math.sin(2*Math.PI*elapsed/4+c.index);x+=3*Math.sin(2*Math.PI*elapsed/3.7+c.index);y+=2*Math.sin(2*Math.PI*elapsed/4.3+c.index)}
 if(!art.motion&&animate){ctx.globalAlpha=Math.max(0,Math.min(1,elapsed/edge,left/edge));if(divider)x+=1280*Math.max(0,1-elapsed/edge)**2;else y+=16*Math.max(0,1-elapsed/edge)**2+16*Math.max(0,1-left/edge)**2;}
 const motionOn=['СМЕНА МАТЧА','ИТОГИ ВЫПУСКА'].includes(c.title)?s.transitions:s.animate_cards;
 let sprite=11;
 if(art.motion){
  const seed=art.seed||0,len=Math.max(1,Math.round(c.end*30)-Math.round(c.start*30)),n=Math.max(0,Math.round(t*30)-Math.round(c.start*30));
  const a=Math.min(19+seed,Math.floor((len-1)/2)),b=Math.min(11+seed%4,Math.floor((len-1)/3));
  if(motionOn)sprite=Math.max(0,Math.min(11,a?Math.floor((n+.49999)*11/a):11,b?Math.ceil((len-1-n-.49999)*11/b):11));
  if(s.wobble&&art.layout!=='full'){
   const phase=elapsed*(1.54+.074*seed)+seed,follow=(1-Math.cos(Math.PI*Math.min(1,elapsed*30/len)))/2;
   rotation=.0055*Math.sin(phase*.72);x+=3.3*Math.sin(phase)+(art.drift?.[0]||0)*follow;y+=3.8*Math.cos(phase*.83)+(art.drift?.[1]||0)*follow;
  }
 }
 ctx.save();ctx.translate(x+iw/2,y+ih/2);ctx.rotate(rotation);art.motion?ctx.drawImage(art.image,(sprite%4)*(art.width/2),Math.floor(sprite/4)*(art.height/2),art.width/2,art.height/2,-iw/2,-ih/2,iw,ih):ctx.drawImage(art.image,-iw/2,-ih/2,iw,ih);ctx.restore();ctx.globalAlpha=1;
 liveHits.push({card:c,x,y,w:iw,h:ih});if(editingItem?.id===c.id){ctx.strokeStyle='#55e1bc';ctx.lineWidth=3;ctx.strokeRect(x,y,iw,ih)}
 }
 paintAssetsBefore(Infinity);drawCaption(ctx,t);
 // Fetch imminent artwork before its first frame, without an unbounded queue.
 for(const c of liveScene.cards){if(c.end>t&&c.start<t+3&&!liveImages.has(c.id)&&!livePending.has(c.id)&&livePending.size<3)fetchLiveArt(c);}
}
function liveTick(){if(liveActive&&$('editorPanel').hidden){bufferingResume=false;$('liveAudio').pause()}if(liveActive&&!$('editorPanel').hidden){
 const audio=$('liveAudio');if(previewPreparing||editorMutating){bufferingResume=false;audio.pause()}if(!audio.paused){playhead=Math.min(liveScene.duration,audio.currentTime);updatePlayhead()}
 drawLive();
 }requestAnimationFrame(liveTick)}requestAnimationFrame(liveTick);
for(const id of ['cardX','cardY','cardScale','editStart','editEnd'])$(id).addEventListener('input',drawLive);
$('editText').addEventListener('input',()=>{clearTimeout(liveTextTimer);const id=editingItem?.id,text=$('editText').value;liveTextTimer=setTimeout(async()=>{if(!liveActive||editingItem?.id!==id)return;const c=liveScene.cards.find(c=>c.id===id);if(!c||!text.trim())return;while(livePending.has(id)){await new Promise(r=>setTimeout(r,100));if(editingItem?.id!==id||$('editText').value!==text)return}if($('editText').value===text)await fetchLiveArt(c,text);},350)});
function livePoint(e){const r=liveCanvas.getBoundingClientRect();return {x:(e.clientX-r.left)*liveScene.width/r.width,y:(e.clientY-r.top)*liveScene.height/r.height}}
liveCanvas.onpointerdown=e=>{if(!liveActive)return;const p=livePoint(e),hit=[...liveHits].reverse().find(a=>p.x>=a.x&&p.x<=a.x+a.w&&p.y>=a.y&&p.y<=a.y+a.h);if(!hit)return;const row=editorState.items.find(c=>c.id===hit.card.id);if(!row)return;$('liveAudio').pause();selectEdit(row,false);liveDrag={pointer:e.pointerId,...p,offset_x:hit.card.offset_x||0,offset_y:hit.card.offset_y||0};liveCanvas.setPointerCapture(e.pointerId);e.preventDefault()};
liveCanvas.onpointermove=e=>{if(!liveDrag||liveDrag.pointer!==e.pointerId)return;const p=livePoint(e);$('cardX').value=Math.round(Math.max(-1280,Math.min(1280,liveDrag.offset_x+p.x-liveDrag.x)));$('cardY').value=Math.round(Math.max(-1280,Math.min(1280,liveDrag.offset_y+p.y-liveDrag.y)));drawLive()};
liveCanvas.onpointerup=()=>{liveDrag=null};liveCanvas.onpointercancel=()=>{liveDrag=null};

// Audio is the master clock. Source videos are reusable, muted decoders.
const sourcePlayers=new Map();let bufferingResume=false,liveAssets=[];
function clearSourcePlayers(){for(const p of sourcePlayers.values()){p.video.pause();p.video.removeAttribute('src');p.video.load()}sourcePlayers.clear();bufferingResume=false;}
function liveTime(){return $('liveAudio').readyState?$('liveAudio').currentTime:playhead;}
function seekLive(t){bufferingResume=false;const audio=$('liveAudio');audio.pause();playhead=frameTime(Math.max(0,Math.min(editorState.duration-1/30,t)));if(audio.readyState)audio.currentTime=playhead;updatePlayhead();drawLive();}
function decoderKey(row){return row.source+'|'+row.kind+'|'+(row.index??0)}
function sourcePlayer(row){
 const id=decoderKey(row);let p=sourcePlayers.get(id);if(p){p.used=performance.now();return p}
 const video=document.createElement('video');video.muted=true;video.playsInline=true;video.preload='auto';
 p={video,used:performance.now(),loading:true};sourcePlayers.set(id,p);
 const key=liveKey,revision=editorState.revision;
 api('live-source',{revision,key,id:row.source}).then(stream=>{if(sourcePlayers.get(id)!==p)return;video.src=stream.url;p.loading=false}).catch(error=>{sourcePlayers.delete(id);$('previewStatus').textContent=error.message});
 return p;
}
function readyFrame(row,t){
 const p=sourcePlayer(row),v=p.video,source=liveScene.sources[row.source];
 const local=Math.max(0,Math.min(source.length-1/30,row.source_in+Math.min(t,row.end-(row.hold||0)-1/30)-row.start));
 const running=!$('liveAudio').paused&&!bufferingResume&&t<row.end-(row.hold||0)-1/30;
 if(v.readyState>=1&&!v.seeking&&Math.abs(v.currentTime-local)>.09)v.currentTime=local;
 v.playbackRate=Number($('editSpeed').value);
 if(running&&v.paused)v.play().catch(()=>{});else if(!running&&!v.paused)v.pause();
 return v.readyState>=2&&!v.seeking&&Math.abs(v.currentTime-local)<.18?v:null;
}
function drawSources(ctx,t,w,h){
 const host=liveScene.host.find(r=>r.start<=t&&t<r.end)||liveScene.host.at(-1);
 const active=[host,...liveScene.layers.filter(r=>r.start<=t&&t<r.end)];
 const frames=active.map(r=>readyFrame(r,t)),audio=$('liveAudio');
 if(frames.some(v=>!v)){
  if(!audio.paused){bufferingResume=true;audio.pause()}
  ctx.fillStyle='#101820';ctx.fillRect(0,0,w,h);ctx.fillStyle='#fff';ctx.font='24px system-ui';ctx.fillText('Загружаю кадр…',30,50);
 }else{
  if(bufferingResume){bufferingResume=false;audio.play().catch(()=>{});}
  let z=1;for(const [a,b,c,d] of liveScene.zoom){let amount=0;if(a<=t&&t<=b)amount=(1-Math.cos(Math.PI*(t-a)/Math.max(.001,b-a)))/2;else if(b<t&&t<c)amount=1;else if(c<=t&&t<=d)amount=(1+Math.cos(Math.PI*(t-c)/Math.max(.001,d-c)))/2;z+=(liveScene.settings.zoom_max-1)*amount*(liveScene.football_camera && b-a>=1.5 ? .42 : 1);}
  const v=frames[0],dx=v.videoWidth*(1-1/z)/2,dy=v.videoHeight*(1-1/z)*(liveScene.zoom_anchor ?? (liveScene.football_camera ? .05 : .5));
  ctx.drawImage(v,dx,dy,v.videoWidth/z,v.videoHeight/z,0,0,w,h);
  for(const [a,b] of liveScene.panels){if(a<=t&&t<b){const e=Math.min(.35,(b-a)/3),amount=liveScene.settings.transitions?(1-Math.cos(Math.PI*Math.min(1,(t-a)/e,(b-t)/e)))/2:1;ctx.drawImage(v,dx,dy,v.videoWidth/z,v.videoHeight/z,0,65*amount,w,h);break;}}
  active.slice(1).forEach((row,i)=>{const src=liveScene.sources[row.source],v=frames[i+1],game=row.kind==='game',short=h>w,sub=row.title==='ПОДПИСКА',s=liveScene.settings;
   const a=row.group_start,b=row.group_end,elapsed=t-a,edge=Math.min(game?(short?.35:.20):(short?.35:.25),(b-a)/(game?4:3));
   const animate=game||short?s.transitions:s.animate_cards;
   const output=ctx;if(!game){const player=sourcePlayers.get(decoderKey(row)),layer=player.layer||(player.layer=document.createElement('canvas'));if(layer.width!==w||layer.height!==h){layer.width=w;layer.height=h;}ctx=layer.getContext('2d');ctx.clearRect(0,0,w,h);liveAssets.push({index:row.index,canvas:layer});}
   ctx.save();ctx.globalAlpha=animate&&!sub?Math.max(0,Math.min(1,row.fade_in?(t-a)/edge:1,row.fade_out?(b-t)/edge:1)):1;
   let x=src.x,y=src.y,rotation=0;
   if(!game&&!short&&!sub){if(s.wobble){rotation=.00349*Math.sin(2*Math.PI*elapsed/4+row.index);x+=3*Math.sin(2*Math.PI*elapsed/3.7+row.index);y+=2*Math.sin(2*Math.PI*elapsed/4.3+row.index)}if(animate)y+=16*Math.max(0,1-elapsed/edge)**2+16*Math.max(0,1-(b-t)/edge)**2;}
   ctx.translate(x+src.width/2,y+src.height/2);ctx.rotate(rotation);
   if(src.alpha){const p=sourcePlayers.get(decoderKey(row));if(!p.canvas)p.canvas=document.createElement('canvas');const c=p.canvas;c.width=v.videoWidth;c.height=v.videoHeight;const d=c.getContext('2d',{willReadFrequently:true});d.drawImage(v,0,0);const half=c.width/2,pixels=d.getImageData(0,0,half,c.height),mask=d.getImageData(half,0,half,c.height);for(let n=3;n<pixels.data.length;n+=4)pixels.data[n]=mask.data[n-3];d.putImageData(pixels,0,0);ctx.drawImage(c,0,0,half,c.height,-src.width/2,-src.height/2,src.width,src.height);
   }else ctx.drawImage(v,-src.width/2,-src.height/2,src.width,src.height);
   ctx.restore();ctx=output;
  });
  liveAssets.sort((a,b)=>a.index-b.index);
 }
 // Preload the following ranges; keep the decoder count bounded on phones.
 const wanted=new Set(active.map(decoderKey));for(const r of [...liveScene.host,...liveScene.layers])if(r.start>t&&r.start<t+2){wanted.add(decoderKey(r));sourcePlayer(r)}
 for(const [id,p] of [...sourcePlayers].sort((a,b)=>a[1].used-b[1].used)){if(!wanted.has(id)){p.video.pause();if(sourcePlayers.size>6){p.video.removeAttribute('src');p.video.load();sourcePlayers.delete(id)}}}
}
function drawCaption(ctx,t){const e=liveScene.captions.find(e=>e.start<=t&&t<e.end);if(!e)return;ctx.save();ctx.font='bold 44px Arial';const width=ctx.measureText(e.text).width,size=Math.min(44,Math.max(16,Math.floor(44*576/Math.max(1,width))));ctx.font='bold '+size+'px Arial';let x=340-ctx.measureText(e.text).width/2;ctx.textBaseline='middle';ctx.lineWidth=6;ctx.strokeStyle='#201914';ctx.lineJoin='round';for(let i=0;i<e.words.length;i++){const word=e.words[i];ctx.strokeText(word,x,1180);ctx.fillStyle=i===e.active?'#ffc65b':'white';ctx.fillText(word,x,1180);x+=ctx.measureText(word+' ').width}ctx.restore();}
$('liveAudio').addEventListener('pause',()=>{for(const p of sourcePlayers.values())p.video.pause()});
$('liveAudio').addEventListener('seeking',()=>{playhead=$('liveAudio').currentTime;updatePlayhead()});
document.addEventListener('keydown',e=>{if($('editorPanel').hidden||/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)||e.target.isContentEditable||e.ctrlKey||e.metaKey||e.altKey)return;let handled=true;
 if(e.code==='Space'){const a=$('liveAudio');if(liveActive){bufferingResume=false;a.paused?a.play().catch(errorNotice):a.pause()}}
 else if(e.code==='KeyC')setMontageTool('razor');
 else if(e.code==='KeyV')setMontageTool('cursor');
 else if(e.code==='Delete'&&editingItem)$('timelineDelete').click();
 else if(e.code==='KeyI'){$('rangeStart').value=timeText(playhead);drawTimeline()}
 else if(e.code==='KeyO'){$('rangeEnd').value=timeText(playhead);drawTimeline()}
 else if(e.code==='ArrowLeft'||e.code==='ArrowRight')seekTimeline(playhead+(e.code==='ArrowLeft'?-1:1)*(e.shiftKey?1:1/30));
 else handled=false;if(handled)e.preventDefault();});

document.addEventListener("visibilitychange",()=>{if(document.hidden){bufferingResume=false;$("liveAudio").pause()}});
