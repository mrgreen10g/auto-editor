"""Small, time-aligned observations for the local football editor.

Only measurements are handed to the text model. The first and last samples
stay inside the same piece of source media, even after a ripple delete.
"""
import hashlib
import json
import time
from pathlib import Path
from .media import Cancelled
from .football_faces import load_cascade,load_yunet,neural_face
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


def measure_face(cv2,cascade,small,source,deadline):
    """Retry a miss on the same decoded frame. Return 256x144 coordinates."""
    if cascade.empty():return None
    faces=cascade.detectMultiScale(small,1.15,5,minSize=(23,23))
    if len(faces):return max(faces,key=lambda v:v[2])
    if time.monotonic()>=deadline or source.shape[1]<384:return None
    gray=cv2.cvtColor(cv2.resize(source,(512,288),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
    faces=cascade.detectMultiScale(cv2.equalizeHist(gray),1.1,6,minSize=(40,40))
    if len(faces):
        face=max(faces,key=lambda v:v[2])
        return tuple(round(int(v)/2) for v in face)
    return None


def observe(project,plan,folder,cancel,log,ids=None,deadline=float('inf')):
    import cv2
    import numpy as np
    from .host_media import identity
    samples=[r for r in sample_times(project,plan) if ids is None or r[0] in ids]
    if not samples:return {}
    files={path:identity(path) for _,path,*_ in samples}
    key=hashlib.sha256(json.dumps([files,samples,project.settings.mirror_host],sort_keys=True).encode()).hexdigest()
    target=Path(folder)/("vision-v3-"+key+".json")
    cached=read_json(target)
    if (isinstance(cached,dict) and cached and set(cached)=={str(r[0]) for r in samples}
            and all(isinstance(v,dict) for v in cached.values())):
        return {int(k):v for k,v in cached.items()}
    cascade=load_cascade(cv2)
    if cascade.empty():log('ИИ · Основной детектор лица недоступен. Использую YuNet.')
    backup=None
    unavailable=False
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
                return raw
            def reduced(raw):
                return cv2.cvtColor(cv2.resize(raw,(256,144),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
            if not cap.set(cv2.CAP_PROP_POS_MSEC,ts*1000):continue
            raw=decode()
            if raw is None:continue
            first=reduced(raw)
            face=measure_face(cv2,cascade,first,raw,deadline)
            rescued=False
            if face is None and not unavailable and time.monotonic()<deadline:
                try:
                    if backup is None:backup=load_yunet(cv2)
                    face=neural_face(cv2,backup,raw)
                    rescued=face is not None
                except (cv2.error,OSError,ValueError,AttributeError):
                    unavailable=True
                    log('ИИ · Резервный детектор YuNet недоступен. Защита кадра включена.')
            del raw
            framing="unknown"
            left="unknown" if face is None else "clear"
            if face is not None:
                x,y,w,h=map(int,face)
                framing="tight" if h>78 or y<6 or x<15 or x+w>241 or y+h>144 else "medium"
                if x<99:left="occupied"
            delta=0
            if dt>=.14:
                for _ in range(max(0,min(18,round(dt*cap.get(cv2.CAP_PROP_FPS)))-1)):cap.grab()
                last=decode()
                if last is not None:delta=float(cv2.absdiff(first,reduced(last)).mean())
                del last
            observations[i]=dict(frame=framing,left=left,
                movement="cut" if delta>42 else "high" if delta>12 else "low",
                light="dark" if float(first[:,:98].mean())<92 else "bright")
            if rescued:observations[i]['detector']='yunet'
    finally:
        if cap is not None:cap.release()
    if observations and len(observations)==len(samples) and not unavailable:
        # Avoid making an all-miss detector/decoder failure permanent.
        if all(o['frame']=='unknown' for o in observations.values()):
            log('ИИ · Лицо не найдено ни в одном кадре. При следующем анализе повторю проверку.')
            return observations
        try:write_json(target,observations)
        except OSError:pass
    return observations
