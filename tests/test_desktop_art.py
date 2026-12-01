import unittest,tempfile
from pathlib import Path
from PIL import Image
from hockey_editor.desktop_art import logo,emblem
class DesktopArtTests(unittest.TestCase):
 def test_icon_sizes_alpha_and_ico(self):
  for n in (16,32,48,128,256):
   im=logo(n);self.assertEqual(im.size,(n,n));self.assertLess(im.getpixel((0,0))[3],8)
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'app.ico';logo().save(p,format='ICO',sizes=[(16,16),(32,32),(48,48),(256,256)])
   with Image.open(p) as im:self.assertIn((16,16),im.ico.sizes());self.assertIn((256,256),im.ico.sizes())
 def test_distinct_sport_symbols(self):
  data=[]
  for sport in ('football','combat','hockey','cs'):
   im=emblem(sport);self.assertEqual(im.size,(160,106));self.assertTrue(im.getbbox());data.append(im.tobytes())
  self.assertEqual(len(set(data)),4)
