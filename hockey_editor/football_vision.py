"""Small, time-aligned observations for the local football editor.

Only measurements are handed to the text model. The first and last samples
stay inside the same piece of source media, even after a ripple delete.
"""
import hashlib
import json
import time
from pathlib import Path
from .media import Cancelled
from .processing_cache import read_json,write_json


def sample_times(project,plan):
    from .live_timeline import media_rows
    spans=[]
    start=0.
    for row in media_rows(project,plan):
        end=start+row["end"]-row["start"]
        spans.append((start,end,row))
        start=end
    for i,line in enumerate(plan.lines):
        if not line.recognized.strip() or line.end-line.start<.35:continue
        point=line.start+min(.42,(line.end-line.start)*.32)
        for a,b,row in spans:
            if a<=point<b and row.get("kind")!="disclaimer":
                ts=row["start"]+point-a
                dt=min(.32,line.end-point-.02,b-point-.02)
                yield i,row["path"],round(ts,3),round(max(0,dt),3),row.get("rotation") or 0
                break


def observe(project,plan,folder,cancel,log,ids=None,deadline=float('inf')):
    import cv2
    import numpy as np
    from .host_media import identity
    samples=[r for r in sample_times(project,plan) if ids is None or r[0] in ids]
    if not samples:return {}
    files={path:identity(path) for _,path,*_ in samples}
    key=hashlib.sha256(json.dumps([files,samples,project.settings.mirror_host],sort_keys=True).encode()).hexdigest()
    target=Path(folder)/("vision-v1-"+key+".json")
    cached=read_json(target)
    if isinstance(cached,dict) and cached and all(k.isdigit() and isinstance(v,dict) for k,v in cached.items()):
        return {int(k):v for k,v in cached.items()}
    cascade=cv2.CascadeClassifier(str(Path(cv2.data.haarcascades)/"haarcascade_frontalface_default.xml"))
    observations={}
    cap=None;current=None
    try:
        for i,path,ts,dt,rotation in samples:
            if cancel.is_set():raise Cancelled("Отменено.")
            if time.monotonic()>=deadline:return observations
            if current!=path:
                if cap is not None:cap.release()
                cap=cv2.VideoCapture(path);current=path
            if not cap.isOpened():continue
            def decode():
                ok,raw=cap.read()
                if not ok:return None
                raw=np.rot90(raw,-int(rotation)//90)
                if project.settings.mirror_host:raw=cv2.flip(raw,1)
                return cv2.cvtColor(cv2.resize(raw,(256,144),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
            if not cap.set(cv2.CAP_PROP_POS_MSEC,ts*1000):continue
            first=decode()
            if first is None:continue
            faces=cascade.detectMultiScale(first,1.15,5,minSize=(23,23)) if not cascade.empty() else []
            face=max(faces,key=lambda v:v[2],default=None)
            framing="unknown"
            left="clear"
            if face is not None:
                x,y,w,h=map(int,face)
                framing="tight" if h>78 or y<6 or x<15 or x+w>241 else "medium"
                if x<99:left="occupied"
            delta=0
            if dt>=.14:
                for _ in range(max(0,min(18,round(dt*cap.get(cv2.CAP_PROP_FPS)))-1)):cap.grab()
                last=decode()
                if last is not None:delta=float(cv2.absdiff(first,last).mean())
            observations[i]=dict(frame=framing,left=left,
                movement="cut" if delta>42 else "high" if delta>12 else "low",
                light="dark" if float(first[:,:98].mean())<92 else "bright")
    finally:
        if cap is not None:cap.release()
    if observations:
        try:write_json(target,observations)
        except OSError:pass
    return observations
