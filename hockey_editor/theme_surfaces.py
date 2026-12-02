"""Shared surfaces for existing and newly opened Tk/ttk windows.

Buttons retain native ttk behaviour; only their image element is replaced.
Opaque corners are painted from the parent, including the header gradient.
"""
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageDraw, ImageTk

class Surfaces:
    def __init__(self, root):
        self.root=root; self.pending=None; self.buttons={}; self.serial=0
        root.bind_all('<Map>',self.schedule,add='+')
        root.bind_all('<Configure>',self.schedule,add='+')

    def schedule(self,event=None):
        if self.pending is None:self.pending=self.root.after_idle(self.refresh)

    def surface(self,w):
        from . import ui
        if w is None or isinstance(w,(tk.Tk,tk.Toplevel)):return ui.BG
        if getattr(w,'_surface_role',None):return getattr(ui,w._surface_role)
        if isinstance(w,ttk.Widget):
            base=getattr(w,'_surface_base',str(w.cget('style')))
            if base.startswith('Card'):return ui.WHITE
        elif 'background' in w.keys():
            return w.cget('background')
        return self.surface(w.master)

    def refresh(self):
        from . import ui
        if self.pending:
            self.root.after_cancel(self.pending);self.pending=None
        style=ttk.Style(self.root)
        def visit(w):
            try:
                self.apply(w,style)
                for c in w.winfo_children():visit(c)
            except tk.TclError:pass # a dialog may close during an idle callback
        visit(self.root)
        for key in list(self.buttons):
            if not self.buttons[key][0].winfo_exists():del self.buttons[key]

    def apply(self,w,style):
        from . import ui
        if isinstance(w,(tk.Tk,tk.Toplevel)):
            if w.cget('background')!=ui.BG:w.configure(background=ui.BG)
            return
        if isinstance(w,ttk.Widget):
            # Explicit widget colours override ttk styles (e.g. the 16:9 badge).
            if 'foreground' in w.keys():
                value=str(w.cget('foreground'))
                if not hasattr(w,'_foreground_role'):
                    w._foreground_role=next((role for palette in ui.PALETTES.values() for role,col in palette.items() if col.lower()==value.lower()),None)
                if w._foreground_role:
                    target=getattr(ui,w._foreground_role)
                    if value!=target:w.configure(foreground=target)
            current=str(w.cget('style'))
            if not hasattr(w,'_surface_base'):w._surface_base=current or w.winfo_class()
            # Application code changes active navigation styles after creation.
            if current and not current.startswith('Surface') and not getattr(w,'_gradient_surface',False):w._surface_base=current
            base=w._surface_base
            if getattr(w,'_gradient_surface',False):
                style.configure(current,foreground=ui.MUTED if 'Muted' in base else ui.INK)
                return
            if isinstance(w,ttk.Button):self.button(w,style,base);return
            if isinstance(w,(ttk.Frame,ttk.Label,ttk.Checkbutton,ttk.Radiobutton,ttk.Labelframe,ttk.Panedwindow)):
                bg=ui.WHITE if base.startswith('Card') else self.surface(w.master)
                name='Surface'+str(w).replace('.','_')+'.'+base
                fg=ui.MUTED if 'Muted' in base else ui.INK
                style.configure(name,background=bg,foreground=fg)
                if isinstance(w,(ttk.Checkbutton,ttk.Radiobutton)):
                    style.map(name,background=[('active',bg),('!active',bg)],foreground=[('!disabled',fg)])
                if current!=name:w.configure(style=name)
            if isinstance(w,ttk.Treeview):
                w.tag_configure('stripe',background=ui.BG)
                w.tag_configure('check',background=ui.PALE,foreground=ui.INK)
            return
        keys=w.keys()
        if not hasattr(w,'_surface_roles'):
            roles={}
            for option in ('background','foreground','activebackground','activeforeground','insertbackground','selectbackground','selectforeground','highlightbackground'):
                if option not in keys:continue
                value=str(w.cget(option)).lower()
                for palette in ui.PALETTES.values():
                    for role,col in palette.items():
                        if value==col.lower():roles[option]=role;break
                    if option in roles:break
            if isinstance(w,(tk.Frame,tk.Label,tk.Checkbutton,tk.Button,tk.Menu)):
                roles.setdefault('background','inherit')
                if 'foreground' in keys:roles.setdefault('foreground','INK')
            if isinstance(w,(tk.Text,tk.Entry,tk.Listbox)):
                roles.update(background='WHITE',foreground='INK',selectbackground='PALE',selectforeground='INK')
                if 'insertbackground' in keys:roles['insertbackground']='INK'
            w._surface_roles=roles
            if roles.get('background') not in (None,'inherit'):w._surface_role=roles['background']
        changes={k:(self.surface(w.master) if v=='inherit' else getattr(ui,v)) for k,v in w._surface_roles.items()}
        changes={k:v for k,v in changes.items() if str(w.cget(k)).lower()!=v.lower()}
        if changes:w.configure(**changes)

    def button(self,w,style,base):
        from . import ui
        width=max(2,w.winfo_width());height=max(2,w.winfo_height())
        if width<3 or height<3:return
        bg=self.surface(w.master);shell=getattr(self.root,'_gradient_shell',None)
        backdrop=None
        if shell and hasattr(shell,'background') and getattr(w.master,'_gradient_surface',False):
            x=w.winfo_rootx()-shell.main.winfo_rootx();y=w.winfo_rooty()-shell.main.winfo_rooty()
            backdrop=shell.background.crop((x,y,x+width,y+height))
        signature=(width,height,base,ui.ACTIVE_THEME,bg,backdrop.tobytes() if backdrop else None)
        key=str(w);old=self.buttons.get(key)
        if old and old[1]==signature:return
        name='Surface'+key.replace('.','_')+'.'+base
        color=ui.WHITE;fg=ui.INK
        if 'Primary' in base:color='#D99B66' if ui.ACTIVE_THEME=='dark' else '#B65B39';fg='#352733' if ui.ACTIVE_THEME=='dark' else '#FFF8F0'
        elif 'ActiveNav' in base:color=ui.PALE
        elif 'Nav' in base:color=ui.NAV
        photos=[]
        for state in ('normal','active','disabled','focus'):
            im=backdrop.copy() if backdrop else Image.new('RGB',(width,height),bg)
            d=ImageDraw.Draw(im)
            fill=ui.PALE if state=='active' else color
            d.rounded_rectangle((1,1,width-2,height-2),radius=min(10,(height-2)//2),fill=fill,outline=ui.TEAL if state=='focus' else ui.LINE,width=2 if state=='focus' else 1)
            if getattr(w,'_theme_switch',False):
                im=backdrop.copy() if backdrop else Image.new('RGB',(width,height),bg)
                d=ImageDraw.Draw(im);cx,cy=width//2,height//2;radius=min(14,height//2-2)
                box=(cx-radius,cy-radius,cx+radius,cy+radius)
                d.ellipse(box,fill='#FFF1DF');d.pieslice(box,90,270,fill='#483644')
                d.ellipse(box,outline=ui.TEAL if state in ('focus','active') else ui.LINE,width=2)
            photos.append(ImageTk.PhotoImage(im,master=self.root))
        if old:
            for target,source in zip(old[2],photos):
                self.root.tk.call(str(target),'configure','-width',width,'-height',height)
                self.root.tk.call(str(target),'copy',str(source))
            photos=old[2];element=old[3]
        else:
            self.serial+=1;element='SurfaceButton'+str(self.serial)
            style.element_create(element,'image',photos[0],('disabled',photos[2]),('pressed',photos[1]),('active',photos[1]),('focus',photos[3]),width=0,height=0,sticky='nsew')
        style.layout(name,[(element,{'sticky':'nsew','children':[('Button.padding',{'sticky':'nsew','children':[('Button.label',{'sticky':'nsew'})]})]})])
        style.configure(name,foreground=fg,background=bg)
        style.map(name,foreground=[('disabled',ui.MUTED),('!disabled',fg)])
        self.buttons[key]=(w,signature,photos,element)
        if str(w.cget('style'))!=name:w.configure(style=name)


def theme_switch(parent,app):
    from . import ui
    button=ttk.Button(parent,text='',width=2,command=lambda:toggle(app),cursor='hand2')
    button.pack(side='left',padx=(10,0))
    ui.Tooltip(button,'Сменить тему: тёмная / Персиковый свет')
    # Use a compact round image, with both halves visible in either theme.
    button._theme_switch=True
    return button


def toggle(app):
    from . import ui,preferences
    name='peach' if ui.ACTIVE_THEME=='dark' else 'dark'
    data=preferences.read();data['interface_theme']=name;preferences.write(data)
    ui.theme(app.root,name)
    app.sport_badge.set(app.project.profile)
    app.gradient_shell.paint()
