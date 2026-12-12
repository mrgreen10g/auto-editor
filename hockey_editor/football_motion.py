"""Deterministic football motion graphics shared by export and both previews."""
import copy,hashlib,json
from pathlib import Path
from PIL import Image
FRAMES=12
FPS=15
VERSION='football-motion-1'
RENDER_VERSION='football-motion-render-3b'

def active(card,profile):return profile=='uz_football' and card.visual.get('design')==VERSION and card.visual.get('source')==card.text

def fullscreen(card):return card.visual.get('layout')=='full' and card.visual.get('design')==VERSION and card.visual.get('source')==card.text

def styled(card,project):
    """Late-bind the user's actual logos, overrides and divisional titles."""
    if project.profile!='uz_football' or card.asset:return card
    titles={'РАЗБОР МАТЧА':('fixture','O‘YIN TAHLILI'),
            'ПРОГНОЗ':('pick','MENING TANLOVIM'),
            'СМЕНА МАТЧА':('divider','KEYINGI O‘YIN'),
            'ИТОГИ ВЫПУСКА':('divider','YAKUNIY TANLOVLAR')}
    if not active(card,project.profile) and card.title not in titles:return card
    from .graphics import block_teams
    c=copy.copy(card);c.visual=dict(card.visual)
    names=[c.visual.get('subject','')]
    if c.title in titles:
        scene,kind=titles[c.title]
        names=block_teams(c.text) if scene!='pick' else []
        c.visual=dict(design=VERSION,source=c.text,layout='full' if scene=='divider' else 'lower',scene=scene,kind=kind)
    if project.team_logos and (fullscreen(c) or c.visual.get('scene')=='fixture'):
        logos={k.casefold():v for k,v in project.team_logos.items()}
        c.visual['logos']=[]
        for name in names:
            path=logos.get(name.casefold())
            try:ref=[path,Path(path).stat().st_mtime_ns] if path else None
            except OSError:ref=None
            c.visual['logos'].append(ref)
    return c

def arrange(plan,project):
    if project.profile=='uz_football':
        plan.cards=[styled(c,project) for c in plan.cards]
    return plan

def position(card):
    from .football_art import dimensions
    w,h=dimensions(card.visual)
    if fullscreen(card):x=y=0
    elif card.visual.get('layout')=='lower':x=(1280-w)//2;y=680-h
    else:
        x=10 if card.visual.get('side')=='left' else 1270-w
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
    if card.scale!=1:im=im.resize(tuple(max(1,round(n*card.scale)) for n in im.size),Image.Resampling.LANCZOS)
    return im

def animated(c,settings):
    return settings.transitions if c.title in ('СМЕНА МАТЧА','ИТОГИ ВЫПУСКА') else settings.animate_cards

def camera(plan,profile):
    from .timeline import zoom_windows
    if profile!='uz_football':return zoom_windows(plan.duration,plan.inserts)
    stops=[(c.start,c.end+.2) for c in plan.inserts]+[(c.start,c.end) for c in plan.cards if fullscreen(c) or c.asset]
    result=[]
    for c in sorted(plan.cards,key=lambda c:c.start):
        if not active(c,profile) or fullscreen(c) or c.visual.get('scene') in ('fixture','comparison'):continue
        if c.start<1 or result and c.start-result[-1][-1]<7:continue
        a=max(0,c.start-.28);d=min(plan.duration,c.end+.32,a+4.8)
        if d-a<1.6 or any(a<end and start<d for start,end in stops):continue
        result.append((a,a+(.54 if c.visual.get('metrics') else .78),d-.69,d))
    return result

def sequence(card,cache):
 root=Path(cache)/RENDER_VERSION/hashlib.sha256(json.dumps([card.visual,card.scale],sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:24];root.mkdir(parents=True,exist_ok=True)
 if not (root/'11.png').exists():
  for i in range(FRAMES):frame(card,i/(FRAMES-1)).save(root/f'{i:02}.png')
 return root

def sheet(card,path):
 first=frame(card,0);w,h=first.size;sw,sh=w//2,h//2;im=Image.new('RGBA',(sw*4,sh*3))
 for i in range(FRAMES):im.paste(frame(card,i/(FRAMES-1)).resize((sw,sh),Image.Resampling.LANCZOS),((i%4)*sw,(i//4)*sh))
 im.save(path);return w,h

def hidden(card,t,cards):return not fullscreen(card) and any(fullscreen(c) and c.start<=t<c.end for c in cards)
