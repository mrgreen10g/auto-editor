import json,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
from hockey_editor import ai_benchmark as benchmark

class BenchmarkTests(unittest.TestCase):
 def test_report_distinguishes_running_from_correct(self):
  class Session:
   spec={'file':'test.gguf'};config={'threads':4}
   def __init__(self,cancel):pass
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def judge(self,task):return dict(verdict='equivalent',reason='Ответ модели')
  with tempfile.TemporaryDirectory() as folder,patch.object(benchmark.local_ai,'Session',Session),patch.object(benchmark.local_ai,'home',return_value=Path(folder)):
   report=benchmark.run(threading.Event(),lambda _:None)
   self.assertEqual(report['matched'],3)
   self.assertEqual(len(report['samples']),6)
   saved=json.loads((Path(folder)/'benchmark.json').read_text(encoding='utf-8'))
   self.assertEqual(saved,report)
   self.assertFalse(saved['samples'][3]['matched'])
 def test_cancel_does_not_replace_previous_report(self):
  class Session:
   def __init__(self,cancel):pass
   def __enter__(self):return self
   def __exit__(self,*args):pass
  with tempfile.TemporaryDirectory() as folder,patch.object(benchmark.local_ai,'Session',Session),patch.object(benchmark.local_ai,'home',return_value=Path(folder)):
   path=Path(folder)/'benchmark.json';path.write_text('previous')
   cancel=threading.Event();cancel.set()
   with self.assertRaises(InterruptedError):benchmark.run(cancel,lambda _:None)
   self.assertEqual(path.read_text(),'previous')
