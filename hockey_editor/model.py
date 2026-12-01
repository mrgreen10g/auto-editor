"""Portable, versioned projects. Media stays on the user's computer."""
from dataclasses import dataclass, field, asdict
from pathlib import Path
import json, math, os, uuid

@dataclass
class Clip:
    path: str
    phrase: str
    goal_time: float | None = None
    context_label: str = ''
    origin_path: str = ''
    origin_start: float = 0.
    kind: str = 'score'
    flexible_source: bool = False

@dataclass
class MatchSource:
    path: str
    home: str
    away: str
    date: str = ''
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    score_box: list[float] | None = None
    sport: str = 'hockey'
    fighter: str = ''

    @property
    def title(self):
        if self.sport=='combat':return self.fighter or self.home
        return f'{self.home} — {self.away}' + (f' · {self.date}' if self.date else '')

@dataclass
class EventSelection:
    candidate_id: str
    source_start: float
    source_end: float
    event_time: float
    source_signature: str
    accepted: bool = False
    context_label: str = ''

@dataclass
class EventRequest:
    source_id: str
    phrase: str
    kind: str = 'score'
    score: list[int] | None = None
    selection: EventSelection | None = None
    skipped: bool = False
    note: str = ''
    requested_teams: list[str] = field(default_factory=list)
    flexible_source: bool = False
    strict_source: bool = False

@dataclass
class Settings:
    rotate: int = 0
    auto_rotate: bool = True
    mirror_host: bool = False
    use_manual_clips: bool = False
    allow_other_matches: bool = True
    insert_frequency: str = 'normal'
    zoom_max: float = 1.20
    zoom: bool = True
    transitions: bool = True
    informative_cards: bool = True
    card_sound_volume: float = 20.0
    animate_cards: bool = True
    subtitles: bool = False
    wobble: bool = True
    denoise: bool = True
    noise_reduction: int = 10
    cut_pauses: bool = True
    color: bool = True
    music_db: float = -28.0
    music_volume: float | None = None
    width: int = 1280
    height: int = 720
    fps: int = 30

    def __post_init__(self):
        if self.music_volume is None:
            from .music_level import percent_from_db
            self.music_volume=percent_from_db(self.music_db)

@dataclass
class Block:
    title: str = 'Новый разбор'
    script: str = ''
    clips: list[Clip] = field(default_factory=list)
    card_overrides: dict[str, str] = field(default_factory=dict)
    match_ids: list[str] = field(default_factory=list)
    events: list[EventRequest] = field(default_factory=list)
    edit_plan: dict | None = None
    edit_key: str = ''
    uid: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    kind: str = 'analysis'
    language: str = 'ru'
    source_hint: list[float] = field(default_factory=list)
    asr_lines: list[dict] = field(default_factory=list)
    speech_key: str = ''
    speech_cards: dict = field(default_factory=dict)
    sport: str = ''
    forecast: str = ''
    featured_pairs: list[str] = field(default_factory=list)
    event_search_key: str = ''
    archive_pool: list[dict] = field(default_factory=list)
    top5_rank: int = 0

@dataclass
class Project:
    version: int = 7
    host: str = ''
    music: str = ''
    blocks: list[Block] = field(default_factory=lambda: [Block()])
    settings: Settings = field(default_factory=Settings)
    matches: list[MatchSource] = field(default_factory=list)
    team_logos: dict[str, str] = field(default_factory=dict)
    whole_episode: bool = False
    episode_plan: dict | None = None
    episode_key: str = ''
    hosts: list[str] = field(default_factory=list)
    microphones: dict[str,str] = field(default_factory=dict)
    host_framing: dict = field(default_factory=dict)
    full_video: bool = False
    intro: Block = field(default_factory=lambda: Block(title='Начало', uid='intro', kind='intro'))
    outro: Block = field(default_factory=lambda: Block(title='Итоги', uid='outro', kind='outro'))
    assets: dict[str, str] = field(default_factory=dict)
    profile: str = 'ru_hockey'
    presenter: str = ''
    recording_times: str = ''
    logo_folder: str = ''
    asset_folder: str = ''

    def host_paths(self):
        # The legacy first-file field remains compatible with earlier projects.
        return [self.host, *self.hosts[1:]] if self.hosts else [self.host]


    def validate(self, index=0):
        if any(not path or not Path(path).is_file() for path in self.host_paths()):
            raise ValueError('Выберите существующий файл ведущего.')
        if not 0 <= index < len(self.blocks):
            raise ValueError('Выберите разбор.')
        block = self.blocks[index]
        from .profiles import PROFILES
        if self.profile not in {key for values in PROFILES.values() for key,_ in values}:raise ValueError('Неизвестный шаблон выпуска.')
        expected='uz' if self.profile.startswith('uz_') else 'ru'
        if '_top5_' in self.profile and block.kind=='analysis' and block.top5_rank not in range(1,6):raise ValueError('Загрузите полный сценарий ТОП‑5 в настройке выпуска, чтобы определить места рейтинга.')
        if block.language!=expected:raise ValueError('Язык блока не совпадает с шаблоном ведущего.')
        if len(block.script.strip()) < (3 if self.profile.endswith('_shorts') else 30):
            raise ValueError('Вставьте сценарий выбранного разбора.')
        if self.music and not Path(self.music).is_file():
            raise ValueError('Музыка не найдена. Выберите файл заново или очистите поле.')
        for c in block.clips if self.settings.use_manual_clips and self.settings.insert_frequency!='none' else []:
            if not Path(c.path).is_file():
                raise ValueError(f'Не найден игровой фрагмент: {c.path}')
            if not c.phrase.strip():
                raise ValueError('Для каждой вставки укажите слова из сценария, например 3:2.')
            if c.goal_time is not None and (not math.isfinite(c.goal_time) or c.goal_time < 0):
                raise ValueError('Некорректное положение события внутри вставки.')
        ids = {m.id: m for m in self.matches}
        if len(ids) != len(self.matches):
            raise ValueError('Повторяющиеся идентификаторы записей матча.')
        used_sources={e.source_id for e in block.events if e.selection and not e.skipped}
        for ident in (block.match_ids if self.settings.insert_frequency!='none' else []):
            if ident not in ids:
                raise ValueError('Не найдена запись матча в проекте.')
            m = ids[ident]
            if (ident in used_sources and not Path(m.path).is_file()) or (not m.fighter.strip() if m.sport=='combat' else not m.home.strip() or not m.away.strip()):
                raise ValueError('Проверьте файл и названия команд: ' + m.title)
            box = m.score_box
            if box is not None and (len(box) != 4 or not all(math.isfinite(v) for v in box)
                    or not 0 <= box[0] < box[2] <= 1 or not 0 <= box[1] < box[3] <= 1):
                raise ValueError('Некорректная область табло.')
        for event in block.events:
            if event.source_id not in block.match_ids and not (not event.source_id and (event.skipped or event.selection is None)):
                raise ValueError('Событие относится к записи вне этого разбора.')
            if event.kind not in ('score', 'result', 'equalizer', 'overtime', 'play'):
                raise ValueError('Неизвестный тип события.')
            if event.score is not None and (len(event.score) != 2 or any(type(n) is not int or not 0 <= n <= 15 for n in event.score)):
                raise ValueError('Некорректный счёт события.')
            c = event.selection
            if c and (not all(math.isfinite(v) for v in (c.source_start, c.event_time, c.source_end))
                      or not 0 <= c.source_start <= c.event_time <= c.source_end or c.source_end <= c.source_start):
                raise ValueError('Некорректные границы игрового эпизода.')
        s = self.settings
        if s.insert_frequency not in ('none','low','normal','high'):
            raise ValueError('Неизвестная частота вставок.')
        if not 1 <= s.zoom_max <= 1.4 or not 1 <= s.noise_reduction <= 20:
            raise ValueError('Некорректная настройка масштаба или очистки звука.')
        if s.rotate not in (0, 90, 180, 270):
            raise ValueError('Поворот должен быть 0, 90, 180 или 270 градусов.')
        sizes=[(720,1280,30),(1080,1920,30)] if self.profile.endswith('_shorts') else [(1280,720,30),(1920,1080,30)]
        if (s.width,s.height,s.fps) not in sizes:
            raise ValueError('Выберите 720p или 1080p при 30 кадрах/с; Shorts — вертикальное видео 9:16.')
        if not math.isfinite(s.card_sound_volume) or not 0<=s.card_sound_volume<=100:
            raise ValueError('Громкость инфографики должна быть от 0 до 100%.')
        if not math.isfinite(s.music_volume) or not 0<=s.music_volume<=100:
            raise ValueError('Громкость музыки должна быть от 0 до 100%.')
        if not math.isfinite(s.music_db) or not -60 <= s.music_db <= -15:
            raise ValueError('Громкость музыки должна быть от −60 до −15 дБ.')

    def save(self, filename):
        target = Path(filename).resolve()
        data = asdict(self)
        def relative(s):
            if not s: return ''
            try: return os.path.relpath(Path(s).resolve(), target.parent)
            except ValueError: return str(Path(s).resolve())
        for key in ('host','music','logo_folder','asset_folder'): data[key] = relative(data[key])
        data['hosts'] = [relative(path) for path in self.host_paths()] if self.hosts else []
        data['host_framing'] = {relative(k):v for k,v in self.host_framing.items()}
        data['microphones'] = {relative(k):relative(v) for k,v in self.microphones.items()}
        data['assets'] = {key: relative(path) for key,path in self.assets.items()}
        def plan_paths(plan):
            if not plan:return
            for c in plan.get('cards',[]):
                if c.get('asset'):c['asset']=relative(c['asset'])
            for c in plan.get('media',[]):
                c['path']=relative(c['path'])
                if c.get('original'):c['original']=relative(c['original'])
            for c in plan.get('edit_baseline',{}).get('cards',[]):
                if c.get('asset'):c['asset']=relative(c['asset'])
            for c in plan.get('edit_baseline',{}).get('inserts',[]):c['path']=relative(c['path'])
            for item in plan.get('review_items',[]):
                c=item.get('deleted_card',{})
                if c.get('asset'):c['asset']=relative(c['asset'])
        for b in [*data['blocks'], data['intro'],data['outro']]:plan_paths(b.get('edit_plan'))
        plan_paths(data.get('episode_plan'))
        data['team_logos'] = {name: relative(path) for name, path in self.team_logos.items()}
        for match in data['matches']: match['path'] = relative(match['path'])
        for block in data['blocks']:
            for c in block['clips']:
                c['path'] = relative(c['path'])
                c['origin_path'] = relative(c.get('origin_path',''))
            if block.get('edit_plan'):
                for c in block['edit_plan']['inserts']: c['path'] = relative(c['path'])
        if data.get('episode_plan'):
            for c in data['episode_plan']['inserts']: c['path'] = relative(c['path'])
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(target.suffix+'.tmp')
        temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        temp.replace(target)

    @classmethod
    def load(cls, filename):
        p = Path(filename).resolve()
        data = json.loads(p.read_text(encoding='utf-8'))
        if data.get('version') not in (1, 2, 3, 4, 5, 6, 7): raise ValueError('Версия проекта не поддерживается.')
        def resolve(s):
            if not s: return ''
            return str((p.parent / s.replace('\\','/')).resolve())
        blocks = [Block(title=b['title'],script=b['script'],uid=b.get('uid') or uuid.uuid4().hex[:12],
                  sport=b.get('sport','combat' if str(data.get('profile','')).startswith(('uz_combat','ru_combat')) else 'hockey' if str(data.get('profile','')).startswith('uz_hockey') else ''),forecast=b.get('forecast',''),featured_pairs=b.get('featured_pairs',[]),kind=b.get('kind','analysis'),language=b.get('language','uz' if data.get('profile','').startswith('uz_') else 'ru'),source_hint=b.get('source_hint',[]),asr_lines=b.get('asr_lines',[]),speech_key=b.get('speech_key',''),speech_cards=b.get('speech_cards',{}), clips=[Clip(**{**c,'path':resolve(c['path']),'origin_path':resolve(c.get('origin_path',''))}) for c in b.get('clips',[])],
                  card_overrides=b.get('card_overrides',{}), match_ids=b.get('match_ids', []),
                  archive_pool=b.get('archive_pool',[]),top5_rank=b.get('top5_rank',0),edit_plan=b.get('edit_plan'), edit_key=b.get('edit_key',''),event_search_key=b.get('event_search_key',''),
                  events=[EventRequest(**{**e, 'selection': EventSelection(**e['selection']) if e.get('selection') else None}) for e in b.get('events', [])]) for b in data['blocks']]
        if not blocks: raise ValueError('В проекте нет разборов.')
        for block in blocks:
            if block.edit_plan:
                for c in block.edit_plan['inserts']: c['path'] = resolve(c['path'])
        def load_plan(plan):
            if not plan:return
            for c in plan.get('cards',[]):
                if c.get('asset'):c['asset']=resolve(c['asset'])
            for c in plan.get('media',[]):
                c['path']=resolve(c['path'])
                if c.get('original'):c['original']=resolve(c['original'])
            for c in plan.get('edit_baseline',{}).get('cards',[]):
                if c.get('asset'):c['asset']=resolve(c['asset'])
            for c in plan.get('edit_baseline',{}).get('inserts',[]):c['path']=resolve(c['path'])
            for item in plan.get('review_items',[]):
                c=item.get('deleted_card',{})
                if c.get('asset'):c['asset']=resolve(c['asset'])
        def framing(name):
            item=data.get(name)
            if not item:return Block(title='Начало' if name=='intro' else 'Итоги',uid=name,kind=name)
            value=Block(**item)
            if value.edit_plan:
                for c in value.edit_plan.get('inserts',[]):c['path']=resolve(c['path'])
            load_plan(value.edit_plan)
            return value
        for b in blocks:load_plan(b.edit_plan)
        load_plan(data.get('episode_plan'))
        settings = data.get('settings', {}).copy()
        episode=data.get('episode_plan')
        if episode:
            for c in episode['inserts']: c['path']=resolve(c['path'])
        if data.get('version', 1) < 3:
            settings.setdefault('auto_rotate', settings.get('rotate', 0) == 0)
            settings.setdefault('use_manual_clips', any(b.clips for b in blocks))
        project=cls(asset_folder=resolve(data.get('asset_folder','')),logo_folder=resolve(data.get('logo_folder','')),host=resolve(data['host']),music=resolve(data.get('music','')),profile=data.get('profile','ru_hockey'),presenter=data.get('presenter',''),recording_times=data.get('recording_times',''),
                   microphones={resolve(k):resolve(v) for k,v in data.get('microphones',{}).items()},
                   host_framing={resolve(k):v for k,v in data.get('host_framing',{}).items()},
                   hosts=[resolve(v) for v in data.get('hosts',[])],full_video=data.get('full_video',False),
                   intro=framing('intro'),outro=framing('outro'),assets={k:resolve(v) for k,v in data.get('assets',{}).items()},
                   whole_episode=data.get('whole_episode',False),episode_plan=episode,episode_key=data.get('episode_key',''),
                   blocks=blocks,settings=Settings(**settings),
                   matches=[MatchSource(**{**m, 'path': resolve(m['path'])}) for m in data.get('matches', [])],
                   team_logos={name: resolve(path) for name, path in data.get('team_logos', {}).items()})
        if project.profile.startswith(('uz_combat','ru_combat')):
            from .combat_cards import migrate_project
            migrate_project(project)
            from .combat import migrate_optional_archives
            migrate_optional_archives(project)
        from .review import migrate_project as migrate_review
        migrate_review(project)
        from .material_folder import resolve as resolve_materials
        project.assets=resolve_materials(project.asset_folder,project.assets)
        return project
