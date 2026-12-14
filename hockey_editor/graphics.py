"""Broadcast-style raster panels; source logos are fitted without inventing detail."""
from pathlib import Path
import os, re
from PIL import Image, ImageDraw, ImageFont, ImageOps


def font(size, bold=False):
    candidates=[]
    if os.name=='nt':
        candidates=[Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/('arialbd.ttf' if bold else 'arial.ttf')]
    candidates += [Path('/usr/share/fonts/truetype/dejavu')/('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf')]
    for p in candidates:
        if p.is_file(): return ImageFont.truetype(str(p),size)
    return ImageFont.load_default(size=size)


def wrap(draw, text, ft, maxwidth):
    lines=[]
    for paragraph in text.splitlines():
        line=''
        for word in paragraph.split():
            candidate=(line+' '+word).strip()
            if draw.textlength(candidate,font=ft)>maxwidth and line:
                lines.append(line);line=word
            else: line=candidate
        if line: lines.append(line)
    return lines


def block_teams(title):
    names = re.split(r'\s*[—–]\s*|\s+-\s+', title, maxsplit=1)
    if len(names)==1:
        from .team_names import ru_identity
        if not ru_identity(title):names=re.split(r'(?<=\w)-(?=\w)',title,maxsplit=1)
        elif ' - ' not in title and title.count('-')==1:
            pair=title.split('-')
            if all(ru_identity(n) for n in pair):names=pair
    return [n.strip() for n in names] if len(names)==2 else [title.strip(), '']


def panel(width, height, accent=(70,211,215,255), profile='ru_hockey'):
    if profile=="ru_cs":
        from .cs_graphics import panel as cyber_panel
        return cyber_panel(width,height)
    margin=12
    image=Image.new('RGBA',(width+24,height+24))
    d=ImageDraw.Draw(image)
    d.rounded_rectangle((15,18,width+15,height+18),radius=19,fill=(0,0,0,70))
    d.rounded_rectangle((12,12,width+12,height+12),radius=18,fill=(12,27,43,248),outline=(68,94,114,220),width=1)
    # Subtle rink markings, clipped to the panel, with restrained red/blue accents.
    rink=Image.new('RGBA',(width,height)); r=ImageDraw.Draw(rink)
    r.line((width*.78,0,width*.78,height),fill=(62,141,181,38),width=2)
    r.ellipse((width*.78-58,height/2-58,width*.78+58,height/2+58),outline=(89,175,203,35),width=2)
    r.line((width*.94,0,width*.94,height),fill=(229,92,111,38),width=2)
    if profile in ('uz_football','ru_football'):
        rink=Image.new('RGBA',(width,height));r=ImageDraw.Draw(rink)
        ink=(89,175,203,38);x=int(width*.78)
        r.line((x,0,x,height),fill=ink,width=2)
        r.ellipse((x-45,height/2-45,x+45,height/2+45),outline=ink,width=2)
        r.rectangle((width-90,height*.18,width+5,height*.82),outline=ink,width=2)
        r.rectangle((width-34,height*.34,width+5,height*.66),outline=ink,width=2)
    image.alpha_composite(rink,(12,12))
    d=ImageDraw.Draw(image)
    d.rounded_rectangle((12,12,18,height+12),radius=3,fill=accent)
    return image


def logo_image(path, size=120):
    with Image.open(path) as source:
        im=ImageOps.exif_transpose(source).convert('RGBA')
    bounds=im.getchannel('A').getbbox()
    if bounds: im=im.crop(bounds)
    im.thumbnail((size,size),Image.Resampling.LANCZOS)
    if max(im.size)<size:
        ratio=min(size/im.width,size/im.height)
        im=im.resize((max(1,round(im.width*ratio)),max(1,round(im.height*ratio))),Image.Resampling.LANCZOS)
    result=Image.new('RGBA',(size,size));result.alpha_composite(im,((size-im.width)//2,(size-im.height)//2))
    return result


def match_card(card, path, logos, profile='ru_hockey'):
    width,height=1080,230
    im=panel(width,height,profile=profile);d=ImageDraw.Draw(im)
    d.text((44,31),'O‘YIN TAHLILI' if profile in ('uz_football','uz_hockey') else 'РАЗБОР МАТЧА',font=font(16,True),fill='#69dbd3')
    names=block_teams(card.text)
    for i,name in enumerate(names):
        cx=130 if i==0 else 974
        d.ellipse((cx-62,86,cx+62,210),fill=(244,249,251,255),outline='#65d9d0',width=2)
        logo=next((p for n,p in logos.items() if n.casefold()==name.casefold()),None)
        if logo and Path(logo).is_file():
            im.alpha_composite(logo_image(logo,100),(cx-50,98))
        else:
            initials=''.join(w[0] for w in name.split()[:3]) if len(name)>4 else name
            d.text((cx,145),initials or '•',font=font(30,True),fill='#173246',anchor='mm')
        x=218 if i==0 else 886
        anchor='lm' if i==0 else 'rm'
        size=35
        while size>20 and d.textlength(name,font=font(size,True))>265: size-=1
        d.text((x,147),name,font=font(size,True),fill='#f6fbff',anchor=anchor)
    d.rounded_rectangle((503,113,600,179),radius=13,fill='#254659')
    d.text((551,146),'VS',font=font(29,True),fill='#72e2d4',anchor='mm')
    im=im.resize((round(im.width*.82),round(im.height*.82)),Image.Resampling.LANCZOS)
    im.save(path);return (1280-im.width)//2,720-im.height-46

def forecast_card(card,path,profile='ru_hockey'):
    width=760;size=44
    dummy=ImageDraw.Draw(Image.new('RGBA',(1,1)))
    while size>24:
        lines=wrap(dummy,card.text,font(size,True),width-110)
        if len(lines)<=3:break
        size-=1
    height=85+len(lines)*(size+9)
    if height>260:raise ValueError('Сократите текст основной ставки до команды, типа и значения.')
    im=panel(width,height,(250,190,77,255),profile);d=ImageDraw.Draw(im)
    d.rounded_rectangle((40,30,260 if profile in ('uz_football','uz_hockey') else 228,62),radius=10,fill='#fabe4d')
    d.text((56,36),'MENING TANLOVIM' if profile in ('uz_football','uz_hockey') else 'МОЙ ВЫБОР',font=font(17,True),fill='#102b40')
    for i,line in enumerate(lines):d.text((48,82+i*(size+9)),line,font=font(size,True),fill='#fff5d9')
    d.line((width-35,35,width-35,height-16),fill='#fabe4d',width=3)
    im.save(path);return (1280-im.width)//2,720-im.height-30

def section_card(card,path,profile='ru_hockey'):
    im=Image.new('RGBA',(1280,720),'#0c1b2b');d=ImageDraw.Draw(im)
    d.polygon([(920,0),(1140,0),(640,720),(420,720)],fill='#14334a')
    d.polygon([(1160,0),(1200,0),(700,720),(660,720)],fill='#43ccd0')
    if profile=="ru_cs":
        from .cs_graphics import backdrop
        backdrop(d,1280,720)
    d.text((100,220),(('YAKUNIY TANLOVLAR' if card.title=='ИТОГИ ВЫПУСКА' else 'KEYINGI O‘YIN') if profile in ('uz_football','uz_hockey') else ('ИТОГИ ВЫПУСКА' if card.title=='ИТОГИ ВЫПУСКА' else 'СЛЕДУЮЩИЙ МАТЧ')),font=font(22,True),fill='#69dbd3')
    size=52
    while size>28:
        lines=wrap(d,card.text,font(size,True),1060)
        if len(lines)<=2:break
        size-=1
    for i,line in enumerate(lines):d.text((100,285+i*(size+14)),line,font=font(size,True),fill='#f5faff')
    d.line((100,470,460,470),fill='#fabe4d',width=5)
    im.save(path);return 0,0


def card_image(card, path, logos=None,profile='ru_hockey'):
    x,y=_card_image(card,path,logos,profile)
    scale=float(getattr(card,'scale',1))
    if not .25<=scale<=2:raise ValueError('Размер плашки должен быть от 25 до 200%.')
    if scale!=1:
        with Image.open(path) as image:
            image.resize((max(1,round(image.width*scale)),max(1,round(image.height*scale))),Image.Resampling.LANCZOS).save(path)
    return x+float(getattr(card,'offset_x',0)),y+float(getattr(card,'offset_y',0))


def _card_image(card, path, logos=None,profile='ru_hockey'):
    from .football_motion import active,frame,position,styled
    if profile=='uz_football' and not card.asset:
        from types import SimpleNamespace
        card=styled(card,SimpleNamespace(profile=profile,team_logos=logos or {}))
    if active(card,profile):
        import copy
        base=copy.copy(card);base.scale=1;base.offset_x=base.offset_y=0
        frame(base).save(path);return position(base)
    if profile.endswith('_shorts') and card.title=='ПОЛНЫЙ РАЗБОР':
        from .shorts_cta import image
        return image(card,path,language='uz' if profile.startswith('uz_') else 'ru')
    if profile.startswith(('ru_combat','uz_combat')) and card.visual and card.visual.get('sport')=='combat':
        from .combat_facts import image
        return image(card,path,shorts=profile.endswith('_shorts'))
    if profile in ('ru_football_shorts','uz_football_shorts') and card.visual:
        from .football_short_graphics import image
        if profile.startswith('uz_'):
            from .uz_football_facts import visual
            return image(card,path,data=card.visual if card.visual.get('source')==card.text else visual(card.text,card.title))
        return image(card,path)
    if profile in ('ru_football','uz_football') and card.visual:
        from .fact_graphics import image
        if profile.startswith('uz_'):
            from .uz_football_facts import visual
            return image(card,path,data=card.visual if card.visual.get('source')==card.text else visual(card.text,card.title))
        return image(card,path)
    if profile in ('uz_combat_shorts','ru_combat_shorts'):
        from .combat_graphics import portrait_card
        return portrait_card(card,path,language='ru' if profile.startswith('ru_') else 'uz')
    if profile.endswith('_shorts'):
        from .shorts_graphics import card_image as short_card
        return short_card(card,path,logos,language="uz" if profile.startswith("uz_") else "ru")
    if profile.startswith(('uz_combat','ru_combat')):
        from .combat_graphics import card_image as combat_card
        return combat_card(card,path,language='ru' if profile.startswith('ru_') else 'uz')
    logos=logos or {}
    if card.title=='РАЗБОР МАТЧА': return match_card(card,path,logos,profile)
    if card.title=='ПРОГНОЗ':return forecast_card(card,path,profile)
    if card.title in ('СМЕНА МАТЧА','ИТОГИ ВЫПУСКА'):return section_card(card,path,profile)
    label=card.title
    if profile in ('uz_football','uz_hockey'):
        from .uzbek import card_label
        label=card_label(card.title)
    forecast=card.title in ('ПРОГНОЗ','УСЛОВИЯ ПРОГНОЗА','ОЖИДАЕМЫЙ СЧЁТ')
    wide=card.title=='СОСТАВ КОМАНДЫ' and len(card.text)>85
    width=1000 if wide else 430
    maxheight=230 if wide else 320
    size=30 if wide else 28
    body=card.text
    measure=ImageDraw.Draw(Image.new('RGBA',(1,1)))
    if not wide:
        width=max(245,min(430,int(max([measure.textlength(s,font=font(size,True)) for s in body.splitlines()]+[measure.textlength(label,font=font(15,True))]))+74))
    dummy=ImageDraw.Draw(Image.new('RGBA',(width,maxheight)))
    while size>=18:
        ft=font(size,True);lines=wrap(dummy,body,ft,width-72)
        if len(lines)*(size+8)+67<=maxheight: break
        size-=1
    if len(lines)*(size+8)+67>maxheight:
        raise ValueError('Плашка слишком длинная. Сократите текст во вкладке «Речь и плашки».')
    height=max(100,65+len(lines)*(size+8))
    accent=(247,182,79,255) if card.title=='ПРОГНОЗ' else (72,211,216,255)
    im=panel(width,height,accent,profile);d=ImageDraw.Draw(im)
    d.text((42,29),label,font=font(15,True),fill=accent)
    for i,line in enumerate(lines): d.text((42,65+i*(size+8)),line,font=ft,fill='#f5faff')
    im.save(path)
    return (88,720-height-48) if wide else (28,28)


