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
        # Production path: real ranking and shot selection, then a cold-server
        # replay on the same input. Only synthetic utterances enter CI.
        from hockey_editor.football_edit import enhance
        from hockey_editor.run_stats import Run
        narration=sample+[
            'Buxoro safarda uchta gol urdi.', 'Mezbonlar to‘pni yaxshi nazorat qiladi.',
            'Himoyada ikkita muammo bor.', 'Tezkor qarshi hujum uchun joy bor.',
            'Jamoa ketma-ket uchta g‘alaba qozondi.', 'Nasaf 15 ochko, Buxoro esa 12 ochko.',
            'Zaxirada yana bir hujumchi bor.', 'Mehmonlar qanotlardan hujum qilishadi.',
            'Nasaf o‘z maydonida kuchli.', 'Standart vaziyatlar ham muhim.']
        demo=Plan(0,72,[[0,72]],[Line(s,6*i,6*i+5,recognized=s) for i,s in enumerate(narration)],
                  [],[],[],72,edit_baseline={'cards':[],'inserts':[]})
        block.title='Nasaf — Buxoro';block.script='\n'.join(narration)
        runtime=SimpleNamespace(project=project,cache=tmp,cancel=cancel,index=0,log=print)
        stats=Run(None)
        with patch.object(local_ai,'enabled',return_value=True),patch('hockey_editor.football_edit.observe',return_value={i:obs[0] for i in range(len(narration))}):
            for name in ('cold','warm'):
                with stats.phase('cards'):
                    edited=enhance(runtime,demo)
                row=stats.stages['cards']
                print('UZ BUDGET',name,row,flush=True)
                report[name]=row
                assert row.get('evaluated') and row['calls']<=6
                if name=='warm' and not report['cold'].get('failed'):
                    assert row['cached'] and row['calls']==0
        # Test the multi-match request shape with real inference. The same
        # local paragraph indices must map back to each match separately.
        from hockey_editor.football_budget import shortlist
        blocks=[];spans=[];lines=[]
        for i in range(8):
            title=f'Klub {i+1}'
            phrases=[f'{title} uyda {i+2} gol urdi.',f'{title} safarda {i+3} ochko oldi.']
            team=Block(title,language='uz',sport='football',script='\n'.join(phrases))
            blocks.append(team)
            spans.append(dict(block_id=team.uid,start=12*i,end=12*i+12,line_start=2*i,line_count=2))
            for phrase in phrases:
                t=6*len(lines)
                lines.append(Line(phrase,t,t+5,recognized=phrase))
        grouped=Plan(0,96,[[0,96]],lines,[],[],[],96,sections=spans,edit_baseline={'cards':[],'inserts':[]})
        project=Project(profile='uz_football',blocks=blocks)
        parts=sections(project,grouped,0)
        options,_=inputs(project,grouped,parts)
        shortlist(parts,grouped,options,config)
        with local_ai.Session(cancel) as session:
            for phase in ('batch_cold','batch_warm'):
                start=time.monotonic()
                reader=Reader(session,tmp,config,cancel,print)
                reader.fast=True
                _,choices=select(reader,parts,outline(reader,parts),grouped,{},options)
                report[phase]=dict(reader.stats,seconds=round(time.monotonic()-start,3))
                print('UZ GROUPS',phase,report[phase],flush=True)
                assert [choices[i]['ref'] for i in range(16)]==[0,1]*8
                assert reader.stats['requests']<=(4 if phase=='batch_cold' else 0)
        # Dense extended analyses used to stop after one slow ten-row answer.
        # Verify the production limits, real 4B replies and offline reuse.
        from hockey_editor.football_budget import BudgetSession
        config.update(tasks=40,seconds=600,football_mode='extended')
        blocks=[];spans=[];lines=[]
        for title,phrases in [('Nasaf',narration[:10]),('Buxoro',narration[3:])]:
            block=Block(title,language='uz',sport='football',script='\n'.join(phrases))
            blocks.append(block)
            start=len(lines)
            for s in phrases:
                t=6*len(lines)
                lines.append(Line(s,t,t+5,recognized=s))
            spans.append(dict(block_id=block.uid,start=start*6,end=len(lines)*6,
                              line_start=start,line_count=len(phrases)))
        project=Project(profile='uz_football',blocks=blocks)
        timeline=Plan(0,114,[[0,114]],lines,[],[],[],114,sections=spans,edit_baseline={'cards':[],'inserts':[]})
        for phase in ('extended_cold','extended_warm'):
            start=time.monotonic()
            parts=sections(project,timeline,0)
            options,_=inputs(project,timeline,parts)
            with BudgetSession(cancel,print,len(lines)) as session:
                reader=Reader(session,tmp,session.config,cancel,print)
                shortlist(parts,timeline,options,session.config)
                reader.fast=any(part['fast'] for part in parts)
                from hockey_editor.football_schedule import shot_options
                frames={i:dict(frame='medium',movement='low',left='clear') for i in options}
                offered=shot_options(project,timeline,parts,options,frames)
                _,choices=select(reader,parts,outline(reader,parts),timeline,frames,offered)
                report[phase]=dict(reader.stats,seconds=round(time.monotonic()-start,3))
                print('UZ EXTENDED',phase,report[phase],flush=True)
                assert len(choices)==19 and reader.stats['sections_seen']==2
                if phase=='extended_warm':
                    assert session.server is None and session.calls==0
                else:
                    assert 4<=session.calls<=5
        # Verify the same constrained verdicts used for automatic review.
        # These are generated examples. Never include a real project's text.
        from hockey_editor.football_review import verify
        from hockey_editor.review import attach
        from hockey_editor.timeline import Card
        same='Atlas 7 ta gol urdi.'
        different='Atlas 3 ta gol urdi.'
        block=Block('Atlas — Meridian',language='uz',sport='football',script=same)
        project=Project(profile='uz_football',blocks=[block])
        for phase in ('verify_cold','verify_warm'):
            lines=[Line(same,0,4,recognized=same),Line(same,5,9,recognized=same)]
            cards=[Card(i*5,i*5+4,'TAHLIL',text,line=i,review_reason='check')
                   for i,text in enumerate((same,different))]
            plan=attach(Plan(0,16,[[0,16]],lines,[],cards,[],16),block,project)
            with BudgetSession(cancel,print,len(lines)) as session:
                reader=Reader(session,tmp,session.config,cancel,print)
                counts=verify(reader,project,plan,{})
                report[phase]=dict(counts,calls=session.calls)
                print('UZ VERIFY',phase,report[phase],flush=True)
                assert [c.text for c in plan.cards if c.title=='TAHLIL']==[same]
                assert counts==dict(review_kept=1,review_removed=1,review_pending=0)
                assert session.calls==(1 if phase=='verify_cold' else 0)
        (root/'local-ai-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('Local AI install and inference passed.',flush=True)

if __name__=='__main__':main()
