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
        (root/'local-ai-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('Local AI install and inference passed.',flush=True)

if __name__=='__main__':main()
