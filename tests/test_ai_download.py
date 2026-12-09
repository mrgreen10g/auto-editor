import hashlib,io,ssl,tempfile,threading,unittest,urllib.error
from pathlib import Path
from unittest.mock import patch
from hockey_editor import ai_download as net
from hockey_editor import ai_config

class Response(io.BytesIO):
 def __init__(self,data,status=200,headers=None):super().__init__(data);self.status=status;self.headers=headers or {'Content-Length':str(len(data))}
 def geturl(self):return 'https://downloads.example/model'

class AIDownloadTests(unittest.TestCase):
 def test_https_context_verifies_and_combines_certificates(self):
  context=net.tls_context();self.assertEqual(context.verify_mode,ssl.CERT_REQUIRED);self.assertTrue(context.check_hostname)
  self.assertGreater(context.cert_store_stats()['x509_ca'],0)
 def test_resumes_and_checks_full_file_hash(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'model';path.with_suffix('.part').write_bytes(b'abc')
   with patch.object(net.urllib.request,'urlopen',return_value=Response(b'def',206,{'Content-Length':'3','Content-Range':'bytes 3-5/6'})) as request:
    net.download('https://example/model',path,hashlib.sha256(b'abcdef').hexdigest(),threading.Event(),lambda _:None)
    self.assertEqual(request.call_args.args[0].get_header('Range'),'bytes=3-')
   self.assertEqual(path.read_bytes(),b'abcdef')
 def test_range_ignored_restarts_instead_of_appending(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'model';path.with_suffix('.part').write_bytes(b'old')
   with patch.object(net.urllib.request,'urlopen',return_value=Response(b'new')):
    net.download('https://example/model',path,hashlib.sha256(b'new').hexdigest(),threading.Event(),lambda _:None)
   self.assertEqual(path.read_bytes(),b'new')
 def test_bad_hash_never_replaces_existing_file(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'model';path.write_bytes(b'good')
   with patch.object(net.urllib.request,'urlopen',return_value=Response(b'bad')):
    with self.assertRaises(ValueError):net.download('https://example/model',path,'0'*64,threading.Event(),lambda _:None)
   self.assertEqual(path.read_bytes(),b'good');self.assertFalse(path.with_suffix('.part').exists())
 def test_tls_failure_explains_without_disabling_verification(self):
  error=urllib.error.URLError(ssl.SSLCertVerificationError('CERTIFICATE_VERIFY_FAILED'))
  with tempfile.TemporaryDirectory() as d,patch.object(net.urllib.request,'urlopen',side_effect=error) as request:
   with self.assertRaisesRegex(ValueError,'сертификат'):net.download('https://example/model',Path(d)/'model','0'*64,threading.Event(),lambda _:None)
   self.assertEqual(request.call_count,1)
 def test_hardware_recommendations_and_limits(self):
  self.assertEqual(ai_config.recommendation(24*1024**3,16),'quality')
  self.assertEqual(ai_config.recommendation(9*1024**3,4),'balanced')
  self.assertEqual(ai_config.recommendation(None,64),'small')
  with patch.object(ai_config.preferences,'read',return_value={'local_ai':{'threads':999,'tasks':999,'context':-1}}),patch.object(ai_config.os,'cpu_count',return_value=8):
   c=ai_config.configuration();self.assertEqual((c['threads'],c['tasks'],c['context']),(8,200,2048))
