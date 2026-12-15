"""Local Uzbek ASR and script-guided section detection. Written times are hints."""
import copy, gc, hashlib, json, os, re, urllib.request
from functools import lru_cache
from pathlib import Path
from difflib import SequenceMatcher
from .media import Cancelled, run
from .run_stats import timed,note
from .uzbek import norm
from .graphics import block_teams
from .team_names import football_aliases, football_identity, normalize, compact, CATALOG_VERSION

MODEL_REPO='hostmepanda/whisper-large-v3-turbo-uzbek-ct2'
MODEL_REV='c1122214fcea840e8fab399df10d22ad7c56919f'
ASR_RECIPE='beam5-vocabulary-v3-every-window'
TOKENIZER_REV='41f01f3fe87f28c78e2fbf8b568835947dd65ed9'
DIGESTS={'config.json':'0bda718f9243009dfbd4163c1890ff1981c90108fe26c615cd698a49625442ec','preprocessor_config.json':'9322fbdbbb58e826043422e8bb6b23fe7976fde192d655f67547d1afdaead82d','vocabulary.json':'c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1','model.bin':'3e3aa474997013533099d8fe7d3e1c0ed0d64d96c36466c78e0edd7490889ea5','tokenizer.json':'297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd'}

def recording_key(project):
    data=[]
    for name in project.host_paths()+[project.microphones[p] for p in project.host_paths() if project.microphones.get(p)]:
        p=Path(name).resolve();s=p.stat();data.append([str(p),s.st_size,s.st_mtime_ns])
    return hashlib.sha256(json.dumps([MODEL_REV,ASR_RECIPE,recognition_prompt(project),project.profile,[b.title for b in project.blocks],data]).encode()).hexdigest()

def speech_key(project):
    return hashlib.sha256(json.dumps(['uz-local-evidence-v20-mid-telegram',CATALOG_VERSION,recording_key(project),project.recording_times,[(b.uid,b.title,b.script) for b in [project.intro,*project.blocks,project.outro]]],ensure_ascii=False).encode()).hexdigest()

def model_path(cancel,log):
    folder=Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.cache')))/'HockeyAutoEditor'/'Models'/'uzbek-turbo'
    folder.mkdir(parents=True,exist_ok=True)
    for name,digest in DIGESTS.items():
        target=folder/name;marker=target.with_suffix(target.suffix+'.sha256')
        if target.exists() and marker.exists() and marker.read_text()==digest:continue
        repo,rev=('openai/whisper-large-v3-turbo',TOKENIZER_REV) if name=='tokenizer.json' else (MODEL_REPO,MODEL_REV)
        log('Первая настройка узбекской речи: модель ~1,6 ГБ. Видео остаётся на компьютере. '+name)
        temp=target.with_suffix(target.suffix+'.part');h=hashlib.sha256();size=0;last=0
        try:
            with urllib.request.urlopen(f'https://huggingface.co/{repo}/resolve/{rev}/{name}',timeout=30) as response,temp.open('wb') as out:
                while True:
                    if cancel.is_set():raise Cancelled('Отменено.')
                    chunk=response.read(1024*1024)
                    if not chunk:break
                    h.update(chunk);out.write(chunk);size+=len(chunk)
                    if size-last>25*1024*1024:log(f'Модель речи: загружено {size//1024//1024} МБ');last=size
            if h.hexdigest()!=digest:raise ValueError('Проверка модели речи не пройдена. Повторите загрузку.')
            temp.replace(target);marker.write_text(digest)
        finally:
            if temp.exists():temp.unlink()
    return folder

def recognition_prompt(project):
    # A short vocabulary prompt, never the narrative or its unspoken numbers.
    names='; '.join(b.title for b in project.blocks)
    if project.profile.startswith('uz_combat'):
        from .fighters import name_spellings
        from .graphics import block_teams
        names='; '.join(dict.fromkeys(n for b in project.blocks for name in block_teams(b.title) for n in name_spellings(name)))
    from .uz_facts import COMBAT_TERMS
    terms=("TOP DOG, UFC, "+', '.join(COMBAT_TERMS)+", g‘alaba, mag‘lubiyat, durang, masofa, bosim, himoya, hujum") if project.profile.startswith('uz_combat') else "futbol, gol, durang, g‘alaba, zarba, hujum, himoya"
    if project.profile=='uz_football':
        terms="futbol, hisobida, gol urgan, gol o‘tkazgan, ochko, o‘rinda, g‘alaba, durang, mag‘lubiyat, mag‘lub bo‘lmagan, hujum, himoya, qarshi hujum, pressing"
    if project.profile.startswith('uz_hockey'):
        from .uz_hockey import clean_script
        text=clean_script('\n'.join(b.script for b in project.blocks))
        people=list(dict.fromkeys(re.findall(r'\b(?:[A-Z][a-z]+)+(?:\s+(?:[A-Z][a-z]+)+){1,2}\b',text)))
        names+='; '+'; '.join(people)
        terms="NHL, KHL, xokkey, shayba, gol, overtaym, bullit, asosiy vaqt, total, fora, power play, penalty kill, zveno, darvozabon"
    from .speech_lexicon import script_names
    people=script_names(project)
    if project.profile=='uz_football':return names[:280]+'. '+terms+'. '+people[:360]
    return names[:400]+'. '+people[:700]+'. '+terms


@timed('speech')
def transcribe(project,cache,cancel,log):
    folder=Path(cache)/'uz-speech';folder.mkdir(parents=True,exist_ok=True);saved=folder/(recording_key(project)+'.json')
    from .uz_refine import decoder_loop,recover_loops,short_holes,fill_short_holes
    previous=json.loads(saved.read_text(encoding='utf-8')) if saved.exists() else None
    # Reuse expensive transcripts, but repair voiced holes from older releases once.
    recovered=saved.with_suffix('.football-gaps-v3')
    def has_gap(rows):
        return bool(rows and (rows[0]['start']>=6 or any(b['start']-a['end']>=6 for a,b in zip(rows,rows[1:]))))
    retry_gap=project.profile=='uz_football' and not recovered.exists() and (has_gap(previous) or any(short_holes(previous)))
    if previous is not None and not retry_gap and not any(decoder_loop(s['text']) for s in previous):
        note(speech_cache=True)
        return previous
    os.environ['HF_HUB_DISABLE_TELEMETRY']='1';os.environ['DO_NOT_TRACK']='1'
    model_dir=model_path(cancel,log)
    from .speech_cache import prepared_audio, recognize
    from .processing_cache import stage
    audio=prepared_audio(project,folder,cancel,log)
    from .speech_cache import with_model
    def work(model):
        if previous is not None:
            result=recover_loops(model,audio,previous,project,cancel,log)
            if retry_gap and has_gap(result):
                from .combat import recover_gaps
                result=recover_gaps(model,audio,result,cancel,log)
            if retry_gap:result=fill_short_holes(model,audio,result,cancel,log)
            return result
        vocabulary=recognition_prompt(project)
        if project.profile=='uz_football':
            from .uz_language import hints
            phrases=hints('\n'.join(b.script for b in project.blocks),vocabulary)
            if phrases:vocabulary+=', '+phrases
        result=recognize(model,audio,saved.with_suffix('.raw.json'),'uz',vocabulary,cancel,log,hotwords=vocabulary)
        from .uz_refine import refine
        with stage(folder,'Уточнение узбекской речи',log):
            result=refine(model,audio,result,project,cancel,log)
            result=recover_loops(model,audio,result,project,cancel,log)
        if project.profile.startswith('uz_combat') or (project.profile=='uz_football' and has_gap(result)):
            from .combat import recover_gaps
            result=recover_gaps(model,audio,result,cancel,log)
        if project.profile=='uz_football':result=fill_short_holes(model,audio,result,cancel,log)
        return result
    result=with_model(model_dir,work,log)
    # Empty recognition is converted to a script draft for manual review.
    temp=saved.with_suffix('.tmp');temp.write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8');temp.replace(saved)
    if project.profile=='uz_football':recovered.touch()
    return result

@lru_cache(maxsize=8192)
def token(text):
    value=compact(text)
    return {'asosuna':'osasuna','padedborn':'paderborn','paddeboron':'paderborn','padiboron':'paderborn','padiborun':'paderborn','maddiboron':'paderborn','padeborn':'paderborn','borussiya':'borussia','borusya':'borussia'}.get(value,value)
@lru_cache(maxsize=32768)
def similar(a,b):
    a=token(a);b=token(b)
    return SequenceMatcher(None,a,b,autojunk=False).ratio() if a and b else 0

def name_hits(name,words,context=()):
    names=[token(v) for v in football_aliases(name,context)];hits=[]
    club=football_identity(name)
    # Uzbek letter-by-letter pronunciation; these are acoustic aliases only.
    if token(name)=='viking':names.extend(('viken','vikin'))
    if club=='Liverpool':names.extend(token(v) for v in ('liupul','livpul','leopul','livrupul'))
    if club=='OKMK':names.extend(token(v) for v in ('okimaka','okimaki','okimak','o ka em ka'))
    for i in range(len(words)):
        for count in (1,2,3):
            if i+count>len(words):break
            text=''.join(token(w['word']) for w in words[i:i+count])
            # Strip only Uzbek grammatical suffixes, never arbitrary word tails.
            variants=[text]+[text[:-len(s)] for s in ('ning','dan','ga','da','ni','mi') if text.endswith(s)]
            score=max([similar(n,v) if min(len(n),len(v))>=4 else float(n==v)
                       for n in names for v in variants]+[0])
            if text in {'bilan','qarshi','uchun','bugun','jamoa','oldin','keyin'} and text not in names:score=0
            if club in ('Manchester United','Manchester City','Coventry City'):
                # Shared city/name words must not pass fuzzy matching alone.
                if text in ('manchester','city','siti','united'):score=0
                required={'Manchester United':('united','yunayted','юнайтед'),
                          'Manchester City':('city','siti','сити'),
                          'Coventry City':('coventry','koventri','ковентри')}[club]
                if not any(similar(token(w['word']),v)>=.78 for w in words[i:i+count] for v in required):score=0
                if club=='Manchester City' and i>0 and any(similar(words[i-1]['word'],v)>=.8 for v in ('koventri','coventry','hull','hall')):score=0
            reserve=re.search(r'\s+(ii|iii|2|3)$',normalize(name))
            tail=token(words[i+count-1]['word'])
            number={'ii':'2','iii':'3'}.get(reserve[1],reserve[1]) if reserve else None
            reserve_tail={'ii':'2','iii':'3'}.get(tail,tail)
            if reserve and reserve_tail!=number:score=0
            if not reserve and (any(token(w['word']) in ('ii','iii') for w in words[i:i+count]) or (i+count<len(words) and token(words[i+count]['word']) in ('ii','iii'))):score=0
            if score>=.74:hits.append((i,i+count-1,score))
    return hits

def pair_hits(title,words):
    a,b=block_teams(title);left=name_hits(a,words,(a,b));right=name_hits(b,words,(a,b))
    choices=[(min(i[0],j[0]),max(i[1],j[1]),i[2]+j[2]) for i in left for j in right if abs(i[0]-j[0])<=8 and (i[1]<j[0] or j[1]<i[0])]
    return [(a,b) for a,b,_ in sorted(choices,key=lambda v:(-v[2],v[0],v[1]-v[0]))]

def intro_sequence_spans(blocks, words):
    """Prefer a compact ordered fixture list over earlier hook/statistics mentions."""
    if len(blocks)<2:return None
    choices=[]
    for block in blocks:
        hits=pair_hits(block.title,words)
        # When one club is clear and the other follows immediately with a
        # small phonetic mismatch, prefer the spoken list to a later statistic.
        if block.sport=='football':
            teams=block_teams(block.title)
            for k,team in enumerate(teams):
                other=teams[1-k]
                if not team or len(token(other))<7:continue
                for a,z,confidence in name_hits(team,words,teams):
                    if confidence<.88:continue
                    for j in (a-1,z+1):
                        if not 0<=j<len(words):continue
                        if .70<=similar(other,words[j]['word'])<.74 and any(
                                re.match(r"birinchi|ikkinchi|uchinchi|keyingi",token(w['word']))
                                for w in words[max(0,a-6):a]):
                            hits.append((min(j,a),max(z,j)))
        spans=list(dict.fromkeys((words[a]['start'],words[z]['end']) for a,z in hits))
        if not spans:return None
        choices.append(sorted(spans))
    chains=[]
    for first in choices[0]:
        chain=[first]
        for spans in choices[1:]:
            later=[span for span in spans if span[0]>=chain[-1][1]-.01]
            if not later:break
            chain.append(min(later,key=lambda span:(span[0],span[1])))
        if len(chain)==len(blocks):chains.append(chain)
    return min(chains,key=lambda chain:chain[-1][1]-chain[0][0]+sum(z-a for a,z in chain)) if chains else None


def telegram_spans(words):
    result=[]
    for i,w in enumerate(words):
        direct=similar(w['word'],'telegram')>=.76
        channel=any(similar(v['word'],'kanalimizda')>=.6 for v in words[i+1:i+4])
        context=norm(' '.join(v['word'] for v in words[max(0,i-9):i+14]))
        # A badly transcribed channel name can still be supported by channel,
        # information and link cues together, never by a generic word alone.
        channel_link=(similar(w['word'],'kanalimizda')>=.6
                      and re.search(r'informats|prognoz|ma.lumot',context)
                      and re.search(r'havola|silqa|silka|tavsif',context))
        if not direct and not(similar(w['word'],'telegram')>=.62 and channel) and not channel_link:continue
        lo=i
        while lo>0 and i-lo<14:
            previous=words[lo-1]
            if words[lo]['start']-previous['end']>.2 or previous['word'].rstrip().endswith(('.','!','?')):break
            lo-=1
        for j in range(lo,i):
            if token(words[j]['word'])=='va' and token(words[j+1]['word']).startswith('shunga'):lo=j
        hi=i
        while hi+1<len(words) and words[hi]['end']-w['start']<14:
            if words[hi]['word'].rstrip().endswith(('.','!','?')):break
            hi+=1
        nxt=norm(' '.join(v['word'] for v in words[hi+1:hi+6]))
        if any(v in nxt for v in ('havola','silka','silqa','sivgay','opisani','tavsif')):
            hi+=1
            while hi+1<len(words) and not words[hi]['word'].rstrip().endswith(('.','!','?')):hi+=1
        # ASR punctuation can merge the promo with the first match.
        stop=next((j for j in range(i+1,hi+1) if token(words[j]['word']) in ('boshladik','boshlaymiz')),None)
        if stop is not None:hi=stop-1
        span=(words[lo]['start'],words[hi]['end'])
        if not result or span[0]>result[-1][1]:result.append(span)
    return result

def contextual_telegram_spans(block,segments,lo,hi,allow_analysis=False):
    """A script-confirmed promo can survive an unrecognized Telegram name."""
    if (block.kind not in ('intro','outro') and not allow_analysis) or 'telegram' not in norm(block.script):return []
    result=[]
    for segment in segments:
        words=[w for w in segment['words'] if lo<=w['start'] and w['end']<=hi]
        text=norm(' '.join(w['word'] for w in words))
        if not re.search(r'\bkanal',text) or not re.search(r'informats|prognoz|ma.lumot|tahlil',text):continue
        stop=next((i for i,w in enumerate(words) if re.search(r"obuna|layk|like|xayr|ko'rish",norm(w['word']))),len(words))
        words=words[:stop]
        if words and .3<=words[-1]['end']-words[0]['start']<=20:result.append((words[0]['start'],words[-1]['end']))
    return result


def spoken_summary(text):
    return bool(re.search(r"\bbugun(?:gi)?\s+(?:(?:ikki|uch|to.rt|besh|olti|\d+)(?:ta)?\s+)?prognoz(?:lar)?imiz\s+quyidagicha\b",norm(text)))

def recap_cue(text):
    t=norm(text)
    # A club having finished a season (yakunlab) is not an episode recap.
    return bool(spoken_summary(t) or re.search(r'\b(?:qaytar\w*|takror\w*|xulosa|jamlaymiz|jamlasak|jamlaylik)\b',t) or
                re.search(r'\byakun(?:laymiz|lasak|ida|iy)?\b',t) or
                re.search(r'\b(?:demak|demek|deming|demir|demi)\b.*bugu\w*.*(?:tanlo|prognozlar|tahlil\s+qildik)',t) or
                re.search(r"\b(?:demak|demek|demi)\b.*(?:ikki|uch|to'rt|besh)\w*\s+uchrashuv\w*\s+bo.yicha\s+(?:tanlo|prognoz)",t) or
                (re.search(r'eslat|isatib',t) and re.search(r'tanlovla(?:r|miz)|variantlar',t) and re.search(r'yana|oxir|qisqacha',t)))


def section_segments(project,segments):
    """Split merged ASR sentences only at explicit, locally grounded transitions."""
    words=[w for s in segments for w in s.get('words',[])]
    cuts={s['start'] for s in segments};cuts.add(words[-1]['end'] if words else 0.)
    for i,w in enumerate(words):
        if token(w['word']) in ('boshladik','boshlaymiz') and i+1<len(words):
            cuts.add(words[i+1]['start'])
        text=norm(' '.join(v['word'].strip() for v in words[i:i+5]))
        if re.match(r"(?:birinchi|ikkinchi|uchinchi|to'rtinchi|beshinchi|oxirgi)\s+(?:uchrashuv|bahs|o.yin)",text):
            local=words[i:i+16]
            if any(pair_hits(b.title,local) for b in project.blocks):
                cuts.add(words[i-1]['start'] if i and token(words[i-1]['word'])=='endi' else w['start'])
                # An ordinal alone at the preceding ASR edge belongs to its pair.
                for edge in list(cuts):
                    if w['start']<edge<=words[min(i+1,len(words)-1)]['start']:cuts.discard(edge)
        if project.profile=='uz_football' and token(w['word']) in ('bugun','bugungi') and spoken_summary(text):
            prev=words[i-1] if i else None
            cuts.add(prev['start'] if prev and token(prev['word']) in ('dostlar','demak') else w['start'])
        if token(w['word']) in ('demak','demek','deming','demir','demi') and recap_cue(' '.join(v['word'] for v in words[i:i+22])):
            cuts.add(w['start'])
    result=[];edges=sorted(cuts)
    for a,z in zip(edges,edges[1:]):
        selected=[w for w in words if a<=w['start']<z]
        if selected:result.append(dict(start=selected[0]['start'],end=selected[-1]['end'],text=' '.join(w['word'] for w in selected),words=selected))
    return result


def sections(project,segments):
    if project.profile=='uz_football_shorts':
        from .shorts import sections as short_sections
        return short_sections(project,segments)
    words=[w for s in segments for w in s['words']];tg=telegram_spans(words);starts=[]
    if project.recording_times.strip():
        from .recording_times import recording_bounds
        return recording_bounds(project,segments),tg,words
    segments=section_segments(project,segments)
    from .uz_anchors import script_ranges
    grounded=script_ranges([project.intro,*project.blocks,project.outro],segments,words[-1]['end']) if words else None
    if grounded:return [a for a,z in grounded]+[grounded[-1][1]],tg,words
    # A clearer repetition in the first analysis must not move the intro floor.
    intro_limit=tg[0][0] if tg and tg[0][0]<60 else 60
    early=[w for w in words if w['start']<intro_limit];floor=0
    for b in project.blocks:
        hits=pair_hits(b.title,early)
        if hits:
            first=min(hits,key=lambda hit:hit[0]);floor=max(floor,early[first[1]]['end'])
    if tg and tg[0][0]<60:floor=max(floor,tg[0][1])
    from .uz_forecasts import features
    for index,b in enumerate(project.blocks):
        def is_start(segment):
            if pair_hits(b.title,segment['words']):return True
            if project.profile=='uz_football' and 'toshkent' in norm(segment['text']):
                # The decoder can split the first club across two windows.
                # A local kick-off mention + a second, complete pair is sufficient.
                if any(name_hits(team,segment['words'],block_teams(b.title)) for team in block_teams(b.title)):
                    local=[w for w in words if segment['start']<=w['start']<segment['start']+21]
                    if pair_hits(b.title,local):return True
            ordinal=features(segment['text'])['ordinal']
            if ordinal==-1:ordinal=len(project.blocks)-1
            if ordinal!=index:return False
            if any(h[2]>=.85 for team in block_teams(b.title) for h in name_hits(team,segment['words'])):return True
            # A clipped team name at an explicit presentation can be verified by
            # both teams in the immediately following discussion, not by a later
            # head-to-head reference halfway through the analysis.
            cue=' '.join(norm(segment['text']).split())
            if not re.search(r'\b(?:birinchi|ikkinchi|uchinchi|to.rt.inchi)\s+(?:uchrashuv|bahs|o.yin)',cue):return False
            nearby=[w for w in words if segment['start']<=w['start']<segment['start']+25]
            hits=[name_hits(team,nearby) for team in block_teams(b.title)]
            return all(hits) and any(h[2]>=.85 for group in hits for h in group)
        def transition_start(segment):
            hits=pair_hits(b.title,segment['words'])
            if not hits:
                for w in segment['words']:
                    if features(w['word'])['ordinal']==index:return w['start']
                return segment['start']
            first=hits[0][0]
            if first<=4:return segment['start']
            # A decoder window can contain the previous bet and the next pair.
            # Locate the new presentation inside that window, never before its cue.
            local=segment['words'];start=first
            for j in range(first-1,max(-1,first-9),-1):
                if re.search(r'uchrashuv|bahs|o.yin',norm(local[j]['word'])):
                    start=j
                    if j and re.search(r'ikkinchi|uchinchi|keyingi|kechuvchi',norm(local[j-1]['word'])):start=j-1
                    break
                if re.search(r'[.!?]$',local[j]['word'].strip()):break
            return local[start]['start']
        choices=[transition_start(s) for s in segments if s['start']>=floor-.1 and is_start(s)]
        if not choices:raise ValueError('Не удалось найти начало разбора по речи: '+b.title+'. Проверьте названия и состав блоков.')
        starts.append(choices[0]);floor=starts[-1]+10
    ending=next((s['start'] for s in segments if s['start']>starts[-1]+10 and recap_cue(s['text'])),None)
    if ending is None and len(project.blocks)>1:
        # A damaged recap noun (e.g. tanlovimiz -> ta'limiz) must not turn the
        # entire episode into guessed script timing. Require all spoken markets
        # and owners after an explicit summary transition instead.
        from .uz_forecasts import match_forecasts
        from .framing import forecast_text
        references={b.uid:forecast_text(b) for b in project.blocks}
        for i,w in enumerate(words):
            if w['start']<=starts[-1]+10 or token(w['word']) not in ('demak','demek','demi','demir','deming'):continue
            cue=norm(' '.join(v['word'].strip() for v in words[i:i+14]))
            if not re.search(r'uchrashuv.*bo.yicha',cue):continue
            try:recap=match_forecasts(segments,w['start'],min(words[-1]['end'],w['start']+45),project.blocks,references,recap=True)
            except ValueError:continue
            if len(recap)==len(project.blocks) and all(not c.get('needs_review') for c in recap):
                ending=w['start'];break
    if ending is None and project.profile=='uz_football' and len(project.blocks)>1 and project.outro.script.strip():
        # A clipped summary often follows a clearly spoken last prediction.
        # Require a return to a previous fixture AND a closing audience cue.
        end=words[-1]['end']
        late=[s for s in segments if s['start']>=max(starts[-1]+12,end*.78)]
        cues=[s for s in late if re.search(r"prog.?[no]oz|prog.oz|tanlov",norm(s['text'])) and not re.search('telegram|kanal',norm(s['text']))]
        for cue in reversed(cues):
            tail=[w for w in words if w['start']>=cue['end']-.01]
            if not re.search(r"obuna|like|layk|izoh|kom[m]?ent",norm(' '.join(w['word'] for w in tail))):continue
            summary=bool(re.search(r"\bbugun(?:gi)?\s+(?:ikki|uch|to.rt|besh|\d+)(?:ta)?\s+prognoz(?:lar)?imiz\b",norm(cue['text'])))
            # The first repetition may be clipped. A plural summary after
            # a prediction and a clearly repeated fixture also identify the cut.
            if not any(pair_hits(b.title,tail) for b in project.blocks[:-1]):
                prior=any(0<=cue['start']-s['end']<6 and features(s['text'])['cue'] for s in late)
                if not (summary and prior and pair_hits(project.blocks[-1].title,
                        [w for w in tail if w['start']<cue['end']+15])):continue
            if summary:
                ending=cue['start']
            else:ending=cue['end']
            break
    if ending is None and not project.outro.script.strip():ending=words[-1]['end']
    if ending is None:raise ValueError('В речи не найден переход к итогам. Таймкоды сценария не использованы.')
    bounds=[words[0]['start'],*starts,ending,words[-1]['end']]
    if any(z-a<3 for block,(a,z) in zip([project.intro,*project.blocks,project.outro],zip(bounds,bounds[1:])) if block.kind=='analysis' or block.script.strip()):raise ValueError('Неустойчивые границы разделов. Нужна проверка записи.')
    return bounds,tg,words

def bet_cue(text):return bool(re.search(r'tanlo|varia|qildik|qila qold',norm(text)))
def bet_score(text,reference):
    t=norm(text);ref=norm(reference);score=2 if bet_cue(t) else 0
    if re.search(r"go['‘’]?[li]?l|golson|go.son",t) and ('ko‘p' in reference or "ko'p" in ref or 'kam' in ref):score+=2
    if re.search(r'g.alab|alaba|qalaba',t) and 'alab' in ref:score+=2
    if 'x2' in t and 'x2' in ref:score+=5
    return score

def make_lines(segments,lo,hi,annotations,sentence_split=False):
    boundaries={lo,hi}
    for s in segments:
        if lo<s['start']<hi:boundaries.add(s['start'])
    for a,b,_,_ in annotations:boundaries.update((max(lo,a),min(hi,b)))
    if sentence_split:
        timed=[w for s in segments for w in s['words'] if lo<=w['start']<hi]
        for left,right in zip(timed,timed[1:]):
            if re.search(r'[.!?;][”\"»\s]*$',left['word']) or right['start']-left['end']>1.6:
                boundaries.add(right['start'])
    # Do not split authored Telegram overlays on ASR sentence boundaries.
    for a,b,title,_ in annotations:
        boundaries={v for v in boundaries if not a<v<b}
    values=sorted(boundaries);words=[w for s in segments for w in s['words'] if w['end']>lo and w['start']<hi];lines=[];cards={}
    for a,b in zip(values,values[1:]):
        selected=[w for w in words if a<=((w['start']+w['end'])/2)<b]
        if not selected or b-a<.15:continue
        text=' '.join(w['word'].strip() for w in selected)
        annotated=False
        for x,y,title,body in annotations:
            if abs(x-a)<.05 and abs(y-b)<.05:
                cards[str(len(lines))]={'title':title,'text':body};annotated=True
        if not annotated:
            a=max(a,selected[0]['start']);b=min(b,selected[-1]['end'])
            if b-a<.15:continue
        lines.append({'text':text,'recognized':text,'start':a,'end':b,'agreement':0.,
                      'words':[dict(word=w['word'],start=max(0,w['start']-a),end=min(b,w['end'])-a,**({'probability':w['probability']} if 'probability' in w else {})) for w in selected]})
    return lines,cards

def _prepare(project,segments):
    from .framing import forecast_text
    from .uz_forecasts import match_forecasts,missing_forecast
    bounds,tg,words=sections(project,segments);key=speech_key(project)
    ranges=list(zip(bounds,bounds[1:]))
    if project.recording_times.strip():
        from .recording_times import recording_ranges
        ranges=recording_ranges(project,segments)
    if project.profile=='uz_football_shorts':
        from .shorts import promo_spans
        tg=promo_spans(project,segments,ranges,tg)
    picks={b.uid:forecast_text(b) for b in project.blocks}
    for index,b in enumerate([project.intro,*project.blocks,project.outro]):
        lo,hi=ranges[index];annotations=[];local=[s for s in segments if lo<=s['start']<hi];forecast_review=[];forecast_owners={};forecast_reasons={}
        if b.kind!='analysis' and not b.script.strip() and hi-lo<.15:
            b.asr_lines=[];b.speech_cards={};b.speech_key=key;continue
        if b.kind=='intro' and project.profile=='uz_football_shorts':
            uncertain=set()  # Hook facts are not a list of the episode fixtures.
        elif b.kind=='intro':
            subset=[w for w in words if lo<=w['start']<hi]
            matched=[];uncertain=set()
            sequence=intro_sequence_spans(project.blocks,subset)
            for owner in project.blocks:
                hits=pair_hits(owner.title,subset)
                if hits:
                    a,z=hits[0];matched.append((subset[a]['start'],subset[z]['end']))
                else:
                    # One clearly spoken team can anchor a known script fixture.
                    teams=block_teams(owner.title)
                    single=[hit for team in teams for hit in name_hits(team,subset) if hit[2]>=.85]
                    if single:
                        a,z,_=max(single,key=lambda hit:hit[2]);matched.append((subset[a]['start'],subset[min(len(subset)-1,z+2)]['end']))
                    else:matched.append(None)
                    uncertain.add(owner.title)
            if sequence is not None:
                matched=sequence
                for owner,span in zip(project.blocks,matched):
                    if not any((subset[a]['start'],subset[z]['end'])==span for a,z in pair_hits(owner.title,subset)):
                        uncertain.add(owner.title)
            for j,owner in enumerate(project.blocks):
                span=matched[j]
                if span is None:
                    # Bounded by neighbouring known fixtures; keep the result reviewable.
                    a=next((matched[k][1] for k in range(j-1,-1,-1) if matched[k]),lo)
                    z=next((matched[k][0] for k in range(j+1,len(matched)) if matched[k]),min(hi,tg[0][0] if tg else hi))
                    remaining=sum(matched[k] is None for k in range(j,len(matched)) if all(matched[n] is None for n in range(j,k+1)))
                    span=(a,a+(z-a)/max(1,remaining));matched[j]=span
                a,z=span
                next_start=next((matched[k][0] for k in range(j+1,len(matched)) if matched[k]),hi)
                z=min(z,next_start)
                if z-a>=.15:annotations.append((a,z,'РАЗБОР МАТЧА',owner.title))
        elif b.kind=='analysis' and picks[b.uid]:
            s=match_forecasts(segments,lo,hi,[b],picks,recap=False,partial=True)[0]
            if s is None:
                s=missing_forecast(segments,lo,hi,b) or dict(start=max(lo,hi-6),end=hi,text='',needs_review=True,review_reason='В этом разделе не найдены слова ставки. Проверьте только эту плашку.')
                forecast_reasons[(s['start'],s['end'])]=s['review_reason']
            if project.profile=='uz_football' and s['end']-s['start']>9:
                # A fallback winner window may contain a sponsor read or an
                # entire argument. Don't join those sentences into one bet.
                local_words=[w for w in words if s['start']<=w['start']<s['end']]
                if local_words:
                    stop=next((w['end'] for w in local_words if re.search(r'[.!?]$',w['word'].strip()) and w['end']-s['start']>=1.5),s['end'])
                    s=dict(s,end=min(stop,s['start']+7),needs_review=True)
                    forecast_reasons[(s['start'],s['end'])]='Длинная фраза со ставкой. Проверьте начало и конец прогноза.'
            spoken_total=re.search(r'(\d+[,.]\d+)\s*(?:ta)?dan',norm(s['text']))
            reference_total=re.search(r'(\d+[,.]\d+)\s+dan',norm(picks[b.uid]))
            if spoken_total and reference_total and spoken_total[1].replace(',','.')!=reference_total[1].replace(',','.'):
                s['needs_review']=True
                forecast_reasons[(s['start'],s['end'])]='Значение ставки в речи отличается от сценария: '+b.title
            annotations.append((s['start'],s['end'],'ПРОГНОЗ',picks[b.uid]))
            if s['needs_review']:
                forecast_review.append((s['start'],s['end']))
                forecast_reasons.setdefault((s['start'],s['end']),s.get('review_reason','Слова ставки распознаны неуверенно.'))
            for phrase in local:
                if phrase['start']<s['end'] and phrase['end']>s['start']:continue
                t=norm(phrase['text']).replace("go'l",'gol').replace("go'il",'gol')
                if 'ikkita' in t and 'gol' in t and any(v in t for v in ('kamida','shart','kerak')):
                    body='Kamida 2 gol'
                    if re.search(r"ma[g']*lub",t) and 'X2' in picks[b.uid]:
                        body=picks[b.uid].splitlines()[0].replace(' X2',' yutadi yoki durang')+'\n'+body
                    annotations.append((phrase['start'],phrase['end'],'УСЛОВИЯ ПРОГНОЗА',body))
        elif b.kind=='analysis':
            pass  # Missing optional pick must not invalidate unrelated speech/cards.
        else:
            owners=[owner for owner in project.blocks if picks[owner.uid]]
            recap=match_forecasts(segments,lo,hi,owners,picks,partial=True) if owners else []
            occupied=[(v['start'],v['end']) for v in recap if v]+[(a,z) for a,z in tg if lo<=a<hi]
            for owner,s in zip(owners,recap):
                if s is None:
                    if project.profile=='uz_football':
                        from .uz_forecasts import uncertain_double_recap
                        s=uncertain_double_recap(segments,lo,hi,owner,picks[owner.uid],owners.index(owner),occupied)
                    if s is None:s=missing_forecast(segments,lo,hi,owner,occupied)
                    if s is None:continue  # framing_draft supplies only this missing pick
                    occupied.append((s['start'],s['end']))
                    forecast_reasons[(s['start'],s['end'])]=s['review_reason']
                annotations.append((s['start'],s['end'],'ПРОГНОЗ',picks[owner.uid]))
                forecast_owners[(s['start'],s['end'])]=owner.uid
                if s['needs_review']:
                    forecast_review.append((s['start'],s['end']))
                    forecast_reasons.setdefault((s['start'],s['end']),s.get('review_reason','Слова повтора ставки распознаны неуверенно.'))
        promos=[(max(lo,a),min(hi,z)) for a,z in tg if min(hi,z)-max(lo,a)>=.15]
        promo_review=[]
        if not promos:
            promo_review=contextual_telegram_spans(b,segments,lo,hi,allow_analysis=True);promos=promo_review
        for a,z in promos:
            if not any(a<end and z>start for start,end,_,_ in annotations):annotations.append((a,z,'ТЕЛЕГРАМ','Telegram'))
        b.asr_lines,b.speech_cards=make_lines(segments,lo,hi,annotations,sentence_split=b.sport=='football');b.speech_key=key
        if not b.asr_lines:
            b.asr_lines=[dict(text='',start=lo,end=hi,agreement=1.,review_reason='В разделе не распознаны слова.')]
            if b.kind=='analysis':b.speech_cards={'0':dict(title='ПРОГНОЗ',text=picks[b.uid],needs_review=True)}
        for i,card in b.speech_cards.items():
            line=b.asr_lines[int(i)]
            if (card['title']=='ПРОГНОЗ' and (line['start'],line['end']) in forecast_review) or (card['title']=='ТЕЛЕГРАМ' and (line['start'],line['end']) in promo_review):card['needs_review']=True
            if (line['start'],line['end']) in forecast_reasons:card['review_reason']=forecast_reasons[(line['start'],line['end'])]
        if b.kind=='intro':
            for card in b.speech_cards.values():
                if card['title']=='РАЗБОР МАТЧА' and card['text'] in uncertain:card['needs_review']=True
        if b.kind=='outro':
            for i,card in b.speech_cards.items():
                if card['title']=='ПРОГНОЗ':
                    line=b.asr_lines[int(i)]
                    card['forecast_id']=forecast_owners[(line['start'],line['end'])]
        b.events=[]  # Previous manual plans remain available for review/rebase.
    project.episode_key=''  # Keep prior episode as a recoverable edit snapshot.
    return bounds

def synchronize(project,cache,cancel,log):
    from .script_sections import repair_premature_outro
    repair_premature_outro(project)
    if project.profile.startswith('uz_hockey'):
        from .uz_hockey import synchronize as hockey_synchronize
        return hockey_synchronize(project,cache,cancel,log)
    if project.profile.startswith('uz_combat'):
        from .combat import synchronize as combat_sync
        return combat_sync(project,cache,cancel,log)
    from .review import retain_legacy_edits
    retain_legacy_edits(project)
    previous_events={b.uid:copy.deepcopy(b.events) for b in project.blocks}
    key=speech_key(project)
    if not all(b.speech_key==key and b.asr_lines for b in [project.intro,*project.blocks,project.outro]):
        segments=transcribe(project,cache,cancel,log)
        from .host_media import sources
        duration=sum(p['duration'] for p in sources(project))
        bounds=prepare(project,segments,review=True,duration=duration)
        from .football_evidence import MISMATCH
        if project.intro.asr_lines and project.intro.asr_lines[0].get('review_reason')==MISMATCH:log(MISMATCH)
        log('Разделы по речи: '+', '.join(f'{v//60:02.0f}:{v%60:05.2f}' for v in bounds))
        for card in project.intro.speech_cards.values():
            if card.get('needs_review'):log('Проверьте плашку во вступлении: '+card['text']+'. Одно из названий распознано неуверенно; сборка продолжена.')
    for block in [*project.blocks,project.outro]:
        for i,card in block.speech_cards.items():
            if card.get('needs_review'):
                line=block.asr_lines[int(i)]
                from .timeline import format_time
                log(f"Проверьте плашку {format_time(line['start'])}–{format_time(line['end'])}: {card['text']}. Текст взят из сценария; часть слов распознана неуверенно.")
    from .uzbek import events
    from .goals import GoalScanner,propose,restore_archive_decisions
    for b in project.blocks:
        if b.events:continue
        local=[m for m in project.matches if m.id in b.match_ids]
        if not local:log('Нет игровой записи: '+b.title+'. Останется ведущий.');continue
        from .shorts import archive_scans
        reused=archive_scans(b,local) if project.profile=='uz_football_shorts' else {}
        scans={m.id:reused[m.id] if m.id in reused else GoalScanner(cancel=cancel,log=log).scan(m) for m in local}
        if reused:log('Использую проверенные эпизоды из лонга: '+b.title)
        actual=copy.deepcopy(b);actual.script='\n'.join(l['text'] for l in b.asr_lines)
        requests=events(actual,local)
        restore_archive_decisions(requests,previous_events.get(b.uid,[]),scans)
        b.events=propose(requests,scans,local,False)
        for event in b.events:
            if event.selection:
                source=next(m for m in local if m.id==event.source_id)
                event.selection.context_label='Архивные кадры · '+source.title



def prepare(project,segments,review=False,duration=None):
    candidate=copy.deepcopy(project)
    if review and project.profile=='uz_football':
        from .football_evidence import unrelated,speech_draft
        if unrelated(candidate,segments):
            return speech_draft(project,segments,duration or segments[-1]['end'])
    try:
        if not segments:raise ValueError('Речь не распознана. Все интервалы предварительные.')
        bounds=_prepare(candidate,segments)
    except ValueError as error:
        if not review:raise
        from .review import draft_alignment,fallback_cards
        from .timeline import Line
        if duration is None:duration=segments[-1]['end'] if segments else 1.
        blocks=[candidate.intro,*candidate.blocks,candidate.outro]
        if candidate.recording_times.strip() and segments:
            from .recording_times import recording_ranges
            from .speech_boundaries import slice_segments
            recovered={}
            for b,(lo,hi) in zip(blocks,recording_ranges(candidate,segments)):
                local=copy.deepcopy(slice_segments(segments,lo,hi))
                for s in local:
                    s['start']-=lo;s['end']-=lo
                    for w in s['words']:w['start']-=lo;w['end']-=lo
                part=draft_alignment([b],local,hi-lo,str(error))
                for line in part[b.uid][0]:line.start+=lo;line.end+=lo
                recovered.update(part)
        else:recovered=draft_alignment(blocks,segments,duration,str(error))
        bounds=[]
        for b in blocks:
            lines,_=recovered[b.uid]
            bounds.append(lines[0].start if lines else (duration if b.kind=='outro' else 0.))
            b.asr_lines=[vars(l) for l in lines];b.speech_key=speech_key(candidate)
            b.speech_cards={}
            if not lines:continue
            from .uzbek import classify
            if b.sport=='hockey':
                from .uz_hockey import classify
            elif b.sport=='combat':
                from .combat import classify
            for i,line in enumerate(lines):
                title,text=classify(line.text)
                if title:
                    from .combat_cards import numbers
                    reason=line.review_reason
                    if numbers(line.text)!=numbers(line.recognized):
                        reason=reason or 'Числа в сценарии и распознанной речи расходятся.'
                    b.speech_cards[str(i)]={'title':title,'text':text,'needs_review':bool(reason),'review_reason':reason}
            # Framing uses authored script semantics for recovered lines.
            if b.kind!='analysis':
                local=[Line(l.text,l.start-lines[0].start,l.end-lines[0].start,l.agreement,l.review_reason,l.recognized,l.review_id) for l in lines]
                cards,_=fallback_cards(candidate,b,local,lines[-1].end-lines[0].start,str(error))
                for c in cards:
                    if c.line>=0:b.speech_cards[str(c.line)]={'title':c.title,'text':c.text,'forecast_id':c.forecast_id,'needs_review':True,'review_reason':str(error)}
        bounds.append(duration)
    for old,new in zip([project.intro,*project.blocks,project.outro],[candidate.intro,*candidate.blocks,candidate.outro]):
        old.asr_lines=new.asr_lines;old.speech_cards=new.speech_cards;old.speech_key=new.speech_key
        old.events=new.events
    project.episode_key=''
    return bounds


