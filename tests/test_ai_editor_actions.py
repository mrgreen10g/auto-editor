import tempfile,threading,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from hockey_editor import ai_editor,local_ai,ai_config
from hockey_editor.timeline import Plan,Line,Card,Insert
from hockey_editor.timeline_clipboard import paste
class AIEditorActionsTests(unittest.TestCase):
 def test_off_blocks_forced_review(self):
  with patch.object(local_ai,'configuration',return_value={'model':'off'}),patch.object(local_ai,'Session') as session:
   local_ai.annotate(SimpleNamespace(review_items=[{'status':'pending'}]),'',threading.Event(),print,True)
   session.assert_not_called()
 def test_clipboard_snapshot_and_bounds(self):
  p=Plan(0,10,[(0,10)],[],[],[Card(0,2,'ПРОГНОЗ','Ставка',review_id='old')],[],10)
  q=paste(p,'card',p.cards[0],5)
  self.assertEqual(len(p.cards),1);self.assertEqual(q.cards[-1].start,5)
  self.assertNotEqual(q.cards[-1].review_id,'old')
  with self.assertRaises(ValueError):paste(p,'card',p.cards[0],9)
 def test_unique_grounded_forecast_and_duplicate_abstention(self):
  class Session:
   spec={'sha':'test'}
   def __init__(self,*args):pass
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def request(self,*args):return {'choices':[{'message':{'content':'{"role":"prediction","reason":"Ставка"}'}}]}
   def judge(self,*args):return {'verdict':'equivalent'}
  for count in (1,2):
   with self.subTest(count=count),tempfile.TemporaryDirectory() as d,patch.object(local_ai,'enabled',return_value=True),patch.object(local_ai,'Session',Session),patch('hockey_editor.framing.forecast_text',return_value='Команда не проиграет.'):
    lines=[Line('Фраза',i*3,i*3+2,recognized='Команда не проиграет.') for i in range(count)]
    p=Plan(0,10,[(0,10)],lines,[],[Card(7,9,'ПРОГНОЗ','Неверный текст')],[],10)
    ai_editor.analyze(p,SimpleNamespace(edit_plan={},kind='analysis',language='ru'),d,threading.Event(),lambda _:None)
    self.assertEqual(p.cards[0].text,'Команда не проиграет.' if count==1 else 'Неверный текст')
    self.assertEqual(p.cards[0].start,0 if count==1 else 7)
