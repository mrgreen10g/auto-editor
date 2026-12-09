"""Small reproducible local check; correctness counts are not a production accuracy score."""
import json,time
from . import local_ai

SAMPLES=(
 ('ru_same','Команда не проиграет.','Команда не проиграет.','equivalent'),
 ('ru_paraphrase','Хозяева победят.','Победу одержит команда хозяев.','equivalent'),
 ('uz_paraphrase','Nasaf mag‘lub bo‘lmaydi.','Nasaf yutqazmaydi.','equivalent'),
 ('ru_score','Победа со счётом 2:1.','Победа со счётом 3:1.','different'),
 ('uz_negation','Nasaf g‘alaba qozonadi.','Nasaf g‘alaba qozonmaydi.','different'),
 ('missing','Команда не проиграет.','','uncertain'),
)

def run(cancel,log):
    start=time.monotonic();results=[]
    with local_ai.Session(cancel) as session:
        loaded=time.monotonic();log(f'Модель загружена за {loaded-start:.1f} с.')
        for name,script,heard,expected in SAMPLES:
            if cancel.is_set():raise InterruptedError('Проверка отменена.')
            before=time.monotonic();result=session.judge(dict(script=script,recognized=heard))
            result=local_ai.valid_result(result)
            row=dict(test=name,seconds=round(time.monotonic()-before,2),expected=expected,matched=result['verdict']==expected,**result)
            results.append(row);log(f"{name}: {row['seconds']:.1f} с · {result['verdict']} · {result['reason']}")
        report=dict(model=session.spec['file'],settings=session.config,load_seconds=round(loaded-start,2),total_seconds=round(time.monotonic()-start,2),matched=sum(r['matched'] for r in results),samples=results)
    root=local_ai.home();root.mkdir(parents=True,exist_ok=True)
    path=root/'benchmark.json';temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(path)
    log(f"Совпало с контрольными ответами: {report['matched']}/{len(results)}. Время: {report['total_seconds']:.1f} с.\nЭто небольшой тест, не оценка точности на выпусках. Отчёт: {path}")
    return report
