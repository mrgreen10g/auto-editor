"""Football art direction. Dimensions are measured in the shared 1280×720 space."""
import math
from functools import lru_cache
import numpy as np
from PIL import Image,ImageDraw,ImageFilter
from .graphics import font as _font,wrap,block_teams,logo_image
from .football_story import WIN,DRAW,LOSS,GA,GF,PTS,RANK,FORM

@lru_cache(maxsize=96)
def font(size):return _font(size,True)

PAPER='#f4fbf8';INK='#061f2b';GOLD='#ffcb59';MINT='#61f4cc';RED='#ff6479';GREEN='#45ef9d'
COLORS={'W':GREEN,'L':RED,'D':GOLD,WIN:GREEN,LOSS:RED,DRAW:GOLD,GF:MINT,GA:RED,RANK:GOLD,PTS:MINT}
LABELS={WIN:'G‘ALABA',DRAW:'DURANG',LOSS:'MAG‘LUBIYAT',GF:'GOL',GA:'O‘TKAZILGAN',RANK:'O‘RIN',PTS:'OCHKO'}
LETTER={'W':'G‘','D':'D','L':'M'}
def ease(p,at=0,duration=.55):
    t=min(1,max(0,(p-at)/duration))-1
    return 1+2.18*t*t*t+1.18*t*t

def label(d,xy,text,size,color=PAPER,width=1120,anchor='lm',shadow=False):
    while size>9 and font(size).getlength(text)>width:size-=1
    if shadow:d.text((xy[0]+1,xy[1]+2),text,font=font(size),anchor=anchor,fill='#031b29',stroke_width=2)
    d.text(xy,text,font=font(size),fill=color,anchor=anchor,stroke_width=1 if shadow else 0,stroke_fill='#0a2931')

def slash(d,x,y,w,h,color,bevel=10):
    d.polygon([(x+bevel,y),(x+w,y),(x+w-bevel,y+h),(x,y+h)],fill=color)

def disk(d,x,y,r,result):
    if r<2:return
    d.ellipse((x-r,y-r+3,x+r,y+r+3),fill='#051b24')
    d.ellipse((x-r,y-r,x+r,y+r),fill=COLORS[result])
    if r>=10:label(d,(x,y),LETTER[result],round(r*1.04),INK,r*1.8,'mm')

def _metrics(v):
    items=v.get('metrics',[])
    return items[:4] if len(items)<=4 else items[:3]

def _caption(v):
    return v.get('subject','').upper() or v.get('kind','')

def _heading(v):
    if v.get('results'):return 'SO‘NGGI NATIJALAR'
    if v.get('scene')=='pitch':return 'TAKTIKA'
    if v.get('scene')=='form':return 'JAMOA FORMASI'
    if v.get('scene')=='score':return 'HISOB'
    return v.get('kind','')

def _points(v):
    if v.get('recent'):return v['recent']
    if v.get('results'):return [r['result'] for r in v['results']]
    run=v.get('series')
    if run and 0<run['count']<=10:return [run['result']]*run['count']
    return []

def _rows(v):
    text=v.get('headline') or v.get('kind','')
    if v.get('formation'):text=' – '.join(map(str,v['formation']))
    rows=wrap(ImageDraw.Draw(Image.new('L',(1,1))),text,font(34),390)
    if len(rows)>3:rows=rows[:3];rows[-1]=rows[-1].rstrip(' ,.')+'…'
    return rows

def dimensions(v):
    if v.get('layout')=='full':return 1280,720
    if v.get('scene')=='fixture':return 1144,222
    if v.get('scene')=='pick':
        rows=wrap(ImageDraw.Draw(Image.new('L',(1,1))),v['source'],font(39),944)
        return min(1080,max(496,round(max((font(39).getlength(r) for r in rows),default=0))+148))//2*2,170+46*(min(4,len(rows))-1)
    rows=_rows(v);metrics=_metrics(v);points=_points(v)
    n=len(metrics);note=v.get('period','')
    content=max(186,font(23).getlength(_caption(v))+24,font(17).getlength(note))
    if n:content=max(content,{1:202,2:322,3:390,4:362}[n])
    elif not points:content=max(content,max([font(34).getlength(row) for row in rows] or [0]))
    if points:content=max(content,min(6,len(points))*63,268)
    body=(116*(2 if n==4 else 1) if n else 0)+(74*math.ceil(len(points)/6) if points else 0)+(0 if n or points else len(rows)*42)
    return 2*math.ceil((min(390,content)+108)/2),2*math.ceil((body+118+(30 if note else 0))/2)

@lru_cache(maxsize=40)
def shade(w,h,brightness,wide=False):
    # Local, gently textured falloff. Keep the centre under the type legible
    # even against a white shirt. Never draw a rectangular backplate.
    y,x=np.mgrid[-1:1:complex(h),-1:1:complex(w)].astype('f')
    alpha=np.exp(-(.57 if wide else .83)*(x*x+y*y))*(1-x**8)*(1-y**4)
    glow=np.exp(-((x+.48)**2+(y+.34)**2)*4)
    rgb=np.array([2,18,32])+glow[:,:,None]*[1,35,32]
    a=np.empty((h,w,4),dtype=np.uint8)
    rgb+=np.random.default_rng(w+31*h).normal(0,1.8,(h,w,1))
    a[:,:,:3]=np.clip(rgb,0,255)
    a[:,:,3]=np.uint8((191+brightness*15)*alpha)
    return Image.fromarray(a)

def side(v,p):
    w,h=dimensions(v);im=shade(w,h,v.get('light',2)).copy();d=ImageDraw.Draw(im)
    if v.get('key_light')=='right':im=im.transpose(Image.Transpose.FLIP_LEFT_RIGHT);d=ImageDraw.Draw(im)
    if len(v.get('silhouette',[]))>=3:
        mask=Image.new('L',(w,h),255);cut=ImageDraw.Draw(mask)
        cut.polygon([tuple(x) for x in v['silhouette']],fill=0)
        cut.rectangle((52,33,w-52,h-33),fill=255)
        im.putalpha(Image.composite(im.getchannel('A'),Image.new('L',(w,h)),mask.filter(ImageFilter.GaussianBlur(14))))
    metrics=_metrics(v);points=_points(v);note=v.get('period','')
    margin=54;inner=w-2*margin;shift=round((1-ease(p))*37)*(-1 if v.get('side')=='left' else 1)
    y=48
    slash(d,margin+shift,y-10,15,20,GOLD,6)
    label(d,(margin+shift+23,y),_caption(v),23,MINT,inner-23,shadow=True)
    y+=27
    if note:
        label(d,(margin,y+8),note,17,PAPER,inner,shadow=True);y+=30
    if metrics:
        cols=2 if len(metrics)==4 else len(metrics)
        cell=inner/cols
        for i,m in enumerate(metrics):
            t=ease(p,.08+i*.087)
            if t<=0:continue
            k=m['label'];value=m['value'];color=COLORS.get(k,GOLD)
            if len(metrics)==1 and value=='0' and k in (LOSS,WIN):
                color=MINT if k==LOSS else GOLD
            x=margin+round((i%cols)*cell);top=y+round((1-t)*34)+(i//cols)*116;cx=x+cell/2
            slash(d,x+2,top+5,cell-4,106,INK,10)
            slash(d,x,top,cell-4,106,PAPER if k not in FORM else color,10)
            if k not in FORM:slash(d,x+7,top,9,31,color,3)
            if k in FORM and len(metrics)>=2:
                # A count in a coloured disk is an aggregate, never a made-up order.
                r=round(34*t)
                if r>2:
                    d.ellipse((cx-r,top+38-r,cx+r,top+38+r),fill=INK)
                    label(d,(cx,top+37),value,39,color,57,'mm')
            else:label(d,(cx,top+37),value,63 if cols==1 else 56,INK,cell-25,'mm')
            label(d,(cx-4,top+83),LABELS.get(k,k.upper()),18,INK,cell-24,'mm')
        y+=116*(2 if len(metrics)==4 else 1)
    if points:
        cols=math.ceil(len(points)/2) if len(points)>6 else len(points)
        step=min(65,inner/cols)
        for i,result in enumerate(points):
            col=i%cols;n=min(cols,len(points)-(i//cols)*cols)
            disk(d,w/2+step*(col-(n-1)/2),y+32+(i//cols)*74,round(step*.435*ease(p,.12+.38*i/len(points),.42)),result)
    elif not metrics:
        for i,row in enumerate(_rows(v)):
            z=ease(p,.12+i*.10)
            if z>0:label(d,(margin+round((1-z)*25),y+17+42*i),row,34,PAPER,inner,shadow=True)
    return im

@lru_cache(maxsize=1)
def stadium():
    rng=np.random.default_rng(746)
    y,x=np.mgrid[0:720,0:1280].astype('f')
    a=np.zeros((720,1280,3),'f')+(4,17,34)
    for cx,cy,r,color in ((-40,125,465,(4,83,91)),(1300,385,525,(5,47,85)),(570,850,460,(0,57,51))):
        a+=np.exp(-((x-cx)**2+(y-cy)**2)/r**2)[:,:,None]*color
    a+=rng.normal(0,1.9,(720,1280,1))
    im=Image.fromarray(np.uint8(np.clip(a,0,255)));d=ImageDraw.Draw(im,'RGBA')
    # Perspective turf and floodlight banks behind the typography.
    for i in range(-9,9,2):
        d.polygon([(640+i*55,460),(640+(i+1)*55,460),(640+(i+1)*144,720),(640+i*144,720)],fill=(36,197,158,14))
    for k in (0,1):
        cx=18+1244*k
        for n in range(7):
            x0=cx+(1-2*k)*n*16
            d.polygon([(x0,38),(x0+5,38),(x0+(1-2*k)*(390+25*n),645),(x0+(1-2*k)*(300+26*n),645)],fill=(97,250,239,5))
            for j in range(3):d.ellipse((x0,20+j*7+n*2,x0+7,23+j*7+n*2),fill=(160,255,248,112))
    for _ in range(1700):
        xx=int(rng.integers(0,1280));yy=int(rng.integers(406,465))-round((xx-640)**2*.00013)
        d.point((xx,yy),fill=(165,243,235,int(rng.integers(20,103))))
    d.ellipse((360,538,920,686),outline=(138,228,212,44),width=2)
    d.line((640,460,640,720),fill=(138,228,212,45),width=2)
    return im.convert('RGBA')

def pitch(im,v,p):
    d=ImageDraw.Draw(im)
    def pt(x,y):return round(640+(x-.5)*(915+260*y)),round(222+416*y)
    def outline(x1,y1,x2,y2):
        d.line([pt(x1,y1),pt(x2,y1),pt(x2,y2),pt(x1,y2),pt(x1,y1)],fill='#85c2b9',width=2)
    for i in range(12):
        l=i/12;r=(i+1)/12
        d.polygon([pt(l,0),pt(r,0),pt(r,1),pt(l,1)],fill='#125850' if i%2 else '#105049')
    outline(0,0,1,1);outline(0,.20,.145,.80);outline(.855,.2,1,.8)
    outline(0,.34,.06,.66);outline(.94,.34,1,.66)
    d.line([pt(.5,0),pt(.5,1)],fill='#85c2b9',width=2)
    d.ellipse((548,366,732,494),outline='#85c2b9',width=2)
    if v.get('formation'):
        cols=[1,*v['formation']]
        for i,n in enumerate(cols):
            for j in range(n):
                e=ease(p,.07*i+j*.025,.48);x,y=pt(.05+.86*i/(len(cols)-1),(j+1)/(n+1))
                if e<=0:continue
                x-=round(50*(1-e))
                d.ellipse((x-19,y+6,x+19,y+21),fill='#093836')
                d.ellipse((x-18,y-18,x+18,y+18),fill=GOLD if not i else MINT,outline=PAPER,width=3)
    else:
        routes={'central_attack':[(.13,.53,.45,.45),(.45,.45,.86,.54)],'wing':[(.14,.36,.78,.10),(.14,.64,.78,.90)],'counter':[(.11,.65,.76,.35),(.29,.76,.87,.61)],
                'centre':[(.18,.18,.47,.44),(.18,.82,.47,.56)],'press':[(.48,.5,.75,.5),(.58,.12,.84,.35),(.58,.88,.84,.65)]}
        for i,(a,b,c,e) in enumerate(routes.get(v.get('diagram'),[])):
            z=min(1,ease(p,.13+i*.11,.67));x,y=pt(a,b);xx,yy=pt(a+(c-a)*z,b+(e-b)*z)
            if not z:continue
            d.line((x,y,xx,yy),fill=GOLD,width=9);ang=math.atan2(yy-y,xx-x)
            d.polygon([(xx,yy)]+[(xx-32*math.cos(ang+v),yy-32*math.sin(ang+v)) for v in (-.58,.58)],fill=GOLD)
            d.ellipse((x-9,y-9,x+9,y+9),fill=PAPER)
            # Moving ball follows the route. No guessed line-up or player names.
            travel=min(.85,max(0,(p-.17-i*.11)*1.45))
            bx=x+(xx-x)*travel;by=y+(yy-y)*travel
            d.ellipse((bx-14,by-9,bx+14,by+19),fill='#082930')
            d.ellipse((bx-14,by-14,bx+14,by+14),fill=PAPER)
            d.regular_polygon((bx,by,6),5,rotation=round(p*180),fill=INK)

def _crest(im,v,i,x,y,size):
    logos=v.get('logos',[])
    if i>=len(logos) or not logos[i]:return
    try:
        logo=logo_image(logos[i][0],size)
        im.alpha_composite(logo,(round(x-logo.width/2),round(y-logo.height/2)))
    except (OSError,ValueError):pass

def fixture(v,p):
    w,h=dimensions(v);full=v['layout']=='full';pick=v['scene']=='pick'
    im=stadium().copy() if full else shade(w,h,4,True).copy()
    d=ImageDraw.Draw(im);names=block_teams(' '.join(v['source'].split()))
    title=v['kind'];dy=round((1-ease(p))*32)
    if full:
        slash(d,490,142+dy,300,46,GOLD)
        label(d,(640,164+dy),title,22,INK,273,'mm')
    else:
        span=max(208,round(font(23).getlength(title))+50)
        slash(d,(w-span)/2,26+dy,span,39,GOLD,12)
        label(d,(w/2,45+dy),title,23,INK,span-30,'mm')
    y=355 if full else 128
    if all(names) and not pick:
        label(d,(w/2,y),'VS',43 if full else 39,GOLD,74,'mm',True)
        for i,name in enumerate(names):
            sign=1 if i else -1
            crest=bool(v.get('logos') and i<len(v['logos']) and v['logos'][i])
            x=w/2+sign*((314 if full else 252 if crest else 280)+round((1-ease(p,.08+i*.10))*92))
            space=469 if full else 376 if crest else 438
            parts=wrap(d,name.upper(),font(43),space)
            if not full and len(parts)==2 and font(40).getlength(name.upper())>space:
                for j,part in enumerate(parts):label(d,(x,y-24+46*j),part,44,PAPER,space,'mm',True)
            else:label(d,(x,y),name.upper(),57 if full else 54,PAPER,space,'mm',True)
            _crest(im,v,i,x if full else x+sign*238,y+129 if full else y,128 if full else 104)
    else:
        size=56 if full else 39
        rows=wrap(d,v['source'],font(size),w-136)
        if len(rows)>4:rows=rows[:4];rows[-1]+='…'
        for i,row in enumerate(rows):
            label(d,(w/2,(310 if full else 104)+i*(size+7)+round((1-ease(p,.11+i*.045))*30)),row,size,PAPER,w-115,'mm',True)
    return im

def full_scene(v,p):
    im=stadium().copy();d=ImageDraw.Draw(im)
    if v.get('director_feature'):
        from .football_feature import render,chart_kind
        if chart_kind(v.get('metrics',[]))==v['director_feature']:return render(im,v,p)
    if v.get('feature') or v.get('scene')=='spotlight':
        from .football_feature_art import render
        return render(im,v,p)
    title=v.get('subject') or _heading(v)
    kicker=_heading(v) if v.get('subject') else 'FUTBOL  /  TAHLIL'
    if v.get('scene')=='pitch':
        title=' – '.join(map(str,v['formation'])) if v.get('formation') else v['headline']
        kicker='TAKTIKA'+('   /   '+v['subject'].upper() if v.get('subject') else '')
    if v.get('period'):kicker+='     /     '+v['period']
    x=round(84-58*(1-ease(p)))
    slash(d,x,73,17,23,GOLD,7);label(d,(x+30,84),kicker.upper(),20,MINT,990)
    label(d,(84,151+round((1-ease(p,.05))*28)),title.upper(),60,PAPER,970)
    _crest(im,v,0,1110,134,115)
    if v.get('scene')=='pitch':pitch(im,v,p);return im
    if v.get('results'):
        rows=v['results'];n=len(rows);step=1120/n
        for i,row in enumerate(rows):
            z=ease(p,.06+i*.088,.48)
            if not z:continue
            cx=round(640+step*(i-(n-1)/2));y=round(255+(1-z)*95)
            color=COLORS[row['result']]
            if i:d.line((cx-step/2,y+5,cx-step/2,y+230),fill='#316068',width=2)
            label(d,(cx,y+12),row['date'],19,MINT,step-20,'mm')
            label(d,(cx,y+65),row['opponent'],24,PAPER,step-20,'mm')
            label(d,(cx,y+143),row['score'],67,PAPER,step-14,'mm')
            disk(d,cx,y+235,round(33*ease(p,.22+i*.085,.43)),row['result'])
        points=_points(v)
        for i,r in enumerate('WDL'):
            cx=640+(i-1)*300
            label(d,(cx,610),str(points.count(r))+'  '+LABELS[FORM[i]],23,COLORS[r],270,'mm')
        return im
    items=_metrics(v);points=_points(v)
    if points and len(items)<=1:
        cell=min(158,1080/len(points))
        for i,r in enumerate(points):disk(d,640+cell*(i-(len(points)-1)/2),365,round(cell*.36*ease(p,.10+i*.40/len(points),.43)),r)
        label(d,(640,548),f'{v["series"]["count"]} TA KETMA-KET '+('G‘ALABA' if points[0]=='W' else 'MAG‘LUBIYAT'),36,PAPER,1030,'mm')
        return im
    # Draw rings only for parts of one total or two quantities with one unit.
    values=[int(m['value']) for m in items if m['value'].isdigit()]
    comparable=v.get('comparable') and len(values)==len(items) and len(values)>1 and (all(m['label'] in FORM for m in items) or {m['label'] for m in items}=={GF,GA})
    if {m['label'] for m in items}=={GF,GA} and len(values)==2 and max(values)<=50:
        # One ball per goal. The grid preserves the absolute scale.
        for i,m in enumerate(items):
            cx=366+i*548
            color=COLORS[m['label']];count=values[i]
            z=ease(p,.08+i*.1)
            if z<=0:continue
            y=round(295+(1-z)*45)
            label(d,(cx,y),str(count),111,color,400,'mm')
            label(d,(cx,y+86),'URILGAN GOL' if m['label']==GF else 'O‘TKAZILGAN GOL',23,PAPER,480,'mm')
            width=10 if max(values)>15 else 5
            size=36 if width==10 else 61
            for j in range(count):
                x=cx+size*(j%width-(width-1)/2)
                yy=453+(j//width)*size
                r=round(size*.39*ease(p,.12+.5*j/max(count,1)+i*.06,.31))
                if r<2:continue
                d.ellipse((x-r,yy-r,x+r,yy+r),fill=color)
                for k in range(6):
                    a=k*math.tau/5
                    dx,dy=(0,0) if k==5 else (r*.79*math.cos(a),r*.79*math.sin(a))
                    d.regular_polygon((x+dx,yy+dy,max(1,r*(.31 if k==5 else .19))),5,rotation=18,fill=INK)
        return im
    step=1100/max(1,len(items))
    for i,m in enumerate(items):
        key=m['label'];cx=round(640+step*(i-(len(items)-1)/2))
        z=ease(p,.08+i*.10,.54)
        if z<=0:continue
        color=COLORS.get(key,GOLD);cy=round(376+(1-z)*65)
        if comparable:
            r=min(133,int(step*.4));box=(cx-r,cy-r,cx+r,cy+r)
            d.ellipse(box,fill='#082637',outline='#245060',width=13)
            sweep=360*min(1,ease(p,.13+i*.10,.57))*values[i]/max(1,sum(values))
            if sweep:d.arc(box,-90,-90+sweep,fill=color,width=13)
        label(d,(cx,cy),m['value'],100 if comparable else 139,color,step*.65,'mm')
        label(d,(cx,cy+180),LABELS.get(key,key.upper()),25,PAPER,step-24,'mm')
        if key in FORM and m['value'].isdigit() and 0<int(m['value'])<=15:
            n=int(m['value']);gap=min(23,(step-34)/n)
            for j in range(n):disk(d,cx+gap*(j-(n-1)/2),cy+229,round(.38*gap*ease(p,.35+.23*j/n,.38)),'WDL'[FORM.index(key)])
    return im
