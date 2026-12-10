import unittest
from types import SimpleNamespace
from hockey_editor.review import script_context
from hockey_editor import local_ai
from hockey_editor.timeline import Line,Card
class AIReviewContextTests(unittest.TestCase):
 def test_uz_forecast_uses_anchored_sentence_not_team_heading(self):
  b=SimpleNamespace(language='uz',script='XOFFENXAYM — BAVARIYA\nMenimcha mehmonlar yutadi.')
  self.assertEqual(script_context(b,Card(0,2,'ПРОГНОЗ','XOFFENXAYM — BAVARIYA'),Line('Menimcha mehmonlar yutadi.',0,2)),'Menimcha mehmonlar yutadi.')
 def test_result_has_separate_sections(self):
  t=dict(script='a',recognized='a',reason='test')
  t['ai_review']=dict(input_key=local_ai.key(t),verdict='different',reason='Различается счёт.')
  result=local_ai.description(t)
  self.assertIn('\n\nОбъяснение:\n',result);self.assertIn('\n\nДействие:\n',result)
