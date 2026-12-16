import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from hockey_editor import notifications, run_stats
from hockey_editor.model import Project


class ProductionReport(unittest.TestCase):
    def test_render_has_own_clock_and_peak_after_an_earlier_analysis(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(run_stats, 'system_load') as load:
            app = SimpleNamespace(cache_path=lambda:Path(tmp), index=0, project=Project(), notifier=Mock())
            load.return_value = 89
            notifications.begin(app, 'analyze')
            run = app.run_stats
            run.fields.update(speech=20, ai=3, ai_status='частичный анализ', lines_total=51,
                              eligible=31, selected=18, decided=15, missed=3,
                              sections_total=8, sections_seen=7, calls=4, cached=2)
            run.save('cards', 40)
            run.close()
            load.return_value = 52
            notifications.begin(app, 'render')
            run = app.run_stats
            run.save('restore', 1)
            load.return_value = 44
            with patch.object(run_stats.time, 'monotonic',return_value=run.started+23):
                run.save('render', 20)
            run.close()
            notifications.emit(app, 'render', 'Готово')
            message = app.notifier.emit.call_args.args[2]
            app.run_stats = None
            report = run_stats.report(run_stats.current(app))
            self.assertIn(report, message)
            for value in ('За последний запуск   23 с', 'Пик ОЗУ системы за запуск   52%',
                          '1 мин 1 с', '89%', '40 с   · ранее', 'Рендер   20 с',
                          'Реплик с решением   15 из 18', 'Разделов с решением   7 из 8',
                          'Без решения   3', 'Подбор кадров   нет замера'):
                self.assertIn(value, report)
            self.assertEqual(report.count('За последний запуск'), 1)
            self.assertLess(len(message), 4000)

    def test_old_report_has_no_fabricated_session(self):
        report = run_stats.report({'cards':dict(seconds=42, ai=9, evaluated=5)})
        self.assertIn('42 с', report)
        self.assertIn('Обработано реплик   5', report)
        self.assertNotIn('За последний запуск', report)
        self.assertNotIn('из 0', report)

    def test_identity_accounts_for_voice_assignments_and_episode_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Project(whole_episode=True, host='a', hosts=['a','b'])
            app = SimpleNamespace(cache_path=lambda:Path(tmp), project=project)
            paths = [run_stats.location(app)]
            project.microphones = {'a':'mic'}
            paths.append(run_stats.location(app))
            project.microphones = {'b':'mic'}
            paths.append(run_stats.location(app))
            project.intro.script = 'Another intro'
            paths.append(run_stats.location(app))
            self.assertEqual(len(set(paths)), 4)
