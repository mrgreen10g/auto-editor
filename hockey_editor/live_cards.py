"""Text overlays composited onto a clean preview, using the export artwork."""
import copy,hashlib,json,math
from pathlib import Path
from PIL import Image
from .graphics import card_image
from .timeline import game_transitions
from .shorts import panel_intervals


def base_plan(plan):
    result=copy.deepcopy(plan);result.cards=[c for c in result.cards if c.asset]
    return result


def base_key(plan,project=None):
    data=base_plan(plan).to_dict()
    # These annotations don't alter video or audio.
    for key in ('review_items','edit_baseline','input_key','warnings','lines','football_cards_revision'):data.pop(key,None)
    for c in data['cards']:
        for key in ('review_id','review_reason','forecast_id','line'):c.pop(key,None)
    from .subtitles import enabled as subtitles_enabled
    if project and subtitles_enabled(project):
        data['subtitles']=[dict(text=l.text,recognized=l.recognized,start=l.start,end=l.end,words=l.words) for l in plan.lines]
    data['layout_version']='combat-night-portrait-v4'
    if project:data['host_framing']=project.host_framing
    return json.dumps(data,sort_keys=True,ensure_ascii=False)


class LiveCards:
    def __init__(self,project,cache):
        self.project=project;self.cache=Path(cache);self.cache.mkdir(parents=True,exist_ok=True)
        self.images={}

    def artwork(self,card):
        key=(card.title,card.text,card.fixture,card.offset_x,card.offset_y,card.scale,repr(card.visual),repr(self.project.team_logos))
        if key not in self.images:
            filename=self.cache/(hashlib.sha256(repr(key).encode()).hexdigest()+'.png')
            x,y=card_image(card,filename,self.project.team_logos,self.project.profile)
            with Image.open(filename) as source:im=source.convert('RGBA')
            self.images[key]=(im,x,y)
            if len(self.images)>128:self.images.pop(next(iter(self.images)))
        return self.images[key]

    def compose(self,source,t,plan):
        from .insert_limit import apply
        plan=apply(copy.copy(plan),self.project.settings.insert_frequency)
        result=source.convert('RGBA');s=self.project.settings
        cw,ch=(720,1280) if self.project.profile.endswith('_shorts') else (1280,720)
        sx=result.width/cw;sy=result.height/ch
        from .football_motion import active,frame,position,hidden,fullscreen,arrange,animated
        arrange(plan,self.project)
        for i,c in enumerate(plan.cards):
            if hidden(c,t,plan.cards):continue
            if c.asset and i in source.info.get('asset_layers',{}):
                asset,x,y=source.info['asset_layers'][i];result.alpha_composite(asset,(x,y))
            if c.asset or c.title in ('АРХИВНЫЕ КАДРЫ','КАДРЫ МАТЧА') or not c.start<=t<c.end:continue
            if c.title=='РАЗБОР МАТЧА' and any(v.start<=t<=v.end+tail for v,tail,_,_ in game_transitions(plan)):continue
            elapsed=t-c.start;left=c.end-t
            if active(c,self.project.profile):
                from .football_motion import sprite_index,pose
                progress=sprite_index(c,t)/11 if animated(c,s) else 1
                key=('motion',repr(c.visual),c.scale,progress)
                if key not in self.images:
                    self.images[key]=frame(c,progress)
                    if len(self.images)>128:self.images.pop(next(iter(self.images)))
                image=self.images[key];x,y=position(c)
            else:image,x,y=self.artwork(c)
            if self.project.profile.endswith('_shorts') and c.title!='РАЗБОР МАТЧА':
                for a,b in panel_intervals(plan):
                    if a<=t<b:
                        edge=min(.35,(b-a)/3)
                        amount=(1-math.cos(math.pi*min(1,(t-a)/edge,(b-t)/edge)))/2 if s.transitions else 1
                        y+=(min(1130-image.height,y+70)-y)*amount
                        break
            divider=c.title in ('СМЕНА МАТЧА','ИТОГИ ВЫПУСКА') or fullscreen(c);edge=min(.25,(c.end-c.start)/3)
            animate=not active(c,self.project.profile) and (s.transitions if divider else s.animate_cards) and c.title!='ПОДПИСКА'
            image=image.resize((max(1,round(image.width*sx)),max(1,round(image.height*sy))),Image.Resampling.BILINEAR)
            if active(c,self.project.profile) and s.wobble and not divider:
                dx,dy,angle=pose(c,t,True)
                x+=dx;y+=dy
                image=image.rotate(-math.degrees(angle),resample=Image.Resampling.BILINEAR)
            if s.wobble and not active(c,self.project.profile) and not divider and c.title!='ПОДПИСКА':
                image=image.rotate(-.2*math.sin(2*math.pi*elapsed/4+i),resample=Image.Resampling.BICUBIC)
                x+=3*math.sin(2*math.pi*elapsed/3.7+i);y+=2*math.sin(2*math.pi*elapsed/4.3+i)
            if animate:
                opacity=min(1,elapsed/edge,left/edge)
                image.putalpha(image.getchannel('A').point(lambda v:round(v*opacity)))
                if divider:x+=1280*max(0,1-elapsed/edge)**2
                else:y+=16*max(0,1-elapsed/edge)**2+16*max(0,1-left/edge)**2
            result.alpha_composite(image,(round(x*sx),round(y*sy)))
        return result.convert('RGB')
