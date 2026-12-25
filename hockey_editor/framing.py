"""Intro/outro semantics; reusable alpha assets and shared forecast cards."""
from pathlib import Path
import copy,re,json,hashlib,subprocess,os
from .timeline import Card,Line,Plan,frame
from .alignment import split_script,SpeechIssue
from .card_text import classify_card,summarize_card
from .graphics import block_teams
from .event_rules import team_position
from .media import probe,ffmpeg


def prepared_script(block):
    if block.sport=="cs":
        from .cs import prepare_script
        return prepare_script(block)
    if block.sport=='combat' and block.language=='ru':return block.script
    if block.language=='uz' and block.sport=='hockey':
        from .uz_hockey import clean_script
        return clean_script(block.script)
    if block.language=='uz':
        from .uzbek import prepared
        return prepared(block)
    if block.kind=='analysis':return block.script
    # Align team introductions independently even inside a single sentence.
    from .event_rules import TEAMS
    from .team_names import RU
    names='|'.join(pattern for patterns in RU.values() for pattern in patterns)
    text=block.script
    if block.kind=='intro':
        text=re.sub(r'[,：:]\s*(?=(?:(?:а|и)\s+)?(?:московск\w*\s+)?«?(?:'+names+r')\b)', '\n', text, flags=re.I)
        text=re.sub(r',\s*(?=(?:а\s+)?в\s+)', '\n', text, flags=re.I)
    if block.kind=='intro':
        from .event_rules import suggested_names
        pattern=r'\s+и\s+(?=«?(?:'+names+r')\b)'
        # Split a list between fixtures, not 'Boston and Montreal' within one.
        for match in reversed(list(re.finditer(pattern,text,re.I))):
            prefix=text[:match.start()].rsplit('\n',1)[-1]
            if len(suggested_names(prefix))==2:text=text[:match.start()]+'\n'+text[match.end():]
    lines=split_script(text);result=[]
    for line in lines:
        if re.search(r'ссылка\s+находится\s+в\s+описании',line,re.I) and result and 'телеграм' in result[-1].lower():
            result[-1]=result[-1].rstrip('.!?')+' — '+line
        else:result.append(line)
    return '\n'.join(result)


def pair_matches(text,block):
    if block.sport=="cs":
        from .cs import mentioned
        return set(block_teams(block.title)) <= set(mentioned(text))
    names=block_teams(block.title)
    if block.sport=='football':
        from .team_names import football_positions
        return bool(names[1]) and all(football_positions(n,text,names) for n in names)
    positions=[team_position(name,text,names) for name in names]
    return bool(names[1]) and all(p is not None for p in positions) and len(set(positions))==2


def forecast_text(block):
    if block.sport=="cs":
        from .cs import forecast
        return block.forecast or forecast(block.script)
    if block.edit_plan:
        card=next((c for c in reversed(block.edit_plan.get('cards',[])) if c['title']=='ПРОГНОЗ'),None)
        if card:return card['text']
    if block.sport=='combat':
        from .combat import classify
        if block.forecast:return block.forecast
        if block.language=='ru':
            from .ru_combat import primary_forecast
            return primary_forecast(block.script)
    if block.language=='uz':
        if block.sport=='hockey':
            from .uz_hockey import classify
        elif block.sport!='combat':from .uzbek import classify
        if block.sport in ('','football') and not block.script.strip():return ''
        lines=split_script(block.script)
        if block.sport in ('','football') and block.kind=='analysis':
            from .football_picks import scripted_pick
            literal=scripted_pick(block,lines)
            if literal is not None:return literal
        for i,line in reversed(list(enumerate(lines))):
            title,text=classify(line)
            if title=='ПРОГНОЗ':return block.card_overrides.get(str(i),text)
        return ''
    for i,line in reversed(list(enumerate(split_script(block.script)))):
        if classify_card(line)=='ПРОГНОЗ':
            return block.card_overrides.get(str(i),summarize_card('ПРОГНОЗ',line))
    return ''


def optional_subscription(cards,duration):
    """Keep authored animation whole, or omit it without extending the ending."""
    kept=[c for c in cards if c.title!='ПОДПИСКА' or c.end<=duration+.034]
    warnings=['Подписка пропущена: анимация не помещается до конца прощания.'] if len(kept)<len(cards) else []
    return kept,warnings


def framing_cards(project,block,lines,duration):
    if project.profile.startswith('ru_combat'):
        from .ru_combat import framing_cards as russian_cards
        return russian_cards(project,block,lines,duration)
    if '_top5_' in project.profile:return [],[]
    if project.profile in ('ru_hockey_shorts','ru_football_shorts'):
        cards=[]
        for i,line in enumerate(lines):
            title=classify_card(line.text)
            if title and line.end-line.start>=.15:
                cards.append(Card(line.start,line.end,title,summarize_card(title,line.text),i))
        return cards,[]  # The shared Shorts pass adds the aligned channel promo.
    if project.profile=='uz_football_shorts':
        from .uzbek import asr_framing_cards
        return asr_framing_cards(project,block,lines,duration)
    if project.profile.startswith('uz_hockey'):
        from .uz_hockey import framing_cards as hockey_cards
        return hockey_cards(project,block,lines,duration)
    if project.profile=='uz_combat_shorts':
        from .combat_shorts import framing_cards as short_cards
        return short_cards(project,block,lines,duration)
    if project.profile.startswith('uz_combat'):
        from .combat import framing_cards as combat_cards
        return combat_cards(project,block,lines,duration)
    if block.language=='uz':
        from .uzbek import framing_cards_uz
        return framing_cards_uz(project,block,lines,duration)
    cards=[];warnings=[];seen_pairs=set()
    analyses=[b for b in project.blocks if b.kind=='analysis']
    for i,line in enumerate(lines):
        low=line.text.lower()
        if 'телеграм' in low:
            asset=project.assets.get('telegram','')
            if not asset:raise ValueError('Добавьте запись Telegram для фразы о канале.')
            if 'ссылка' not in low:raise SpeechIssue('В сценарии после упоминания Telegram должна быть фраза о ссылке в описании.')
            cards.append(Card(line.start,line.end,'ТЕЛЕГРАМ','Telegram · канал автора',i,asset))
            continue
        pairs=[b for b in analyses if pair_matches(line.text,b)]
        if block.kind=='intro' and not pairs:
            # A city can identify a single fixture in this episode. Ambiguous
            # cities never choose between multiple fixtures on their own.
            candidates=[b for b in analyses if any(team_position(n,line.text,block_teams(b.title)) is not None for n in block_teams(b.title))]
            if block.sport=='cs':
                from .cs import mentioned
                named=set(mentioned(line.text))
                candidates=[b for b in analyses if named.intersection(block_teams(b.title))]
            if re.search(r'зел[её]н\w*\s+дерби',low):
                candidates=[b for b in analyses if pair_matches('Салават Юлаев — Ак Барс',b)]
            if len(candidates)==1:pairs=candidates
        if block.kind=='intro' and pairs and pairs[0].uid not in seen_pairs:
            # Normally prepared_script splits the spoken pairs; fail visibly if
            # a custom sentence still contains several rather than guess timing.
            if len(pairs)>1:raise SpeechIssue('Разделите представления пар в сценарии начала переносом строки: '+line.text)
            seen_pairs.add(pairs[0].uid)
            cards.append(Card(line.start,line.end,'РАЗБОР МАТЧА',pairs[0].title,i));continue
        if block.kind=='outro':
            if pairs and 'комментари' not in low and re.search(r'беру|выбираю|вариант|выбор|став|побед|плюс|минус|\b[xх]2\b|\bфор(?:а|ой|у|ы|е)\b|\bтотал\w*',low):
                owner=pairs[0];text=forecast_text(owner)
                if not text:raise SpeechIssue('Не найден основной прогноз в разборе: '+owner.title)
                cards.append(Card(line.start,line.end,'ПРОГНОЗ',text,i,forecast_id=owner.uid));continue
            if re.search(r'подписывай|ставьте\s+лайк',low):
                asset=project.assets.get('subscribe','')
                if not asset:raise ValueError('Добавьте анимацию подписки для призыва ведущего.')
                end=frame(line.start+probe(asset)['duration'])
                cards.append(Card(line.start,end,'ПОДПИСКА','Подписка и лайк',i,asset))
            if 'комментари' in low:
                question=re.split(r'комментари\w*\s*:\s*',line.text,maxsplit=1,flags=re.I)[-1]
                # Keep the choice in the question; remove rhetorical filler only.
                question=re.sub(r'действительно\s+должен\s+идти\s+настолько\s+явным', '—',question,flags=re.I)
                question=re.sub(r'рынок\s+сейчас\s+просто\s+слишком\s+сильно\s+покупает\s+имя\s+клуба','переоценённое имя',question,flags=re.I)
                question=re.sub(r'\s+',' ',question).strip()
                cards.append(Card(line.start,line.end,'ВОПРОС ЗРИТЕЛЯМ',question,i))
            continue
        if re.search(r'проиграл\w*\s+оба\s+(?:официальных\s+)?матча',low):
            team=next((n for n in ('Динамо','СКА','ЦСКА','Лада','Адмирал','Торпедо') if team_position(n,line.text) is not None),'Команда')
            cards.append(Card(line.start,line.end,'СТАРТ СЕЗОНА',team+'\nДва поражения',i));continue
        if 'спасаться в концовке' in low and pairs:
            cards.append(Card(line.start,line.end,'ПРЕДЫДУЩАЯ ВСТРЕЧА',pairs[0].title+'\nБорьба до концовки',i));continue
        if re.match(r'(?:всем привет|сегодня разбер)',low):continue
        if 'фаворит' in low and 'букмекер' in low:
            cards.append(Card(line.start,line.end,'ЛИНИЯ БУКМЕКЕРОВ','Хозяева — фавориты',i));continue
        if block.sport=="cs":
            from .cs import classify
            title,text=classify(line.text)
        else:
            title=classify_card(line.text)
            text=summarize_card(title,line.text) if title else ""
        if title:
            if text:cards.append(Card(line.start,line.end,title,text,i))
    if block.kind=='outro':
        for b in analyses:
            if not any(c.forecast_id==b.uid for c in cards):
                raise SpeechIssue('В итогах не найден повтор прогноза: '+b.title+'. Проверьте сценарий завершения.')
        if not lines or not re.search(r'до\s+(?:встречи|свидания)|увидимся|пока',lines[-1].text,re.I):
            raise SpeechIssue('В конце сценария укажите полное прощание ведущего.')
    if block.kind=='intro':
        missing=[b.title for b in analyses if b.uid not in seen_pairs]
        if missing:warnings.append('Во вступлении не названы однозначно: '+', '.join(missing)+'. Плашки этих пар появятся в самих разборах; проверьте начало.')
    updated=[]
    for card in cards:
        override=block.card_overrides.get(str(card.line))
        if override is not None and not card.asset and card.title!='ПРОГНОЗ':
            if not override.strip():continue
            card.text=override
        updated.append(card)
    updated,extra=optional_subscription(updated,duration)
    return updated,warnings+extra


def disclaimer_plan(path):
    info=probe(path)
    if not info['video']:raise ValueError('Дисклеймер должен быть видео.')
    duration=frame(info['duration'])
    return Plan(0,duration,[(0,duration)],[],[],[],[],duration,0,[],
                [{'path':path,'start':0,'end':duration,'rotation':0,'kind':'disclaimer'}])


def alpha_bounds(path,cache,cancel):
    """Union of nontransparent pixels at sampled times, in original dimensions."""
    from PIL import Image
    import io
    from .host_media import identity
    key=hashlib.sha256(json.dumps(identity(path)).encode()).hexdigest()
    target=Path(cache)/(key+'-alpha.json')
    if target.exists():return json.loads(target.read_text())
    info=probe(path);bounds=[]
    flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
    for t in (min(.5,info['duration']/3), min(2,info['duration']/2),info['duration']*.5,info['duration']*.85):
        if cancel.is_set():
            from .media import Cancelled
            raise Cancelled()
        r=subprocess.run([ffmpeg(),'-hide_banner','-loglevel','error','-ss',str(t),'-i',str(path),'-frames:v','1',
                          '-vf','scale=480:-1','-f','image2pipe','-c:v','png','-pix_fmt','rgba','-'],capture_output=True,timeout=30,creationflags=flags)
        if r.returncode:raise ValueError('Не удалось прочитать прозрачную анимацию: '+Path(path).name)
        im=Image.open(io.BytesIO(r.stdout));a=im.getchannel('A');box=a.point(lambda v:255 if v>8 else 0).getbbox()
        if box:bounds.append((box,im.size))
    if not bounds:raise ValueError('Анимация полностью прозрачна: '+Path(path).name)
    lo=min(b[0]/size[0] for b,size in bounds);top=min(b[1]/size[1] for b,size in bounds)
    hi=max(b[2]/size[0] for b,size in bounds);bottom=max(b[3]/size[1] for b,size in bounds)
    margin=.012
    x=max(0,int((lo-margin)*info['width']));y=max(0,int((top-margin)*info['height']))
    w=min(info['width']-x,int((hi-lo+2*margin)*info['width']));h=min(info['height']-y,int((bottom-top+2*margin)*info['height']))
    result=[x,y,w,h];target.write_text(json.dumps(result));return result


def asset_filter(card,cache,cancel):
    length=card.end-card.start;info=probe(card.asset)
    if card.source_in>=info['duration']:raise ValueError('Начало анимации выходит за исходник.')
    hold=max(0,card.source_in+length-info['duration'])
    filt=f'setpts=PTS-STARTPTS,fps=30,format=rgba'+(f',tpad=stop_mode=clone:stop_duration={hold:.6f}' if hold else '')+f',trim=duration={length:.6f}'
    if card.title=='ТЕЛЕГРАМ':
        x,y,w,h=alpha_bounds(card.asset,cache,cancel)
        filt+=f',crop={w}:{h}:{x}:{y},scale=340:600:force_original_aspect_ratio=decrease,pad=iw+16:ih+16:8:8:color=black@0'
        return filt,'38','(720-overlay_h)/2'
    # Subscription retains its complete canvas, position and authored timing.
    filt+=',scale=1280:720'
    return filt,'0','0'


RU_PAIR_CUE=r'(?:(?:начинаем\s+с|начн[её]м\s+с|переходим\s+к)(?:\s+матч[ау])?|теперь|далее|дальше|(?:и\s+)?(?:следующий|первый|второй|третий|четв[её]ртый|пятый|последний)\s+матч)\s*(?:[—–:]\s*)?\s+'


def ru_fixture_heading(line,sport='hockey'):
    """Recognize explicit fixture announcements, not arbitrary club mentions."""
    from .team_names import RU,normalize,football_positions,FOOTBALL
    clean=re.sub(r'^\s*(?:#{1,4}\s*|\d+[.)]\s*)','',line).strip().strip('*').strip()
    cue=re.match(RU_PAIR_CUE,clean,re.I)
    candidate=clean[cue.end():] if cue else clean
    if cue:candidate=re.split(r'[.!?](?:\s|$)',candidate,maxsplit=1)[0]
    candidate=candidate.strip(' .:')
    parts=re.split(r'\s+[—–-]\s+|\s+и\s+|\s+против\s+',candidate,flags=re.I)
    if len(parts)!=2:return None
    names=[]
    for part in parts:
        value=normalize(part).strip()
        if sport=='football':
            matches=[club for club in FOOTBALL if any(a==0 and z==len(value) for a,z in football_positions(club,value))]
        else:
            matches=[]
            for club,patterns in RU.items():
                rest=list(value)
                for pattern in patterns:
                    for m in re.finditer(r'(?<!\w)(?:'+pattern+r')(?!\w)',value):rest[m.start():m.end()]=' '*(m.end()-m.start())
                if not re.search(r'\w',''.join(rest)):matches.append(club)
            if value=='динамо':matches=['Динамо']
        if len(set(matches))!=1:return None
        names.append(matches[0])
    if names[0]==names[1]:return None
    if not cue and re.search(r'\s+[—–-]\s+',candidate):return candidate
    if sport=='football':
        names=[next((a for a in FOOTBALL[n] if re.search('[А-Яа-яЁё]',a)),n) for n in names]
    return ' — '.join(names)


def split_full_script(text,sport='hockey'):
    """Standalone fixtures and recap intent, independent of one catchphrase."""
    from .speech_boundaries import recap_cue
    # A recap can start inside a paragraph. Preserve the wording verbatim.
    rows=[]
    for line in text.splitlines():
        parts=re.split(r'(?<=[.!?])\s+(?=(?:Итак|Подвед|Подытож|Напомню|Повтор|В\s+итоге|На\s+сегодня|Коротко|Теперь\s+к\s+итогам)\b)',line,flags=re.I)
        for part in parts:
            cursor=0
            for match in re.finditer(r'(?<=[.!?])\s+(?='+RU_PAIR_CUE+r')',part,re.I):
                if ru_fixture_heading(part[match.end():],sport):
                    rows.append(part[cursor:match.start()]);cursor=match.end()
            rows.append(part[cursor:])
    # A document title before the greeting is metadata, not spoken analysis.
    # Relocate only when a subsequent explicit transition identifies its place.
    first=next((i for i,r in enumerate(rows) if r.strip()),None)
    if first is not None and ru_fixture_heading(rows[first],sport) and not re.match(RU_PAIR_CUE,rows[first],re.I):
        transition=next((i for i in range(first+1,min(len(rows),first+12)) if re.search(r'переходим\s+к\s+разбору[.!]?\s*$',rows[i],re.I)),None)
        if transition is not None and any(re.search(r'всем\s+привет',r,re.I) for r in rows[first+1:transition+1]):
            heading=rows.pop(first);rows.insert(transition,heading)
    headers=[];titles={}
    for i,line in enumerate(rows):
        # Recap announcements cannot create additional analysis blocks.
        if headers and recap_cue(line):break
        title=ru_fixture_heading(line,sport)
        if title:headers.append(i);titles[i]=title
    if not headers:raise ValueError('Не найдены пары команд. Укажите названия в заголовке или во фразе начала разбора, например «Начинаем с Торпедо и московского Динамо».')
    end=next((i for i in range(headers[-1]+1,len(rows)) if recap_cue(rows[i])),None)
    if end is None:
        # An unlabelled recap repeats at least two distinct fixtures' choices,
        # followed by a closing CTA. One last analysis bet is not a recap.
        promo=next((i for i in range(headers[-1]+1,len(rows)) if re.search(r'телеграм|подписывай|до\s+встреч',rows[i],re.I)),len(rows))
        owners=[type('Pair',(),{'title':titles[h],'sport':sport})() for h in headers]
        choices=[(i,{b.title for b in owners if pair_matches(rows[i],b)}) for i in range(headers[-1]+1,promo) if re.search(r'беру|выбор|ставк|тотал|фор[ауо]|побед',rows[i],re.I)]
        for k,(i,names) in enumerate(choices):
            remaining=set().union(*(n for j,n in choices[k:]))
            if names and len(remaining)>=2 and promo-i<=max(12,2*len(owners)):
                end=i;break
    if end is None:
        raise ValueError('Не удалось отделить повтор ставок от последнего разбора. Добавьте перед итогами строку «Итоги» или задайте конец вручную.')
    intro='\n'.join(rows[:headers[0]]).strip();outro='\n'.join(rows[end:]).strip()
    blocks=[(titles[a],'\n'.join(rows[a:(headers[j+1] if j+1<len(headers) else end)]).strip()) for j,a in enumerate(headers)]
    if not intro:raise ValueError('Перед первым разбором не найден текст начала.')
    return intro,blocks,outro
