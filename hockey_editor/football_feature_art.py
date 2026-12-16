"""Full-screen chapters. The clock, rows and score order are read from evidence."""
import math
from PIL import ImageDraw
from .football_art import ease,slash,label,_crest,MINT,PAPER,GOLD,INK,font,wrap

def render(im,v,p):
    d=ImageDraw.Draw(im);data=v.get('details',{});scene=v['scene']
    names=v.get('teams',[])
    shift=round((1-ease(p))*60)
    slash(d,76-shift,69,18,29,GOLD,8)
    label(d,(108-shift,82),v['kind'].upper(),28,MINT,930)
    if scene=='frequency':
        from .football_angle_art import frequency
        return frequency(im,v,p)
    if scene=='scoring':
        from .football_angle_art import scoring
        return scoring(im,v,p)
    if scene in ('duel','scenario'):
        from .football_angle_art import split,diagram
        return (split if scene=='duel' else diagram)(im,v,p)
    if scene=='table':
        rows=data['table']
        if data['show_rank']:label(d,(126,180),'O‘RIN',19,PAPER,154)
        label(d,(320,180),'JAMOA',19,PAPER,360)
        label(d,(1070,180),'OCHKO',19,PAPER,180,'mm')
        for i,row in enumerate(rows):
            z=ease(p,.08+i*.17,.56)
            if z<=0:continue
            y=round(274+i*151+(1-z)*62)
            color=MINT if i==0 else GOLD
            d.line((78,y+69,1195,y+69),fill='#34757a',width=2)
            if data['show_rank']:
                slash(d,86,y-46,145,94,color,12)
                label(d,(159,y),str(row['rank']),64,INK,118,'mm')
            else:slash(d,169,y-33,24,66,color,10)
            _crest(im,v,names.index(row['team']),274,y,68)
            label(d,(320,y),row['team'].upper(),51,PAPER,624)
            label(d,(1070,y),str(row['points']),86,color,192,'mm')
        y=round(595+40*(1-ease(p,.36,.48)))
        delta=rows[0]['points']-rows[1]['points']
        label(d,(640,y),'OCHKOLAR FARQI    '+str(delta),34,GOLD,980,'mm')
    elif scene=='matchday':
        # The hands converge on the advertised local kick-off.
        hh,mm=map(int,data['kickoff'].split(':'))
        cx,cy=303,372
        d.ellipse((111,180,495,564),fill='#082538',outline='#397978',width=3)
        for i in range(60):
            a=math.tau*i/60
            length=19 if i%5==0 else 8
            def point(r):return cx+r*math.sin(a),cy-r*math.cos(a)
            d.line([point(173-length),point(173)],width=5 if i%5==0 else 2,fill=PAPER if i%5==0 else '#397978')
        for i,(angle,r,color) in enumerate((((hh+mm/60)/12,92,PAPER),(mm/60,139,MINT))):
            a=math.tau*angle-(1-ease(p,.09+i*.14,.65))*2.2
            d.line((cx,cy,cx+r*math.sin(a),cy-r*math.cos(a)),fill=color,width=11-i*4)
        d.ellipse((cx-10,cy-10,cx+10,cy+10),fill=GOLD)
        x=round(575+(1-ease(p,.10))*72)
        label(d,(x,210),data['date'].upper()+'   /   TOSHKENT VAQTI',26,MINT,626)
        label(d,(x-8,342),data['kickoff'],147,PAPER,610)
        label(d,(x,486),data['venue'],32,GOLD,626)
        label(d,(640,623),'   —   '.join(names).upper(),39,PAPER,1100,'mm')
    elif scene=='meetings':
        rows=data['meetings'];step=435/len(rows)
        for i,row in enumerate(rows):
            z=ease(p,.08+i*.1,.5)
            if z<=0:continue
            y=round(159+step*(i+.5)+55*(1-z))
            label(d,(88,y),row['date'],21,MINT,222)
            label(d,(625,y),row['home'].upper(),33,PAPER,283,'rm')
            slash(d,664,y-38,165,76,GOLD,9)
            label(d,(746,y),row['score'],42,INK,144,'mm')
            label(d,(870,y),row['away'].upper(),33,PAPER,326)
            if i<len(rows)-1:d.line((86,y+step/2,1190,y+step/2),fill='#32656e',width=2)
    else:
        text=v['headline'].upper()
        rows=wrap(d,text,font(83),1050)
        for i,row in enumerate(rows):
            x=640+round(84*(1-ease(p,.10+i*.09)))
            label(d,(x,360+105*(i-(len(rows)-1)/2)),row,83,GOLD if i==0 else PAPER,1088,'mm')
    return im
