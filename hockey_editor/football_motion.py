"""Deterministic football motion graphics shared by export and both previews."""
import copy,hashlib,json,math,os,shutil
from pathlib import Path
from PIL import Image
FRAMES=12
FPS=15
VERSION='football-motion-1'
RENDER_VERSION='football-motion-render-6'
# Most UZ studio takes have little space above the presenter's head.
FOCUS_Y=.05

def active(card,profile):return profile=='uz_football' and card.visual.get('design')==VERSION and card.visual.get('source')==card.text

def fullscreen(card):return card.visual.get('layout')=='full' and card.visual.get('design')==VERSION and card.visual.get('source')==card.text

def styled(card,project):
    """Late-bind the user's actual logos, overrides and divisional titles."""
    if project.profile!='uz_football' or card.asset:return card
    titles={'РАЗБОР МАТЧА':('fixture','O‘YIN TAHLILI'),
            'ПРОГНОЗ':('pick','MENING TANLOVIM'),
            'СМЕНА МАТЧА':('divider','KEYINGI O‘YIN'),
            'ИТОГИ ВЫПУСКА':('divider','YAKUNIY TANLOVLAR')}
    from .graphics import block_teams
    c=copy.copy(card);c.visual=dict(card.visual)
    names=c.visual.get('teams') or [c.visual.get('subject','')]
    if c.title in titles:
        scene,kind=titles[c.title]
        names=block_teams(' '.join(c.text.split())) if scene!='pick' else []
        c.visual=dict(design=VERSION,source=c.text,layout='full' if scene=='divider' else 'lower',scene=scene,kind=kind)
    elif not active(c,project.profile):
        from .football_story import facts,topic
        from .uz_football_facts import classify
        from .uzbek import card_label
        title=classify(c.text) or card_label(c.title)
        headline,_=topic(c.text,title)
        if len(c.text.split())<=8 or headline.casefold()==title.casefold():
            from .football_editorial import concise
            headline=concise(c.text,78)[0]
        metrics=[] if c.title in ('УСЛОВИЯ ПРОГНОЗА','ОЖИДАЕМЫЙ СЧЁТ','КОЭФФИЦИЕНТЫ') else facts(c.text,title)
        if len(set(m['label'] for m in metrics))!=len(metrics):metrics=[]
        c.visual=dict(design=VERSION,source=c.text,layout='side',side='left',scene='fact',
                      kind=title,headline=headline,metrics=metrics)
    elif c.visual.get('layout')=='side' and c.visual.get('scene')!='comparison':
        if c.visual.get('side')!='left':
            for key in ('anchor_y','silhouette','light'):c.visual.pop(key,None)
        c.visual['side']='left'
    if project.team_logos and (fullscreen(c) or c.visual.get('scene')=='fixture'):
        from .team_names import football_identity
        logos={k.casefold():v for k,v in project.team_logos.items()}
        c.visual['logos']=[]
        for name in names:
            path=logos.get(name.casefold())
            if not path and name:
                club=football_identity(name)
                alternatives={v for k,v in logos.items() if club and football_identity(k)==club}
                if len(alternatives)==1:path=alternatives.pop()
            try:ref=[path,Path(path).stat().st_mtime_ns] if path else None
            except OSError:ref=None
            c.visual['logos'].append(ref)
    return c

def normalize_pair(c,cards):
    # The fixture and prediction used to finish their reveal underneath
    # the opaque chapter transition. Use the first visible frame instead.
    if active(c,'uz_football') and c.visual.get('layout')=='lower':
        for v in cards:
            if (v.title in ('СМЕНА МАТЧА','ИТОГИ ВЫПУСКА') and not v.asset
                    and v.start<=c.start<v.end and c.end-v.end>=1.15):
                c=copy.copy(c);c.start=v.end
    if c.visual.get('side')=='right' and not any(
            v.visual.get('side')=='left' and v.visual.get('scene')=='comparison'
            and v.start<=c.start and v.end>=c.end for v in cards):
        c=copy.copy(c);c.visual=dict(c.visual,side='left')
        for key in ('anchor_y','silhouette','light'):c.visual.pop(key,None)
    return c

def arrange(plan,project):
    if project.profile=='uz_football':
        plan.cards=[normalize_pair(styled(c,project),plan.cards) for c in plan.cards]
    return plan

def position(card):
    from .football_art import dimensions
    w,h=dimensions(card.visual)
    if fullscreen(card):x=y=0
    elif card.visual.get('layout')=='lower':x=(1280-w)//2;y=680-h
    else:
        x=1232-w if card.visual.get('side')=='right' else 48
        y=card.visual.get('anchor_y',98)
    return x+card.offset_x,y+card.offset_y

def frame(card,progress=1):
    from .football_art import fixture,side,full_scene
    v=card.visual
    if v.get('scene') in ('fixture','pick','divider'):im=fixture(v,progress)
    elif fullscreen(card):im=full_scene(v,progress)
    else:im=side(v,progress)
    if v.get('layout')=='side' and progress<1:
        # Measured motion is in the host's 1280x720 coordinates.
        dx,dy=v.get('flow',(0,0))
        dx*=1-progress;dy*=1-progress
        if dx or dy:im=im.transform(im.size,Image.Transform.AFFINE,(1,0,dx,0,1,dy),Image.Resampling.BILINEAR)
    if progress<.4:
        # A slanted shutter folds away on exit. Full screens keep the
        # opaque stadium beneath it until the exact cut frame.
        from PIL import ImageDraw
        from .football_art import stadium
        w,h=im.size
        mask=Image.new('L',(w,h))
        edge=round((w+72)*min(1,ease_in_out(progress/.4)))
        ImageDraw.Draw(mask).polygon([(0,0),(edge,0),(edge-72,h),(0,h)],fill=255)
        if progress<=0:mask.paste(0,(0,0,w,h))
        if v.get('side')=='right':mask=mask.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        im=Image.composite(im,stadium() if fullscreen(card) else Image.new('RGBA',im.size),mask)
    if card.scale!=1:im=im.resize(tuple(max(1,round(n*card.scale)) for n in im.size),Image.Resampling.LANCZOS)
    return im

def animated(c,settings):
    return settings.transitions if c.title in ('СМЕНА МАТЧА','ИТОГИ ВЫПУСКА') else settings.animate_cards

def ease_in_out(x):
    return x*x*(3-2*x)

def timing(c):
    length=max(1,round(c.end*30)-round(c.start*30))
    seed=sum(map(ord,c.title+c.text[:20]))%7
    return length,min(19+seed,(length-1)//2),min(11+seed%4,(length-1)//3),seed

def sprite_index(c,t):
    length,opening,closing,_=timing(c)
    n=max(0,round(t*30)-round(c.start*30))
    # Nearest presentation timestamp of the last visible sprite at this frame.
    a=math.floor((n+.49999)*11/opening) if opening else 11
    b=math.ceil((length-1-n-.49999)*11/closing) if closing else 11
    return max(0,min(a,b,11))

def pose(c,t,wobble):
    if not wobble or fullscreen(c):return 0,0,0
    length,_,_,seed=timing(c)
    sec=t-c.start;phase=sec*(1.54+.074*seed)+seed
    dx,dy=c.visual.get('drift',[0,0])
    follow=(1-math.cos(math.pi*max(0,min(1,sec*30/length))))/2
    return (3.3*math.sin(phase)+dx*follow,3.8*math.cos(phase*.83)+dy*follow,
            .0055*math.sin(phase*.72))

def filter_motion(c,x,y,animate,wobble):
    """Image sequence, hold, reverse exit and measured parallax on a 30 Hz clock."""
    length,opening,closing,seed=timing(c)
    if animate:
        pts=f'if(lt(N,12),round(N*{opening}/11),{length-1}-round((23-N)*{closing}/11))'
        filt=f"format=rgba,settb=1/30,setpts='{pts}',fps=30,tpad=stop_mode=clone:stop=4,trim=end_frame={length+2},setpts=PTS-STARTPTS"
    else:filt=f'trim=end_frame={length+2},setpts=PTS-STARTPTS,format=rgba'
    if wobble and not fullscreen(c):
        rate=1.54+.074*seed
        filt+=f",rotate='0.0055*sin((t*{rate}+{seed})*.72)':ow=iw:oh=ih:c=none"
        dt=f'(t-{round(c.start*30)}/30)'
        phase=f'({dt}*{rate}+{seed})'
        follow=f'(1-cos(PI*clip({dt}*30/{length},0,1)))/2'
        dx,dy=c.visual.get('drift',[0,0])
        x=f'{x}+3.3*sin({phase})+({float(dx)})*{follow}'
        y=f'{y}+3.8*cos({phase}*.83)+({float(dy)})*{follow}'
    return filt,str(x),str(y)

def camera(plan,profile,*,placed=None):
    from .timeline import zoom_windows
    if profile!='uz_football':return zoom_windows(plan.duration,plan.inserts)
    stops=[(c.start,c.end+.2) for c in plan.inserts]+[(c.start,c.end) for c in plan.cards
           if fullscreen(c) or c.asset or c.visual.get('scene')=='fixture']
    stops+=[(0,m['end']-m['start']) for m in plan.media if m.get('kind')=='disclaimer']
    stops+=[(t,t) for t in plan.video_cuts]
    stops+=[(s['start'],s['start']) for s in plan.sections if s.get('start',0)>0]
    result=[]
    def free(a,d):
        return not any(a<end and start<d for start,end in stops) and not any(
            a<z+1.65 and lo<d+1.65 for lo,_,_,z in result)
    from .football_director import cue
    for line in plan.lines:
        direction=line.direction
        if direction.get('camera')=='hold':
            stops.append((line.start,line.end))
    for index,line in enumerate(plan.lines):
        if line.direction.get('camera')!='push':continue
        point=cue(line,line.direction.get('focus',''))
        limit=next((s['end'] for s in plan.sections if s['start']<=point<s['end']),plan.duration)
        a=max(line.start,point-.15)
        d=min(limit,plan.duration,a+4.4,line.end+.6)
        if d-a>=3 and free(a,d):
            result.append((a,a+.62,d-.79,d))
            if placed is not None:placed.add(index)
    # Select a small number of held close-ups at strong spoken cues.
    for c in sorted(plan.cards,key=lambda c:(not c.visual.get('emphasis'),c.start)):
        if not active(c,profile) or fullscreen(c) or c.visual.get('scene') in ('fixture','comparison'):continue
        if not (c.visual.get('emphasis') or c.visual.get('metrics') or c.visual.get('scene')=='pick'):continue
        if c.start<1 or any(abs(c.start-a)<12 for a,*_ in result):continue
        a=c.start-.24;d=min(plan.duration,a+4.9,max(a+3.45,c.end+.27))
        if d-a>=3 and free(a,d):result.append((a,a+.62,d-.79,d))
    # Long takes also need changes in framing away from a statistic.
    # Scan free spans through the closing section. Keep the two-speed rhythm
    # even with frequent inserts, without crossing edit or section boundaries.
    start=1.6
    while start+3.45<=plan.duration:
        limit=plan.duration
        for length in (5.9,4.55,3.45):
            d=start+length
            if d<=limit and free(start,d):
                result.append((start,start+max(1.55,length*.40),d-length*.33,d))
                start+=length+1.85
                break
        else:start+=.35
    return sorted(result)

def sequence(card,cache):
    root=Path(cache)/RENDER_VERSION/hashlib.sha256(json.dumps([card.visual,card.scale],sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:24]
    root.mkdir(parents=True,exist_ok=True)
    if not (root/'23.png').exists():
        for i in range(FRAMES):frame(card,i/(FRAMES-1)).save(root/f'{i:02}.png')
        # No per-frame copies during a long hold. Hard links share disk space.
        for i in range(FRAMES):
            source=root/f'{11-i:02}.png';dest=root/f'{12+i:02}.png'
            if not dest.exists():
                try:os.link(source,dest)
                except OSError:shutil.copyfile(source,dest)
    return root

def sheet(card,path):
 first=frame(card,0);w,h=first.size;sw,sh=w//2,h//2;im=Image.new('RGBA',(sw*4,sh*3))
 for i in range(FRAMES):im.paste(frame(card,i/(FRAMES-1)).resize((sw,sh),Image.Resampling.LANCZOS),((i%4)*sw,(i//4)*sh))
 im.save(path);return w,h

def hidden(card,t,cards):return not fullscreen(card) and any(fullscreen(c) and c.start<=t<c.end for c in cards)
