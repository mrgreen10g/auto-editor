"""Local model catalogue and conservative CPU resource budgeting."""
import os
from . import preferences

MODELS={
 'off':dict(label='Без ИИ',file='',repo='',sha='off',disk=0,ram=0),
 'small':dict(label='Qwen3 1.7B · экономный',file='Qwen3-1.7B-Q4_K_M.gguf',repo='ggml-org/Qwen3-1.7B-GGUF',sha='d2387ca2dbfee2ffabce7120d3770dadca0b293052bc2f0e138fdc940d9bc7b5',disk=3,ram=3),
 'balanced':dict(label='Qwen3 4B · сбалансированный',file='Qwen3-4B-Q4_K_M.gguf',repo='Qwen/Qwen3-4B-GGUF',sha='7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5',disk=6,ram=6),
 'quality':dict(label='Qwen3 8B · повышенное качество',file='Qwen3-8B-Q4_K_M.gguf',repo='Qwen/Qwen3-8B-GGUF',sha='d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785',disk=12,ram=10),
}

def free_memory():
    if os.name!='nt':return None
    import ctypes
    class Memory(ctypes.Structure):
        _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong)]+[(n,ctypes.c_ulonglong) for n in ('total','available','page_total','page_available','virtual_total','virtual_available','extended')]
    m=Memory();m.length=ctypes.sizeof(m)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):return m.available
    return None


FOOTBALL_MODES={'fast':'Быстрый · до 4 минут','extended':'Расширенный · до 8 минут',
                'deep':'Подробный · до 15 минут','auto':'Автоматический · по длине выпуска'}


def configuration():
    value=preferences.read().get('local_ai',{})
    if not isinstance(value,dict):value={}
    model=value.get('model','small')
    if model not in MODELS:model='small'
    def number(key,default,lo,hi):
        try:return max(lo,min(hi,int(value.get(key,default))))
        except (ValueError,TypeError):return default
    cpus=os.cpu_count() or 2
    mode=value.get('football_mode','fast')
    if not isinstance(mode,str) or mode not in FOOTBALL_MODES:mode='fast'
    return dict(model=model,football_mode=mode,threads=number('threads',max(1,min(16,cpus//2)),1,max(1,min(32,cpus))),
                context=number('context',4096,2048,8192),tasks=number('tasks',40,1,200),seconds=number('seconds',600,30,3600))

def model_spec(config=None):return MODELS[(config or configuration())['model']]

def recommendation(free_bytes,cpus=None):
    cpus=cpus or os.cpu_count() or 2
    if free_bytes is None:return 'small'
    if free_bytes>=16*1024**3 and cpus>=8:return 'quality'
    if free_bytes>=8*1024**3 and cpus>=4:return 'balanced'
    return 'small'

def save(config):
    if config.get('model') not in MODELS:raise ValueError('Выберите модель из списка.')
    data=preferences.read();data['local_ai']=config;preferences.write(data)
