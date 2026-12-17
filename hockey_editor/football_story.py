"""Evidence and scene selection for the two Uzbek football long formats."""
import copy
import re
from difflib import SequenceMatcher
from .graphics import block_teams
from .team_names import football_positions
from .uz_football_facts import digits,norm,visual,classify,NO_WIN,NO_LOSS
from .football_facts import without_clock
from .uzbek import number
from .timeline import Card

WIN,DRAW,LOSS='G‘alabalar','Duranglar','Mag‘lubiyatlar'
GF,GA='Gollar','O‘tkazilgan gollar'
RANK,PTS='O‘rin','Ochkolar'
GAMES='Uchrashuvlar'
FORM=(WIN,DRAW,LOSS)
ORD={norm(number(n))+('nchi' if number(n)[-1] in 'ia' else 'inchi'):str(n) for n in range(1,100)}
ORDINAL=re.compile(r"\b("+'|'.join(map(re.escape,sorted(ORD,key=len,reverse=True)))+r")(?=\s+o'rin)")
CAUTION=r"\bagar\b|mumkin|ehtimol|kutil|kafolat|degani emas|o'zgartiradi|bo'lsa|qozonsa|\bursa\b|yetarli|kerak"
# No factual score is implied by the conditional or an attempt to equalise.
OPENING = r"\b(?:hisobni (?:birinchi bo'lib )?ochsa|birinchi (?:bo'lib )?go'?l(?:ni)? (?:ursa|kiritsa|uradigan bo'lsa))\b"
FORWARD = r"\b(?:(?:oldinga chiq|hujumga o't)(?:ishi (?:kerak|zarur)|ishga majbur)|oldinga chiqarishga majbur)\b"
GOAL_CHANCE = r"\bgo'?l bo'lishi (?:mumkin|kerak|shart)\b"
CAUTION += '|'+OPENING+'|'+FORWARD+'|'+GOAL_CHANCE+r"|\b(?:chiqsa|o'tsa)\b"
DISPUTED = (r"\?|\b(?:emas|yo'q|lekin|ammo|biroq|aksincha|kerakmas|shartmas|hech|bekor)\b"
            r"|\b[a-z']+(?:may\w*|magan\w*|masa\w*|madi\w*|maslik\w*|masdi\w*)\b"
            r"|telegram|tanlo|obuna|layk|havola|koeffi|prognoz|\d+\s*:\s*\d+")


TACTICS=[
 (r"qarshi hujum|kontrataka","Qarshi hujum","counter"),
 (r"qanot\w*.{0,26}hujum|flang","Qanotlardan hujum","wing"),
 (r"yuqori pressing","Yuqori pressing","press"),
 (r"pressing","Pressing","press"),
 (r"markaz\w*.{0,24}yop","Markazni yopish","centre"),
 (r"to'p\w*.{0,15}nazorat","To‘p nazorati",""),
 (r"tezkor (?:pas|uzatma)","Tezkor uzatmalar",""),
 (r"jarohat","Jarohat",""),(r"rotatsiya","Tarkibdagi o‘zgarishlar",""),
 (r"qizil kart","Qizil kartochka",""),(r"sariq kart","Sariq kartochka",""),
 (r"himoya\w*.{0,15}muammo","Himoyadagi muammolar",""),
 (r"g'alaba (?:qozonma|qozona olma)|g'alabasiz","G‘alabasiz seriya",""),
 (r"tarkib","Jamoa tarkibi",""),(r"yangi avlod","Yosh futbolchilar",""),
 (r"safar","Safardagi o‘yin",""),(r"standart","Standart vaziyatlar",""),
 (r"to'p\w*.{0,14}farq","To‘plar farqi",""),(r"o'zaro","O‘zaro uchrashuvlar","")]

# Keep the ordered replacements compiled independently of the global re cache.
# Number words and ordinals must be handled before the numeric pass.
_WORDS = (
    (re.compile(r"\bo'rnida\b"),"o'rinda"),
    (re.compile(r"\bo'o'n\b"),"o'n"),
    # A truncated tens word is ambiguous. Suppress the isolated units digit.
    (re.compile(r"\bo'o\s+(?:bir|ikki|uch|to'rt|besh|olti|yetti|sakkiz|to'qqiz)(?:ta)?\b"),""),
    (re.compile(r"\bgo'(?=urib|urgan)"),"gol "),
    (re.compile(r"\b(\d{1,2})\s*[-–]\s*da (?=lig|o'yin|uchrashuv)"),r"\1 ta "),
    (re.compile(r"\b(?:ligga|lig)\b"),"liga"),
    (re.compile(r"\bo'on\b"),"o'n"),
    (re.compile(r"\bo'n\s*-?\s*to'?rta{1,2}(?= (?:uchrashuv|o'yin))"),"o'n to'rtta"),
    (re.compile(r"\bo'n\s*-\s*tortta(?= (?:uchrashuv|o'yin))"),"o'n to'rtta"),
    (re.compile(r"\bsak(?:zi|iz)ta(?= g'alaba)"),"sakkizta"),
    (re.compile(r"\bmag'iyot(?= (?:qildi|qayd))"),"mag'lubiyat"),
    (re.compile(r"\bo'n to (?=g'alaba)"),"o'n ta "),
    (re.compile(r"\b(?:bechta|beshta|beshti|beshda|benchti)\b"),"beshta"),
    (re.compile(r"\b(?:o'tiz|o'rtiz)(?= |ta\b)"),"o'ttiz"),
    (re.compile(r"\b(o'ttiz|yigirma|qirq|o'n) \1\b"),r"\1"),
    (re.compile(r"\bo'(?:on|un)(?=bir|ikki|uch|to'rt|besh|olti|yetti|sakkiz|to'qqiz|\s)"),"o'n "),
    (re.compile(r"\b(?:biti|bitda)(?= ma.lub)"),"bitta"),
    (re.compile(r"\b(?:o'n|yigirma|o'ttiz) (?:to'r|to'ri)(?= ach)"),lambda m:m[0].split()[0]+" to'rt"),
    (re.compile(r"\b(?:uchashuv|uch oshuv|uchrashi)(?=da|lar|ning|\b)"),"uchrashuv"),
    (re.compile(r"\b(?:durayma|durayn|duray|durangma)\b"),"durang"),
    (re.compile(r"\b(?:mavlubiyat|malubiyat|ma'lubiyat)"),"mag'lubiyat"),
    (re.compile(r"\b(?:otaqazgan|o'tqizgan|o'tkazgan)\b"),"o'tkazgan"),
    (re.compile(r"\b(?:o'on|o'n)(?=bir|ikki|uch|to'rt|besh|olti|yetti|sakkiz|to'qqiz)"),"o'n "),
    (re.compile(r"\b(o'n|yigirma|o'ttiz|qirq|bir|ikki|uch|to'rt|besh|olti|yetti|sakkiz|to'qqiz)(?=a?ch[kq]|ochko)"),r"\1 "),
    (re.compile(r"\b(?:ach[kq][uoa]\w*|achiq[ou]\w*|achquv\w*)\b"),"ochko"),
    (re.compile(r"\b(ikki|uch|to'rt|besh|olti|yetti|sakkiz|to'qqiz|o'n)da (?=go'?l\b)"),r"\1 ta "),
    (re.compile(r"\bo'(\d+)ach[kq]\w*"),r"\1 ochko"),
    (re.compile(r"\bno'l\b"),"nol"),
    (re.compile(r"\b(ikki|uch|bir|to'rt|besh|nol)(?:yu|uv|u|\s+-?u)\s+-?(bir|ikki|uch|nol)(?=\s+(?:hi|so|sa))"),lambda m:digits(m[1])+':'+digits(m[2])),
    (re.compile(r"\b(ikki|uch|bir|to'rt|besh|nol)\s*-\s*(\d)(?=\s+(?:hi|so|sa))"),lambda m:digits(m[1])+':'+m[2]),
    (re.compile(r"\bachqiqo\b"),"ochko"),
    (re.compile(r"\botis to'r(?= ochko)"),"o'ttiz to'rt"),
    (re.compile(r"\b(10|20|30|40|50|60|70|80|90) bitta\b"),lambda m:str(int(m[1])+1)+" ta"),
    (re.compile(r"\bo'nitortta\b"),"o'n to'rtta"),
    (re.compile(r"\byetkinchi o'rindi"),"yettinchi o'rinda"),
    (re.compile(r"\b(olti|yetti)sida (?=go'l)"),r"\1 ta "),
    (re.compile(r"\bgo'l o'otqazgan"),"gol o'tkazgan"),
    (re.compile(r"\b(\d) -(\d) so[bp]ida"),r"\1:\2 hisobida"),
    (ORDINAL,lambda m:ORD[m[1]]),
    (re.compile(r"\b(?:ma'lub|maqlub)(?=iyat)"),"mag'lub"),
    (re.compile(r"\b(?:durrang|durra|turay|dunoy)\b"),"durang"),
    (re.compile(r"\b(?:qalaba|g'araba)\b"),"g'alaba"),
    (re.compile(r"(?<=ta )qali(?= va .*durang.*mag.lubiyat)"),"g'alaba"),
    (re.compile(r"\byettishta\b"),"yettita"),
    (re.compile(r"\bo'tiz uchrachku\b"),"o'ttiz uch ochko"),
    (re.compile(r"\buchrachku\b"),"ochko"),
    (re.compile(r"\b(?:ach[i]?k[oau]\w*|achqa)\b"),"ochko"),
    (re.compile(r"\bto'r(?=\s+ochko)"),"to'rt"),
    (re.compile(r"\bo'tiz(?=\s+to'rt\b)"),"o'ttiz"),
    (re.compile(r"\bsaqizta\s+go'?l\b"),"sakkizta gol"),
    (re.compile(r"\bo'tizbitta\s+go'l\b"),"o'ttiz bir ta gol"),
    (re.compile(r"\bsakkizdi\s+go'l\b"),"sakkizta gol"),
    (re.compile(r"\bo'qazgan\b"),"o'tkazgan"),
    (re.compile(r"\b(?:o'tqazmagan|o'tkazmagan|o'tkazilmagan)\b"),"o'tkazmagan"),
    (re.compile(r"\bbitnayam\s+go'l\b"),"birorta gol"),
    (re.compile(r"\b(o'n|yigirma|o'ttiz|qirq|ellik|oltmish|yetmish|sakson|to'qson)\s+bitta\b"),r"\1 bir ta"),
    (re.compile(r"\bqirqita\b"),"qirqta"),
    (re.compile(r"\bo'tqaz(?!ma)\w*"),"o'tkazgan"),
    (re.compile(r"\bg[o‘']+'?l\b"),"gol"),
    (re.compile(r"\b(ikki|uch|bir|to'rt|besh|nol)\s*[-— ]\s*(ikki|uch|bir|to'rt|besh|nol)(?=\s+hisob)"),lambda m:digits(m[1])+':'+digits(m[2])),
    (re.compile(r"(?<=liga )uchashuv"),"uchrashuv"),
    (re.compile(r"\b(\d+)\s*-\s*(\d+)(?=\s+hisob)"),r"\1:\2"),
    # Keep the distributive suffix. "Beshtasida" means in five of
    # the games. It does not describe the number of goals.
    (re.compile(r"\bbittasida\b"),"bir tasida"),
    (re.compile(r"\b(ikki|uch|to'rt|besh|olti|yetti|sakkiz|to'qqiz|o'n|yigirma|o'ttiz)tasida\b"),r"\1 tasida"),
)
_NUMBERS = (
    (re.compile(r"(\d+) (?:ta )?(?:liga )?(?:o'yin|uchrashuv)\w*"),r"\1 ta uchrashuv"),
    (re.compile(r"(\d+) (?:ta )?urilgan va (\d+) (?:ta )?o'tkazilgan gol"),r"\1 ta urilgan gol va \2 ta o'tkazilgan gol"),
    (re.compile(r"(\d+) (?:ta )?gol (urgan|urib),? (?:ammo |lekin |va )(\d+) (?:ta )?o'tkazgan"),r"\1 ta gol \2 va \3 ta gol o'tkazgan"),
    (re.compile(r'(\d+)\s*[-—.]\s*(?=o.rin|tur\b|daqiqa|ta\b)'),r'\1 '),
    (re.compile(r"(\d+) (?:ta )?(?:liga |o'zaro )?(?:bahs|match|uchrashuv)\w*"),r"\1 ta uchrashuv"),
    (re.compile(r'(\d+) (?:ta )?(?:javobsiz|ham) gol'),r'\1 ta gol'),
    (re.compile(r"o'tkazilgan gol"),"o'tkazib yuborilgan gol"),
    (re.compile(r"gol(?:ni)? o'tkaz(?:gan|ilgan|di|ib)\w*"),"gol o'tkazib"),
)


def clean(text):
    s=re.sub(r"(?<=\w)\s+'(?=\w)","'",norm(' '.join(text.split())))
    for pattern,replacement in _WORDS:
        s=pattern.sub(replacement,s)
    s=digits(s)
    for pattern,replacement in _NUMBERS:
        s=pattern.sub(replacement,s)
    return s

def facts(text,kind):
    s=clean(text)
    if kind=='EHTIMOL VA XAVF' or re.search(CAUTION,s):return []
    if re.search(r"\b(?:tanlovim|tanlovimiz|kafolat|prognozim)\w*|\b(?:qilsa|topsa|chiqsa|o'tsa|tursa|tugasa|yakunlansa|yutsa)\b",s):return []
    # Only the ratio renderer can present a subset of matches. A single
    # "zero goals conceded" metric would silently apply to the entire period.
    if re.search(r"uchrashuv [^.,!?]{0,20}tasida (?:gol|darvoza)",s):return []
    # Exclude clock times and the trailing half of scores from quantity parsing.
    s=without_clock(s)
    if re.search(r"o'rindan.+o'rin.+(?:play|pley)|kamida.+gol.+(?:mumkin|taxmin)|ta (?:uchrashuv|o'yin).*tahlil qil",s):return []
    if 'hisob' in s and not re.search(r"soat|vaqt|sxema",s):
        s=re.sub(r"(?<![\d-])(\d)\s*[-— ]\s*(\d)(?![\d-])(?=\s+hisob)",r"\1:\2",s)
    scores=re.findall(r"\b\d{1,2}:\d{1,2}(?=\b|ga\b|da\b|dan\b|ni\b)",s)
    s=re.sub(r"\d{1,2}:\d{1,2}","",s)
    items=visual(s,kind)['metrics']
    if len(scores)==1 and len(re.findall(r"hisob|sobida",s))<2:items.append(dict(label='Hisob',value=scores[0]))
    for item in items:
        if item['label']==PTS and re.search(r"farq\w*.{0,10}"+re.escape(item['value'])+r"\s*(?:ta )?ochko",s):
            item['label']='Ochkolar farqi'
    if re.search(NO_WIN,s):
        items=[m for m in items if m['label']!=WIN]
        if re.search(r"\d+ (?:ta )?(?:o'yin|uchrashuv)",s):
            items.append(dict(value='0',label=WIN))
    if re.search(r"birorta gol o'tkazma|birorta gol o'tkazilma|1 ta ham gol o'tkazma",s):
        items=[m for m in items if m['label'] not in (GA,GF)]+[dict(label=GA,value='0')]
    if re.search(r"gol ura olma|gol urmagan|golni bekor|yutgan emas",s):
        items=[m for m in items if m['label'] not in (GF,WIN)]
    # Uzbek negative suffixes must not turn a clean run into a defeat.
    if re.search(NO_LOSS,s):
        items=[m for m in items if m['label']!=LOSS]
        if re.search(r"\d+ ta uchrashuv",s):items.append(dict(label=LOSS,value='0'))
    if re.search(r"durang\w* yo'q",s):
        items=[m for m in items if m['label']!=DRAW]+[dict(label=DRAW,value='0')]
    if re.search(r"go'?lsiz (?:durang|yakun)",s) and not scores:items.append(dict(label='Hisob',value='0:0'))
    if re.search(r"gol o'tkazma|gol o'tkazilma|darvozasini daxlsiz saqla(?:di|gan)\b",s):
        items=[m for m in items if m['label'] not in (GF,GA)]+[dict(label=GA,value='0')]
    for m in re.finditer(r"(\d+) (?:ta |marta )?mag'lub bo'l(?:gan|di)\b",s):items.append(dict(label=LOSS,value=m[1]))
    for m in re.finditer(r"(\d+) (?:ta |marta )?(?:yutqazdi|yutqazgan)\b",s):items.append(dict(label=LOSS,value=m[1]))
    diff=re.search(r"to'plar farqi\s+(plus|minus|\+|-)\s*(\d+)",s)
    if diff:items.append(dict(label='To‘plar farqi',value=('+' if diff[1] in ('+','plus') else '−')+diff[2]))
    return list({(m['label'],m['value']):m for m in items}.values())

def tactical_topic(s):
    if re.search(DISPUTED,s):return ''
    if re.search(OPENING,s):return 'Birinchi gol omili'
    if re.search(r"\bhisobni tenglashtirish(?:ga|i| uchun)\b",s):return 'Hisobni tenglashtirish'
    if re.search(FORWARD,s):return 'Hujumga o‘tish'
    if re.search(r"\bhimoyaviy o'yin\b",s):return 'Himoyaviy o‘yin'
    if re.search(GOAL_CHANCE,s):return 'Gol ehtimoli'
    return ''


def topic(text,kind,ai='',*,heard=None):
    s=norm(text)
    s=re.sub("nazorata","nazorati",s)
    s=re.sub(r"\bqaniyatlardan|\bqarovatlardan","qanotlardan",s)
    focus=tactical_topic(s)
    if focus and (heard is None or tactical_topic(norm(heard))==focus):return focus,''
    for pattern,label in (
        (NO_LOSS,"Mag‘lubiyatsiz seriya"),(NO_WIN,"G‘alabasiz seriya"),
        (r"quruq g.alaba","Quruq g‘alaba"),(r"golsiz durang|go.lsiz durang","Golsiz durang"),
        (r"o.z maydon\w*.{0,55}kuchli raqib","Uyda kuchli raqibga qarshi"),
        (r"uy\w*.{0,20}safar","Uy va safar natijalari"),
        (r"pley.?off|play.?off","Pley-off uchun kurash"),
        (r"birinchi (?:gol|bo.lib gol)","Birinchi gol"),
        (r"himoya\w*.{0,20}ixcham","Ixcham himoya"),
        (r"hali uchrashishmagan|birinchi to.qnashuv","Ilk uchrashuv"),
        (r"safar\w*.{0,40}g.alaba","Safardagi g‘alaba"),
        (r"gol (?:urolmagan|ura olmagan)","Golsiz o‘yin"),
        (r"himoyada (?:xicham|ixcham)","Ixcham himoya"),
        (r"\berta gol\b","Erta gol ehtimoli"),
        (r"darvozasini daxlsiz saqla(?:di|gan)\b","Daxlsiz darvoza"),
        (r"qayta pressing","Qayta pressing"),
        (r"orqa chiziq.{0,30}bo.sh|himoya ortida.{0,20}bo.sh","Himoya ortidagi bo‘shliq"),
        (r"uyda.{0,30}ustun|o.z maydon.{0,30}ustun","Maydon ustunligi"),
        (r"derbi","Derbi"),(r"bo.sh (?:zona|hudud|joy)","Bo‘sh hududlar"),
        (r"hujum\w*.*(?:faol|kuchli)","Hujumdagi faollik"),
        (r"uy muxlis","Muxlislar qo‘llab-quvvatlashi")):
        if re.search(pattern,s):return label,''
    if re.search(r"markaz\w*.{0,20}hujum",s):
        return 'Markazdan hujum','central_attack' if not re.search(r"emas|yo'q|qilmay|bo'lmay",s) else ''
    for pattern,label,diagram in TACTICS:
        if re.search(pattern,s):
            return label,diagram if not re.search(r"emas|yo'q|qilmay|bo'lmay",s) else ''
    # Model suggestions have to be a short literal excerpt, never generated numbers.
    from .football_evidence import evidence_focus
    if evidence_focus(text,ai):return ai,''
    if re.search(r"himoyada.*tartib",s):return 'Himoyadagi tartib',''
    if re.search(r"barqaror",s):return 'Barqarorlik',''
    if re.search(r"g.alaba yo.q",s):return 'G‘alabasiz seriya',''
    return kind.capitalize(),''

def matches(teams,text):
    found=[]
    for team in teams:
        if not team:continue
        hits=football_positions(team,text,teams)
        if not hits:
            from .team_names import football_aliases
            # A decoder separates hyphens and case suffixes from the club.
            for alias in football_aliases(team,teams):
                if not alias or len(alias)<4:continue
                pattern=r"\s*[-–—]\s*".join(map(re.escape,alias.split('-')))
                match=re.search(r"(?<!\w)"+pattern+r"(?:ning|ni|ga|gi|da|dan|es[ad]a?|ligi|ysi)?(?!\w)",text,re.I)
                if match and ('-' in alias or match[0].casefold()!=alias.casefold()):
                    hits=[match.span()];break
        if not hits and len(_key(team))>=5:
            # One damaged vowel or ASR case suffix. Require a unique club match.
            for m in re.finditer(r"[\w'‘’]+",text):
                key=re.sub(r"(?:tasi|asi|ning|dan)$","",_key(m[0]))
                if len(key)<5 or key in {'bilan','uchun','jamoa','ammo','qarshi','keyin','oldin','tomon','safar','bugun','bunda','misol'}:continue
                choices=[t for t in teams if t and similar(t,[key])]
                if choices==[team]:hits=[m.span()];break
            if not hits and len(_key(team))>8:
                parts=list(re.finditer(r"[\w'‘’]+",text))
                for one,two in zip(parts,parts[1:]):
                    pieces=_key(one[0]+two[0])
                    if abs(len(pieces)-len(_key(team)))<=2 and SequenceMatcher(None,pieces,_key(team)).ratio()>=.84:
                        hits=[(one.start(),two.end())];break
        if hits:
            a,b=hits[0]
            direct=re.search(r"(?<!\w)"+re.escape(team)+r"(?!\w)",text,re.I)
            if direct:a,b=direct.span()
            found.append((a,b,team))
    return sorted(found)

def group_results(block,*,recent=True):
    """Only dated rows with an unambiguous home/away side, oldest first."""
    from datetime import datetime
    teams=block_teams(block.title);groups={}
    pattern=r"^\s*(\d{2}[./]\d{2}[./]\d{4})\s*[—–-]\s*(.+?)\s+(\d{1,2})\s*[:-]\s*(\d{1,2})\s+([^!\r\n]+)"
    # Accept both "A 2:1 B" and "A — B, 2:1" without splitting Al-... names.
    script=re.sub(r'^(\s*\d{2}[./]\d{2}[./]\d{4}\s*[—–-]\s*)(.+?)\s+[—–-]\s+([^,\r\n]+),\s*(\d{1,2}:\d{1,2})',r'\1\2 \4 \3',block.script,flags=re.M)
    for m in re.finditer(pattern,script,re.M):
        date,left,a,b,right=m.groups()
        try:day=datetime.strptime(date.replace('/','.'),'%d.%m.%Y')
        except ValueError:continue
        names=[left.strip(' .!'),right.strip(' .!')]
        from .team_names import football_aliases
        sides=[next((t for t in teams if norm(name) in map(norm,football_aliases(t,teams))),None) for name in names]
        if sum(bool(t) for t in sides)!=1:continue
        i=0 if sides[0] else 1
        x,y=(int(b),int(a)) if i else (int(a),int(b))
        groups.setdefault(sides[i],[]).append((day,dict(date=date[:5],opponent=names[1-i],score=f'{x}:{y}',result='W' if x>y else 'L' if x<y else 'D')))
    runs={t:[v for _,v in sorted(rows,key=lambda x:x[0])] for t,rows in groups.items() if len(rows)>=3}
    return {t:rows[-5:] for t,rows in runs.items()} if recent else runs

def _key(s):return re.sub(r"[^a-z0-9]","",norm(s)).replace("ts","s").replace("ch","c").replace('kh','x')
def similar(name,words):
    key=_key(name)
    return len(key)>=4 and any(w and (w.startswith(key) or SequenceMatcher(None,key,w[:len(key)]).ratio()>=.79) for w in words)

def anchored_runs(block,lines):
    """Locate a narrated run by *several* opponents, not a single club mention."""
    found={};used=set()
    for team,rows in group_results(block).items():
        candidates=[];announced=[]
        for i,line in enumerate(lines):
            if not line.text or i in used or str(i) in block.card_overrides:continue
            local=' '.join(l.text for l in lines[i:] if l.start<line.start+23)
            words=list(map(_key,local.split()))
            words+=[a+b+c for a,b,c in zip(words,words[1:],words[2:])]+[a+b for a,b in zip(words,words[1:])]
            if not re.search(r"hisob|sobida|durang|ma[gq]?.?lub|yutqaz|\d:\d",norm(local)):continue
            hits={r['opponent'] for r in rows if similar(r['opponent'],words)}
            if len(hits)==1:
                # A club plus a second phonetic opponent is stronger than one bare match.
                for row in rows:
                    key=_key(row['opponent'])
                    if len(key)>=5 and any(SequenceMatcher(None,key,w[:len(key)]).ratio()>=.73 for w in words):
                        hits.add(row['opponent'])
            if len(hits)<2:continue
            first=list(map(_key,line.text.split()))
            first.extend([a+b for a,b in zip(first[:4],first[1:5])])
            own=bool(matches([team],line.text))
            cue=own and re.search(r"natijalar|musobaqa|o.tsak",norm(line.text))
            cue=cue or similar(team,first[:5]+first[-4:]) and re.search(r"uchrashuv|o.tsak|qaraysak",norm(line.text)) and re.search(r"so.ng|so.ing|oxirgi|o.tsak",norm(line.text))
            if cue:announced.append(i)
            if cue or any(similar(r['opponent'],first) for r in rows):
                candidates.append(i)
        if candidates:
            # An opponent can occur in the previous club's summary. Prefer
            # an explicit introduction in this same lookahead window.
            first=next((i for i in announced if lines[i].start-lines[candidates[0]].start<23),candidates[0])
            index=next((i for i in candidates if i>=first and lines[i].end-lines[i].start>=2.1 and lines[i].start-lines[first].start<10),first)
            found[index]=(team,rows);used.add(index)
    return found

def collect(block,lines,cards):
    """Extend rather than replace timed, manually protected and AI-selected cues."""
    runs=anchored_runs(block,lines)
    # Old generic "statistics" cards may be script navigation ("we will
    # discuss two predictions"). It contains no visual statistic.
    result=[]
    for card in cards:
        if (card.title=='СТАТИСТИКА' and not card.visual and not card.asset
                and 0<=card.line<len(lines) and str(card.line) not in block.card_overrides
                and card.text==lines[card.line].text and not card.review_id):
            if re.search(r'prognoz|telegram',norm(card.text)):continue
            kind=classify(card.text) or 'O‘YIN STATISTIKASI'
            if not facts(card.text,kind):continue
            card=copy.deepcopy(card)
            card.visual=visual(card.text,kind);card.visual['source']=card.text
        result.append(card)
    for i,line in enumerate(lines):
        if line.end-line.start<.5 or not line.text or str(i) in block.card_overrides:continue
        existing=[c for c in result if c.line==i]
        if any(c.asset or c.visual.get('sport')!='football' or c.visual.get('source')!=c.text for c in existing):continue
        kind=classify(line.text)
        headline,diagram=topic(line.text,kind,heard=line.recognized or '')
        topical=bool(diagram or (headline and headline.casefold()!=kind.casefold() and headline!='Safardagi o‘yin'))
        if i not in runs and (existing or not (facts(line.text,kind) or topical) or re.search(r'telegram|prognoz|obuna|soat|\?',norm(line.text))):continue
        if not existing:
            title=kind or 'O‘YIN STATISTIKASI'
            data=visual(line.text,title)
            result.append(Card(line.start,line.end,title,data['source'],line=i,visual=data))
        if i in runs:
            c=existing[0] if existing else result[-1]
            c.visual['run_team'],c.visual['results']=runs[i]
            c.review_reason=c.review_reason or 'Серия из датированных результатов сценария. Сверьте счета с речью.'
    # Revisit a confirmed chronological run at the last named opponent.
    # A season total alone cannot supply an ordering of wins and losses.
    for index,(team,rows) in runs.items():
        last=rows[-1]
        for j in range(index+1,len(lines)):
            line=lines[j];elapsed=line.start-lines[index].start
            if elapsed>28:break
            if elapsed<7 or line.end-line.start<1.6 or j in runs or str(j) in block.card_overrides:continue
            local=list(map(_key,line.text.split()))
            local=local+[a+b for a,b in zip(local,local[1:])]
            if not similar(last['opponent'],local):continue
            old=[c for c in result if c.line==j]
            if any(c.asset or c.review_id or c.visual.get('sport')!='football' or c.visual.get('direction') for c in old):continue
            heard={m['value'] for m in facts(line.text,'X') if m['label']=='Hisob'}
            if heard and heard!={last['score']}:continue
            data=visual(line.text,'SO‘NGGI NATIJALAR')
            data.update(recent=[r['result'] for r in rows],run_team=team)
            result=[c for c in result if c.line!=j]
            result.append(Card(line.start,min(line.start+4.4,line.end),'SO‘NGGI NATIJALAR',data['source'],line=j,
                               visual=data,review_reason='Порядок результатов взят из датированных матчей сценария.'))
            break
    return result
