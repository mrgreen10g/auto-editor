import json,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
from hockey_editor.model import Project
from hockey_editor.profiles import group_for,group_profiles,apply_profile,presenter_for
from hockey_editor.mobile_inputs import Inputs,selected_presenter
from hockey_editor.mini_bridge import Bridge
from hockey_editor.mini_server import RemoteError
from test_mini_app import app_fixture

class SaidPresenterTests(unittest.TestCase):
 def test_same_formats_and_project_roundtrip(self):
  with tempfile.TemporaryDirectory() as tmp:
   for kind in ('long','shorts'):
    self.assertEqual(group_profiles('said_'+kind),group_profiles('uz_'+kind))
    for profile,_ in group_profiles('said_'+kind):
     p=Project(presenter='said');apply_profile(p,profile)
     self.assertTrue(all(b.language=='uz' for b in [p.intro,*p.blocks,p.outro]))
     path=Path(tmp)/'project.hockeyproj';p.save(path);q=Project.load(path)
     self.assertEqual(group_for(q.profile,q.presenter),'said_'+kind)
     self.assertEqual(q.settings.height>q.settings.width,kind=='shorts')
   apply_profile(p,'ru_football');self.assertEqual(p.presenter,'egor')
 def test_legacy_defaults(self):
  self.assertEqual(group_for('uz_combat'),'uz_long')
  self.assertEqual(presenter_for('uz_football'),'sardor')
  self.assertEqual(group_for('ru_hockey_shorts'),'ru_shorts')
 def test_draft_persists_and_activates_said(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);app=app_fixture(root);bridge=Bridge(app);inputs=Inputs(bridge,root/'index.json');bridge.inputs=inputs
   args=dict(parent=str(root),name='Саид выпуск',profile='uz_football',presenter='said',request='said-request-01')
   ident=inputs.create(args)['id'];d=inputs.load(ident)
   self.assertEqual(d['presenter'],'said')
   with self.assertRaises(RemoteError):inputs.create(dict(folder=d['folder'],profile=d['profile'],presenter='sardor',request='other-request-02'))
   host=root/'host.mp4';host.write_bytes(b'host')
   d.update(intro={'kind':'intro','language':'uz'},outro={'kind':'outro','language':'uz'},blocks=[{'title':'Arsenal — Milan','script':'Arsenal kuchli jamoa.','language':'uz'}],files=[dict(id='host',role='host',status='ready',path=str(host))])
   inputs.save(d);inputs.summary=Mock(return_value={'problems':[]});app.restore_plan=Mock();app.status.set=Mock()
   result=inputs.activate(dict(id=ident,revision=bridge.revision()))
   self.assertEqual(app.project.presenter,'said');self.assertEqual(Project.load(result['project']).presenter,'said')
 def test_language_validation(self):
  with self.assertRaises(RemoteError):selected_presenter(dict(profile='ru_football',presenter='said'))
