"""Score changes produce reviewable candidates, never substitute another match."""
from dataclasses import dataclass, asdict
from pathlib import Path
from .run_stats import timed
import copy
import hashlib
import json
import os
import shutil
from .model import EventSelection, Clip
from .media import probe, run, Cancelled

SCAN_VERSION = 'score-v4-continuous-rink-2'

@dataclass
class Observation:
    time: float
    score: tuple[int, int] | None
    confidence: float = 0.
    clock: int | None = None
    period: str = ''
    goal_banner: bool = False
    banner_side: int | None = None
    ice: float = 0.

@dataclass
class Candidate:
    id: str
    score: list[int] | None
    before: list[int] | None
    time: float
    start: float
    end: float
    confidence: float
    note: str = ''
    period: str = ''
    kind: str = 'goal'

    @property
    def label(self):
        label = ':'.join(map(str, self.score)) if self.score else 'Игра' if self.kind == 'play' else 'Счёт не прочитан'
        return f'{label} · {int(self.time)//60:02}:{int(self.time)%60:02}'


def source_signature(source):
    p = Path(source.path).resolve(); st = p.stat()
    data = [SCAN_VERSION, str(p), st.st_size, st.st_mtime_ns, source.score_box]
    if source.sport=='cs':data.append('cs-archive-v1')
    if source.sport=='football':data.append('football-wide-play-v2')
    if source.sport=='combat':data.append('combat-clock-action-v3')
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()


def scan_root():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home()/'.cache'))) / 'HockeyAutoEditor' / 'Matches'


def read_image(path):
    import numpy as np
    from PIL import Image
    with Image.open(path) as im:
        return np.asarray(im.convert('RGB'))[:, :, ::-1].copy()


def event_time(observations, first, previous, step):
    recent = [o for o in observations if first.time-30 <= o.time < first.time and o.score == previous]
    if recent and recent[-1].clock is not None:
        frozen = [recent[-1]]
        for o in reversed(recent[:-1]):
            if o.clock != frozen[-1].clock or frozen[-1].time-o.time > step*1.6:
                break
            frozen.append(o)
        if len(frozen) >= 2:
            return frozen[-1].time, True
    banners = [o for o in observations if first.time-24 <= o.time <= first.time and o.goal_banner]
    if banners:
        return max(0, banners[0].time-3), False
    last = recent[-1].time if recent else first.time-step
    return max(0, (last+first.time)/2-3), False


def detect_candidates(observations, duration, step=2):
    groups = []
    for o in observations:
        if o.score is None:
            continue
        if groups and groups[-1][-1].score == o.score and o.time-groups[-1][-1].time <= 30:
            groups[-1].append(o)
        else:
            groups.append([o])
    stable = [g for g in groups if len(g) >= 2]
    result = []; baseline = None; last_group = None; seen = set()
    for i, group in enumerate(stable):
        first = group[0]; score = first.score
        if baseline is None:
            baseline = score; last_group = group; continue
        delta = [score[k]-baseline[k] for k in (0, 1)]
        if min(delta) < 0:
            continue  # A replay cannot reset the live baseline.
        if sum(delta) == 0:
            last_group = group; continue
        gap = first.time-last_group[-1].time
        when, clock_clue = event_time(observations, first, baseline, step)
        confidence = .88 if clock_clue else .72
        notes = []
        if sum(delta) != 1 or gap > 20:
            confidence = .45; notes.append('Пропуск счёта: проверьте эпизод.')
        if min(o.confidence for o in group[:2]) < .65:
            confidence = min(confidence, .72); notes.append('Цифры табло прочитаны неуверенно.')
        if i+1 < len(stable) and any(stable[i+1][0].score[k] < score[k] for k in (0, 1)):
            confidence = min(confidence, .5); notes.append('Далее счёт уменьшается: возможен повтор или отмена гола.')
        if score not in seen:
            result.append(Candidate(f'goal-{len(result)}', list(score), list(baseline), when, max(0, when-7),
                                    min(duration, when+5), confidence, ' '.join(notes), first.period))
            seen.add(score)
        baseline = score; last_group = group
    for o in observations:
        if not o.goal_banner or o.banner_side is None:
            continue
        previous = [p for p in observations if o.time-25 <= p.time < o.time and p.score is not None]
        if not previous:
            continue
        before = list(previous[-1].score); score = before.copy(); score[o.banner_side] += 1
        if any(abs(c.time-o.time) < 18 or c.score == score for c in result):
            continue
        when = max(0, o.time-3)
        result.append(Candidate(f'banner-{len(result)}', score, before, when, max(0, when-7), min(duration, when+5),
                                .55, 'Сигнал GOAL: проверьте команду и момент гола.', o.period))
    last_play = -40
    for a, b in zip(observations, observations[1:]):
        if (a.score is not None and a.score == b.score and a.clock is not None and b.clock is not None
                and 0 < abs(a.clock-b.clock) <= step+1 and min(a.ice, b.ice) > .3
                and a.time-last_play >= 40 and a.time >= 4 and a.time+8 <= duration
                and all(abs(a.time-c.time) > 20 for c in result if c.kind == 'goal')):
            result.append(Candidate(f'play-{len(result)}', None, None, a.time+3, a.time, a.time+8, .7,
                                    'Обычный игровой фрагмент. Проверьте картинку.', a.period, 'play'))
            last_play = a.time
            if sum(c.kind == 'play' for c in result) >= 40:
                break
    return sorted(result, key=lambda c: c.time)


class GoalScanner:
    def __init__(self, root=None, cancel=None, log=lambda _: None, reader=None):
        import threading
        self.root = Path(root) if root else scan_root()
        self.cancel = cancel or threading.Event(); self.log = log; self.reader = reader

    def check(self):
        if self.cancel.is_set():
            raise Cancelled('Отменено.')

    def scan(self, source):
        if source.sport=="cs":
            from .cs_scan import scan
            return scan(source,self)
        if source.sport=='combat':
            from .combat_scan import scan
            return scan(source,self)
        if source.sport=='football':
            from .football import scan
            return scan(source,self)
        signature = source_signature(source)
        folder = self.root/signature[:24]; folder.mkdir(parents=True, exist_ok=True)
        saved = folder/'goals.json'
        if saved.exists():
            data = json.loads(saved.read_text(encoding='utf-8'))
            if data.get('signature') == signature:
                self.log('Использую сохранённый поиск: '+source.title)
                return data
        info = probe(source.path); duration = info['duration']
        if not info['video'] or not 5 <= duration <= 4*3600:
            raise ValueError('Нужна видеозапись матча длительностью от 5 секунд до 4 часов.')
        from .scan_cache import hockey_frames, hockey_ranges
        from .gameplay import candidates_from_ranges, bound_goal
        files, visual_files = hockey_frames(source, folder, duration, self.cancel, self.log)
        self.log('Подбираю игровые сцены независимо от табло…')
        ranges = hockey_ranges(folder, visual_files, duration, self.cancel, self.log)
        gameplay = candidates_from_ranges(ranges)
        observations = []; scan_note = ''
        try:
            if self.reader is None:
                from .score_ocr import ScoreReader
                self.reader = ScoreReader()
            # Locate the live scoreboard on actual play, not countdowns in the intro.
            sample = sorted(set(min(len(files)-1,int((a+b)/4)) for a,b in ranges))
            sample = sample[::max(1,len(sample)//12)][:12] or [int(len(files)*v) for v in (.2,.4,.6,.8)]
            self.reader.locate([read_image(files[i]) for i in sample], self.cancel, self.log, source.score_box)
            from .scan_cache import observations as scan_observations
            observations = scan_observations(self.reader, files, folder, self.cancel, self.log)
        except Cancelled:
            raise
        except Exception as error:
            scan_note = 'Табло прочитано не полностью: ' + str(error)
            self.log(scan_note + ' Использую игровые сцены.')
        candidates = detect_candidates(observations, duration) if observations else []
        candidates = [c for c in candidates if c.kind == 'goal'] + gameplay
        for candidate in candidates:
            if candidate.kind != 'goal': continue
            try:
                self.check()
                from .processing_cache import read_json, write_json
                detail_key = hashlib.sha256(json.dumps(asdict(candidate), sort_keys=True).encode()).hexdigest()
                checkpoint = folder/'details-v1'/(detail_key+'.json')
                refined = read_json(checkpoint)
                if refined is not None:
                    candidate.time = refined['time']; candidate.start = refined['start']; candidate.end = refined['end']
                    candidate.confidence = refined['confidence']; candidate.note = refined['note']
                    continue
                self.log('Уточняю момент: '+candidate.label)
                detail = folder/'detail'
                if detail.exists(): shutil.rmtree(detail)
                detail.mkdir()
                start = max(0, candidate.time-8)
                run(['-y', '-ss', start, '-t', min(16, duration-start), '-i', source.path, '-an', '-vf',
                     'fps=2,scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2',
                     '-q:v', '3', '-start_number', '0', detail/'%04d.jpg'], self.cancel)
                dense = []
                for i, file in enumerate(sorted(detail.glob('*.jpg'))):
                    self.check(); dense.append(self.reader.read(read_image(file), start+i*.5))
                runs = []
                for o in dense:
                    if o.clock is None or o.score is None: continue
                    if runs and runs[-1][-1].clock == o.clock and o.time-runs[-1][-1].time <= .6:
                        runs[-1].append(o)
                    else: runs.append([o])
                plateaus = [g for g in runs if len(g) >= 3 and abs(g[0].time-candidate.time) <= 6
                            and list(g[0].score) == candidate.before]
                if plateaus:
                    candidate.time = min(plateaus, key=lambda g: abs(g[0].time-candidate.time))[0].time
                else:
                    candidate.confidence = min(candidate.confidence, .72)
                    candidate.note += ' Момент гола приблизительный.'
                candidate.start = max(0, candidate.time-7); candidate.end = min(duration, candidate.time+5)
                write_json(checkpoint, asdict(candidate))
                shutil.rmtree(detail)
            except Cancelled:
                raise
            except Exception as error:
                candidate.confidence=min(candidate.confidence,.5)
                candidate.note+=' Не удалось уточнить момент; доступна игровая замена.'
                self.log('Уточнение эпизода пропущено: '+str(error))
        # All automatically proposed footage must be inside a continuous game shot.
        candidates = [c for c in candidates if c.kind == 'play' or bound_goal(c,ranges)]
        data = {'signature': signature, 'duration': duration, 'gameplay_ranges': ranges, 'box': getattr(self.reader, 'box', None), 'note': scan_note,
                'candidates': [asdict(c) for c in candidates], 'observations': [asdict(o) for o in observations]}
        payload = json.dumps(data, ensure_ascii=False)
        temp = saved.with_suffix('.tmp'); temp.write_text(payload, encoding='utf-8'); temp.replace(saved)
        self.log(f'Поиск готов: {sum(c.kind == "goal" for c in candidates)} голов-кандидатов.')
        return json.loads(payload)


def restore_archive_decisions(requests, previous, scans):
    """Keep reviewed decisions when script requests are replaced by ASR clauses."""
    import copy
    def phrase(text):return ' '.join(text.casefold().split())
    exact={(e.source_id,e.kind,phrase(e.phrase)):e for e in previous}
    missing_sources={e.source_id for e in previous if e.kind=='play' and e.skipped and e.selection is None}
    for event in requests:
        old=exact.get((event.source_id,event.kind,phrase(event.phrase)))
        data=scans.get(event.source_id)
        if old and old.selection and data and old.selection.source_signature==data.get('signature'):
            event.selection=copy.deepcopy(old.selection);event.skipped=old.skipped;event.note=old.note
        elif old and old.skipped:
            event.skipped=True;event.note=old.note
        elif event.kind=='play' and event.source_id in missing_sources and data is not None and not any(c['kind']=='play' and c['confidence']>=.65 for c in data.get('candidates',[])):
            event.skipped=True;event.note='В этой записи нет пригодных игровых сцен; ранее выбрано оставить ведущего.'


def propose(requests, scans, sources=(), allow_other=False):
    from .event_rules import clean, team_position
    source_map = {m.id: m for m in sources}
    usage = {}; source_usage = {}; last_source = None
    for event in requests:
        if event.selection and event.selection.accepted:
            usage.setdefault(event.source_id,set()).add(event.selection.candidate_id)
            if source_map.get(event.source_id) and source_map[event.source_id].sport=='combat':
                usage[event.source_id].add(('combat-range',event.selection.source_start,event.selection.source_end))
    def next_play(source_id):
        data = scans.get(source_id, {})
        choices = [Candidate(**c) for c in data.get('candidates', []) if c['kind'] == 'play' and c['confidence']>=.65]
        choices.sort(key=lambda c: (-c.confidence, c.time))
        if not choices: return None
        used = usage.setdefault(source_id, set())
        remaining = [c for c in choices if c.id not in used]
        if not remaining:
            used.clear(); remaining = choices
        candidate = remaining[0]
        used.add(candidate.id)
        return candidate
    for event in requests:
        if event.skipped:continue
        source=source_map.get(event.source_id)
        if event.kind=='play' and source and source.sport=='football' and event.selection and event.selection.accepted and event.selection.source_signature==scans.get(event.source_id,{}).get('signature'):
            continue
        if (source_map.get(event.source_id) and source_map[event.source_id].sport=='combat') or (sources and all(m.sport=='combat' for m in sources)):
            from .combat import propose_event
            propose_event(event,scans,usage,source_map.get(event.source_id))
            continue
        if event.skipped: continue
        data = scans.get(event.source_id, {})
        candidates = [Candidate(**c) for c in data.get('candidates', []) if c['kind'] == 'goal']
        if event.score is not None:
            candidates = [c for c in candidates if c.score == event.score]
        elif event.kind == 'equalizer':
            candidates = [c for c in candidates if c.score and c.score[0] == c.score[1]]
        elif event.kind not in ('overtime',):
            candidates = []
        if event.kind == 'overtime':
            ot = [c for c in candidates if any(x in c.period.upper() for x in ('OT', 'ОТ'))]
            candidates = ot or candidates
        candidates.sort(key=lambda c: (-c.time,-c.confidence) if (event.kind=='overtime' and event.score is None) or event.kind=='result' else (-c.confidence,c.time))
        exact = candidates[0] if candidates and event.kind != 'play' else None
        # A detected score remains the score candidate even without a frozen clock.
        # Weak evidence is reviewed, never silently replaced by an unrelated attack.
        c = exact or (None if event.flexible_source and allow_other else next_play(event.source_id))
        original_id = event.source_id
        if c is None and allow_other and not event.strict_source:
            alternatives = [m for m in sources if (m.id != original_id or event.flexible_source) and m.id in scans]
            alternatives.sort(key=lambda m: (source_usage.get(m.id,0),m.id==last_source,
                -sum(any(team_position(team,name) is not None for name in (m.home,m.away)) for team in event.requested_teams)))
            for source in alternatives:
                c = next_play(source.id)
                if c:
                    event.source_id = source.id; data = scans[source.id]; break
        if c is None and exact:
            c = exact
        if c is None:
            event.note = 'Нет пригодного видео в загруженных записях. Добавьте запись или оставьте ведущего.'
            continue
        source_usage[event.source_id] = source_usage.get(event.source_id,0)+1
        last_source = event.source_id
        fallback = c.kind == 'play'
        source = source_map.get(event.source_id)
        archive = event.source_id != original_id
        title = source.title if source else 'другой матч'
        label = ('Архивные кадры CS · '+title) if source and source.sport=='cs' else ('Архивные кадры · '+title) if archive else ('Кадры матча' if fallback and event.kind != 'play' else '')
        event.selection = EventSelection(c.id, c.start, c.end, c.time, data['signature'],
                                         fallback or c.confidence >= .65, label)
        if archive:
            event.note = 'Резерв из другой встречи: '+title+'. '+c.note
        elif fallback and event.kind != 'play':
            event.note = 'Точный гол не подтверждён — игровая вставка из этой встречи. '+c.note
        else:
            event.note = c.note
    # Missing generic b-roll is one source problem, not a separate review of
    # every sentence. Keep exact goal requests independent.
    missing=set();result=[]
    for event in requests:
        source=source_map.get(event.source_id)
        if source and source.sport in ('football','cs') and event.kind=='play' and not event.skipped and event.selection is None:
            if event.source_id in missing:continue
            missing.add(event.source_id)
        result.append(event)
    return result


def unresolved(block):
    return [e for e in block.events if not e.skipped and (e.selection is None or not e.selection.accepted)]


@dataclass
class _SourceRange(Clip):
    """Runtime only. The project keeps its original events, the plan stores Inserts."""
    range_duration: float = 0.


def _checked_range(source, selection):
    if source_signature(source) != selection.source_signature:
        raise ValueError('Запись матча изменилась. Выполните поиск заново.')
    info = probe(source.path)
    if not info['video']:raise ValueError('Игровая вставка должна содержать видео.')
    if not 0 <= selection.source_start <= selection.event_time <= selection.source_end <= info['duration']+.05:
        raise ValueError('Границы эпизода выходят за запись матча.')
    duration = selection.source_end-selection.source_start
    if not .5 <= duration <= 60: raise ValueError('Длина вставки должна быть от 0,5 до 60 секунд.')
    return duration


def cut_candidate(source, selection, directory, cancel):
    duration = _checked_range(source,selection)
    folder = Path(directory); folder.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(json.dumps([selection.source_signature, selection.source_start, selection.source_end]).encode()).hexdigest()[:24]
    target = folder/f'goal-{key}.mp4'
    def complete(path):
        try:
            metadata=probe(path)
            return metadata['video'] and abs(metadata['duration']-duration)<.15
        except (ValueError,OSError):return False
    # Interrupted cache files must never be treated as finished game footage.
    if target.exists() and complete(target): return target
    temp = target.with_suffix('.partial.mp4')
    try:
        run(['-y', '-ss', selection.source_start, '-i', source.path, '-t', duration, '-an', '-vf',
             'fps=30,scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1',
             '-c:v', 'libx264', '-preset', 'fast', '-crf', '19', '-threads', '2', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', temp], cancel)
        if not complete(temp):raise ValueError('Игровой фрагмент записан не полностью. Повторите подготовку: '+source.title)
        temp.replace(target)
    finally:
        if temp.exists(): temp.unlink()
    return target


@timed('footage_prep')
def montage_block(project, index, cache, cancel):
    from .event_search import needs_search
    block = copy.deepcopy(project.blocks[index])
    if project.settings.insert_frequency=='none':block.clips=[];return block
    if not project.settings.use_manual_clips: block.clips = []
    if needs_search(block,project.matches,project.settings.use_manual_clips) and block.sport!='combat':
        raise ValueError('Сначала выполните поиск голов в исходных матчах.')
    if unresolved(block) and block.sport!='combat':
        raise ValueError(f'Проверьте найденные эпизоды: {len(unresolved(block))}. Можно оставить ведущего вместо вставки.')
    sources = {m.id: m for m in project.matches}
    if block.sport=='hockey' and block.language=='uz':
        from .uz_hockey import bind_archives
        bind_archives(block,project.matches)
    if block.sport=='combat':
        from .combat import bind_confirmed_archives
        bind_confirmed_archives(block,project.matches)
    for event in block.events:
        if event.skipped or (block.sport=='combat' and (not event.selection or not event.selection.accepted)): continue
        selection = event.selection
        source = sources[event.source_id]
        if (project.profile=='uz_football' and source.sport=='football' and event.kind=='play'
                and selection.event_time<selection.source_end):
            # Placement and export already use origin_path and absolute offsets.
            # Do not encode every candidate just to read back its duration.
            if cancel is not None and cancel.is_set():raise Cancelled('Отменено.')
            duration=_checked_range(source,selection)
            block.clips.append(_SourceRange(source.path,event.phrase,selection.event_time-selection.source_start,
                               selection.context_label,source.path,selection.source_start,event.kind,
                               event.flexible_source,duration))
            continue
        path = cut_candidate(source, selection, Path(cache)/'inserts', cancel)
        block.clips.append(Clip(str(path), event.phrase, selection.event_time-selection.source_start, selection.context_label,
                                sources[event.source_id].path,selection.source_start,event.kind,event.flexible_source))
    return block

