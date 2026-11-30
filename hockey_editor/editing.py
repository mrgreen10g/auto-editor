"""Durable timeline edits and validation shared by preview and final export."""
import copy
import hashlib
import json
import math
from dataclasses import asdict
from pathlib import Path
from .timeline import Plan


def project_edit_key(project, index):
    block = asdict(project.blocks[index]); block.pop('edit_plan',None);block.pop('edit_key',None)
    if project.settings.cut_pauses:block['voice_safety_revision']='v3-retakes'
    if project.profile.startswith('ru_') and project.settings.cut_pauses:block['retake_version']='acoustic-retry-v4'
    if project.profile.startswith('uz_'):block['review_context_version']='heard-v2'
    if not block.get('archive_pool'):block.pop('archive_pool',None)
    if not block.get('top5_rank'):block.pop('top5_rank',None)
    block.pop('event_search_key',None)  # Search status does not change the montage.
    if project.profile in ('ru_hockey','uz_hockey','ru_hockey_shorts','uz_hockey_shorts'):block['player_cards_version']='nhl-v1'
    for field in ('asr_lines','speech_key','speech_cards'):
        if not block.get(field):block.pop(field,None)
    if block.get('language')=='ru':block.pop('language',None)
    if not block.get('source_hint'):block.pop('source_hint',None)
    for field in ('sport','forecast','featured_pairs'):
        if not block.get(field):block.pop(field,None)
    block.pop('kind',None);block.pop('uid',None)  # Preserve the v0.4 per-block edit fingerprint.
    def identity(path):
        if not path: return None
        p=Path(path)
        if not p.is_file(): return [str(p),'missing']
        st=p.stat();return [str(p.resolve()),st.st_size,st.st_mtime_ns]
    if project.profile.startswith(('ru_combat','uz_combat')):block['combat_facts_revision']=['v2-uz',project.settings.informative_cards]
    if project.profile in ('ru_football','ru_football_shorts'):block['facts_revision']=['v2-shorts',project.settings.informative_cards]
    structural={k:getattr(project.settings,k) for k in ('cut_pauses','insert_frequency','auto_rotate','rotate','mirror_host','use_manual_clips','allow_other_matches')}
    if project.settings.insert_frequency=='low':structural['insert_limit']='whole-video-10-v1'
    for clip in block['clips']:
        clip['path']=identity(clip['path'])
        if clip.get('origin_path'):clip['origin_path']=identity(clip['origin_path'])
    if project.profile.endswith('_shorts'):
        structural['shorts_revision']='longform-cta-v5-uz'
        structural['telegram_asset']=identity(project.assets.get('telegram',''))
    data=['workflow-0.8.9rc6',block,structural,identity(project.host),
          [(m.id,m.home,m.away,identity(m.path),m.score_box) for m in project.matches if m.id in block['match_ids']]]
    if project.full_video and project.profile=='ru_hockey':data.append('intro-boundary-v3-exact-nhl')
    data.append(['microphone-v1',[(identity(k),identity(v)) for k,v in project.microphones.items() if k in project.host_paths()]])
    data.append(['manual-recording-ranges',project.recording_times])
    if project.profile!='ru_hockey':data.append(['uz-montage-v2',project.profile,project.recording_times,[(m.id,m.fighter,m.sport) for m in project.matches if m.id in block['match_ids']]])
    if len(project.host_paths())>1:data.append([identity(path) for path in project.host_paths()])
    return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def validate_plan(plan, check_files=True):
    if not math.isfinite(plan.duration) or plan.duration<=0: raise ValueError('Некорректная длина дорожки.')
    def span(start,end,label='Элемент'):
        if not all(math.isfinite(v) for v in (start,end)) or not 0<=start<end<=plan.duration+.034:
            raise ValueError('Границы элемента должны находиться внутри дорожки.')
        if end-start<.15: raise ValueError(f'{label}: длительность {end-start:.2f} с меньше 0,15 с. Увеличьте длительность на дорожке.')
    end=0
    for c in sorted(plan.inserts,key=lambda c:c.start):
        span(c.start,c.end,'Вставка «'+c.label+'»')
        if c.start<end-.001: raise ValueError('Игровые вставки пересекаются. Сдвиньте или сократите одну из них.')
        end=c.end
        if not all(math.isfinite(v) for v in (c.source_in,c.source_min)) or c.source_in<c.source_min-.001:
            raise ValueError('Начало вышло за проверенный игровой фрагмент.')
        if c.source_max is not None and not math.isfinite(c.source_max):raise ValueError('Некорректная граница исходника.')
        if c.source_max is not None and c.source_in+c.end-c.start>c.source_max+.034:
            raise ValueError('Вставка выходит за конец игрового фрагмента. Сократите её или выберите другой момент.')
        if check_files and not Path(c.path).is_file(): raise ValueError('Не найдена запись: '+c.path)
    for c in plan.cards:
        if not all(math.isfinite(v) for v in (c.offset_x,c.offset_y,c.scale)) or not .25<=c.scale<=2 or abs(c.offset_x)>1280 or abs(c.offset_y)>1280:raise ValueError('Некорректное положение или размер плашки.')
        span(c.start,c.end,'Плашка «'+c.title+'»')
        if c.asset:
            if check_files and not Path(c.asset).is_file():raise ValueError('Не найдена анимация: '+c.asset)
            if not math.isfinite(c.source_in) or c.source_in < -1e-9:raise ValueError('Некорректное начало анимации.')
            if c.source_in<0:c.source_in=0.  # Recover already saved rounding residue.
        if c.title=='ТЕЛЕГРАМ' and c.line>=0:
            line=plan.lines[c.line]
            if abs(c.start-line.start)>.035 or abs(c.end-line.end)>.035:
                raise ValueError('Telegram должен занимать ровно фразу о канале и ссылке. Измените текст начала или конца и определите тайминги заново.')
        if not c.text.strip(): raise ValueError('Плашка пуста. Удалите её или введите текст.')
    if not plan.keep or any(not all(math.isfinite(v) for v in (a,b)) or a<0 or b<=a for a,b in plan.keep):
        raise ValueError('Некорректные интервалы в монтажной разметке речи. Это не означает повреждение аудиофайла. Определите тайминги заново.')
    if abs(sum(b-a for a,b in plan.keep)-plan.duration)>.07:
        raise ValueError('Длительность речи не совпадает с дорожкой.')
    if plan.media:
        if abs(sum(m['end']-m['start'] for m in plan.media)-plan.duration)>.1:
            raise ValueError('Длительность исходников не совпадает с дорожкой.')
        for m in plan.media:
            if not all(math.isfinite(m[k]) for k in ('start','end')) or not 0<=m['start']<m['end']:
                raise ValueError('Повреждены границы исходной записи.')
            if check_files and not Path(m['path']).is_file():raise ValueError('Не найден исходник: '+m['path'])
    if plan.sections:
        cursor=0;seen=set()
        for section in plan.sections:
            a,b=section['start'],section['end'];span(a,b)
            if abs(a-cursor)>.035 or section['block_id'] in seen:raise ValueError('Повреждён порядок разборов.')
            cursor=b;seen.add(section['block_id'])
        if abs(cursor-plan.duration)>.035:raise ValueError('Неполная дорожка выпуска.')
        for item in [*plan.inserts,*plan.cards]:
            if not any(item.start>=s['start']-.001 and item.end<=s['end']+.035 for s in plan.sections):
                raise ValueError('Элемент пересекает границу разборов. Сократите его или перенесите целиком в один блок.')
    return plan


class EditHistory:
    def __init__(self,plan):
        self.plan=copy.deepcopy(plan);self.undo_stack=[];self.redo_stack=[]
    def replace(self,plan):
        validate_plan(plan)
        self.undo_stack.append(copy.deepcopy(self.plan));self.undo_stack=self.undo_stack[-50:]
        self.redo_stack.clear();self.plan=copy.deepcopy(plan)
    def undo(self):
        if not self.undo_stack: return False
        self.redo_stack.append(self.plan);self.plan=self.undo_stack.pop();return True
    def redo(self):
        if not self.redo_stack: return False
        self.undo_stack.append(self.plan);self.plan=self.redo_stack.pop();return True


def store_plan(project,index,plan):
    if plan.sections:
        from .episode import store_episode
        return store_episode(project,plan)
    validate_plan(plan)
    block=project.blocks[index]
    block.edit_plan=plan.to_dict();block.edit_key=project_edit_key(project,index)


def saved_plan(project,index):
    block=project.blocks[index]
    if block.edit_plan and block.edit_key==project_edit_key(project,index):
        return validate_plan(Plan.from_dict(copy.deepcopy(block.edit_plan)))
    return None

