"""Train the lightweight Uzbek football lexicon on LOCAL, paired examples.

Usage: python scripts/train_uz_language.py pairs.json output.py
Input is a UTF-8 array of {script: text, recognized: text}, one pair per
training episode. Keep validation episodes out. Use --adapt only for
screened training clips (split=train) with independent fixture evidence.
Join separate clips with a newline so no phrase crosses a cut. No arbitrary strings, club
names, quotes, counts of goals or audio can leave the allowlist below.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hockey_editor.uzbek import norm

VOCAB = set("""gol gollar gollarni golga goldan g'alaba g'alabasi mag'lub mag'lubiyat
durang hisob hisobida hisobni hisobga urdi urgan uradi urish kiritdi ochko ochkolar
o'rin o'rinda uyda uyida safar safarda maydon maydonida maydonda mezbonlar mehmonlar
jamoa jamoalar jamoaning jamoalarining jamoani jamoalarning jamoada ikkala raqib
raqibga raqibning oldinga to'p to'pni to'pga temp o'yin o'yini o'yinda o'yinni
o'ynaydi uchrashuv uchrashuvni uchrashuvda qarshi bosim hujum hujumga hujumda
hujumlar hujumlarda himoya himoyada himoyani himoyaviy chiziq tezkor tezlik
standart vaziyat vaziyatlar qanot markaz pressing ochiq ochiladi jarima darvoza
darvozasini daxlsiz saqladi o'tkazdi o'tkazgan o'tkazib yubordi imkoniyat
imkoniyatlar xavfli zarba penalti burchak daqiqa maydoniga mavsum turnir
jadvali jadvalida turdan keyin natija natijalar o'zaro oxirgi so'nggi kuchli
ustunlik muhim kurash bo'sh hudud hududlar zona joy erta chiqqan chiqadi
sababli tanlov tanlovim tanlovimiz taxmin prognoz futbol chempionat chempionati
chempionatida ligada liga ligasi liga tahlil qilamiz bugun uchrashuvi
tez birinchi ikkinchi ochilish ochilishi o'tkazadi bo'lishi mumkin ehtimol
shart agar ham lekin va uchun bilan bu juda o'z ta""".split())

# Candidate spellings are bounded. Require evidence in the training speech
# AND the corresponding written lexicon before activating any mapping.
CANDIDATES = {"go'l":'gol',"go'llar":'gollar','jamola':'jamoalar','jamolani':'jamoani',
              'durrang':'durang','achko':'ochko','achqa':'ochko',
              'achqo':'ochko','achqilar':'ochkolar','xisobida':'hisobida',
              "o'tqazdi":"o'tkazdi","o'tqazgan":"o'tkazgan","o'tqazib":"o'tkazib",
              'uchrashu':'uchrashuv','uchrashuvdi':'uchrashuvni','uchrashuvki':'uchrashuvni',
              'hujim':'hujum','xujum':'hujum','ximoya':'himoya','hamoida':'himoyada',
              'shimpionatida':'chempionatida','chimpionatida':'chempionatida',
              'tanloyimiz':'tanlovimiz',"tanlo'yimiz":'tanlovimiz','tanloyim':'tanlovim',
              'tanlo':'tanlov','mumqin':'mumkin','muqin':'mumkin','sabibli':'sababli',
              'sabbli':'sababli',"to'pna":"to'pni","to'ppini":"to'pni"}


def tokens(text):
    return re.findall(r"[a-z]+(?:'[a-z]+)*|\d+|[.!?\n]",norm(text))


def train(pairs):
    doc,counts,edges,errors=Counter(),Counter(),Counter(),Counter()
    for pair in pairs:
        written=tokens(pair['script'])
        spoken=tokens(pair['recognized'])
        present=set(written)&VOCAB
        doc.update(present)
        for word in set(spoken)&CANDIDATES.keys():
            if CANDIDATES[word] in present and word not in present:
                errors[word]+=1
        for seq,weight in ((written,1),(spoken,2)):
            counts.update({w:min(12,n)*weight for w,n in Counter(seq).items() if w in VOCAB})
            edges.update({k:min(4,n)*weight for k,n in Counter(zip(seq,seq[1:])).items()
                          if set(k)<=VOCAB})
    # Keep only repeatable evidence. Values are clipped to reduce speaker bias.
    uni={w:counts[w] for w in sorted(counts) if doc[w]>=2}
    bi={k:edges[k] for k in sorted(edges) if edges[k]>=3 and set(k)<=uni.keys()}
    variants={w:(CANDIDATES[w],n) for w,n in sorted(errors.items()) if CANDIDATES[w] in uni}
    return uni,bi,variants


# Only an additional prior for search. Do not accumulate weights from a
# potentially overlapping earlier training set, or change decoder prompts.
CUE_WORDS = VOCAB | set("""bo'ladi golni ursa majbur kerak ochsa chiqishi chiqishga
bo'lib tenglashtirish javob hujumkor o'tish himoyani yuqori""".split())
FOCUS = set("""ikkala gol golni golga hisobida hisobni ochko zarba maydonida safarda
g'alaba mag'lub durang himoyaviy himoya hujumga hujum pressing qarshi hudud
joy zona chiqishi chiqishga majbur ochsa tenglashtirish hujumkor""".split())
SPELLINGS = {**CANDIDATES, "ma'lub":"mag'lub", "oyini":"o'yini", "oyinda":"o'yinda",
             "oyinni":"o'yinni", "sabli":"sababli", "go'lni":"golni", "go'ldan":"goldan",
             "go'llarni":"gollarni", "go'lga":"golga", "go'lli":"golli"}


def supported_clip(fixtures, text):
    """Match both clubs in one fixture or a repeated exact club alias.
    Two spellings at the same time are only one observation.
    """
    from hockey_editor.uz_speech import name_hits
    words=[dict(word=w) for w in tokens(text) if len(w)>=3 and not w.isdigit()]
    for teams in fixtures:
        if len(teams)!=2 or not all(teams):
            continue
        hits=[]
        for name in teams:
            part=[(a,b,score) for a,b,score in name_hits(name,words,teams) if score>=.83]
            if any(a>d and v==z==1. for a,b,v in part for c,d,z in part):
                return True
            hits.append(part)
        if any(max(v,z)>=.88 and (a>d or b<c) for a,b,v in hits[0] for c,d,z in hits[1]):
            return True
    return False


def screen(episodes):
    """One local row per episode. Clips carry no script prompts or names."""
    from hockey_editor.folder_import import parse_episode
    from hockey_editor.graphics import block_teams
    for row in episodes:
        if row.get('split')!='train' or row.get('profile')!='uz_football':
            continue
        _,blocks,_=parse_episode(row['script'],'uz_football')
        games=[block_teams(b.title) for b in blocks if b.kind=='analysis']
        accepted=[s for s in row['clips'] if supported_clip(games,s)]
        if accepted:
            yield dict(script=row['script'],recognized='\n'.join(accepted),split='train')


def adapt(pairs):
    """Count in distinct written/spoken episodes, once per cue per episode."""
    from hockey_editor.uz_language_data import ALIASES
    cues,variants = Counter(),Counter()
    seen_scripts,seen_audio = set(),set()
    def edges(seq):
        return {(x,y) for x,y in zip(seq,seq[1:]) if x in CUE_WORDS and y in CUE_WORDS
                and (x in FOCUS or y in FOCUS)}
    for pair in pairs:
        if pair.get('split')!='train':
            raise ValueError('Для адаптации нужны только проверенные обучающие выпуски.')
        written,spoken = tokens(pair['script']),tokens(pair['recognized'])
        script_key,audio_key = tuple(written),tuple(spoken)
        if not written or not spoken or script_key in seen_scripts or audio_key in seen_audio:
            continue
        seen_scripts.add(script_key)
        seen_audio.add(audio_key)
        for word in set(spoken) & SPELLINGS.keys():
            if word not in ALIASES and word not in written and SPELLINGS[word] in written:
                variants[word]+=1
        spoken = [ALIASES[w][0] if w in ALIASES and ALIASES[w][1]>=2 else w for w in spoken]
        cues.update(edges(written)&edges(spoken))
    return ({k:n for k,n in sorted(cues.items()) if n>=2},
            {k:(SPELLINGS[k],n) for k,n in sorted(variants.items()) if n>=2})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pairs',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--adapt',action='store_true',help='Write supplementary retrieval weights only')
    parser.add_argument('--screen',action='store_true',
                        help='With --adapt, select supported clips from {split,profile,script,clips:[text,...]}')
    args=parser.parse_args()
    if args.screen and not args.adapt:
        parser.error('--screen requires --adapt')
    pairs=json.loads(args.pairs.read_text('utf-8-sig'))
    if args.screen:pairs=list(screen(pairs))
    if len(pairs)<3:raise SystemExit('Нужно хотя бы три обучающих выпуска.')
    if args.adapt:
        cues,variants=adapt(pairs)
        tables=[('CUES',cues),('SPELLINGS',variants)]
    else:
        uni,bi,variants=train(pairs)
        tables=[('WORDS',uni),('PAIRS',bi),('ALIASES',variants)]
    lines=['"""Aggregate Uzbek football language weights. See scripts/train_uz_language.py."""']
    for name,data in tables:
        lines.append(name+' = {')
        lines.extend(f'    {k!r}: {v!r},' for k,v in data.items())
        lines.append('}')
    args.output.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(len(pairs),'episodes', {name:len(data) for name,data in tables})


if __name__=='__main__':main()
