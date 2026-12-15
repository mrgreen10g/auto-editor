"""Small domain language model. Work on search keys, never overwrite the audio record."""
from functools import lru_cache
import math
import re
from .uzbek import norm
from .uz_language_data import WORDS,PAIRS,ALIASES

_TOKEN = re.compile(r"[a-z]+(?:'[a-z]+)*|\d+|[.!?\n]")
_CONTENT = set("""ochko ochkolar hisobida durang qarshi bosim hujum hujumga hujumda
hujumlar hujumlarda himoyada himoyani himoya himoyaviy o'tkazdi o'tkazgan
to'pni saqladi bo'sh hudud hududlar ochiq ochiladi ochilishi mezbonlar mehmonlar
darvozasini daxlsiz safarda jadvalida g'alaba mag'lubiyat pressing erta""".split())


def affinity(a,b):
    # Positive normalized bigram association, discounted for rare observations.
    count = PAIRS.get((a,b),0)
    if not count:
        return 0.
    return count/math.sqrt(WORDS[a]*WORDS[b])*count/(count+3)


@lru_cache(maxsize=2048)
def search_text(text):
    """Use recurring recognizer spellings or a supported immediate neighbour."""
    s=norm(text)
    tokens=list(_TOKEN.finditer(s))
    for i in reversed(range(len(tokens))):
        token=tokens[i]
        candidate=ALIASES.get(token[0])
        if not candidate:
            continue
        word,docs=candidate
        left=tokens[i-1][0] if i else ''
        right=tokens[i+1][0] if i+1<len(tokens) else ''
        support=affinity(left,word)+affinity(word,right)
        if docs>=2 or support>.025:
            s=s[:token.start()]+word+s[token.end():]
    return s


def weight(text):
    """For preselection only. Values and team ownership never come from priors."""
    tokens=_TOKEN.findall(search_text(text))
    return min(2.,sum(affinity(a,b) for a,b in zip(tokens,tokens[1:])
                      if a in _CONTENT or b in _CONTENT)*4)


def hints(script,prior,limit=105):
    """Choose repeated, verbatim football bigrams in this episode for Whisper."""
    words=_TOKEN.findall(norm(script))
    pairs=set(zip(words,words[1:]))
    seen=set(_TOKEN.findall(norm(prior)))
    chosen=[]
    for a,b in sorted(pairs,key=lambda k:(-affinity(*k),k)):
        if not ({a,b}&_CONTENT) or {a,b}<=seen or not affinity(a,b):
            continue
        if a in ('va','lekin','yoki','ham','bu','ta') or b in ('va','lekin','yoki','ham','bu','ta'):
            continue
        phrase=a+' '+b
        if len(', '.join(chosen+[phrase]))>limit:
            continue
        chosen.append(phrase)
        seen.update((a,b))
    return ', '.join(chosen).replace("'","‘")
