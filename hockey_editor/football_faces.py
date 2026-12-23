"""Small CPU detectors for the presenter. Use bytes even in a Unicode install path."""
import hashlib
from pathlib import Path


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
