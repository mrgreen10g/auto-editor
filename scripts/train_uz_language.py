"""Train the lightweight Uzbek football lexicon on LOCAL, paired examples.

Usage: python scripts/train_uz_language.py pairs.json output.py
Input is a UTF-8 array of {script: text, recognized: text}, one pair per
training episode. Keep validation episodes out. No arbitrary strings, club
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


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pairs',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    pairs=json.loads(args.pairs.read_text('utf-8-sig'))
    if len(pairs)<3:raise SystemExit('Нужно хотя бы три обучающих выпуска.')
    uni,bi,variants=train(pairs)
    lines=['"""Aggregate Uzbek football language weights. See scripts/train_uz_language.py."""']
    for name,data in [('WORDS',uni),('PAIRS',bi),('ALIASES',variants)]:
        lines.append(name+' = {')
        lines.extend(f'    {k!r}: {v!r},' for k,v in data.items())
        lines.append('}')
    args.output.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(len(pairs),'episodes',len(uni),'words',len(bi),'bigrams',len(variants),'aliases')


if __name__=='__main__':main()
