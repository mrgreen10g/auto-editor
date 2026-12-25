"""Bounded local placement pass. A missing face is never a reason to lose a card."""
from pathlib import Path
from .run_stats import timed
from .media import Cancelled

@timed('placement')
def track(plan,project,cancel,log):
    from .live_timeline import media_rows
    from .football_art import dimensions
    from .football_motion import active,position
    import numpy as np
    sides=[c for c in plan.cards if active(c,project.profile) and c.visual.get('layout')=='side']
    if not sides or not Path(project.host).is_file():return
    captures={};reads={};hits=set()
    try:
        import cv2
        from .football_faces import load_cascade,read_presenter_frame
        cascade=load_cascade(cv2)
        spans=[];cursor=0
        for row in media_rows(project,plan):
            end=cursor+row['end']-row['start']
            spans.append((cursor,end,row));cursor=end
        for c in sides[:64]:
            if cancel.is_set():raise Cancelled()
            if any(i.start<=c.start<i.end for i in plan.inserts):continue
            span=next(((a,b,m) for a,b,m in spans if a<=c.start<b),None)
            if not span:continue
            a,b,m=span
            if m.get('kind')=='disclaimer':continue
            path=m['path'];sec=m['start']+c.start-a
            if path not in captures:captures[path]=cv2.VideoCapture(path)
            cap=captures[path]
            if not cap.isOpened():continue
            key=(path,sec,m.get('rotation') or 0)
            if key not in reads:
                cap.set(cv2.CAP_PROP_POS_MSEC,1000*sec)
                def sample():
                    raw=read_presenter_frame(cv2,cap,m.get('rotation'))
                    if raw is None:return None
                    if abs(raw.shape[1]/raw.shape[0]-16/9)>.12:return None
                    small=cv2.resize(raw,(320,180),interpolation=cv2.INTER_AREA)
                    if project.settings.mirror_host:small=cv2.flip(small,1)
                    return small
                image=sample()
                if image is None:continue
                gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
                found=cascade.detectMultiScale(gray,1.15,5,minSize=(30,30)) if not cascade.empty() else []
                face=max(found,key=lambda row:row[2],default=None)
                flow=[0,0]
                if b-c.start>.35 and face is not None:
                    for _ in range(max(1,min(10,round(cap.get(cv2.CAP_PROP_FPS)*.25)))):cap.grab()
                    after=sample()
                    if after is not None:
                        x,y,w,h=map(int,face);mask=np.zeros_like(gray);mask[y:y+h,x:x+w]=255
                        pts=cv2.goodFeaturesToTrack(gray,36,.01,4,mask=mask)
                        if pts is not None:
                            xy,ok,err=cv2.calcOpticalFlowPyrLK(gray,cv2.cvtColor(after,cv2.COLOR_BGR2GRAY),pts,None)
                            good=(ok.ravel()>0)&(err.ravel()<20)
                            if good.sum()>=5:
                                shift=np.median((xy-pts)[good,0,:],axis=0)
                                flow=np.clip(np.rint(shift*1.6),-10,10).astype(int).tolist()
                drift=[0,0];last_gray=None;last_face=None
                # A second anchor measures the net shoulder/face displacement.
                # Never follow a different shot or extrapolate a fast gesture.
                offset=min(b-c.start-.12,c.end-c.start-.32,3.8)
                if face is not None and offset>1.0:
                    cap.set(cv2.CAP_PROP_POS_MSEC,1000*(sec+offset))
                    last=sample()
                    if last is not None:
                        last_gray=cv2.cvtColor(last,cv2.COLOR_BGR2GRAY)
                        candidates=cascade.detectMultiScale(last_gray,1.15,5,minSize=(30,30))
                        x,y,w,h=map(int,face)
                        for box in candidates:
                            x1,y1,w1,h1=map(int,box)
                            shift=np.array([x1-x+(w1-w)*.5,y1-y+(h1-h)*.5])
                            if .76<w1/w<1.28 and np.linalg.norm(shift)<36:
                                last_face=box
                                drift=np.clip(np.rint(shift*.64),-12,12).astype(int).tolist()
                                break
                reads[key]=(image,gray,face,flow,drift,last_gray,last_face)
            image,gray,face,flow,drift,last_gray,last_face=reads[key]
            v=c.visual;w,h=dimensions(v);xx,yy=position(c);x=round(xx/4)
            if face is not None:
                fx,fy,fw,fh=map(int,face);hits.add(key)
                # Protect the face before placing the text. Keep the requested side.
                boxes=[tuple(map(int,face))]
                if last_face is not None:boxes.append(tuple(map(int,last_face)))
                collision=any(x+10<u+r+5 and x+w//4-10>u-5 for u,_,r,_ in boxes)
                below=max(4*(y0+h0) for _,y0,_,h0 in boxes)
                yy=min(682-h,max(55,below+5 if collision else 4*fy+fh))
                v.update(anchor_y=yy,flow=flow,drift=drift)
                # The foreground mask cuts into the feathered light only.
                # Use detected shoulder pixels instead of covering text or making a black notch.
                if 60<fx+fw/2<260 and fw>=36:
                    fg=np.full(gray.shape,cv2.GC_PR_BGD,np.uint8)
                    fg[:,:10]=fg[:,-10:]=cv2.GC_BGD
                    fx0=max(10,fx-fw//2);fx1=min(310,fx+fw+fw//2)
                    fg[fy:,fx0:fx1]=cv2.GC_PR_FGD
                    fg[fy+fh//4:fy+fh*3//4,fx+fw//4:fx+fw*3//4]=cv2.GC_FGD
                    # GrabCut seeds k-means from OpenCV's thread-local RNG.
                    # Make the mask independent of earlier frames and cache hits.
                    cv2.setRNGSeed(0)
                    cv2.grabCut(image,fg,None,None,None,1,cv2.GC_INIT_WITH_MASK)
                    contours,_=cv2.findContours(fg%2,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
                    body=max(contours,key=cv2.contourArea,default=None)
                    if body is not None and 1200<cv2.contourArea(body)<36000:
                        v['silhouette']=[[int(i)*4-xx,int(j)*4-yy] for i,j in cv2.approxPolyDP(body,1.3,True)[:,0,:]]
            roi=gray[int(yy/4):int((yy+h)/4),x:x+w//4]
            if roi.size:
                level=roi.mean()
                if last_gray is not None:
                    finish=last_gray[int(yy/4):int((yy+h)/4),x:x+w//4]
                    if finish.size:level=.55*level+.45*finish.mean()
                v['light']=min(4,int(level//51))
                v['key_light']='right' if roi[:,roi.shape[1]//2:].mean()>level else 'left'
        if reads:log(f'Свет и положение плашек проверены по кадрам: {len(reads)}. Лицо найдено: {len(hits)}.')
    except Cancelled:raise
    except Exception as e:log('Привязка к кадру недоступна. Сохранены базовые позиции плашек. '+str(e))
    finally:
        for cap in captures.values():cap.release()
