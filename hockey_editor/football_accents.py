"""One shared creative pass over verified chart, heading and framing options."""
from .football_planner import clipped,encode,valid_items

ACCENTS="""Choose standout moments for an Uzbek football broadcast. Each row has ONE feasible offer. Choose full to turn a basic statistics card into a visual comparison chart for a useful trend. Choose side to introduce a new topic with its verified heading. Choose push to emphasize a strong spoken point on a steady medium shot. Choose none for repetition, filler or an unnecessary change. Prefer clear statistics and distinct ideas. Seek a visual highlight in each match where justified. Do not mix matches or invent claims. Return one choice per ID."""


def choose_accents(reader,parts,plan,options):
    """Offer one pass across matches. A deliberate pass also leaves the queue."""
    candidates=[]
    for group,part in enumerate(parts):
        for i in sorted(part['picks']):
            item=options[i]
            allowed=item.get('available',())
            if item['locked'] or item.get('duel') or item.get('footage'):continue
            if item.get('feature') and 'full' in allowed:
                action='full'
            elif item.get('side_topic') and 'side' in allowed:
                action='side'
            elif item['card']=='gap' and 'push' in allowed:
                action='push'
            else:continue
            row=dict(id=i,match=group,offer=action,speech=clipped(plan.lines[i].recognized,135))
            if action!='push':row['graphic']=item.get('feature') or item['side_topic']
            candidates.append(row)
    if not candidates:return {}
    # Fill a single small request, giving each match a chance at a chart first.
    rows=[];used=0;seen=set()
    for r in sorted(candidates,key=lambda x:('full','side','push').index(x['offer'])):
        key=(r['match'],r['offer'])
        if key in seen:continue
        rows.append(r);seen.add(key)
    ordered=rows+[r for r in candidates if r not in rows]
    rows=[]
    for r in ordered:
        size=len(encode(r).encode())+1
        if used+size>reader.config['context']*.72 or len(rows)>=min(12,reader.config['tasks']):break
        rows.append(r);used+=size
    if not rows:return {}
    rows.sort(key=lambda r:r['id'])
    answers=reader.request('beats',ACCENTS,dict(rows=rows),20*len(rows)+36,reserve=reader.config['seconds']*.5)
    valid=valid_items(answers,rows)
    choices={}
    for row in rows:
        i=row['id'];action=row['offer']
        verdict=valid.get(i,{}).get('verdict')
        if verdict not in (action,'none'):continue
        # A refusal is a decision too. Never ask a second prompt to reverse it.
        choices[i]=dict(role='analysis',show=verdict,focus='',ref=-1)
        parts[row['match']]['picks'].discard(i)
    reader.stats['nominated']+=sum(c['show']!='none' for c in choices.values())
    return choices
