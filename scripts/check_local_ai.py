"""Windows smoke test: verified real downloads, runtime startup and RU/UZ inference.
No user recordings or scripts are used. Called only by the explicit AI workflow.
"""
import json,os,sys,tempfile,threading,time
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hockey_editor import local_ai,ai_config

def main():
    root=Path(__file__).resolve().parents[1]/'build';root.mkdir(exist_ok=True)
    results=[];cancel=threading.Event()
    config=dict(model='balanced',threads=4,context=4096,tasks=4,seconds=300)
    with tempfile.TemporaryDirectory(prefix='auto-editor-ai-') as tmp,patch.object(local_ai,'home',return_value=Path(tmp)),patch('hockey_editor.ai_config.preferences.read',return_value={'local_ai':config}):
        start=time.monotonic();local_ai.install(cancel,lambda m:print(m,flush=True))
        installed=time.monotonic();assert local_ai.ready()
        from hockey_editor.ai_benchmark import run
        report=run(cancel,lambda m:print(m,flush=True))
        report['install_seconds']=round(installed-start,2)
        from hockey_editor.football_director import direct
        from hockey_editor.timeline import Line
        from types import SimpleNamespace
        sample=['Mezbonlar yuqori pressing bilan himoyani yorib o‘tadi.',
                'Jamoa beshta o‘yinda to‘rtta g‘alaba qozondi va o‘n ikkita gol urdi.']
        plan=SimpleNamespace(lines=[Line(s,i*5,i*5+4,recognized=s) for i,s in enumerate(sample)])
        with local_ai.Session(cancel) as session:
            actions=direct(plan,SimpleNamespace(script=''),session,Path(tmp),config,time.monotonic()+120,cancel,print)
        print('UZ DIRECTOR',actions,flush=True)
        report['football_actions']=actions
        assert any(row['show'] in ('full','side','push') and row['role']=='analysis' for row in actions.values())
        from hockey_editor.model import Project,Block
        from hockey_editor.timeline import Plan
        from hockey_editor.football_planner import Reader,sections,outline,select,audit
        from hockey_editor.football_schedule import inputs,schedule,summary
        block=Block('Paxtakor — Nasaf',script='\n'.join(sample),language='uz',sport='football')
        project=Project(profile='uz_football',blocks=[block])
        episode=Plan(0,10,[[0,10]],plan.lines,[],[],[],10,edit_baseline={'cards':[],'inserts':[]})
        parts=sections(project,episode,0)
        obs={i:dict(frame='medium',movement='low',left='clear',light='bright') for i in range(len(sample))}
        with local_ai.Session(cancel) as session:
            reader=Reader(session,tmp,config,cancel,print)
            overview=outline(reader,parts)
            options,clips=inputs(project,episode,parts)
            rows,choices=select(reader,parts,overview,episode,obs,options)
            first,_=schedule(project,episode,parts,options,clips,choices,{},obs)
            changes=audit(reader,parts,episode,rows,summary(first,True))
            final,_=schedule(project,episode,parts,options,clips,choices,changes,obs)
        report['episode']=dict(stats=dict(reader.stats),choices=choices,changes=changes,final=summary(final,True))
        print('UZ EPISODE',report['episode'],flush=True)
        assert all(reader.stats[s] for s in ('outline','plan','audit'))
        assert set(choices)=={0,1} and [choices[i]['ref'] for i in range(2)]==[0,1]
        assert not any(c['show']=='duplicate' for c in changes.values())
        assert any(c.line==1 and c.visual.get('metrics') for c in final.cards)
        (root/'local-ai-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('Local AI install and inference passed.',flush=True)

if __name__=='__main__':main()
