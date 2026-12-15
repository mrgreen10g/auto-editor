"""Local lexical fallback for continuous Russian episodes; script text is retained."""
import copy,hashlib,json,os,re,urllib.request
from pathlib import Path
from difflib import SequenceMatcher
import numpy as np
from .alignment import AlignmentError,split_script,spoken
from .timeline import Line
from .media import Cancelled,run
from .run_stats import timed,note

MODEL_REPO='Systran/faster-whisper-small'
MODEL_REV='536b0662742c02347bc0e980a01041f333bce120'
DIGESTS={
 'config.json':'b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828',
 'tokenizer.json':'fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab',
 'vocabulary.txt':'34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913',
 'model.bin':'3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671',
}

def model_path(cancel,log):
    folder=Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.cache')))/'HockeyAutoEditor'/'Models'/'russian-small'
    folder.mkdir(parents=True,exist_ok=True)
    for name,digest in DIGESTS.items():
        target=folder/name;marker=target.with_suffix(target.suffix+'.sha256')
        if target.is_file() and marker.is_file() and marker.read_text()==digest:continue
        log('Первая настройка запасного распознавания русской речи: ~460 МБ один раз. '+name)
        temp=target.with_suffix(target.suffix+'.part');h=hashlib.sha256();size=0;last=0
        try:
            with urllib.request.urlopen(f'https://huggingface.co/{MODEL_REPO}/resolve/{MODEL_REV}/{name}',timeout=30) as src,temp.open('wb') as out:
                while True:
                    if cancel.is_set():raise Cancelled('Отменено.')
                    data=src.read(1024*1024)
                    if not data:break
                    out.write(data);h.update(data);size+=len(data)
                    if size-last>=25*1024*1024:log(f'Модель русской речи: загружено {size//1024//1024} МБ');last=size
            if h.hexdigest()!=digest:raise ValueError('Проверка модели русской речи не пройдена. Повторите загрузку.')
            temp.replace(target);marker.write_text(digest)
        finally:temp.unlink(missing_ok=True)
    return folder

def recording_key(project):
    from .host_media import identity
    return hashlib.sha256(json.dumps([MODEL_REV,'nhl-names-v1',recognition_prompt(project),[identity(p) for p in project.host_paths()]+[identity(project.microphones[p]) for p in project.host_paths() if project.microphones.get(p)]]).encode()).hexdigest()

def recognition_prompt(project):
    if project.profile=='ru_cs':
        from .cs import mentioned,DICTIONARY,PLAYERS,aliases
        text=' '.join(b.script for b in project.blocks)
        names=list(dict.fromkeys(n for b in project.blocks for n in mentioned(b.title)))
        names+=[p for p in PLAYERS if any(a.lower() in text.lower() for a in aliases(p))]
        return ('Counter-Strike 2; Mirage; Dust2; Nuke; Ancient; Inferno; Anubis; Cache; '+ '; '.join(' / '.join(DICTIONARY[n]) for n in dict.fromkeys(names)))[:1500]

    if project.profile.startswith('ru_combat'):
        from .graphics import block_teams
        from .fighters import name_spellings
        return '; '.join(dict.fromkeys(v for b in project.blocks for n in block_teams(b.title) if n for v in name_spellings(n)))[:1500]
    from .nhl_players import prompt_names
    if 'football' in project.profile:
        from .football_players import mentioned_names as prompt_names
    text='\n'.join(b.script for b in project.blocks)
    names=prompt_names(text)
    if 'football' in project.profile or '_top5_' in project.profile:names=[b.title for b in project.blocks]+names
    return '; '.join(names)[:1500] or None

@timed('speech')
def transcribe(project,cache,cancel,log):
    folder=Path(cache)/'ru-speech';folder.mkdir(parents=True,exist_ok=True)
    saved=folder/(recording_key(project)+'.json')
    if saved.exists():
        note(speech_cache=True)
        log('Использую сохранённое распознавание русской речи.')
        return json.loads(saved.read_text(encoding='utf-8'))
    os.environ['HF_HUB_DISABLE_TELEMETRY']='1';os.environ['DO_NOT_TRACK']='1'
    model_dir=model_path(cancel,log)
    from .speech_cache import prepared_audio, recognize
    audio=prepared_audio(project,folder,cancel,log)
    from .speech_cache import with_model
    result=with_model(model_dir,lambda model:recognize(model,audio,saved.with_suffix('.raw.json'),
                      'ru',recognition_prompt(project),cancel,log),log)
    # Empty ASR is handled by a fully reviewable script draft, not a lost episode.
    temp=saved.with_suffix('.tmp');temp.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(saved)
    return result

def tokens(text,cs=False):
    from .ru_lexical import normalized
    text=normalized(text)
    if cs:
        from .cs import normalize_speech as cs_speech
        text=cs_speech(text)
    from .nhl import speech_names
    from .nhl_players import normalize_speech
    text=speech_names(normalize_speech(text.lower().replace('ё','е')))
    # Local ASR spelling variants of club names. Do not rewrite the original
    # recognized text displayed to the reviewer or numeric forecast terms.
    text=re.sub(r'\b(?:салават|соловат|словат)\s+юл(?:аев|айев|айов)\b','салават юлаев',text)
    text=re.sub(r'\bметалург([а-я]*)\b',r'металлург\1',text)
    text=re.sub(r'\bнефтихимик([а-я]*)\b',r'нефтехимик\1',text)
    text=re.sub(r'(\d)\s*([,.])\s*(\d)',r'\1\2\3',text)
    text=re.sub(r'\bcska\b|\bцск\b','цска',text)
    text=re.sub(r'\b(?:ska|sk)\b','ска',text)
    halves={'одного':'один','одной':'один','двух':'два','трех':'три','четырех':'четыре','пяти':'пять','шести':'шесть','семи':'семь','восьми':'восемь','девяти':'девять'}
    text=re.sub(r'\b('+ '|'.join(halves) +r')\s+с\s+половиной',lambda m:halves[m[1]]+' половина',text)
    text=re.sub(r'\b(\d+)[,.]5\b',lambda m:spoken(m[1])+' половина',text)
    text=spoken(text)
    return [w if len(w)<6 else w[:6] for w in re.findall(r'[а-яa-z]+',text)]

def _align_episode(blocks,segments):
    """One monotone mapping for the whole script, not independent phrase searches."""
    from .framing import prepared_script
    from .team_names import normalize
    from functools import partial
    tokenize=partial(tokens,cs=bool(blocks and blocks[0].sport=="cs"))
    rows=[];script=[];source=[];stamps=[]
    for block in blocks:
        for index,text in enumerate(split_script(prepared_script(block))):
            ts=tokenize(text);lo=len(script);script+=ts
            heading=block.kind=='analysis' and index==0 and normalize(text).strip('. ') == normalize(block.title).strip('. ')
            rows.append((block.uid,text,lo,len(script),heading))
    for w in speech_word_units([w for s in segments for w in s['words']],cs=bool(blocks and blocks[0].sport=='cs')):
        ts=tokenize(w['word'])
        for i,token in enumerate(ts):
            source.append(token)
            span=(w['end']-w['start'])/len(ts)
            stamps.append((w['start']+i*span,w['start']+(i+1)*span))
    if not script or not source:raise AlignmentError('Не найден текст или голос для сопоставления выпуска.')
    mapping={}
    for a,b,size in SequenceMatcher(None,script,source,autojunk=False).get_matching_blocks():
        for i in range(size):mapping[a+i]=b+i
    if len(mapping)<.55*len(script):raise AlignmentError('Распознанная речь существенно отличается от полного сценария. Проверьте запись и текст выпуска.')
    keys=sorted(mapping);starts=[stamps[mapping[k]][0] for k in keys]
    result={b.uid:[] for b in blocks};warnings={b.uid:[] for b in blocks};pending=[]
    for uid,text,lo,hi,heading in rows:
        matched=[k for k in range(lo,hi) if k in mapping]
        if heading and len(matched)<max(1,(hi-lo)/2):
            warnings[uid].append('Заголовок разбора не прочитан отдельно; начало взято по первой произнесённой фразе.')
            continue
        coverage=len(matched)/max(1,hi-lo)
        if not matched or (hi-lo>=8 and coverage<.35):
            raise AlignmentError('Не удалось подтвердить фразу по русской речи: «'+text+'». Проверьте эту фразу в сценарии и записи.')
        start=float(np.interp(lo,keys,starts))
        end=stamps[mapping[matched[-1]]][1]
        if hi-lo>=8 and coverage<.7:warnings[uid].append('Проверьте фразу по распознанным словам: '+text)
        pending.append((uid,text,start,end,coverage))
    for i,(uid,text,start,end,coverage) in enumerate(pending):
        if i+1<len(pending):end=pending[i+1][2]
        if end-start<.15:raise AlignmentError('Слишком короткое совпадение фразы: '+text)
        result[uid].append(Line(text,start,end,0. if coverage>=.7 else 1.))
    # Preserve a short spoken sign-off omitted from the written script.
    last=result[blocks[-1].uid][-1] if result[blocks[-1].uid] else None
    if last and blocks[-1].kind=='outro':
        tail=[w for s in segments for w in s['words'] if w['start']>=last.end-.01 and w['end']<=last.end+2]
        if tail and tail[-1]['end']-last.end<=2 and tokens(' '.join(w['word'] for w in tail)) in (['пока'],['всем','пока']):
            last.end=tail[-1]['end']
    previous=0
    for block in blocks:
        lines=result[block.uid]
        if not lines:raise AlignmentError('В записи не найден раздел: '+block.title)
        if block.kind=='intro' and (lines[0].start>=120 or lines[-1].end>120):
            raise AlignmentError('Начало не подтверждено в первых двух минутах записи. Проверьте вступление.')
        if lines[0].start<previous-.001:raise AlignmentError('Нарушен порядок разделов: '+block.title)
        previous=lines[-1].end
        warnings[block.uid].insert(0,'Разметка восстановлена по распознанным словам. Текст плашек сохранён из сценария; проверьте предпросмотр.')
    return {uid:(lines,warnings[uid]) for uid,lines in result.items()}

def align_episode(blocks,segments):
    from .speech_boundaries import first_analysis_start,slice_segments
    boundary=first_analysis_start(blocks,segments)
    if boundary is None:return _align_episode(blocks,segments)
    left=_align_episode(blocks[:1],slice_segments(segments,0,boundary))
    right=_align_episode(blocks[1:],slice_segments(segments,boundary,float('inf')))
    right[blocks[1].uid][0][0].start=boundary
    left[blocks[0].uid][0][-1].end=boundary
    return {**left,**right}


def prepare(project,blocks,cache,cancel,log):
    segments=transcribe(project,cache,cancel,log)
    from .speech_cleanup import remove_retakes
    cuts=[]
    if project.settings.cut_pauses:
        from .speech_cleanup import acoustic_evidence,acoustic_cleanup,merge_ranges
        regions,duration=acoustic_evidence(project,cache,cancel,log)
        from .speech_retry import improve
        segments=improve(project,segments,regions,duration,cache,cancel,log)
        segments,pauses=acoustic_cleanup(segments,regions,duration,trim_edges=project.profile.endswith('_shorts'))
        segments,cuts=remove_retakes(blocks,segments)
        retake_count=len(cuts)
        if pauses:log(f'Подтверждено длинных пауз без речи: {len(pauses)}.')
        cuts=merge_ranges(cuts+pauses)
        if retake_count:log(f'Удалены повторные неудачные дубли: {retake_count}.')
    try:
        if project.recording_times.strip():
            from .recording_times import recording_ranges
            from .speech_boundaries import slice_segments
            from .review import draft_alignment
            result={}
            ranges=recording_ranges(project,segments)
            owners=[project.intro,*project.blocks,project.outro]
            by_id={b.uid:r for b,r in zip(owners,ranges)}
            for block in blocks:
                lo,hi=by_id[block.uid]
                local=slice_segments(segments,lo,hi)
                local=copy.deepcopy(local)
                for segment in local:
                    segment['start']-=lo;segment['end']-=lo
                    for word in segment['words']:word['start']-=lo;word['end']-=lo
                recovered=draft_alignment([block],local,hi-lo,'Ручные границы: проверьте сомнительные фразы.')
                for line in recovered[block.uid][0]:line.start+=lo;line.end+=lo
                result.update(recovered)
        else:result=align_episode(blocks,segments)
    except AlignmentError as error:
        from .review import draft_alignment
        from .host_media import sources
        duration=sum(p['duration'] for p in sources(project))
        result=draft_alignment(blocks,segments,duration,str(error))
        log('Создана черновая разметка. Сомнительные фразы сохранены для ручной проверки.')
    for b in blocks:
        lines,_=result[b.uid]
        if lines:lines[0].omit=list(cuts)
        for line in lines:
            words=[w for s in segments for w in s['words'] if line.start<=w['start']<line.end]
            line.recognized=' '.join(w['word'].strip() for w in words)
            line.words=[dict(word=w['word'].strip(),start=max(0,w['start']-line.start),end=min(line.end,w['end'])-line.start) for w in words if w['end']>w['start']]
            if line.agreement>.8 and not line.review_reason:line.review_reason='Неуверенное совпадение со сценарием.'
            from .review import semantic_conflict
            conflict=semantic_conflict(line.text,line.recognized)
            if conflict:line.review_reason=conflict;line.agreement=1.
        log(f'Подтверждён раздел «{b.title}»: {lines[0].start:.2f}–{lines[-1].end:.2f} с.')
    if project.profile.startswith('ru_combat'):
        for block in blocks:block.asr_lines=[vars(line).copy() for line in result[block.uid][0]]
        from .combat import prepare_archives
        prepare_archives(project,cache,cancel,log)
    return result



def speech_word_units(words,cs=False):
    """Keep multiword club names/decimals intact across ASR word boundaries."""
    from .nhl import NHL
    from .nhl_players import vocabulary,plain
    player_pattern=vocabulary()[1]
    patterns=[re.compile('(?:'+p[0]+')',re.I) for p in NHL.values()]
    result=[];i=0
    while i<len(words):
        count=1
        for size in range(min(4,len(words)-i),1,-1):
            window=words[i:i+size]
            if any(b['start']-a['end']>.8 for a,b in zip(window,window[1:])):continue
            value=' '.join(w['word'].strip() for w in window).strip(' .,!?:;«»').replace('ё','е')
            from .cs import speech_name
            from .ru_lexical import names as lexical_names
            if lexical_names(value)!=value or (cs and speech_name(value)) or any(p.fullmatch(value) for p in patterns) or player_pattern.fullmatch(plain(value)) or re.fullmatch(r'\d+\s*[,.]\s*\d+',value):
                count=size;break
        window=words[i:i+count]
        result.append(dict(words[i],word=' '.join(w['word'].strip() for w in window),end=window[-1]['end']))
        i+=count
    return result

