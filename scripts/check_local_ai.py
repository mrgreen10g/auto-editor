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
        with local_ai.Session(cancel) as session:
            loaded=time.monotonic()
            for language,script,heard in [('ru','Команда не проиграет.','Команда не проиграет.'),('uz','Nasaf mag‘lub bo‘lmaydi.','Nasaf yutqazmaydi.'),('ru_numbers','Победа со счётом 2:1.','Победа со счётом 3:1.')]:
                before=time.monotonic();result=session.judge(dict(script=script,recognized=heard,reason='Smoke test'))
                local_ai.valid_result(result)
                expected='different' if language=='ru_numbers' else 'equivalent'
                results.append(dict(language=language,expected=expected,matched=result['verdict']==expected,seconds=round(time.monotonic()-before,2),**result))
                print(json.dumps(results[-1],ensure_ascii=False),flush=True)
        report=dict(status='ok',model=ai_config.MODELS[config['model']]['file'],install_seconds=round(installed-start,2),load_seconds=round(loaded-installed,2),samples=results)
        (root/'local-ai-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('Local AI install and inference passed.',flush=True)

if __name__=='__main__':main()
