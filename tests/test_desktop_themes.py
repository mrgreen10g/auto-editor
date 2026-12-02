import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from hockey_editor import drive_upload as drive, preferences, ui

class ThemeAndFolderTests(unittest.TestCase):
    def test_presenter_destinations_preserve_saved_folders(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(drive,'location',return_value=Path(tmp)/'drive.json'):
            drive.write(drive.location(),{'folders':{'uz_long':'sardorFolder','ru_shorts':'egorFolder'},'auto':False})
            c=drive.public_config()
            self.assertEqual(c['folders']['uz_long'],'sardorFolder')
            self.assertEqual(c['folders']['ru_shorts'],'egorFolder')
            self.assertEqual(c['folders']['said_long'],'')
            c['folders']['said_long']='saidFolder';drive.save_config(c)
            self.assertEqual(drive.public_config()['folders']['uz_long'],'sardorFolder')
            self.assertEqual(drive.public_config()['folders']['said_long'],'saidFolder')
        for profile in ('uz_football','uz_combat','uz_hockey'):
            self.assertEqual(drive.destination(profile,'said'),'said_long')
            self.assertEqual(drive.destination(profile+'_shorts','said'),'said_shorts')
            self.assertEqual(drive.destination(profile),'uz_long')
        self.assertEqual(drive.destination('ru_football','egor'),'ru_long')
    def test_theme_preference_does_not_replace_presets(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'prefs.json';preferences.write({'shared_presets':{'demo':{}}},p)
            data=preferences.read(p);data['interface_theme']='peach';preferences.write(data,p)
            self.assertEqual(preferences.read(p)['shared_presets'],{'demo':{}})
        self.assertEqual(set(ui.PALETTES['dark']),set(ui.PALETTES['peach']))
