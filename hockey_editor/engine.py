from .music_level import bed_filter
"""A cancellable local pipeline. Source media and accepted exports are immutable."""
from pathlib import Path
import hashlib,json,re,math,os,shutil
from . import __version__
from .media import probe,run,audio_extract,Cancelled,audio_stream
from .alignment import align,AlignmentError,SpeechIssue,BoundaryReviewRequired
from .timeline import Plan,Line,Card,keep_ranges,map_time,placements,zoom_windows,frame
from .graphics import card_image

# Recompute raw acoustic caches after adding section search bounds.
ALIGNMENT_VERSION = '0.7.5-align-limits'

def publish_export(temp, target, cache):
    """Publish MP4 last. Exclusive sidecars protect files created during encoding."""
    created=[]
    try:
        for name,suffix in [('timing.srt','.srt'),('edit-plan.json','.timing.json')]:
            dest=target.with_suffix(suffix)
            with (cache/name).open('rb') as src, dest.open('xb') as out:
                created.append((dest,os.fstat(out.fileno())))
                shutil.copyfileobj(src,out)
        if os.name=='nt':
            temp.rename(target)  # Windows refuses to replace an existing name.
        else:
            os.link(temp,target)
    except BaseException:
        for path,stat in created:
            try:
                if os.path.samestat(stat,path.lstat()):path.unlink()
            except OSError:pass
        raise


class Engine:
    def __init__(self,project,index,cache,cancel,log=lambda _:None):
        self.project=project;self.index=index;self.cancel=cancel;self.log=log
        self.cache=Path(cache).resolve();self.cache.mkdir(parents=True,exist_ok=True)

    def check(self):
        if self.cancel.is_set():raise Cancelled('Отменено.')

    def signature(self,source_floor=0):
        def stat(p):
            s=Path(p).stat();return [str(Path(p).resolve()),s.st_size,s.st_mtime_ns]
        from .framing import prepared_script
        data={'microphones':[[stat(k),stat(v)] for k,v in self.project.microphones.items() if k in self.project.host_paths()],'version':ALIGNMENT_VERSION,'host':stat(self.project.host) if len(self.project.host_paths())==1 else [stat(v) for v in self.project.host_paths()],'script':prepared_script(self.project.blocks[self.index]),'floor':frame(source_floor)}
        if self.project.profile not in ('ru_hockey','ru_football','ru_hockey_shorts'):data['profile']=self.project.profile
        return hashlib.sha256(json.dumps(data,ensure_ascii=False).encode()).hexdigest()

    def analyze(self,source_floor=0,speech=None,recover=True):
        if recover and speech is None and self.project.profile.startswith('ru_') and (self.project.recording_times.strip() or self.project.settings.cut_pauses or self.project.profile.startswith('ru_combat')) and getattr(self,'recover_speech',True):
            self.project.validate(self.index)
            from .ru_speech import prepare
            found=prepare(self.project,self.project.blocks,self.cache,self.cancel,self.log)
            speech=found[self.project.blocks[self.index].uid]
        self.restored=False
        try:
            result=self._analyze(source_floor,speech)
        except BoundaryReviewRequired:raise
        except AlignmentError:
            if not recover or not getattr(self,'recover_speech',True) or speech is not None:raise
            from .ru_speech import prepare
            block=self.project.blocks[self.index]
            found=prepare(self.project,[block],self.cache,self.cancel,self.log)
            result=self._analyze(0,found[block.uid])
        from .telegram_cues import ensure
        ensure(result,self.project)
        if (self.project.profile=='uz_football' and not getattr(self,'defer_director',False)
                and (not self.restored or getattr(self,'redo_director',False))):
            from .football_edit import enhance
            result=enhance(self,result)
            self.save_plan(result)
        return result

    def _analyze(self,source_floor=0,speech=None):
        p=self.project;p.validate(self.index);self.check()
        from .review import retain_legacy_edits
        retain_legacy_edits(p)
        if p.profile.startswith('uz_') and all(b.kind=='analysis' for b in p.blocks):
            from .uz_speech import synchronize
            synchronize(p,self.cache,self.cancel,self.log)
        from .editing import saved_plan
        restored=saved_plan(p,self.index)
        if restored is not None and speech is None and restored.source_start>=source_floor-.035 and not (p.blocks[self.index].kind=='intro' and restored.source_end>120):
            self.log('Использую сохранённую монтажную дорожку с вашими правками.')
            if (len(p.host_paths())>1 or p.full_video) and not restored.media:
                from .host_media import sources,media_ranges
                restored.media=media_ranges(p,restored,sources(p),self.cache,self.cancel,self.log)
            self.restored=True
            return restored
        from .goals import montage_block
        block=montage_block(p,self.index,self.cache,self.cancel)
        from .host_media import analysis_source,media_ranges
        audio_source,total,parts=analysis_source(p,self.cache,self.cancel,self.log)
        info={'duration':total}
        if info['duration']>1800:raise ValueError('Поддерживается запись ведущего длительностью до 30 минут.')
        if speech is None and source_floor>=info['duration']-1:raise AlignmentError('В записи не осталось места для следующего разбора. Требуется проверка порядка частей.')
        key=self.signature(source_floor);cached=self.cache/'alignment.json'
        saved=json.loads(cached.read_text(encoding='utf-8')) if cached.exists() else {}
        protected_tail=None
        if speech is not None:
            source,warnings=speech
            source=[Line(**vars(line)) for line in source];warnings=list(warnings)
        elif block.language=='uz' and block.asr_lines:
            source=[Line(**l) for l in block.asr_lines]
            warnings=['Узбекская речь распознана автоматически. Проверьте предпросмотр и написание текста. Тайминги документа не использованы.']
            if p.recording_times.strip():warnings.append('Границы разделов заданы таймкодами записи и уточнены по ближайшей речи (до 2,5 с).')
            warnings.extend(('Проверьте время плашки во вступлении: ' if c['title']=='РАЗБОР МАТЧА' else 'Проверьте распознанную фразу ставки; текст плашки взят из сценария: ')+c['text'] for c in block.speech_cards.values() if c.get('needs_review'))
            if block.kind=='outro' and source and .15<total-source[-1].end<=2:
                # A short farewell may be missing from ASR. Retain original A/V,
                # without extending the Telegram card or inventing spoken text.
                protected_tail=source[-1].end
                source.append(Line('',protected_tail,total,0.))
                warnings.append('Распознавание не охватило короткий конец записи; последние кадры и звук сохранены для проверки прощания.')
            if source[0].start<source_floor-.3:raise ValueError('Границы распознанных разделов пересекаются.')
        elif saved.get('key')==key:
            self.log('Использую сохраненную разметку речи.')
            source=[Line(**l) for l in saved['lines']];warnings=saved['warnings']
        else:
            self.log('Извлекаю голос ведущего…')
            audio=self.cache/'host.wav'
            limit=['-t',min(120,info['duration'])] if block.kind=='intro' else []
            run(['-y','-ss',source_floor,'-i',audio_source,*limit,'-map',audio_stream(audio_source),'-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',audio],self.cancel)
            from .framing import prepared_script
            source,warnings=align(audio,prepared_script(block),self.cache,self.cancel,self.log,language=block.language)
            for line in source:line.start+=source_floor;line.end+=source_floor
            cached.write_text(json.dumps({'key':key,'lines':[vars(l) for l in source],'warnings':warnings},ensure_ascii=False,indent=2),encoding='utf-8')
        if not source or any(l.end<=l.start for l in source):
            raise AlignmentError('Некорректная разметка: требуется ручная проверка границ.')
        if block.kind=='intro' and source[-1].end>120 and not p.recording_times.strip() and not any(l.review_reason for l in source):
            from .alignment import BoundaryReviewRequired
            raise BoundaryReviewRequired(f'Конец вступления определён на {source[-1].end:.2f} с — позже 02:00. Проверьте границу вступления и первого разбора; это не время начала видео.')
        warnings=list(warnings)
        if block.source_hint and (abs(block.source_hint[0]-source[0].start)>3 or block.source_hint[-1]>total+1):
            warnings.append('Таймкоды сценария не совпадают с записью. Использована проверка по речи, а не отметки из текста.')
        start=max(math.ceil(source_floor*30)/30,math.floor((source[0].start-.15)*30)/30)
        end=min(math.floor(info['duration']*30)/30,math.ceil((source[-1].end+.15)*30)/30)
        self.log(f'Найден разбор в исходнике: {start:.2f}–{end:.2f} с.')
        from .host_media import identity
        from .processing_cache import read_json, write_json, stage
        from .voice_safety import REVISION,detect,protect_spoken
        silence_key=hashlib.sha256(json.dumps([identity(audio_source),start,end,REVISION]).encode()).hexdigest()
        silence_file=self.cache/'silence'/f'{silence_key}.json'
        spans=read_json(silence_file)
        if spans is None:
            with stage(self.cache,'Поиск пауз',self.log):
                spans,threshold=detect(audio_source,start,end,self.cache,self.cancel)
                self.log(f'Паузы: безопасный порог {threshold:.1f} дБ; защищаю распознанные слова.')
                write_json(silence_file,spans)
        else:
            self.log('Использую сохранённые границы пауз.')
        if protected_tail is not None:
            limit=protected_tail-start
            spans=[(a,min(b,limit)) for a,b in spans if a<limit and min(b,limit)>a]
        spans=protect_spoken(spans,source,start)
        keep=keep_ranges(end-start,spans,enabled=p.settings.cut_pauses,trim_edges=p.profile.endswith('_shorts'))
        if p.settings.cut_pauses:
            from .speech_cleanup import subtract_ranges
            cuts=[(max(0,frame(a-start)),min(frame(end-start),frame(b-start))) for l in source for a,b in l.omit if b>start and a<end]
            keep=subtract_ranges(keep,cuts)
            if not keep:raise AlignmentError('После очистки не осталось речи. Проверьте сценарий и запись.')
        duration=sum(b-a for a,b in keep)
        lines=[Line(l.text,frame(map_time(l.start-start,keep)),frame(map_time(l.end-start,keep)),l.agreement,l.review_reason,l.recognized,l.review_id) for l in source]
        from .subtitles import cut_words
        for original,line in zip(source,lines):line.words=cut_words(original,line,start,keep)
        meta={c.path:probe(c.path) for c in block.clips}
        if any(not x['video'] for x in meta.values()):raise ValueError('Игровая вставка должна содержать видео.')
        from .football_evidence import speech_only,MISMATCH
        isolated=p.profile=='uz_football' and speech_only(lines)
        if isolated:
            import copy
            block=copy.copy(block);block.title=block.script=block.forecast=''
            inserts,cards,extra=[],[],[MISMATCH]
            self.log(MISMATCH)
        else:
            inserts,cards,extra=placements(block,lines,meta,duration,p.settings.insert_frequency,shorts=p.profile.endswith('_shorts'))
        if block.kind=='analysis' and p.profile.startswith('ru_combat'):
            from .ru_combat import framing_cards as promos
            extra_cards,notes=promos(p,block,lines,duration)
            cards.extend(extra_cards);extra.extend(notes)
        if block.kind!='analysis' and not isolated:
            from .framing import framing_cards
            from .review import framing_draft
            inserts=[];cards,extra=framing_draft(p,block,lines,duration)
        if p.profile in ('ru_football','ru_football_shorts') and p.settings.informative_cards:
            from .football_facts import enrich
            cards=enrich(block,lines,cards)
        if p.profile in ('uz_football','uz_football_shorts') and p.settings.informative_cards:
            from .uz_football_facts import enrich
            cards=enrich(block,lines,cards)
        if p.profile.startswith('uz_combat') and p.settings.informative_cards:
            from .uz_combat_facts import enrich
            cards=enrich(block,lines,cards)
        if p.profile.startswith('ru_combat') and p.settings.informative_cards:
            from .combat_facts import enrich
            cards=enrich(block,lines,cards)
        if p.profile.endswith('_shorts'):
            from .shorts import finish_cards
            cards,inserts=finish_cards(p,block,lines,cards,inserts,duration)
        from .orientation import detect_rotation
        rotation=detect_rotation(p.host,self.cache,self.cancel,self.log) if p.settings.auto_rotate else p.settings.rotate
        plan=Plan(start,end,keep,lines,inserts,cards,list(warnings)+extra,duration,rotation)
        if len(parts)>1 or p.full_video or p.microphones:
            plan.media=media_ranges(p,plan,parts,self.cache,self.cancel,self.log)
        directed=p.profile=='uz_football' and p.settings.informative_cards
        if not directed:
            from .ai_editor import analyze as ai_edit
            ai_edit(plan,block,self.cache,self.cancel,self.log)
        else:
            from .uz_football_facts import editorial
            plan.cards=editorial(plan.cards,block,plan.lines,[] if isolated else [b.title for b in p.blocks if b.kind=='analysis'])
            from .football_editorial import REVISION
            plan.football_cards_revision=REVISION
            # A spoken promo in an analysis is initially a text annotation.
            # Bind it before the review baseline is recorded, as for intro/outro.
            from .telegram_cues import bind_promos
            bind_promos(plan,p,block)
            from .football_tracking import track
            track(plan,p,self.cancel,self.log)
        from .review import attach,preserve_edits
        attach(plan,p.blocks[self.index] if isolated else block,p)
        preserve_edits(p.blocks[self.index].edit_plan,plan)
        if p.profile=='uz_football' and p.settings.informative_cards:
            self.log(f'Информационные плашки на дорожке: {sum(bool(c.visual) for c in plan.cards)}; полноэкранные: {sum(c.visual.get("layout")=="full" for c in plan.cards)}.')
        from .insert_limit import apply
        apply(plan,p.settings.insert_frequency)
        if not directed:
            from .local_ai import annotate
            annotate(plan,self.cache,self.cancel,self.log)
        self.check()
        self.save_plan(plan)
        self.log(f'Разметка готова: {len(lines)} фраз, {len(inserts)} вставок, {duration:.1f} с.')
        return plan

    def save_plan(self,plan):
        (self.cache/'edit-plan.json').write_text(json.dumps(plan.to_dict(),ensure_ascii=False,indent=2),encoding='utf-8')
        def stamp(t):
            ms=round(t*1000);return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
        (self.cache/'timing.srt').write_text('\n\n'.join(f'{i+1}\n{stamp(l.start)} --> {stamp(l.end)}\n{l.text}' for i,l in enumerate(plan.lines))+'\n',encoding='utf-8')

    def render(self,plan,target,draft=False):
        self.check();self.project.validate(self.index)
        import copy
        from .insert_limit import apply
        plan=apply(copy.deepcopy(plan),self.project.settings.insert_frequency)
        from .football_motion import arrange,camera,animated,active as is_motion,FOCUS_Y
        arrange(plan,self.project)
        if not draft and self.project.settings.insert_frequency!='none' and self.project.profile.startswith(('uz_combat','ru_combat')):
            from .goals import unresolved
            if any(unresolved(b) for b in self.project.blocks):raise ValueError('Проверьте боевые вставки или выберите «Оставить ведущего» перед экспортом.')
        from .editing import validate_plan
        validate_plan(plan)
        target=Path(target).resolve();p=self.project;s=p.settings
        shorts=p.profile.endswith('_shorts');cw,ch=(720,1280) if shorts else (1280,720)
        protected=p.host_paths()+list(p.microphones.values())+list(p.assets.values())+[p.music]+[c.path for b in p.blocks for c in b.clips]+[m.path for m in p.matches]+list(p.team_logos.values())
        if any(target==Path(f).resolve() for f in protected if f):raise ValueError('Нельзя записывать результат поверх исходного файла.')
        for path in (target,target.with_suffix('.srt'),target.with_suffix('.timing.json'),target.with_suffix('.partial.mp4')):
            if os.path.lexists(path):raise ValueError('Файл уже существует: '+path.name+'. Выберите новое имя.')
        target.parent.mkdir(parents=True,exist_ok=True)
        self.log('Готовлю ведущего: паузы, очистка голоса и цвет…')
        base=self.cache/'host-prepared.mp4'
        if plan.media:
            from .host_media import prepare_base
            prepare_base(self,plan,base)
        else:
            base=self.cache/'host-prepared.mp4';n=len(plan.keep)
            video="select='"+'+'.join(f'between(n,{round(a*30)},{round(b*30)-1})' for a,b in plan.keep)+"',setpts=N/(30*TB)"
            # Normalize VFR sources before frame-index selection.
            video='fps=30,'+video
            from .video_color import sdr_filter
            color=sdr_filter(p.host)
            if color:video+=','+color.rstrip(',')
            from .orientation import detect_rotation
            rotation=(plan.rotation if plan.rotation is not None else detect_rotation(p.host,self.cache,self.cancel,self.log)) if s.auto_rotate else s.rotate
            if rotation==180:video+=',hflip,vflip'
            elif rotation==90:video+=',transpose=clock'
            elif rotation==270:video+=',transpose=cclock'
            from .shorts_framing import filter_for
            crop=filter_for(p,p.host,rotation,self.cache,self.cancel)
            if crop:video+=','+crop.rstrip(',')
            if s.mirror_host:video+=',hflip'
            video+=f',scale={cw}:{ch}:force_original_aspect_ratio=decrease,pad={cw}:{ch}:(ow-iw)/2:(oh-ih)/2,setsar=1'
            if s.color:video+=',eq=contrast=1.045:saturation=1.035:brightness=-0.004'
            fl=[f'[0:v]{video}[video]',f'[{audio_stream(p.host)}]asplit='+str(n)+''.join(f'[s{i}]' for i in range(n))]
            for i,(a,b) in enumerate(plan.keep):fl.append(f'[s{i}]atrim=start={a:.6f}:end={b:.6f},asetpts=PTS-STARTPTS[a{i}]')
            from .voice_safety import voice_filters,measured_gain
            voice=f'concat=n={n}:v=0:a=1,'+voice_filters(s,measured_gain([p.host],self.cache,self.cancel))
            fl.append(''.join(f'[a{i}]' for i in range(n))+voice+'[voice]')
            args=['-y','-threads','2','-ss',plan.source_start,'-t',plan.source_end-plan.source_start,'-i',p.host]
            if p.music and s.music_volume>0:
                args+=['-stream_loop','-1','-i',p.music]
                fl.append(f'[1:a]'+bed_filter(s,plan.duration)+'[bed]')
                fl.append('[voice]asplit=2[vmain][vside]')
                fl.append('[bed][vside]sidechaincompress=threshold=0.03:ratio=4:attack=20:release=350[duck]')
                fl.append('[vmain][duck]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.85:level=false:latency=true[audio]')
            else:fl.append('[voice]alimiter=limit=0.85:level=false:latency=true[audio]')
            graph=self.cache/'base-filter.txt';graph.write_text(';\n'.join(fl),encoding='utf-8')
            args+=['-filter_complex_threads','2','-filter_complex_script',graph,'-map','[video]','-map','[audio]',
                   '-c:v','libx264','-preset','fast','-crf','19','-threads','4','-pix_fmt','yuv420p','-r','30',
                   '-c:a','aac','-b:a','160k','-ar','48000','-t',plan.duration,base]
            def media_key(path):
                if not path:return None
                st=Path(path).stat();return [str(Path(path).resolve()),st.st_size,st.st_mtime_ns]
            base_key='single:'+hashlib.sha256(json.dumps([media_key(p.host),media_key(p.music),plan.source_start,
                plan.source_end,plan.keep,fl,s.music_db],ensure_ascii=False).encode()).hexdigest()
            ready=self.cache/'host-prepared-v2.txt'
            if not (base.is_file() and ready.exists() and ready.read_text()==base_key):
                ready.unlink(missing_ok=True)
                run(args,self.cancel,self.cache/'base-render.log',lambda t:self.log(f'Подготовка ведущего: {min(100,int(t/plan.duration*100))}%'))
                ready.write_text(base_key)
            else:self.log('Использую подготовленную дорожку ведущего.')
        from .media import normalize_encoded_orientation
        normalize_encoded_orientation(base,self.cancel)
        self.check();self.log('Собираю игровые вставки, наезды до 120% и анимацию…')
        args=['-y','-threads','2','-display_rotation:v:0','0','-noautorotate','-i',base];fl=[];v='0:v';inputs=1
        windows=camera(plan,p.profile) if s.zoom else []
        intro_head=next((m['end']-m['start'] for m in plan.media if m.get('kind')=='disclaimer'),0)
        windows=[w for w in windows if w[0]>=intro_head]
        if windows:
            from .zoom_expression import expression
            z=expression(windows,s.zoom_max-1,p.profile=='uz_football')
            focus_y=f"{FOCUS_Y}*ih*(1-1/zoom)" if p.profile=='uz_football' else "ih/2-ih/zoom/2"
            fl.append(f"[0:v]scale={cw*2}:{ch*2},zoompan=z='{z}':x='iw/2-iw/zoom/2':y='{focus_y}':d=1:s={cw}x{ch}:fps=30[zv]");v='zv'
        from .timeline import game_transitions
        from .shorts import panel_intervals,panel_motion
        split_spans=panel_intervals(plan) if shorts else []
        if split_spans:
            # Move the presenter down continuously; at rest this matches the
            # former crop, without switching abruptly between two compositions.
            motion=panel_motion(plan,s.transitions)
            fl.append(f'[{v}]split=2[portrait][lower]')
            fl.append(f"[portrait][lower]overlay=0:y='65*({motion})':eval=frame[gamebase]");v='gamebase'
        for i,(c,tail,joined_before,joined_after) in enumerate(game_transitions(plan)):
            meta=probe(c.path);fade=(.35 if shorts else .20) if s.transitions else 0
            # Transitions stay INSIDE the selected shot, never pull crowd frames in.
            pre=post=0
            start=c.start;source_length=c.end-c.start;length=source_length+tail
            args+=['-threads','1','-ss',f'{c.source_in:.6f}','-t',f'{source_length:.6f}','-i',c.path]
            gw,gh=(720,404) if shorts else (1280,720)
            filt=f'trim=duration={source_length:.6f},setpts=PTS-STARTPTS,fps=30,scale={gw}:{gh}:force_original_aspect_ratio=decrease,pad={gw}:{gh}:(ow-iw)/2:(oh-ih)/2,setsar=1'
            if tail:filt+=f',tpad=stop_mode=clone:stop_duration={tail:.6f}'
            filt+=',format=rgba'
            if fade:
                fin=pre or min(fade,length/4);fout=post or min(fade,length/4)
                if not joined_before:filt+=f',fade=t=in:st=0:d={fin:.6f}:alpha=1'
                if not joined_after:filt+=f',fade=t=out:st={length-fout:.6f}:d={fout:.6f}:alpha=1'
            fl.append(f'[{inputs}:v]{filt},setpts=PTS+{start:.6f}/TB[clip{i}]');inputs+=1
            nv=f'ins{i}';fl.append(f"[{v}][clip{i}]overlay=0:0:eof_action=pass:repeatlast=0:enable='gte(t,{start:.6f})*lt(t,{start+length:.6f})'[{nv}]");v=nv
        for i,card in enumerate(plan.cards):
            if card.title in ('АРХИВНЫЕ КАДРЫ','КАДРЫ МАТЧА'): continue
            length=card.end-card.start
            if length<.15:continue
            if card.asset:
                if shorts:
                    from .shorts_graphics import asset_filter
                    filt,x,y=asset_filter(card)
                else:
                    from .framing import asset_filter
                    filt,x,y=asset_filter(card,self.cache,self.cancel)
                args+=['-threads','1','-ss',card.source_in,'-i',card.asset]
            elif animated(card,s) and is_motion(card,p.profile):
                from .football_motion import sequence,position,FPS,FRAMES
                image=sequence(card,self.cache)/'%02d.png';x,y=position(card)
                args+=['-threads','1','-framerate',str(FPS),'-i',image]
                # Resample *before* applying the 30 fps timeline offset. A 15 fps
                # PTS otherwise truncates odd-frame starts and exposes the host
                # one or two frames before the end of full-screen scenes.
                filt=f'format=rgba,tpad=stop_mode=clone:stop_duration={length:.6f},fps=30,trim=duration={length+.1:.6f},setpts=PTS-STARTPTS'
            else:
                image=self.cache/f'card-{i}.png';x,y=card_image(card,image,p.team_logos,p.profile)
                args+=['-loop','1','-framerate','30','-i',image]
                hold=length+.1 if is_motion(card,p.profile) else length
                filt=f'trim=duration={hold:.6f},setpts=PTS-STARTPTS,format=rgba'
            edge=min(.35 if shorts and card.asset else .25,length/3)
            divider=card.title in ('СМЕНА МАТЧА','ИТОГИ ВЫПУСКА') or __import__('hockey_editor.football_motion',fromlist=['fullscreen']).fullscreen(card)
            animate=not is_motion(card,p.profile) and (s.transitions if divider or (shorts and card.asset) else s.animate_cards) and card.title!='ПОДПИСКА'
            if animate:filt+=f',fade=t=in:d={edge:.6f}:alpha=1,fade=t=out:st={length-edge:.6f}:d={edge:.6f}:alpha=1'
            if s.wobble and not is_motion(card,p.profile) and not divider and card.title!='ПОДПИСКА' and not (shorts and card.asset):filt+=f",rotate='0.00349*sin(2*PI*t/4+{i})':ow=iw:oh=ih:c=none"
            if is_motion(card,p.profile):
                from .football_motion import filter_motion
                filt,x,y=filter_motion(card,x,y,animated(card,s),s.wobble)
            offset=str(round(card.start*30)) if is_motion(card,p.profile) else f'{card.start:.6f}/TB'
            fl.append(f'[{inputs}:v]{filt},setpts=PTS+{offset}[card{i}]');inputs+=1
            xpos=str(x);ypos=str(y)
            if shorts and not card.asset and card.title!='РАЗБОР МАТЧА' and split_spans:
                from PIL import Image
                with Image.open(image) as artwork:lower=min(1130-artwork.height,float(y)+70)
                active=panel_motion(plan,s.transitions)
                ypos=f'{y}+({lower}-{y})*({active})'
            if s.wobble and not is_motion(card,p.profile) and not divider and card.title!='ПОДПИСКА' and not (shorts and card.asset):
                xpos+=f'+3*sin(2*PI*(t-{card.start:.6f})/3.7+{i})'
                ypos+=f'+2*sin(2*PI*(t-{card.start:.6f})/4.3+{i})'
            if animate and not divider and not (shorts and card.asset):ypos+=f'+16*pow(max(0,1-(t-{card.start:.6f})/{edge:.6f}),2)+16*pow(max(0,1-({card.end:.6f}-t)/{edge:.6f}),2)'
            if animate and divider:xpos+=f'+1280*pow(max(0,1-(t-{card.start:.6f})/{edge:.6f}),2)'
            enabled=f'gte(t,{card.start:.6f})*lt(t,{card.end:.6f})'
            from .football_motion import fullscreen
            def on_air(c):
                # Compare frame indices, not rounded decimal timestamps.
                return f'gte(round(t*30),{round(c.start*30)})*lt(round(t*30),{round(c.end*30)})'
            if is_motion(card,p.profile):enabled=on_air(card)
            if not fullscreen(card):enabled+=''.join(f'*not({on_air(c)})' for c in plan.cards if fullscreen(c))
            if card.title=='РАЗБОР МАТЧА':
                enabled+=''.join(f'*not(between(t,{c.start:.6f},{c.end+tail:.6f}))' for c,tail,_,_ in game_transitions(plan))
            nv=f'panel{i}';fl.append(f"[{v}][card{i}]overlay=x='{xpos}':y='{ypos}':eof_action=pass:repeatlast=0:enable='{enabled}'[{nv}]");v=nv
        width,height=((360,640) if shorts else (640,360)) if draft else (s.width,s.height)
        from .subtitles import enabled as subtitles_enabled
        if subtitles_enabled(p):
            from .subtitles import write_ass,filter_path
            ass=self.cache/'speech-subtitles.ass'
            if write_ass(plan,ass):
                fl.append(f"[{v}]subtitles=filename='{filter_path(ass)}'[captioned]");v='captioned'
        fl.append(f'[{v}]scale={width}:{height},setsar=1,format=yuv420p[final]')
        from .card_sounds import create as card_sounds
        sound=card_sounds(plan,s,self.cache)
        audio_map='0:a:0';audio_codec=['-c:a','copy']
        if sound:
            args+=['-i',sound]
            fl.append(f'[0:a][{inputs}:a]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:level=false:latency=true[fxaudio]')
            audio_map='[fxaudio]';audio_codec=['-c:a','aac','-b:a','192k']
        graph=self.cache/'final-filter.txt';graph.write_text(';\n'.join(fl),encoding='utf-8')
        from tempfile import NamedTemporaryFile
        with NamedTemporaryFile(dir=target.parent,suffix='.partial.mp4',delete=False) as out:
            temp=Path(out.name)
        args+=['-filter_complex_threads','2','-filter_complex_script',graph,'-map','[final]','-map',audio_map,'-c:v','libx264','-preset','ultrafast' if draft else 'fast','-crf','27' if draft else '19','-threads','4',*audio_codec,'-r','30','-t',plan.duration,'-movflags','+faststart',temp]
        try:
            run(args,self.cancel,self.cache/'final-render.log',lambda t:self.log(f'Экспорт: {min(100,int(t/plan.duration*100))}%'))
            self.check()
            normalize_encoded_orientation(temp,self.cancel)
            info=probe(temp)
            if (info['width'],info['height'])!=(width,height) or info['sample_aspect_ratio']!=[1,1] or abs(info['rotation'])>=.01:
                raise ValueError('Неверная ориентация или пропорции готового видео. Экспорт не сохранён.')
            if target.exists():raise ValueError('Файл с выбранным именем появился во время экспорта. Выберите другое имя.')
            self.save_plan(plan)
            try:publish_export(temp,target,self.cache)
            except FileExistsError as error:
                raise ValueError('Файл появился во время экспорта. Выберите другое имя.') from error
        finally:
            temp.unlink(missing_ok=True)
        # Use the exact post-styling timeline and the windows sent to FFmpeg.
        from .run_stats import output
        output(plan,p,windows=windows)
        self.log('Готово: '+str(target))
        return target
