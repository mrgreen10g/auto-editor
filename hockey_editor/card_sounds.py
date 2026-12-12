"""Quiet synthesized accents. No samples, licenses, or voice gain automation."""
import hashlib,math,struct,wave

def create(plan,settings,cache):
 level=float(settings.card_sound_volume)
 if not math.isfinite(level):raise ValueError('Громкость анимаций должна быть от 0 до 100%.')
 if not settings.animate_cards or level<=0:return None
 events=accents(plan,settings)
 if not events:return None
 rate=24000;level=min(100,level)/100
 key=hashlib.sha256(repr(('football-sound-3',events,plan.duration,level)).encode()).hexdigest()[:16]
 path=cache/f'card-sounds-{key}.wav'
 if path.is_file():return path
 sounds={kind:tone_for(kind,rate,level) for _,kind in events}
 events=[(round(t*rate),sounds[kind]) for t,kind in events]
 temp=path.with_suffix('.partial.wav')
 try:
  with wave.open(str(temp),'wb') as out:
   out.setparams((1,2,rate,0,'NONE','not compressed'))
   for offset in range(0,round(plan.duration*rate),rate):
    n=min(rate,round(plan.duration*rate)-offset);chunk=[0.]*n
    for event,tone in events:
     a=max(offset,event);b=min(offset+n,event+len(tone))
     for j in range(a,b):chunk[j-offset]+=tone[j-event]
    out.writeframes(struct.pack('<'+'h'*n,*(round(max(-1,min(1,v))*32767) for v in chunk)))
  temp.replace(path)
 finally:
  if temp.exists():temp.unlink()
 return path

def accents(plan,settings):
    from .football_motion import fullscreen,VERSION,animated
    starts=[]
    for card in sorted(plan.cards,key=lambda c:(c.start,not fullscreen(c))):
        if not card.visual or card.asset or card.end-card.start<.55:continue
        if not animated(card,settings):continue
        t=card.start
        if card.visual.get('design')!=VERSION:
            if card.end-t>=1 and (not starts or t-starts[-1][0]>=1.2):starts.append((t,'tone'))
            continue
        if card.visual.get('source')!=card.text:continue
        scene=card.visual.get('scene')
        if fullscreen(card):
            if starts and 0<=t-starts[-1][0]<1.4:starts.pop()
            starts.append((t,'sweep' if scene in ('pitch','divider') else 'impact'))
        elif scene in ('score','pick','fixture','comparison','form') and (not starts or t-starts[-1][0]>=6):
            starts.append((t+.08,'snap' if scene in ('form','score','comparison') else 'swish'))
    return starts

def tone_for(kind,rate,level):
    import numpy as np
    length={'sweep':.54,'impact':.46,'swish':.34,'snap':.115,'tone':.14}[kind]
    t=np.arange(round(rate*length))/rate
    u=t/length
    env=np.sin(np.pi*u)**2
    if kind=='tone':signal=.10*env*(.75*np.sin(2*np.pi*820*t)+.25*np.sin(2*np.pi*1230*t))
    elif kind=='snap':
        signal=.18*np.sin(2*np.pi*(710*t-1100*t*t))*np.exp(-45*t)*np.minimum(1,t*280)
    else:
        rng=np.random.default_rng(108)
        noise=np.convolve(rng.normal(size=len(t)),np.ones(13)/13,mode='same')
        signal=.22*env*noise*np.sin(2*np.pi*(420*t+740*t*t))
        if kind in ('impact','sweep'):
            v=np.maximum(0,t-(.115 if kind=='impact' else .225))
            signal+=.29*np.sin(2*np.pi*(64*v+5*(1-np.exp(-19*v))))*np.exp(-14*v)*np.minimum(1,v*110)
    return (signal*level).tolist()
