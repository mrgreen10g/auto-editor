"""Local preselection for the editor. Only the model decides the shot."""
import re
import time
from contextlib import ExitStack
from . import local_ai
from .football_story import clean
from .media import Cancelled
from .uz_language import weight as language_weight

GIB = 1024**3


class BudgetSession:
    """Open the CPU server on the first cache miss, on the owning thread."""
    def __init__(self,cancel,log,lines=0):
        self.log = log
        self.cancel = cancel
        self.stack = ExitStack()
        self.server = None
        self.config = dict(local_ai.configuration())
        self.spec = local_ai.model_spec(self.config)
        self.reason = ''
        self.calls = 0
        mode=self.config.get('football_mode','fast')
        if mode=='auto':
            mode='fast' if lines<=30 else 'extended' if lines<=90 else 'deep'
        limit={'extended':480,'deep':900}.get(mode,240)
        self.config['seconds']=min(limit,self.config['seconds'])
        available = local_ai.free_memory()
        if available is not None:
            headroom = available/GIB-self.spec['ram']
            if headroom < (self.config['context']-2048)/2048+1.25:
                self.config['context'] = min(self.config['context'],3072 if headroom>=1.75 else 2048)
                self.config['tasks'] = min(self.config['tasks'],5)
                self.config['seconds'] = min(self.config['seconds'],150)
                self.config['threads'] = min(self.config['threads'],4)
        seconds=self.config['seconds']
        self.config['coverage']=1 if seconds<=240 else 2 if seconds<=480 else 3
        self.config['requests']=6*self.config['coverage']
        self.deadline = time.monotonic()+self.config['seconds']
        self.log(f"ИИ · До {self.config['seconds']} с на выпуск, контекст {self.config['context']}, "
                 f"потоков {self.config['threads']}. Настройки модели сохранены.")

    def __enter__(self):
        return self

    def __exit__(self,*args):
        return self.stack.__exit__(*args)

    def stop_generation(self):
        """A socket timeout need not cancel llama.cpp's only generation slot.
        Close it on the owning thread before another cache miss can start it.
        ExitStack can be reused. Keep the same deadline and request counter.
        """
        self.stack.close()
        self.server = None

    def prepare(self):
        if self.cancel.is_set():
            raise Cancelled()
        if self.reason or time.monotonic()>=self.deadline:
            return False
        available = local_ai.free_memory()
        need = .95 if self.server is not None else self.spec['ram']+(self.config['context']-2048)/2048+.5
        if available is not None and available/GIB<need:
            self.reason = 'мало свободной ОЗУ'
            self.log('ИИ · '+self.reason+'. Сохраняю решения из кеша и базовую разметку.')
            return False
        if self.server is None:
            try:
                session = local_ai.Session(self.cancel)
                session.config = dict(self.config)
                session.spec = self.spec
                session.deadline = self.deadline
                self.server = self.stack.enter_context(session)
            except Cancelled:
                raise
            except Exception:
                if self.cancel.is_set():raise Cancelled()
                if not self.calls:
                    self.reason = 'модель не запустилась'
                    raise
                # A failed restart must not discard already validated groups.
                self.reason = 'не удалось перезапустить модель'
                self.log('ИИ · '+self.reason+'. Сохраняю готовые решения.')
                return False
            return self.prepare()
        return True

    def under_pressure(self):
        value=local_ai.free_memory()
        if value is not None and value < .625*GIB:
            self.reason='критически мало свободной ОЗУ'
            return True
        return False

    def request(self,path,payload,timeout):
        self.calls += 1
        return self.server.request(path,payload,timeout)

    def judge(self,task):
        if not self.prepare():
            return {}
        self.calls += 1
        self.server.deadline = self.deadline
        return self.server.judge(task)


def shortlist(parts,plan,options,config):
    """Cover every analysis. Include context neighbours and space for novel speech."""
    fast = sum(len(p['ids']) for p in parts)>10
    # Grow the number of bounded batches, never the model context.
    factor=config.get('coverage',1)
    size = (4 if config['context']<3072 else 7)*factor
    active = [p for p in parts if any(not options[i]['locked'] for i in p['ids'])]
    per_part = min(size,max(2,21*factor//max(1,len(active))),config['tasks'])
    selected = set()
    for part in parts:
        seen = set()
        scores = {}
        for i in part['ids']:
            line = plan.lines[i]
            item = options[i]
            if item['locked'] or not line.recognized.strip() or line.end<=line.start:
                continue
            said = clean(line.recognized)
            if fast:
                if len(said.split())<3 and not re.search(r'\d',said):
                    continue
                if re.search(r"\b(?:obuna|telegram|like|layk|youtube|tanlovim)\b",said):
                    continue
                fingerprint = re.sub(r"[^\w']+",' ',said).strip()
                if fingerprint in seen:
                    continue
                seen.add(fingerprint)
            weight = 10*item['footage'] + 9*bool(item.get('duel')) + 8*bool(item.get('feature'))
            weight += 3*bool(re.search(r'\d|ochko|g.alaba|mag.lub|durang|hisob|gol',said))
            weight += 2*(item['card']=='gap') + min(1,len(said)/80)
            weight += 1.5*bool(re.search(r'pressing|himoya|maydon|qarshi|hujum|jarohat|qanot',said))
            scores[i] = weight+language_weight(line.recognized)
        if not fast or len(scores)<=per_part:
            picks = set(scores)
        else:
            # One request per section in the normal case. Pair the strongest
            # anchors with adjacent phrases, then fill uncovered parts.
            picks = set()
            while len(picks)<per_part:
                def priority(i):
                    nearby = min((abs(i-j) for j in picks),default=100)
                    return scores[i]+min(2,nearby*.23)+(1 if nearby==1 else 0),-i
                i = max(set(scores)-picks,key=priority)
                picks.add(i)
                if len(picks)<per_part and i+1 in scores and scores[i+1]>=2:
                    picks.add(i+1)
        part['eligible'] = list(scores)
        part['picks'] = picks
        part['fast'] = fast
        selected.update(picks)
    # In a longer pass avoid a separate nomination call just to discard
    # one remaining line. Keep the per-request and per-episode ceilings.
    if factor>1:
        for part in active:
            remaining=set(part['eligible'])-part['picks']
            if len(remaining)==1 and len(part['picks'])<config['tasks'] and len(selected)<21*factor:
                part['picks'].update(remaining)
                selected.update(remaining)
    return selected


def themes(paragraphs):
    """Rank the full script locally. Do not spend one inference per paragraph."""
    def score(i):
        s = paragraphs[i].lower()
        return (3*bool(re.search(r'\d+\s*(?:ta|ochko|gol|o.rin|:)',s))+
                2*bool(re.search(r'himoya|hujum|pressing|safar|raqib|taktik',s))-
                6*bool(re.search(r'telegram|youtube|obuna|layk',s)),min(100,len(s)),-i)
    return sorted(range(len(paragraphs)),key=score,reverse=True)[:4]


CAST = """Read these Uzbek football speech excerpts in order. Select up to five IDs for
the first broadcast cut. Prefer important new facts, two-team contrasts, changes of
play or tactics and key statements worth emphasizing. Ignore greetings, repeated
claims, promotions, filler and bets. Use script themes only for context. Return
{"key":[2,5]} using only the supplied speech IDs, in order of importance."""


def _nomination_room(active,config):
    """Estimate primary batches conservatively before spending a generation."""
    capacity=min(10,config['tasks'],max(1,int(config['context']*1.15)//740))
    calls=used=0
    for part in active:
        count=len(part['picks'])
        if part.get('isolated') or count>capacity:
            calls+=(count+capacity-1)//capacity
            used=0
        else:
            if not used or count+used>capacity:
                calls+=1
                used=0
            used+=count
    return calls<config.get('requests',6)


def cast(reader,parts,plan,options):
    """Nominate important facts across the episode in one optional request."""
    from .football_planner import clipped
    active=[p for p in parts if p['picks']]
    selected=set().union(*(p['picks'] for p in active))
    context=reader.config['context']
    if not reader.fast or context<3072 or not _nomination_room(active,reader.config):
        return selected

    def protected(i):
        return options[i]['footage'] or options[i]['duel'] or options[i].get('feature')

    dense=[p for p in active if len(p['eligible'])>len(p['picks'])
           and not all(protected(i) for i in p['picks'])
           and (len(active)==1 or not p.get('isolated'))]
    if not dense:return selected
    # Keep one-section cache keys stable. Sample longer sections evenly,
    # leaving equal space for late matches in the shared request.
    limit=max(8,context//88)//len(dense)
    if limit<=max(len(p['picks']) for p in dense):return selected
    paragraphs=[];sections=[]
    for part in dense:
        candidates=part['eligible']
        if len(candidates)>limit:
            candidates=[candidates[round(j*(len(candidates)-1)/(limit-1))] for j in range(limit)]
        sections.append(dict(title=part['title'][:60],ids=candidates))
        paragraphs.extend([i,clipped(plan.lines[i].recognized,86)] for i in candidates)
    if len(dense)==1:
        part=dense[0]
        data=dict(section=part['title'][:72],
                  themes=[part['paragraphs'][j][:64] for j in part['keys'][:3]],
                  paragraphs=paragraphs)
        instruction=CAST
    else:
        data=dict(sections=sections,paragraphs=paragraphs)
        instruction=CAST+' Each section is a separate match. Seek distinct key moments across matches.'
    nominations=reader.request('outline',instruction,data,56,reserve=reader.config['seconds']*.66)
    for part,section in zip(dense,sections):
        trusted=[i for i in nominations if type(i) is int and i in section['ids']]
        if not trusted:continue
        original=sorted(part['picks'])
        priority=[i for i in original if protected(i)]
        ordered=list(dict.fromkeys([*priority,*trusted,*original]))
        part['picks']=set(ordered[:len(original)])
        reader.stats['nominated']+=len(set(trusted)&part['picks'])
    return set().union(*(p['picks'] for p in active))
