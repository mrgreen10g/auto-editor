"""Deterministic, scalable desktop artwork; no network or font dependencies."""
import math
from PIL import Image,ImageDraw,ImageTk

def logo(size=256):
    n=256;im=Image.new('RGBA',(n,n));d=ImageDraw.Draw(im)
    mask=Image.new('L',(n,n));ImageDraw.Draw(mask).rounded_rectangle((8,8,248,248),radius=57,fill=255)
    for y in range(n):
        t=y/(n-1);d.line((0,y,n,y),fill=(int(240-40*t),int(177-50*t),int(105-24*t),255))
    im.putalpha(mask);d.polygon([(102,72),(102,184),(188,128)],fill='#FFF4E4')
    return im.resize((size,size),Image.Resampling.LANCZOS)

def install_icon(root):
    import sys
    if sys.platform=='win32':
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('AutoEditor.Desktop')
        except (AttributeError,OSError):pass
    root._app_icons=[ImageTk.PhotoImage(logo(n),master=root) for n in (16,32,48,128)]
    root.iconphoto(True,*root._app_icons)

def emblem(sport,size=(160,106)):
    im=Image.new('RGBA',(320,212));d=ImageDraw.Draw(im);c='#BA948F';fill='#694F5D';w=4
    if sport=='football':
        d.ellipse((75,20,245,190),outline=c,width=w)
        center=(160,105);pts=[(160+33*math.sin(i*2*math.pi/5),105-33*math.cos(i*2*math.pi/5)) for i in range(5)]
        d.polygon(pts,fill=fill,outline=c)
        for x,y in pts:
            a=math.atan2(y-105,x-160);q=(160+82*math.cos(a),105+82*math.sin(a));d.line((x,y,*q),fill=c,width=w)
        for i in range(5):
            a=-math.pi/2+i*2*math.pi/5;b=a+.28
            d.line((160+80*math.cos(b),105+80*math.sin(b),160+59*math.cos(a+.62),105+59*math.sin(a+.62),160+80*math.cos(a+.98),105+80*math.sin(a+.98)),fill=c,width=3)
    elif sport=='hockey':
        d.rounded_rectangle((63,77,257,153),radius=18,fill=fill,outline=c,width=w)
        d.ellipse((63,103,257,174),fill=fill,outline=c,width=w)
        d.rectangle((65,77,255,137),fill=fill)
        d.line((63,78,63,137),fill=c,width=w);d.line((257,78,257,137),fill=c,width=w)
        d.ellipse((63,39,257,117),fill='#493A47',outline=c,width=w)
        d.arc((78,54,242,104),0,180,fill=c,width=2)
    elif sport=='combat':
        for mirror in (False,True):
            g=Image.new('RGBA',(150,180));q=ImageDraw.Draw(g)
            q.rounded_rectangle((36,11,125,104),radius=36,fill=fill,outline=c,width=w)
            q.rounded_rectangle((16,61,65,123),radius=23,fill=fill,outline=c,width=w)
            q.rounded_rectangle((40,98,118,160),radius=12,fill=fill,outline=c,width=w)
            q.line((44,128,115,128),fill=c,width=3)
            g=g.rotate(-15 if mirror else 15,Image.Resampling.BICUBIC,expand=True)
            im.alpha_composite(g,(133 if mirror else 3,8))
    else:
        # Recognisable AK silhouette: stock, receiver, curved magazine, barrel.
        pts=[(21,90),(70,78),(83,92),(158,92),(172,82),(212,82),(212,88),(286,88),(286,97),(212,97),(201,110),(164,110),(157,128),(144,124),(143,112),(113,112),(101,144),(85,140),(93,110),(70,106),(26,125)]
        d.polygon(pts,fill=fill,outline=c);d.line(pts+[pts[0]],fill=c,width=3)
        d.line((158,111,160,143,173,165,190,156,177,139,174,111),fill=c,width=5)
        d.line((109,91,120,75,151,75,161,88),fill=c,width=3)
        d.line((257,87,257,73,266,73,266,87),fill=c,width=3)
    return im.resize(size,Image.Resampling.LANCZOS)

class SportBadge:
    def __init__(self,parent):
        import tkinter as tk
        from . import ui
        self.widget=tk.Label(parent,bg=ui.NAV,bd=0);self.widget.pack(fill='both',expand=True,padx=22,pady=4)
        self.key=None
    def set(self,profile):
        sport='football' if 'football' in profile else 'combat' if 'combat' in profile else 'cs' if '_cs' in profile else 'hockey'
        if sport==self.key:return
        self.key=sport;self.image=ImageTk.PhotoImage(emblem(sport),master=self.widget);self.widget.configure(image=self.image)

def rounded_styles(style,root):
    from . import ui
    root._skin_images=[]
    for name,color,hover,fg in [('TButton',ui.WHITE,'#735762',ui.INK),('Primary.TButton','#D99B66','#E8AC79','#352733'),('Nav.TButton',ui.NAV,'#674D5C',ui.INK),('ActiveNav.TButton','#A9675F','#B97A6A',ui.INK)]:
        images=[]
        for col in (color,hover,'#50434D'):
            im=Image.new('RGBA',(64,40));d=ImageDraw.Draw(im);d.rounded_rectangle((1,1,62,38),radius=10,fill=col,outline='#947078')
            photo=ImageTk.PhotoImage(im,master=root);images.append(photo);root._skin_images.append(photo)
        element='Warm'+name.replace('.','')
        style.element_create(element,'image',images[0],('disabled',images[2]),('pressed',images[1]),('active',images[1]),border=12,sticky='nsew')
        style.layout(name,[(element,{'sticky':'nsew','children':[('Button.focus',{'sticky':'nsew','children':[('Button.padding',{'sticky':'nsew','children':[('Button.label',{'sticky':'nsew'})]})]})]})])
        style.configure(name,foreground=fg,font=('Segoe UI',10,'bold'),padding=(12,8),anchor='center')
        style.map(name,foreground=[('disabled','#B19DAB'),('!disabled',fg)])
    for name in ('Nav.TButton','ActiveNav.TButton'):style.configure(name,padding=(16,13),anchor='w',font=('Segoe UI',11,'bold'))

class GradientShell:
    """One cached background, cropped behind header/footer widgets on resize."""
    def __init__(self,root,main,widgets):
        self.root=root;self.main=main;self.widgets=[main,*widgets];self.photos={};self.pending=None;self.elements=set()
        main.bind('<Configure>',self.schedule,add='+');root.after_idle(self.paint)
    def schedule(self,event=None):
        if self.pending:self.root.after_cancel(self.pending)
        self.pending=self.root.after(100,self.paint)
    def paint(self):
        from tkinter import ttk
        self.pending=None
        if not self.main.winfo_exists():return
        width,height=self.main.winfo_width(),self.main.winfo_height()
        if width<2 or height<2:return
        # Low-resolution smooth gradient scaled once, no animation/render load.
        im=Image.new('RGB',(100,80));pix=im.load()
        for y in range(80):
            for x in range(100):
                glow=math.exp(-((x-42)/38)**2-((y-3)/29)**2);rose=math.exp(-((x-90)/40)**2-((y-65)/40)**2)
                pix[x,y]=(int(72+58*glow+10*rose),int(54+31*glow),int(68+12*glow+5*rose))
        im=im.resize((width,height),Image.Resampling.BILINEAR);style=ttk.Style(self.root)
        widgets=[]
        def visit(w):
            if isinstance(w,(ttk.Frame,ttk.Label)):
                widgets.append(w)
                if w is not self.main:
                    for child in w.winfo_children():visit(child)
        for w in self.widgets:visit(w)
        for w in dict.fromkeys(widgets):
            if not w.winfo_ismapped():continue
            x=w.winfo_rootx()-self.main.winfo_rootx();y=w.winfo_rooty()-self.main.winfo_rooty();ww,hh=w.winfo_width(),w.winfo_height()
            photo=ImageTk.PhotoImage(im.crop((x,y,x+ww,y+hh)),master=self.root)
            key=str(w).replace('.','_');element='Sunset'+key
            if element not in self.elements:
                style.element_create(element,'image',photo,sticky='nsew',width=0,height=0);self.elements.add(element)
            else:
                self.root.tk.call(str(self.photos[key]),'configure','-width',ww,'-height',hh)
                self.root.tk.call(str(self.photos[key]),'copy',str(photo))
                continue
            self.photos[key]=photo
            base=w.cget('style') or ('TLabel' if isinstance(w,ttk.Label) else 'TFrame');name=key+'.'+base
            children=[('Label.padding',{'sticky':'nsew','children':[('Label.label',{'sticky':'nsew'})]})] if isinstance(w,ttk.Label) else []
            options={'sticky':'nsew'}
            if children:options['children']=children
            style.layout(name,[(element,options)]);w.configure(style=name)
