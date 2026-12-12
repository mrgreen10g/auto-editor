"""Non-destructive razor cuts and overlay stacking, shared by both interfaces."""
import copy
from .timeline import frame

def speech_clips(plan):
    edges=sorted({0.,plan.duration,*[frame(t) for t in plan.video_cuts if 0<t<plan.duration]})
    return list(zip(edges,edges[1:]))

def split(plan,kind,index,t):
    if kind not in ('host','insert','card'):raise ValueError('Неизвестный тип дорожки.')
    if index<0:raise ValueError('Выберите клип на дорожке.')
    p=copy.deepcopy(plan);t=frame(float(t))
    if kind=='host':
        a,b=speech_clips(p)[index]
        if not frame(a+1/30)<=t<=frame(b-1/30):raise ValueError('Поставьте разрез внутри клипа.')
        p.video_cuts=sorted(set([*p.video_cuts,t]));return p
    items=p.inserts if kind=='insert' else p.cards
    v=items[index]
    if not v.start+.15<=t<=v.end-.15:raise ValueError('По краям разреза должно остаться не менее 0,15 секунды.')
    right=copy.deepcopy(v);right.start=t
    if kind=='insert' or v.asset:right.source_in+=t-v.start
    v.end=t
    if kind=='card':v.line=right.line=-1;right.review_id=''
    items.insert(index+1,right)
    return p

def reorder(plan,index,direction):
    p=copy.deepcopy(plan);card=p.cards[index]
    candidates=[i for i,c in enumerate(p.cards) if c.start<card.end and c.end>card.start and (i-index)*direction>0]
    if not candidates:return p,index
    other=min(candidates,key=lambda i:abs(i-index))
    p.cards[index],p.cards[other]=p.cards[other],p.cards[index]
    return p,other

def card_lanes(plan):
    lanes=[]
    for i,c in enumerate(plan.cards):
        lanes.append(max([lanes[j]+1 for j,v in enumerate(plan.cards[:i]) if v.start<c.end and v.end>c.start] or [0]))
    return lanes
