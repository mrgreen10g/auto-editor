"""Clipboard snapshots preserve media boundaries and use the normal undo path."""
import copy,uuid
from .editing import validate_plan

def paste(plan,kind,item,start):
    p=copy.deepcopy(plan);v=copy.deepcopy(item)
    if kind not in ('card','insert'):raise ValueError('Копирование доступно для плашек и видео-вставок.')
    length=v.end-v.start;v.start=float(start);v.end=v.start+length
    if kind=='card':v.review_id=uuid.uuid4().hex;v.line=-1
    (p.cards if kind=='card' else p.inserts).append(v)
    validate_plan(p)
    return p
