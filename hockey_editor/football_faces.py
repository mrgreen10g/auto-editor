"""Small CPU detectors for the presenter. Use bytes even in a Unicode install path."""
import hashlib
from pathlib import Path


def read_presenter_frame(cv2,cap,rotation):
    """Match FFmpeg's display transform followed by the editor's extra turn.

    OpenCV can return either coded or already oriented pixels. Its FFmpeg
    backend reports the display correction in clockwise degrees, whereas
    the project's rotation is measured on the already displayed video.
    """
    import numpy as np
    ok,raw=cap.read()
    if not ok or raw is None:return None
    angle=int(rotation or 0)
    if not cap.get(cv2.CAP_PROP_ORIENTATION_AUTO):
        turn=cap.get(cv2.CAP_PROP_ORIENTATION_META)
        if turn in (-270,-180,-90,90,180,270):angle+=int(turn)
    return np.rot90(raw,-(angle//90)%4)


def load_cascade(cv2):
    detector=cv2.CascadeClassifier()
    path=Path(cv2.data.haarcascades)/'haarcascade_frontalface_default.xml'
    try:
        # OpenCV's filename reader can fail silently on Windows.
        storage=cv2.FileStorage(path.read_text(encoding='utf-8'),cv2.FILE_STORAGE_MEMORY|cv2.FILE_STORAGE_READ)
        try:
            detector.read(storage.getFirstTopLevelNode())
        finally:
            storage.release()
    except (OSError,ValueError,cv2.error):
        return cv2.CascadeClassifier()
    return detector


def load_yunet(cv2):
    import numpy as np
    path=Path(__file__).with_name('face_data')/'face_detection_yunet_2023mar.onnx'
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!='8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4':
        raise ValueError('Повреждена модель YuNet.')
    return cv2.FaceDetectorYN.create('onnx',np.frombuffer(data,dtype=np.uint8),
                                     np.empty(0,np.uint8),(512,288),.90,.3)


def neural_face(cv2,model,source):
    """Match the 256x144 coordinate system used by the shot safety rules."""
    image=cv2.resize(source,(512,288),interpolation=cv2.INTER_AREA)
    _,boxes=model.detect(image)
    if boxes is None:return None
    faces=[row for row in boxes if row[2]>=32 and row[3]>=40 and row[-1]>=.90]
    if len(faces)!=1:return None
    return tuple(round(float(x)/2) for x in faces[0][:4])
