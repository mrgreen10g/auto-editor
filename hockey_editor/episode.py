"""Ordered analyses from one recording, one editable timeline and one music bed."""
import copy
import hashlib
import json
from pathlib import Path
from .engine import Engine
from .alignment import AlignmentError,BoundaryReviewRequired
from .editing import project_edit_key,store_plan,saved_plan,validate_plan
from .timeline import Plan,Card,frame


def assembly_project(project):
    runtime=copy.copy(project)
    runtime.blocks=([project.intro]+project.blocks+([project.outro] if project.outro.script.strip() or not project.profile.startswith(('uz_combat','ru_combat')) else [])) if project.full_video else project.blocks
    if project.profile.endswith('_shorts'):
        runtime.blocks=[b for b in runtime.blocks if b.kind=='analysis' or b.script.strip()]
    elif project.profile.startswith('uz_'):
        runtime.blocks=[b for b in runtime.blocks if b.kind=='analysis' or b.script.strip() or b.asr_lines]
    if project.profile.startswith('ru_combat'):runtime.blocks=[b for b in runtime.blocks if b.script.strip()]
    return runtime


def episode_key(project):
    def canonical_plan(value):
        result=copy.deepcopy(value)
        if result:
            for clip in result.get('inserts',[]):
                # Project.load resolves paths (including Windows short names).
                # Compare the same canonical path before and after saving.
                clip['path']=str(Path(clip['path']).resolve())
            for clip in result.get('cards',[]):
                if clip.get('asset'):clip['asset']=str(Path(clip['asset']).resolve())
            for clip in result.get('media',[]):clip['path']=str(Path(clip['path']).resolve())
        return result
    runtime=assembly_project(project)
    data=[(b.uid,project_edit_key(runtime,i),canonical_plan(b.edit_plan)) for i,b in enumerate(runtime.blocks)]
    if project.full_video:
        from .host_media import identity
        data.append({k:identity(v) for k,v in project.assets.items() if v})
    return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def saved_episode(project):
    if project.episode_plan and project.episode_key==episode_key(project):
        from .football_editorial import restore
        return validate_plan(restore(Plan.from_dict(copy.deepcopy(project.episode_plan)),project))
    return None


def remap_lines(plan, original, removed=0):
    # The automatic originals must use the same timeline as the user edits.
    # Otherwise trimming even a frame marks every later card as hand-edited.
    for name in ('cards','inserts'):
        for row in plan.edit_baseline.get(name,[]):
            if name=='inserts':row['source_in']+=max(0,removed-row['start'])
            row['start']=frame(max(0,row['start']-removed))
            row['end']=frame(min(plan.duration,max(0,row['end']-removed)))
    for task in plan.review_items:
        for value in (task,task.get('deleted_card')):
            if not value:continue
            value['start']=frame(max(0,value['start']-removed))
            value['end']=frame(min(plan.duration,max(0,value['end']-removed)))
    mapping={i:next((j for j,line in enumerate(plan.lines) if line is old),-1) for i,old in enumerate(original)}
    for card in plan.cards:
        if card.line>=0:card.line=mapping.get(card.line,-1)
    for card in plan.edit_baseline.get('cards',[]):
        if card.get('line',-1)>=0:card['line']=mapping.get(card['line'],-1)


def trim_overlap(plan,previous_end):
    """Remove duplicated source frames from padding, without losing spoken audio."""
    p=copy.deepcopy(plan);original=list(p.lines);removed=0;keep=[]
    for a,b in p.keep:
        # Compare frame-aligned boundaries, not floating-point residues.
        cut=frame(min(b,max(a,previous_end-p.source_start)))
        removed+=cut-a
        if b>cut:keep.append((frame(cut),b))
    if removed>1.0:raise AlignmentError('Разборы пересекаются в записи. Проверьте порядок сценариев и соответствие текстов речи.')
    if not keep:raise AlignmentError('Разбор целиком пересекается с предыдущим.')
    p.keep=keep;p.duration=frame(sum(b-a for a,b in keep))
    if p.media:
        from .host_media import slice_media
        p.media=slice_media(p.media,removed,removed+p.duration)
    for name in ('lines','inserts','cards'):
        output=[]
        for item in getattr(p,name):
            if item.end<=removed:continue
            trimmed=max(0,removed-item.start)
            item.start=frame(max(0,item.start-removed));item.end=frame(item.end-removed)
            if name=='inserts':item.source_in+=trimmed
            if name=='lines' and trimmed:
                item.words=[dict(w,start=max(0,w['start']-trimmed),end=w['end']-trimmed) for w in item.words if w['end']>trimmed]
            if item.end-item.start>=(1/60 if name=='lines' else .15):output.append(item)
        setattr(p,name,output)
    remap_lines(p,original,removed)
    return p


def source_time(plan,output_time):
    cursor=0
    for a,b in plan.keep:
        if output_time<=cursor+b-a:return plan.source_start+a+output_time-cursor
        cursor+=b-a
    return plan.source_start+plan.keep[-1][1]


def crop_padding_at_next_speech(plan,next_plan):
    p=copy.deepcopy(plan);original=list(p.lines)
    last=p.source_start+p.keep[-1][1]
    if next_plan.source_start>=last or not next_plan.lines:return p
    boundary=frame(source_time(next_plan,next_plan.lines[0].start))
    if not last-1<=boundary<last:return p
    # Subtraction can leave an epsilon beyond a cut (e.g. 109.3 seconds).
    # Such a sliver becomes a zero-length interval in the combined timeline.
    limit=frame(boundary-p.source_start)
    p.keep=[(a,min(b,limit)) for a,b in p.keep if a<limit]
    p.duration=frame(sum(b-a for a,b in p.keep));p.source_end=boundary
    if p.media:
        from .host_media import slice_media
        p.media=slice_media(p.media,0,p.duration)
    for name in ('lines','inserts','cards'):
        values=[]
        for item in getattr(p,name):
            item.end=min(item.end,p.duration)
            if item.end-item.start>=(1/60 if name=='lines' else .15):values.append(item)
        setattr(p,name,values)
    remap_lines(p,original)
    return p


def combine(project,plans):
    if len(plans)!=len(project.blocks):raise ValueError('Не все разборы подготовлены.')
    plans=[crop_padding_at_next_speech(p,plans[i+1]) if i+1<len(plans) else copy.deepcopy(p) for i,p in enumerate(plans)]
    keep=[];lines=[];inserts=[];cards=[];warnings=[];sections=[];media=[];cursor=0;previous=0
    review_items=[];video_cuts=[];baseline={'cards':[],'inserts':[]}
    for block,original in zip(project.blocks,plans):
        p=trim_overlap(original,previous)
        if not p.lines:raise AlignmentError('В разборе нет речи: '+block.title)
        line_start=len(lines)
        absolute=[(frame(p.source_start+a),frame(p.source_start+b)) for a,b in p.keep]
        previous=absolute[-1][1];keep+=absolute
        sections.append({'block_id':block.uid,'title':block.title,'start':cursor,'end':frame(cursor+p.duration),
                         'source_start':p.source_start,'source_end':p.source_end,'keep':p.keep,
                         'line_start':line_start,'line_count':len(p.lines),'rotation':p.rotation,'kind':block.kind,'input_key':p.input_key})
        for name,target in (('lines',lines),('inserts',inserts),('cards',cards)):
            for item in getattr(p,name):
                item=copy.deepcopy(item);item.start=frame(item.start+cursor);item.end=frame(item.end+cursor)
                if name=='cards' and item.line>=0:item.line+=line_start
                target.append(item)
        from .review import shifted_metadata
        tasks,base=shifted_metadata(p,cursor,line_start)
        review_items.extend(tasks)
        for name in baseline:baseline[name].extend(base.get(name,[]))
        media.extend(p.media)
        video_cuts.extend(frame(t+cursor) for t in p.video_cuts)
        from .football_evidence import speech_only
        if cursor>0 and not project.profile.endswith('_shorts') and not speech_only(p.lines):
            title='ИТОГИ ВЫПУСКА' if block.kind=='outro' else 'СМЕНА МАТЧА'
            text=('Tanlovlarni takrorlaymiz' if block.language=='uz' else 'Повторим прогнозы') if block.kind=='outro' else block.title
            cards.append(Card(cursor,frame(cursor+min(.8,p.duration)),title,text))
        warnings.extend(block.title+': '+v for v in p.warnings)
        cursor=frame(cursor+p.duration)
    result=Plan(0,max(p.source_end for p in plans),keep,lines,inserts,cards,warnings,cursor,plans[0].rotation,sections,media)
    result.review_items=review_items;result.edit_baseline=baseline;result.video_cuts=video_cuts
    result.football_cards_revision=min((p.football_cards_revision for p in plans),default=0)
    return validate_plan(result)


def store_episode(project,plan):
    validate_plan(plan)
    runtime=assembly_project(project)
    sections=[s for s in plan.sections if s.get('kind')!='disclaimer']
    removed=set(plan.removed_blocks)
    if not removed.issubset({b.uid for b in runtime.blocks}) or [s['block_id'] for s in sections]!=[b.uid for b in runtime.blocks if b.uid not in removed]:
        raise ValueError('Состав или порядок разделов изменился. Определите тайминги всего выпуска заново.')
    from .host_media import slice_media
    # The analysis forecast is the source of truth. Editing either occurrence
    # updates its counterpart before persisting both section and episode plans.
    for b in runtime.blocks:
        if b.kind!='analysis' or b.uid in removed:continue
        owned=[c for c in plan.cards if c.title=='ПРОГНОЗ' and c.forecast_id==b.uid]
        section=next(s for s in sections if s['block_id']==b.uid)
        primary=next((c for c in plan.cards if c.title=='ПРОГНОЗ' and section['start']<=c.start<section['end']),None)
        if primary:
            primary.forecast_id=b.uid
            for c in owned:c.text=primary.text
    indices={b.uid:i for i,b in enumerate(runtime.blocks)}
    for s in sections:
        i=indices[s['block_id']]
        def local(items,cards=False):
            result=[]
            for value in items:
                lo=max(value.start,s['start']);hi=min(value.end,s['end'])
                if hi-lo<.15:continue
                if cards and value.title in ('СМЕНА МАТЧА','ИТОГИ ВЫПУСКА'):continue
                v=copy.deepcopy(value);v.start=frame(lo-s['start']);v.end=frame(hi-s['start'])
                # Source timestamps belong to the source media timebase, not the output frame grid.
                if not cards or v.asset:v.source_in=v.source_in+max(0.,lo-value.start)
                if cards and (lo!=value.start or hi!=value.end):v.line=-1
                if cards and v.line>=0:v.line-=s['line_start']
                result.append(v)
            return result
        lines=copy.deepcopy(plan.lines[s['line_start']:s['line_start']+s['line_count']])
        for l in lines:l.start=frame(l.start-s['start']);l.end=frame(l.end-s['start'])
        part=Plan(s['source_start'],s['source_end'],s['keep'],lines,local(plan.inserts),local(plan.cards,True),[],
                  frame(s['end']-s['start']),s['rotation'],[],slice_media(plan.media,s['start'],s['end']) if plan.media else [])
        part.video_cuts=[frame(t-s['start']) for t in plan.video_cuts if s['start']<t<s['end']]
        part.football_cards_revision=plan.football_cards_revision
        part.input_key=s.get('input_key','')
        from .review import section_metadata
        section_metadata(plan,part,s)
        store_plan(runtime,i,part)
    project.episode_plan=plan.to_dict();project.episode_key=episode_key(project)


def prepend_disclaimer(plan,path):
    from .framing import disclaimer_plan
    head=disclaimer_plan(path);p=copy.deepcopy(plan);offset=head.duration
    p.video_cuts=[frame(t+offset) for t in p.video_cuts]
    for item in [*p.lines,*p.inserts,*p.cards]:item.start=frame(item.start+offset);item.end=frame(item.end+offset)
    for section in p.sections:section['start']=frame(section['start']+offset);section['end']=frame(section['end']+offset)
    from .review import shifted_metadata
    p.review_items,p.edit_baseline=shifted_metadata(plan,offset)
    p.sections.insert(0,{'block_id':'disclaimer','kind':'disclaimer','title':'Дисклеймер','start':0,'end':offset,'line_start':0,'line_count':0})
    p.media=head.media+p.media
    p.keep=[(0,offset)]+p.keep;p.duration=frame(p.duration+offset)
    return validate_plan(p)


class EpisodeEngine(Engine):
    def __init__(self,project,index,cache,cancel,log=lambda _:None):
        super().__init__(project,0,cache,cancel,log)

    def validate_all(self):
        if not self.project.blocks:raise ValueError('Добавьте хотя бы один разбор.')
        runtime=assembly_project(self.project)
        if self.project.full_video:
            # Uzbek scripts can contain CTAs omitted in the actual recording.
            # Spoken overlays validate their assets in asr_framing_cards.
            required=() if self.project.profile.endswith('_shorts') else ('disclaimer',) if self.project.profile.startswith(('uz_','ru_combat')) else ('disclaimer','telegram','subscribe')
            for key in required:
                if not self.project.assets.get(key) or not Path(self.project.assets[key]).is_file():raise ValueError('Добавьте материал полного выпуска: '+{'disclaimer':'дисклеймер','telegram':'Telegram','subscribe':'подписка'}[key])
            for key,path in self.project.assets.items():
                if path and not Path(path).is_file():raise ValueError('Не найден материал полного выпуска: '+key)
        for i,b in enumerate(runtime.blocks):
            try:runtime.validate(i)
            except ValueError as error:raise ValueError(b.title+': '+str(error)) from error

    def analyze(self):
        self.validate_all();self.check()
        if self.project.profile.startswith('uz_'):
            from .uz_speech import synchronize
            synchronize(self.project,self.cache,self.cancel,self.log)
        restored=saved_episode(self.project)
        self.restored=restored is not None
        if restored:
            self.log('Использую общую дорожку с сохранёнными правками.')
            if self.project.profile=='uz_football' and getattr(self,'redo_director',False):
                from .football_edit import enhance
                restored=enhance(self,restored)
                store_episode(self.project,restored)
                self.save_plan(restored)
            return restored
        runtime=assembly_project(self.project)
        snapshot=[(copy.deepcopy(b.edit_plan),b.edit_key) for b in runtime.blocks]
        try:
            if self.project.profile.startswith('ru_') and (self.project.recording_times.strip() or self.project.full_video or self.project.settings.cut_pauses or self.project.profile.startswith('ru_combat')) and runtime.blocks[0].script.strip():
                from .ru_speech import prepare
                return self._assemble(runtime,prepare(self.project,runtime.blocks,self.cache,self.cancel,self.log))
            return self._assemble(runtime)
        except BoundaryReviewRequired:
            for block,(plan,key) in zip(runtime.blocks,snapshot):block.edit_plan=plan;block.edit_key=key
            raise
        except AlignmentError:
            for block,(plan,key) in zip(runtime.blocks,snapshot):block.edit_plan=plan;block.edit_key=key
            if not self.project.profile.startswith('ru_'):raise
            from .ru_speech import prepare
            self.log('Обычная разметка неустойчива. Проверяю весь выпуск по словам и порядку частей…')
            speech=prepare(self.project,runtime.blocks,self.cache,self.cancel,self.log)
            try:return self._assemble(runtime,speech)
            except Exception:
                for block,(plan,key) in zip(runtime.blocks,snapshot):block.edit_plan=plan;block.edit_key=key
                raise

    def _assemble(self,runtime,speech=None):
        plans=[];previous=0
        for i,block in enumerate(runtime.blocks):
            self.check();self.log(f'Разбор {i+1}/{len(runtime.blocks)}: {block.title}')
            engine=Engine(runtime,i,self.cache/block.uid,self.cancel,self.log)
            existing=saved_plan(runtime,i) if speech is None else None
            kwargs={'speech':speech[block.uid]} if speech is not None else {}
            engine.recover_speech=False
            engine.defer_director=True
            p=engine.analyze(source_floor=max(0,previous-(.15 if self.project.full_video else 1)),**kwargs)
            if p.source_start<previous-1.01:
                raise BoundaryReviewRequired('Порядок разборов не совпадает с записью: '+block.title)
            # Refresh intro/outro overlays from current assets and shared bets, even when speech is cached.
            if block.kind!='analysis':
                from .framing import framing_cards
                if existing is None:
                    pass  # Engine generated the cards and attached review tasks.
                else:
                    from .framing import forecast_text
                    for card in p.cards:
                        if card.title=='ТЕЛЕГРАМ':card.asset=self.project.assets['telegram']
                        elif card.title=='ПОДПИСКА':
                            from .media import probe
                            card.asset=self.project.assets['subscribe'];card.end=frame(card.start+probe(card.asset)['duration'])
                        elif card.forecast_id:
                            owner=next((b for b in runtime.blocks if b.uid==card.forecast_id),None)
                            if owner:card.text=forecast_text(owner)
            from .framing import optional_subscription
            p.cards,extra=optional_subscription(p.cards,p.duration);p.warnings+=extra
            store_plan(runtime,i,p)
            plans.append(p);previous=p.source_end
        plan=combine(runtime,plans)
        from .telegram_cues import ensure
        ensure(plan,self.project)
        if self.project.full_video and self.project.assets.get('disclaimer'):plan=prepend_disclaimer(plan,self.project.assets['disclaimer'])
        from .insert_limit import apply
        apply(plan,self.project.settings.insert_frequency)
        if self.project.profile=='uz_football':
            from .football_edit import enhance
            plan=enhance(self,plan)
        store_episode(self.project,plan);self.save_plan(plan)
        self.log(f'Выпуск готов к проверке: {len(plans)} разбора, {plan.duration:.1f} с.')
        return plan

    def render(self,plan,target,draft=False):
        self.validate_all()
        return super().render(plan,target,draft)
