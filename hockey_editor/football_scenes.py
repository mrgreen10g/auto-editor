"""Script tables and schedules, promoted only at matching spoken cues."""
import re
from .football_story import matches,clean,facts,PTS,RANK,CAUTION
from .graphics import block_teams
from .uzbek import norm
from .uz_football_facts import visual
from .timeline import Card

def owned_facts(teams,text):
    owners=matches(teams,text)
    result={}
    for index,(start,_,name) in enumerate(owners):
        tail=owners[index+1][0] if index+1<len(owners) else len(text)
        for item in facts(text[start:tail],'TURNIR JADVALI'):
            result.setdefault((name,item['label']),set()).add(item['value'])
    return result


def table_conflict(table,text):
    if not table:return False
    owned=owned_facts([r['team'] for r in table],text)
    return any(owned.get((r['team'],label),{str(r[field])})!={str(r[field])}
               for r in table for label,field in ((PTS,'points'),(RANK,'rank')))


def standings(script,teams):
    result={}
    for line in script.splitlines():
        team=next((t for t in teams if norm(line.strip()).startswith(norm(t)+' ')),None)
        if not team or team in result:continue
        row=facts(line,'TURNIR JADVALI')
        pt=[m['value'] for m in row if m['label']==PTS]
        rank=[m['value'] for m in row if m['label']==RANK]
        if len(pt)==len(rank)==1 and pt[0].isdigit() and rank[0].isdigit() and int(rank[0])>0:
            result[team]=dict(team=team,rank=int(rank[0]),points=int(pt[0]))
    rows=sorted(result.values(),key=lambda r:r['rank'])
    if len(rows)==2 and rows[0]['rank']<rows[1]['rank'] and rows[0]['points']>=rows[1]['points']:return rows
    return []

def meetings(script,teams):
    result=[]
    for m in re.finditer(r"^(\d{4})-yil (\d{1,2})-([a-z]+):\s*(.+?)\s+[—–-]\s+([^,\n]+),\s*(\d{1,2}:\d{1,2})",script,re.M|re.I):
        year,day,month,a,b,score=m.groups()
        if {norm(a.strip()),norm(b.strip())}!=set(map(norm,teams)):continue
        result.append(dict(date=f'{day} {month} {year}',home=a.strip(),away=b.strip(),score=score))
    return result[:4] if len(result)>=2 else []

def schedule(script):
    match=re.search(r"^(\d{1,2}-[a-z]+),\s*Toshkent [^\n]*?([012]\d:[0-5]\d)",script,re.M|re.I)
    if not match or int(match[2][:2])>23:return {}
    venue=re.search(r"^Uchrashuv (.+?) stadionida",script,re.M)
    return dict(date=match[1],kickoff=match[2],venue=venue[1]+' stadioni' if venue else '')

def season_records(script,teams):
    """Use only the labelled season section. Ignore historical match rows."""
    from .football_story import FORM
    records={}
    for chapter in re.split(r"(?m)(?=^[^\n]+?\s+[—–]\s+[A-Z‘’' -]{4,}\s*$)",script):
        lines=chapter.strip().splitlines()
        if not lines or 'STATISTIKA' not in lines[0].upper():continue
        name=next((t for t in teams if norm(lines[0]).startswith(norm(t)+' ')),None)
        if not name:continue
        row={}
        for line in lines[1:9]:
            for m in facts(line,'JAMOA FORMASI'):
                if m['label'] in FORM and m['value'].isdigit():row.setdefault(m['label'],m['value'])
            if len(row)==3:break
        if len(row)==3:records[name]=row
    return records

def verify_record(block,owner,speech,metrics,record,points):
    """Check season W/D/L against dated games. Never change the transcript."""
    from .football_story import FORM,GAMES,group_results
    if re.search(r"so.nggi|oxirgi|o.zaro|ketma.ket|uyda|safarda|maydon|avvalgi|o.tgan|qarshi|kubog|derbi",speech):
        return metrics,''
    form={m['label']:m['value'] for m in metrics if m['label'] in FORM}
    if len(form)!=3 or sum(m['label'] in FORM for m in metrics)!=3:return metrics,''
    conflict={k for k in FORM if record[k]!=form[k]}
    if not conflict:return metrics,''
    games=sum(map(int,record.values()))
    totals=[m['value'] for m in metrics if m['label']==GAMES]
    if totals and totals!=[str(games)]:return metrics,''
    # A season table must not be used to rewrite a different run. Require
    # either its stated game total or the points following the three outcomes.
    if not totals and not re.search(r"\b"+str(points)+r"\s+(?:ta )?(?:ochko|ach\w*)\b",speech):
        return metrics,''
    rows=group_results(block,recent=False).get(owner,[])
    if (len(conflict)==1 and len(rows)==games and len({r['date'] for r in rows})==games
            and all(m['value']==str(points) for m in metrics if m['label']==PTS)
            and 3*int(record[FORM[0]])+int(record[FORM[1]])==points
            and all(sum(r['result']==code for r in rows)==int(record[k]) for k,code in zip(FORM,'WDL'))):
        revised=[dict(m,value=record[m['label']]) if m['label'] in conflict else m for m in metrics]
        return revised,'Распознанное число исправлено по итогам всех матчей и таблице сценария. Сверьте с речью.'
    # Do not draw a complete distribution from disputed numbers.
    return ([m for m in metrics if m['label'] not in conflict],
            'Итоги сезона расходятся со сценарием. Спорные показатели скрыты до проверки.')

def corroborated_pair(text,table):
    """Two correct points and two owners, allowing one damaged club suffix."""
    if len(table)!=2 or table[0]['points']==table[1]['points']:return []
    s=clean(text)
    if re.search(CAUTION+r"|emas|farq|oldinda|ortda|prognoz|tanlov|\?",s):return []
    points=list(re.finditer(r"\b(\d+)\s+(?:ta )?ochko",s))
    if len(points)!=2 or {int(p[1]) for p in points}!={r['points'] for r in table}:return []
    teams=[r['team'] for r in table]
    start=0;confirmed=0;result=[]
    for p in points:
        fragment=s[start:p.start()]
        name=next(r['team'] for r in table if r['points']==int(p[1]))
        owners=matches(teams,fragment)
        if owners:
            if [r[2] for r in owners]!=[name]:return []
            confirmed+=1
        else:
            # Require a unique long name prefix in the appropriate clause.
            prefix=norm(name)[:4]
            if len(prefix)<4 or sum(norm(t).startswith(prefix) for t in teams)!=1:return []
            if not re.search(r"\b"+re.escape(prefix)+r"\w{2,}",fragment):return []
        result.append((name,p[1]));start=p.end()
    return result if confirmed else []

def scenes(block,lines,cards):
    if block.kind!='analysis' or not block.script or not lines:return cards
    teams=block_teams(block.title)
    if not all(teams):return cards
    table=standings(block.script,teams);history=meetings(block.script,teams);game=schedule(block.script)
    from .football_angles import scenario,duel,scoring,frequency
    from .local_ai import enabled
    choose_duel=not enabled()
    output=list(cards);seen=set()
    for i,line in enumerate(lines):
        if not line.text or str(i) in block.card_overrides:continue
        speech=line.recognized or line.text
        s=clean(speech)
        if re.search(r"telegram|obuna|prognoz|tanlov|\?",s):continue
        near=' '.join(l.recognized or l.text for l in lines[i:] if l.start<line.start+8 and l.text)
        names={t for _,_,t in matches(teams,near)}
        key='';details={};start=line.start
        if game and 'matchday' not in seen and start-lines[0].start<28 and 'toshkent' in s and names:
            times=re.findall(r"\b\d{1,2}:\d{2}\b",s)
            if times and game['kickoff'] not in times:continue
            key='matchday';title='O‘YIN VAQTI';details=game
            # Keep the opening fixture on air before the venue transition.
            start=max(start,lines[0].start+3.1)
        elif table and 'table' not in seen and len(names)==2 and re.search(r"ochko|o'rin",s) and not re.search(CAUTION,s):
            # Two independent points values, or both exact positions.
            local=speech if len(matches(teams,speech))==2 else near
            values=facts(local,'TURNIR JADVALI')
            pts={int(m['value']) for m in values if m['label']==PTS and m['value'].isdigit()}
            ranks={int(m['value']) for m in values if m['label']==RANK and m['value'].isdigit()}
            if not (pts=={r['points'] for r in table} or ranks=={r['rank'] for r in table}):continue
            if pts-{r['points'] for r in table} or ranks-{r['rank'] for r in table}:continue
            owned=owned_facts(teams,local)
            if any(owned.get((r['team'],label),set())!={str(r[field])}
                   for label,field,seen_values in ((PTS,'points',pts),(RANK,'rank',ranks))
                   for r in table if len(seen_values)==2 or (r['team'],label) in owned):continue
            key='table';title='TURNIR JADVALI';details=dict(table=table,show_rank=len(ranks)==2)
        elif history and 'meetings' not in seen and re.search(r"o.zaro|tarix|der[bv]i",s):
            group=clean(' '.join(l.recognized or l.text for l in lines[i:] if l.start<line.start+20))
            if len(matches(teams,group))<2 or not re.search(r'hisob|so[bp]ida|\d:\d',group):continue
            if not re.search(r"o.zaro|tarix",s) and not re.search(r"yil|yanvar|mart|noyabr|oktabr|may\b",group):continue
            key='meetings';title='O‘ZARO UCHRASHUVLAR';details=dict(meetings=history)
        if not key and line.recognized.strip() and line.end-line.start>=2.6:
            # No multi-line joins across cuts or other speakers. Hypotheses are
            # explicitly titled as such and never acquire numerical metrics.
            situation=scenario(speech)
            goals=scoring(speech,teams)
            share=frequency(speech,teams)
            if share and 'frequency' not in seen:
                witnesses=[frequency(row,teams) for row in block.script.splitlines()]
                same=[w for w in witnesses if w and w['team']==share['team'] and w['scored']==share['scored']]
                if not same or any(w!=share for w in same):continue
                key='frequency';details=share
                title='HUJUM BARQARORLIGI' if share['scored'] else 'DAXLSIZ DARVOZA'
            elif goals and 'scoring' not in seen:
                records=[scoring(row,teams) for row in block.script.splitlines() if 'gol' in norm(row)]
                conflict=any(g and g['period']==goals['period'] and g['rounds']==goals['rounds']
                             and (not g['team'] or not goals['team'] or g['team']==goals['team'])
                             and g['goals']!=goals['goals'] for g in records)
                if conflict:continue
                key='scoring';title='HUJUM SAMARADORLIGI';details=goals
            elif situation and 'scenario' not in seen:
                key='scenario';title='EHTIMOLIY SSENARIY';details=situation
            elif 'duel' not in seen and len(names)==2 and (choose_duel or 'ochko' in s):
                pair=duel(block,speech)
                if pair and (pair.get('review') or choose_duel and any(duel(block,row)==pair for row in block.script.splitlines())):
                    key='duel';title='JAMOALAR TAQQOSLOVI';details=pair
        if not key:continue
        protected=[c for c in output if c.asset or c.review_id or c.visual.get('sport')!='football'
                   or c.visual.get('feature') or c.visual.get('results') or str(c.line) in block.card_overrides]
        start=max([start]+[c.end for c in protected if c.start<=start<c.end])
        if start>line.end+.15:continue
        end=min([lines[-1].end,start+(5.8 if key=='meetings' else 4.65)]+[c.start for c in protected if c.start>start])
        if key in ('duel','scenario','scoring','frequency'):
            end=min(end,line.end)
            if any(c.line==i and c in protected for c in output):continue
        if end-start<2.6:continue
        data=visual(speech,title)
        data.update(feature=key,teams=details.get('teams',teams),details=details,speech=speech)
        # Keep the candidate in the original line. Never erase a manual cue.
        output=[c for c in output if c.line!=i or c in protected]
        reason=line.review_reason if key in ('duel','scenario','scoring','frequency') else 'Данные из таблицы сценария. Сверьте со словами ведущего.'
        if details.get('review'):reason='Одно число распознано неточно. Сверьте очки обеих команд со сценарием перед экспортом.'
        output.append(Card(start,end,title,data['source'],line=i,visual=data,review_reason=reason))
        seen.add(key)
    return output
