"""Stage one: a reusable video bed and export-generated live card artwork.

The bed key deliberately excludes text cards/logos. It includes all actual
video/audio inputs and settings. No client-supplied path is served.
"""
import base64,copy,hashlib,json
from dataclasses import asdict
from pathlib import Path
from .live_cards import base_key,base_plan
from .mini_server import RemoteError


def identity(path):
    if not path:return None
    p=Path(path)
    try:
        s=p.stat()
        with p.open('rb') as f:
            sample=f.read(4096)
            if s.st_size>4096:f.seek(max(4096,s.st_size-4096));sample+=f.read(4096)
        return [str(p.resolve()),s.st_size,s.st_mtime_ns,hashlib.sha256(sample).hexdigest()]
    except OSError:return [str(p),'missing']


def key(project,plan):
    paths=set(project.host_paths()+[project.music])
    paths.update(m['path'] for m in plan.media)
    paths.update(v.path for v in plan.inserts)
    paths.update(c.asset for c in plan.cards if c.asset)
    settings=asdict(project.settings)
    # Animation of text is evaluated live; transitions also affect video.
    settings.pop('animate_cards',None)
    content=['live-bed-v3-safe-voice',project.profile,settings,base_key(plan,project),[identity(p) for p in sorted(paths)]]
    return hashlib.sha256(json.dumps(content,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def scene(bridge,data):
    bridge.check_revision(data);app=bridge.app
    if not app.plan:raise RemoteError('Сначала определите тайминги.')
    from .live_timeline import service
    prep=service(app);key=prep.request(app.project,app.plan,retry=bool(data.get('retry')))
    job=prep.status(key)
    if job['status']!='ready':return dict(key=key,status=job['status'],message=job.get('message',''))
    result=copy.deepcopy(job['scene']);result['key']=key;result['status']='ready'
    for value in result['sources'].values():
        value.pop('file',None);value.pop('wav',None)
    result['audio'].pop('file',None);result['audio'].pop('wav',None)
    from .timeline import game_transitions
    result['games']=list({(v['group_start'],v['group_end']) for v in result['layers'] if v['kind']=='game'})
    from .football_motion import styled,normalize_pair
    def public(c):
        row=asdict(normalize_pair(styled(c,app.project),app.plan.cards))
        row['visual'].pop('logos',None)
        return row
    result['cards']=[dict(id=f'card:{i}',index=i,**public(c)) for i,c in enumerate(app.plan.cards)
                     if not c.asset and c.title not in ('АРХИВНЫЕ КАДРЫ','КАДРЫ МАТЧА')]
    return result


def source(bridge,data):
    bridge.check_revision(data)
    from .live_timeline import service,request_key
    app=bridge.app
    if not app.plan:raise RemoteError('Нет монтажной дорожки.',404)
    key=request_key(app.project,app.plan)
    if data.get('key')!=key:raise RemoteError('Монтаж изменился. Обновите предпросмотр.',409)
    job=service(app).status(key)
    if job['status']!='ready':raise RemoteError('Исходники ещё готовятся.',409)
    scene=job['scene'];ident=data.get('id')
    value=scene['audio'] if ident==scene['audio']['id'] else scene['sources'].get(ident)
    if not value:raise RemoteError('Источник не принадлежит монтажной дорожке.',404)
    path=Path(value['file']);st=path.stat()
    return dict(file=str(path),identity=[st.st_size,st.st_mtime_ns],mime='audio/mp4' if path.suffix=='.m4a' else 'video/mp4')


def artwork(bridge,data):
    bridge.check_revision(data);app=bridge.app
    try:
        kind,index=str(data['id']).split(':');index=int(index)
        if kind!='card' or index<0:raise ValueError()
        c=copy.deepcopy(app.plan.cards[index])
    except (ValueError,IndexError,AttributeError):raise RemoteError('Плашка не найдена.',404) from None
    if c.asset:raise RemoteError('Этот элемент относится к видеослою.')
    # A draft text preview never mutates the project. Geometry stays in the
    # manifest, so drag/scale requires neither PNG generation nor a request.
    if 'text' in data:
        c.text=str(data['text']).strip()
        if not c.text or len(c.text)>4000:raise RemoteError('Введите текст до 4000 символов.')
    c.offset_x=c.offset_y=0;c.scale=1
    from .football_motion import RENDER_VERSION,styled,normalize_pair,timing
    c=normalize_pair(styled(c,app.project),app.plan.cards)
    digest=hashlib.sha256(json.dumps([RENDER_VERSION,c.title,c.text,c.fixture,c.visual,app.project.profile,
        {k:identity(v) for k,v in app.project.team_logos.items()}],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    cache=Path(app.cache_path())/'mobile-live-art';cache.mkdir(parents=True,exist_ok=True)
    path=cache/(digest+'.png');meta=cache/(digest+'.json')
    from .graphics import card_image
    from PIL import Image
    if not path.exists() or not meta.exists():
        from .football_motion import active,sheet,position
        motion=active(c,app.project.profile)
        if motion:width,height=sheet(c,path);x,y=position(c)
        else:
            x,y=card_image(c,path,app.project.team_logos,app.project.profile)
            with Image.open(path) as im:width,height=im.size
        meta.write_text(json.dumps(dict(x=x,y=y,width=width,height=height,motion=motion)))
    result=json.loads(meta.read_text())
    return dict(**result,seed=timing(c)[-1],layout=c.visual.get('layout'),drift=c.visual.get('drift',[0,0]),image=base64.b64encode(path.read_bytes()).decode())


def prepare(bridge,data):
    app=bridge.app
    if not app.plan:raise RemoteError('Сначала определите тайминги.')
    digest=key(app.project,app.plan)
    from .mini_preview import snapshot
    from .timeline import Card
    marker=Card(0,app.plan.duration,'','Предпросмотр',review_id='__mobile_preview__')
    spec=snapshot(app.project,app.plan,app.index,dict(id=marker.review_id),marker,
                  dict(start=0,end=app.plan.duration,timeline=True))
    spec['plan']=base_plan(spec['plan'])
    spec['live_key']=digest
    return spec,digest
