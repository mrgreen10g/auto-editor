"""Motion diagrams in 1280x720. The pitch illustrates a possible move, not tracking data."""
from math import hypot
from PIL import Image,ImageDraw
from .football_art import ease,label,slash,PAPER,INK,GOLD,MINT,_crest


def split(im,v,p):
    d=ImageDraw.Draw(im)
    data=v['details']
    nums=data['values']
    label(d,(1184,82),data['unit'],30,PAPER,390,'rm')
    center=round(640+65*(1-ease(p)))
    d.line([(center+32,177),(center-32,470)],fill='#416875',width=2)
    for i,(name,count,tint) in enumerate(zip(data['teams'],nums,(MINT,GOLD))):
        k=ease(p,.025+i*.105,.60)
        x=round(640+(1 if i else -1)*(316+115*(1-k)))
        if k<=0:continue
        y=round(212+40*(1-k))
        if v.get('logos') and i<len(v['logos']) and v['logos'][i]:
            _crest(im,v,i,x,y-60,64)
        label(d,(x,y),name.upper(),41,PAPER,450,'mm')
        label(d,(x,y+145),str(count),round(105+88*k),tint,402,'mm',True)
    # Both bars use the same zero and maximum. Ranks are ordinal.
    if data['unit']!='O‘RIN':
        for i,(n,color) in enumerate(zip(nums,(MINT,GOLD))):
            w=round(497*n/max(1,*nums)*min(1,ease(p,.16+i*.09,.62)))
            x=656 if i else 624-w
            if w>4:slash(d,x,492,w,20,color,min(w//2,6))
    t=ease(p,.35,.55)
    if t>0:
        y=round(604+54*(1-t))
        delta=abs(nums[0]-nums[1])
        title=f'FARQ    {delta}  '+data['unit'] if delta else 'TENG NATIJA'
        width=min(930,max(364,len(title)*24))
        slash(d,640-width//2,y-35,width,70,PAPER,18)
        label(d,(640,y),title,33,INK,width-48,'mm')
    return im


def diagram(im,v,p):
    data=v['details']
    early=data['mode']=='early'
    vacancy=data['mode']=='vacancy'
    push=vacancy or data['mode']=='response'
    d=ImageDraw.Draw(im)
    label(d,(1184,82),'TAKTIKA',24,PAPER,320,'rm')
    # Tilted chalkboard. Lines, zones, markers and path share one projection.
    def xy(x,y):
        return round(640+(x-.5)*(814+315*y)),round(262+376*y)
    def line(points,color='#74b5b2',width=2):
        d.line([xy(x,y) for x,y in points],fill=color,width=width)
    def rect(l,t,r,b):
        line([(l,t),(r,t),(r,b),(l,b),(l,t)])
    ground=Image.new('RGBA',im.size)
    g=ImageDraw.Draw(ground)
    for j in range(12):
        l=j/12;r=(j+1)/12
        g.polygon([xy(l,0),xy(r,0),xy(r,1),xy(l,1)],fill=(11,88+10*(j%2),85,206))
    z=min(1,ease(p,.06,.65))
    goal=.84 if early else .82
    if push:
        # Keep the space BEHIND the advancing line for the vacancy diagram.
        left,right=(.13,.41) if vacancy else (.52,.75)
        g.polygon([xy(left,.12),xy(right,.12),xy(right,.88),xy(left,.88)],
                  fill=(251,206,95,round(89*z)) if vacancy else (70,247,189,round(56*z)))
        if vacancy and z>.3:
            for y in (.12,.88):
                for i in range(7):
                    x=left+.04*i
                    g.line([xy(x,y),xy(x+.024,y)],fill=GOLD,width=3)
    elif early:
        for x,y in ((.08,.64),(.65,.05)):
            g.polygon([xy(x,y),xy(x+.27,y),xy(x+.27,y+.28),xy(x,y+.28)],
                      fill=(70,247,189,round(45*z)))
    else:
        hot=[xy(.58,.12),xy(goal,.12),xy(goal,.56),xy(.58,.56)]
        g.polygon(hot,fill=(70,247,189,round(56*z)))
    im.alpha_composite(ground)
    rect(0,0,1,1)
    line([(.5,0),(.5,1)])
    for a,b in ((0,.15),(1,.85)):
        rect(a,.22,b,.78)
        rect(a,.36,a+(b-a)*.37,.64)
    d.ellipse((572,407,708,491),outline='#76b8b1',width=2)
    for n,key,x in ((0,'first',350),(1,'second',930)):
        k=ease(p,.04+n*.17,.58)
        if k<=0:continue
        y=round(175+(1-k)*48)
        label(d,(x,y),data[key].upper(),47,PAPER if n==0 else MINT,440 if push else 480,'mm',True)
    if p>.12:
        d.line((584,174,683,174),fill=GOLD,width=5)
        d.polygon([(696,174),(674,161),(674,187)],fill=GOLD)
    markers=[]
    block=data['mode']=='block'
    for x,y in ((.11,.47),(.20,.33),(.21,.56),(.27,.75),(.31,.43),(.38,.56),(.36,.20)):
        markers.append((x if block else x+.065,y,MINT))
    for x,y in ((.42,.82),(.38,.34),(.51,.67),(.50,.18),(.64,.74),(.80,.64),(.94,.50)):
        markers.append((x+.05*(1-z),y,GOLD))
    if early:
        markers=[(x,y,MINT) for x,y in ((.07,.5),(.16,.27),(.29,.50),(.40,.23),(.50,.83),(.62,.44),(.76,.14))]
        markers.extend((x,y,GOLD) for x,y in ((.94,.5),(.84,.72),(.71,.55),(.57,.19),(.41,.62),(.31,.77),(.17,.89)))
    if push:
        runners=[(.31,.22,.29,.02,MINT),(.38,.51,.28,0,MINT),(.31,.78,.29,-.02,MINT)]
        back=.22+.23*z if vacancy else .22
        markers=[(.06,.50,MINT),(back,.40,MINT),(back,.60,MINT)]
        markers.extend((x+dx*z*.40,y,color) for x,y,dx,_,color in runners)
        markers.extend((x,y,GOLD) for x,y in ((.73,.14),(.76,.38),(.76,.62),(.73,.86),(.94,.5)))
    for j,(x,y,color) in enumerate(markers):
        a,b=xy(x,y)
        r=round((11+6*y)*ease(p,(j%7)*.024,.48))
        if r<2:continue
        d.ellipse((a-r,b-r+5,a+r,b+r+5),fill='#032632')
        d.ellipse((a-r,b-r,a+r,b+r),fill=color,outline=INK,width=2)
        d.ellipse((a-5,b-6,a-1,b-2),fill=PAPER)
    if early or push:
        if early:
            runners=[(.63,.43,.27,-.23,MINT),(.4,.62,-.3,.10,GOLD)]
        for x,y,dx,dy,color in runners:
            reach=min(1,ease(p,.16,.75))
            if reach<.05:continue
            if push and reach<=z*.40+.05:continue
            u,w=xy(x+(dx*z*.40 if push else 0),y)
            a,b=xy(x+reach*dx,y+reach*dy)
            length=max(1,hypot(a-u,b-w))
            vx=(a-u)/length;vy=(b-w)/length
            d.line((u,w,a,b),fill=color,width=7)
            d.polygon([(a+18*vx,b+18*vy),(a-10*vx-14*vy,b-10*vy+14*vx),
                       (a-10*vx+14*vy,b-10*vy-14*vx)],fill=color)
        return im
    curve=[]
    for j in range(101):
        t=j/100
        x=(.34 if not early else .41)+(goal-(.34 if not early else .41))*t
        y=.57-.30*t-.40*t*(1-t)
        curve.append(xy(x,y))
    count=round(100*min(1,ease(p,.18,.72)))
    if count>2:
        for j in range(0,count-2,5):
            d.line(curve[j:j+4],fill=PAPER,width=5)
        x,y=curve[count];a,b=curve[count-2]
        length=max(1,hypot(x-a,y-b))
        u=(x-a)/length;w=(y-b)/length
        d.polygon([(x+14*u,y+14*w),(x-12*u-12*w,y-12*w+12*u),
                   (x-12*u+12*w,y-12*w-12*u)],fill=PAPER)
    return im


def scoring(im,v,p):
    d=ImageDraw.Draw(im)
    data=v['details']
    count=data['goals'];period=data['period']
    name=data['team'].upper() or 'JAMOA'
    label(d,(1180,82),name,31,PAPER,580,'rm')
    lift=round(69*(1-ease(p,.02,.56)))
    label(d,(85,222+lift),str(period)+(' TURDAN SO‘NG' if data['rounds'] else ' O‘YINDA'),32,GOLD,420)
    label(d,(68,370+lift),str(count),202,MINT,365)
    label(d,(85,518+lift),'GOL',57,PAPER,350)
    # Each filled disc is exactly one goal. The animation never counts through
    # false interim totals. Do not infer games played from a round number.
    rows=(count+9)//10
    step=min(60,405/max(1,rows-1))
    for j in range(count):
        y=round(360+step*(j//10-(rows-1)/2))
        x=565+61*(j%10)
        r=round(min(21,.36*step)*ease(p,.05+.48*j/count,.43))
        if r<=0:continue
        color=MINT if j<10*(count//10) else GOLD
        d.ellipse((x-r,y-r+4,x+r,y+r+4),fill=INK)
        d.ellipse((x-r,y-r,x+r,y+r),fill=color)
        if r>5:d.ellipse((x-r//2-2,y-r//2-2,x-r//2+2,y-r//2+2),fill=PAPER)
    if p>.32:
        line='1 BELGI  =  1 GOL' if data['rounds'] else ('O‘RTACHA   %.2f GOL  /  O‘YIN'%(count/period)).replace('.',',')
        label(d,(840,643+round(40*(1-ease(p,.32)))),line,26,PAPER,600,'mm')
    return im


def frequency(im,v,p):
    data=v['details']
    d=ImageDraw.Draw(im)
    n,total=data['count'],data['period']
    tint=GOLD if data['scored'] else MINT
    label(d,(1188,82),'SO‘NGGI O‘YINLAR',24,PAPER,380,'rm')
    label(d,(88,215),data['team'].upper(),64,PAPER,580)
    label(d,(88,345),f'{n} / {total}',116,tint,556,shadow=True)
    label(d,(88,461),'GOL URGAN' if data['scored'] else 'GOL O‘TKAZMAGAN',34,PAPER,553)
    label(d,(88,518),'O‘YINLAR SONI',34,PAPER,540)
    circle=(725,166,1155,596)
    d.ellipse(circle,outline='#244b56',width=32)
    fraction=min(1,ease(p,.08,.76))*n/total
    if fraction>0:d.arc(circle,-90,-90+360*fraction,fill=tint,width=32)
    label(d,(940,380),f'{100*n/total:.1f}'.replace('.',',').removesuffix(',0')+'%',74,PAPER,310,'mm')
    return im
