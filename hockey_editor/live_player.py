"""Direct source decoding for the desktop timeline; no timeline MP4 encoder."""
import math, os, queue, threading, time, uuid, wave
from pathlib import Path
from PIL import Image, ImageDraw
from .preview import PreviewPlayer

class Frames:
    def __init__(self):self.readers={}
    def get(self,source,t):
        import av
        key=source['id'];t=max(0,min(t,source['length']-1/30))
        if key not in self.readers:
            if len(self.readers)>=6:
                _,old=self.readers.popitem();old['container'].close()
            container=av.open(source['file']);stream=container.streams.video[0];stream.thread_type='AUTO'
            self.readers[key]=dict(container=container,stream=stream,frames=iter(()),time=-1,image=None)
        r=self.readers[key]
        if t<r['time']-.02 or t>r['time']+1 or r['image'] is None:
            r['container'].seek(max(0,int(t/r['stream'].time_base)),stream=r['stream'],backward=True)
            r['frames']=r['container'].decode(r['stream']);r['time']=-1
        while r['time']<t-.02:
            f=next(r['frames'],None)
            if f is None:break
            r['time']=float(f.time or 0);r['image']=f.to_image()
        if r['image'] is None:raise ValueError('Не удалось декодировать исходник предпросмотра.')
        image=r['image'].copy().convert('RGBA')
        if source['alpha']:
            w=image.width//2;mask=image.crop((w,0,w*2,image.height)).convert('L')
            image=image.crop((0,0,w,image.height));image.putalpha(mask)
        return image
    def close(self):
        for r in self.readers.values():r['container'].close()
        self.readers.clear()

def pulse(t,spans,animate=True):
    for a,b in spans:
        if a<=t<b:
            e=min(.35,(b-a)/3)
            return (1-math.cos(math.pi*min(1,(t-a)/e,(b-t)/e)))/2 if animate else 1
    return 0

def zoom_at(scene,t):
    amount=0
    for a,b,c,d in scene['zoom']:
        weight=.42 if scene.get("football_camera") and b-a>=1.5 else 1
        if a<=t<=b:amount+=weight*(1-math.cos(math.pi*(t-a)/max(.001,b-a)))/2
        elif b<t<c:amount+=weight
        elif c<=t<=d:amount+=weight*(1+math.cos(math.pi*(t-c)/max(.001,d-c)))/2
    return 1+(scene['settings']['zoom_max']-1)*amount

def compose(scene,t,frames,defer_assets=False):
    size=scene['width']//2,scene['height']//2;s=scene['settings']
    host=next((r for r in scene['host'] if r['start']<=t<r['end']),scene['host'][-1])
    result=frames.get(scene['sources'][host['source']],host['source_in']+t-host['start']).resize(size)
    z=zoom_at(scene,t)
    if z>1:
        w,h=size;dx=w*(1-1/z)/2;dy=h*(1-1/z)/2
        if scene.get('football_camera'):
            from .football_motion import FOCUS_Y
            dy=h*(1-1/z)*FOCUS_Y
        result=result.crop((dx,dy,w-dx,dy+h/z)).resize(size,Image.Resampling.BILINEAR)
    amount=pulse(t,scene['panels'],s['transitions'])
    if amount:result.alpha_composite(result.copy(),(0,round(65*amount/2)))
    assets={}
    for row in scene['layers']:
        if not row['start']<=t<row['end']:continue
        source=scene['sources'][row['source']]
        local=row['source_in']+min(t,row['end']-row.get('hold',0)-1/30)-row['start']
        image=frames.get(source,local);a=row['group_start'];b=row['group_end'];elapsed=t-a
        short=scene['height']>scene['width'];game=row['kind']=='game';subscription=row.get('title')=='ПОДПИСКА'
        animate=s['transitions'] if game or short else s['animate_cards']
        edge=min((.35 if short else .20) if game else (.35 if short else .25),(b-a)/(4 if game else 3))
        alpha=min(1,(t-a)/edge if row['fade_in'] else 1,(b-t)/edge if row['fade_out'] else 1) if animate and not subscription else 1
        image.putalpha(image.getchannel('A').point(lambda v:round(v*max(0,alpha))))
        x,y=source['x']/2,source['y']/2;i=row['index']
        if not game and not short and not subscription:
            if s['wobble']:
                image=image.rotate(-.2*math.sin(2*math.pi*elapsed/4+i),resample=Image.Resampling.BICUBIC)
                x+=1.5*math.sin(2*math.pi*elapsed/3.7+i);y+=math.sin(2*math.pi*elapsed/4.3+i)
            if animate:y+=8*max(0,1-elapsed/edge)**2+8*max(0,1-(b-t)/edge)**2
        if defer_assets and row['kind']=='asset':assets[row['index']]=(image,round(x),round(y))
        else:result.alpha_composite(image,(round(x),round(y)))
    result=result.convert('RGB');result.info['asset_layers']=assets
    return result

def captions(image,t,events):
    from .graphics import font
    event=next((e for e in events if e['start']<=t<e['end']),None)
    if not event:return image
    image=image.copy();d=ImageDraw.Draw(image);sx=image.width/720;sy=image.height/1280
    measure=ImageDraw.Draw(Image.new('RGB',(1,1)));width=measure.textlength(event['text'],font=font(44,True))
    size=min(44,max(16,int(44*576/max(1,width))));ft=font(max(8,round(size*sx)),True)
    width=d.textlength(event['text'],font=ft);x=340*sx-width/2
    for i,word in enumerate(event['words']):
        d.text((x,1180*sy),word,anchor='lm',font=ft,fill='#ffc65b' if i==event['active'] else 'white',stroke_width=max(1,round(3*sx)),stroke_fill='#201914')
        x+=d.textlength(word+' ',font=ft)
    return image

class LivePlayer(PreviewPlayer):
    def load_scene(self,scene,position=0):
        self.stop();self.scene=scene;self.duration=scene['duration']
        self.audio=Path(scene['audio']['wav']);self.path=self.audio.parent
        self.seek(position)
    def seek(self,position,play=False):
        if not self.path or self.closed:return
        self.stop();self.position=max(0,min(float(position),max(0,self.duration-1/30)))
        self.base=self.position;self.playing=play;self.started=None;self.index=0;self.pending=None
        generation=self.generation;frames=queue.Queue(4);self.queue=frames
        scene=self.scene;position=self.position;speed=self.speed
        self.decode_cancel=threading.Event();cancel=self.decode_cancel
        def put(value):
            while generation==self.generation and not self.closed:
                try:frames.put(value,timeout=.1);return
                except queue.Full:pass
        def decode():
            reader=Frames();segment=None
            try:
                if play and os.name=='nt':
                    segment=self.audio.parent/('seek-'+uuid.uuid4().hex+'.wav')
                    with wave.open(str(self.audio),'rb') as src,wave.open(str(segment),'wb') as dst:
                        dst.setparams(src.getparams());src.setpos(min(src.getnframes(),round(position*src.getframerate())))
                        while generation==self.generation:
                            data=src.readframes(65536)
                            if not data:break
                            dst.writeframesraw(data)
                    if speed!=1:
                        from .media import run
                        fast=segment.with_name(segment.stem+'-fast.wav')
                        try:run(['-y','-i',segment,'-af',f'atempo={speed}','-c:a','pcm_s16le',fast],cancel)
                        finally:segment.unlink(missing_ok=True)
                        segment=fast
                n=0
                while generation==self.generation:
                    if play and self.started is not None:n=max(n,int((time.monotonic()-self.started)*15*speed))
                    t=position+n/15
                    if t>=scene['duration']:break
                    image=compose(scene,t,reader,defer_assets=True);image.info['timeline_time']=t
                    put(('frame',image,segment));n+=1
                    if not play:break
                put(('end',None,None))
                # winsound owns the file until playback stops, not until decoding ends.
                while segment and generation==self.generation and not self.closed:cancel.wait(.1)
            except Exception as e:put(('error',str(e),None))
            finally:
                reader.close()
                if segment:
                    try:segment.unlink(missing_ok=True)
                    except OSError:pass
        threading.Thread(target=decode,daemon=True).start();self.tick(generation)

    def tick(self,generation):
        if self.closed or generation!=self.generation:return
        if self.pending is None:
            try:self.pending=self.queue.get_nowait()
            except queue.Empty:pass
        if self.pending and self.pending[0]=='frame':
            self.index=round((self.pending[1].info['timeline_time']-self.base)*15)
        super().tick(generation)
