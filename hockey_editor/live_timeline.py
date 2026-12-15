"""Immutable source proxies and an edit decision list, shared by both editors.

Video cache keys never include destination times. Only the lightweight audio
mix depends on cuts; no rendered timeline video exists in this preview path.
"""
import copy, hashlib, json, math, threading, wave
from dataclasses import asdict
from pathlib import Path
from .media import probe, run, audio_stream, Cancelled
from .host_media import identity

CHUNK = 60
VERSION = 'live-source-3'

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

def media_rows(project, plan):
    return plan.media or [dict(path=project.host, start=plan.source_start+a,
        end=plan.source_start+b, rotation=plan.rotation or 0, kind='host') for a,b in plan.keep]

def request_key(project, plan):
    paths={m['path'] for m in media_rows(project,plan)} | {v.path for v in plan.inserts} | {c.asset for c in plan.cards if c.asset}
    paths.update(p for p in [project.music,*project.team_logos.values()] if p)
    data=plan.to_dict()
    for key in ('video_cuts','warnings','review_items','edit_baseline','input_key','football_cards_revision'):data.pop(key,None)
    return digest([VERSION,project.profile,asdict(project.settings),project.host_framing,
                   data,[identity(p) for p in sorted(paths)]])

def proxy_spec(project, row, kind, chunk, cache, cancel):
    path=row['path'];info=probe(path);short=project.profile.endswith('_shorts')
    w,h=(360,640) if short else (640,360)
    start=chunk*CHUNK;length=min(CHUNK,info['duration']-start)
    if length<=0:raise ValueError('Фрагмент выходит за конец исходника: '+Path(path).name)
    from .video_color import sdr_filter
    video=sdr_filter(path)+'fps=30'
    alpha=False;x=y=0
    if kind=='asset':
        from .timeline import Card
        card=Card(0,info['duration'],'','',asset=path)
        card.title=row['title']
        if short:
            from .shorts_graphics import asset_filter
            filt,_,_=asset_filter(card)
            video=filt+ ',scale=iw/2:ih/2';h=640 if card.title=='ТЕЛЕГРАМ' else 202
        else:
            from .framing import asset_filter
            filt,_,_=asset_filter(card,cache,cancel)
            video=filt+',scale=trunc(iw/4)*2:trunc(ih/4)*2'
            alpha=True
            if card.title=='ТЕЛЕГРАМ':x=38;y=-1 # centre vertically after probing proxy
        # Assets start at zero so authored timing stays independent of edits.
        start=0;length=info['duration']
    elif kind=='game':
        h=202 if short else 360
        video+=f',scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1'
    else:
        rot=row.get('rotation',0)
        if rot==180:video+=',hflip,vflip'
        elif rot==90:video+=',transpose=clock'
        elif rot==270:video+=',transpose=cclock'
        if kind!='disclaimer':
            from .shorts_framing import filter_for
            crop=filter_for(project,path,rot,cache,cancel,original=row.get('original',path))
            if crop:video+=','+crop.rstrip(',')
            if project.settings.mirror_host:video+=',hflip'
        video+=f',scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1'
        if project.settings.color and kind!='disclaimer':video+=',eq=contrast=1.045:saturation=1.035:brightness=-0.004'
    key=digest([VERSION,identity(path),kind,start,length,video,alpha])
    return dict(id=key,path=path,start=start,length=length,filter=video,alpha=alpha,x=x,y=y,
                audio=kind in ('host','disclaimer'),has_audio=bool(info['audio']))

def prepare_proxy(spec, root, cancel):
    key=spec['id'];target=root/(key+'.mp4');wav=root/(key+'.wav');meta=root/(key+'.json')
    if target.is_file() and meta.is_file() and (not spec['audio'] or wav.is_file()):
        return json.loads(meta.read_text())
    temp=root/(key+'.partial.mp4');audio_tmp=root/(key+'.partial.wav')
    args=['-y','-threads','2','-ss',spec['start'],'-i',spec['path']]
    video=spec['filter']
    if spec['alpha']:
        video+=' ,format=rgba,split[r][a];[a]alphaextract,format=rgb24[mask];[r]format=rgb24[rgb];[rgb][mask]hstack'
    try:
        args+=['-filter_complex_threads','1','-filter_complex','[0:v]'+video+'[v]',
               '-map','[v]','-an','-t',spec['length'],'-c:v','libx264','-preset','veryfast','-crf','20',
               '-threads','2','-g','30','-pix_fmt','yuv420p','-movflags','+faststart',temp]
        if spec['audio'] and spec['has_audio']:
            args+=['-map',audio_stream(spec['path']),'-vn','-t',spec['length'],'-af','aresample=48000,apad',
                   '-ac','2','-ar','48000','-c:a','pcm_s16le',audio_tmp]
        run(args,cancel)
        if spec['audio'] and not spec['has_audio']:
            run(['-y','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t',spec['length'],'-c:a','pcm_s16le',audio_tmp],cancel)
        info=probe(temp);width=info['width']//(2 if spec['alpha'] else 1);height=info['height']
        result=dict(id=key,file=str(target),wav=str(wav),width=width*2,height=height*2,
                    alpha=spec['alpha'],x=spec['x'],y=(720-height*2)/2 if spec['y']==-1 else spec['y'],length=spec['length'])
        temp.replace(target)
        if spec['audio']:audio_tmp.replace(wav)
        meta.write_text(json.dumps(result),encoding='utf-8')
        return result
    finally:
        temp.unlink(missing_ok=True);audio_tmp.unlink(missing_ok=True)

def build(project, plan, root, cancel, log=lambda _:None):
    from .timeline import game_transitions
    from .football_motion import camera,arrange,FOCUS_Y
    from .shorts import panel_intervals
    from .insert_limit import apply
    plan=apply(copy.deepcopy(plan),project.settings.insert_frequency)
    arrange(plan,project)
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    sources={};specs={};descriptors={};host=[];layers=[];cursor=0
    def spans(row,kind,a,b,dest):
        out=[]
        if kind=='asset':chunks=[0]
        else:chunks=range(int(a//CHUNK),int(max(a,b-1e-7)//CHUNK)+1)
        for chunk in chunks:
            descriptor=(row['path'],row.get('rotation',0),row.get('original'),row.get('title'),kind,chunk)
            if descriptor not in descriptors:descriptors[descriptor]=proxy_spec(project,row,kind,chunk,root,cancel)
            spec=descriptors[descriptor];specs[spec['id']]=spec
            lo=max(a,spec['start']);hi=min(b,spec['start']+spec['length'])
            if hi>lo:out.append(dict(source=spec['id'],start=dest+lo-a,end=dest+hi-a,source_in=lo-spec['start'],kind=kind))
        return out
    for m in media_rows(project,plan):
        kind='disclaimer' if m.get('kind')=='disclaimer' else 'host'
        host+=spans(m,kind,m['start'],m['end'],cursor);cursor+=m['end']-m['start']
    for i,(v,tail,before,after) in enumerate(game_transitions(plan)):
        parts=spans(dict(path=v.path),'game',v.source_in,v.source_in+v.end-v.start,v.start)
        for p in parts:p.update(group_start=v.start,group_end=v.end+tail,fade_in=not before,fade_out=not after,index=i)
        if parts:parts[-1]['end']+=tail;parts[-1]['hold']=tail
        layers+=parts
    for i,c in enumerate(plan.cards):
        if not c.asset:continue
        parts=spans(dict(path=c.asset,title=c.title),'asset',c.source_in,c.source_in+c.end-c.start,c.start)
        for p in parts:p.update(group_start=c.start,group_end=c.end,fade_in=True,fade_out=True,index=i,title=c.title)
        if parts:parts[-1]['end']=c.end
        layers+=parts
    for n,spec in enumerate(specs.values()):
        if cancel.is_set():raise Cancelled()
        log(f'Исходники предпросмотра: {n+1}/{len(specs)}')
        sources[spec['id']]=prepare_proxy(spec,root,cancel)
    from .subtitles import enabled,caption_events
    short=project.profile.endswith('_shorts');s=project.settings
    head=next((m['end']-m['start'] for m in plan.media if m.get('kind')=='disclaimer'),0)
    scene=dict(width=720 if short else 1280,height=1280 if short else 720,duration=plan.duration,
        host=host,layers=layers,sources=sources,panels=panel_intervals(plan) if short else [],
        football_camera=project.profile=='uz_football',zoom_anchor=FOCUS_Y if project.profile=='uz_football' else .5,
        zoom=[w for w in camera(plan,project.profile) if w[0]>=head] if s.zoom else [],
        captions=caption_events(plan) if enabled(project) else [],settings=asdict(s))
    log('Готовлю звуковую дорожку; видео повторно не собирается.')
    scene['audio']=prepare_audio(project,plan,scene,root,cancel)
    return scene

def audio_result(key,target,wav):
    import numpy as np
    meta=wav.with_suffix('.peaks.json')
    if meta.is_file():peaks=json.loads(meta.read_text())
    else:
        peaks=[]
        with wave.open(str(wav),'rb') as src:
            count=max(1,src.getframerate()//10)
            while True:
                data=src.readframes(count)
                if not data:break
                samples=np.frombuffer(data,dtype='<i2').astype(np.float32)/32768
                peaks.append(round(float(np.max(np.abs(samples))),3))
        meta.write_text(json.dumps(peaks))
    return dict(id=key,file=str(target),wav=str(wav),peaks=peaks,peak_rate=10)

def prepare_audio(project,plan,scene,root,cancel):
    from .card_sounds import create
    from .voice_safety import voice_filters,measured_gain
    from .music_level import bed_filter
    s=project.settings;fx=create(plan,s,root)
    audio_settings={k:getattr(s,k) for k in ('denoise','noise_reduction','music_volume','music_db')}
    key=digest(['mix-v2',scene['host'],identity(project.music),audio_settings,identity(fx) if fx else None])
    target=root/(key+'.m4a');wav=root/(key+'-mix.wav')
    if target.is_file() and wav.is_file():return audio_result(key,target,wav)
    joined=root/(key+'-joined.wav');temp=root/(key+'.partial.m4a');temp_wav=root/(key+'-mix.partial.wav')
    try:
        with wave.open(str(joined),'wb') as dst:
            dst.setparams((2,2,48000,0,'NONE','not compressed'))
            for row in scene['host']:
                with wave.open(scene['sources'][row['source']]['wav'],'rb') as src:
                    offset=round(row['source_in']*48000);remaining=round((row['end']-row['start'])*48000)
                    src.setpos(min(offset,src.getnframes()))
                    while remaining:
                        if cancel.is_set():raise Cancelled()
                        count=min(16384,remaining);chunk=src.readframes(count)
                        dst.writeframesraw(chunk+b'\0'*(count*4-len(chunk)));remaining-=count
        gain=measured_gain([m['path'] for m in media_rows(project,plan) if m.get('kind')!='disclaimer'],root,cancel)
        voice=voice_filters(s,gain);head=next((m['end']-m['start'] for m in plan.media if m.get('kind')=='disclaimer'),0)
        args=['-y','-i',joined];fl=[];idx=1
        if head:
            fl+=['[0:a]asplit[headraw][vr]',f'[headraw]atrim=end={head},asetpts=PTS-STARTPTS[head]',
                 f'[vr]atrim=start={head},asetpts=PTS-STARTPTS,{voice}[voicebody]',
                 '[head][voicebody]concat=n=2:v=0:a=1[voice]']
        else:fl+=['[0:a]'+voice+'[voice]']
        if project.music and s.music_volume>0:
            args+=['-stream_loop','-1','-i',project.music];idx+=1
            fl+=['[1:a]'+bed_filter(s,plan.duration)+'[bed]','[voice]asplit[vmain][vside]',
                 '[bed][vside]sidechaincompress=threshold=0.03:ratio=4:attack=20:release=350[duck]',
                 '[vmain][duck]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.85:level=false:latency=true[base]']
        else:fl+=['[voice]alimiter=limit=0.85:level=false:latency=true[base]']
        if fx:
            args+=['-i',fx];fl+=[f'[base][{idx}:a]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:level=false:latency=true[mixed]']
        else:fl+=['[base]anull[mixed]']
        fl+=['[mixed]asplit[mobile][desktop]']
        run(args+['-filter_complex_threads','1','-filter_complex',';'.join(fl),'-map','[mobile]','-t',plan.duration,
            '-c:a','aac','-b:a','160k','-movflags','+faststart',temp,'-map','[desktop]','-t',plan.duration,
            '-ac','2','-ar','48000','-c:a','pcm_s16le',temp_wav],cancel)
        temp.replace(target);temp_wav.replace(wav)
    finally:
        joined.unlink(missing_ok=True);temp.unlink(missing_ok=True);temp_wav.unlink(missing_ok=True)
    return audio_result(key,target,wav)

class Preparation:
    """One coalescing worker, no Tk calls; old jobs cannot replace a newer scene."""
    def __init__(self,root):
        self.root=Path(root)/'live-sources';self.lock=threading.Lock();self.jobs={};self.pending=None;self.worker=None
        self.cancel=threading.Event()
    def request(self,project,plan,retry=False):
        key=request_key(project,plan)
        with self.lock:
            if key in self.jobs and (not retry or self.jobs[key]['status']!='error'):return key
            self.jobs[key]=dict(status='working',message='Подготовка исходников предпросмотра…')
            if self.pending:
                old=self.pending[0]
                if old!=key:self.jobs.pop(old,None)
            self.pending=(key,copy.deepcopy(project),copy.deepcopy(plan))
            if not self.worker or not self.worker.is_alive():
                self.worker=threading.Thread(target=self.work,daemon=True);self.worker.start()
        return key
    def status(self,key):
        with self.lock:return dict(self.jobs.get(key,dict(status='superseded')))
    def work(self):
        while True:
            with self.lock:
                if not self.pending:self.worker=None;return
                key,project,plan=self.pending;self.pending=None
            def log(message):
                with self.lock:
                    if key in self.jobs:self.jobs[key]['message']=message
            try:
                scene=build(project,plan,self.root,self.cancel,log)
                with self.lock:self.jobs[key]=dict(status='ready',scene=scene,message='Живой предпросмотр готов')
            except Exception as e:
                with self.lock:self.jobs[key]=dict(status='error',message=str(e))
            with self.lock:
                while len(self.jobs)>8:self.jobs.pop(next(iter(self.jobs)))

def service(app):
    if not hasattr(app,'live_preparation'):app.live_preparation=Preparation(app.cache_path())
    return app.live_preparation

def schedule(app):
    if not app.plan:return None
    try:return service(app).request(app.project,app.plan)
    except (OSError,ValueError):return None # Source errors remain visible when opening the editor.

# A bounded lock pool prevents the analysis warm-up and final plan from encoding
# the same immutable source concurrently (including their .partial files).
_PROXY_LOCKS=[threading.Lock() for _ in range(32)]
_prepare_proxy_unlocked=prepare_proxy

def prepare_proxy(spec,root,cancel):
    with _PROXY_LOCKS[int(spec['id'][:8],16)%len(_PROXY_LOCKS)]:
        if cancel.is_set():raise Cancelled()
        return _prepare_proxy_unlocked(spec,root,cancel)

def warm_sources(project,root,cancel,stop,log=lambda _:None):
    """Prepare camera proxies while ASR runs; microphones wait for synchronization."""
    if project.microphones:return
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    from .orientation import detect_rotation
    for path in project.host_paths():
        if cancel.is_set() or stop.is_set():return
        rotation=detect_rotation(path,root,cancel,log) if project.settings.auto_rotate else project.settings.rotate
        row=dict(path=path,rotation=rotation,original=path)
        duration=probe(path)['duration']
        for chunk in range(math.ceil(duration/CHUNK)):
            if cancel.is_set() or stop.is_set():return
            if project.profile=='uz_football':
                from .ai_config import free_memory
                available=free_memory()
                if available is not None and available<2*1024**3:
                    log('Недостаточно свободной памяти. Продолжу подготовку предпросмотра после анализа.')
                    return
            prepare_proxy(proxy_spec(project,row,'host',chunk,root,cancel),root,cancel)
