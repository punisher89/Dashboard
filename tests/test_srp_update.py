import io,json,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
import updater

class ProxyUpdateTests(unittest.TestCase):
 def archive(self,code):
  b=io.BytesIO()
  with zipfile.ZipFile(b,'w') as z:z.writestr('proxy.py',code)
  return b.getvalue()
 def test_candidate(self):
  self.assertEqual(updater.srp_candidate(self.archive("VERSION='1.3'"),'1.3'),b"VERSION='1.3'")
 def test_wrong_version(self):
  with self.assertRaises(ValueError):updater.srp_candidate(self.archive("VERSION='1.2'"),'1.3')
 def test_bad_python(self):
  with self.assertRaises(SyntaxError):updater.srp_candidate(self.archive("VERSION='1.3'\ninvalid !"),'1.3')
 def test_failed_install_restores(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp); app=root/'app';app.mkdir();(app/'proxy.py').write_text("VERSION='1.2'")
   def snapshot(p):
    p.mkdir();(p/'proxy.py').write_bytes((app/'proxy.py').read_bytes());(p/'image-name').touch();(p/'image-tag').touch()
   def restore(p):(app/'proxy.py').write_bytes((p/'proxy.py').read_bytes())
   with patch.object(updater,'R',root),patch.object(updater,'S',root/'releases'),patch.object(updater,'SRP_DIR',app),patch.object(updater,'srp_release',return_value=('1.3',b"VERSION='1.3'")),patch.object(updater,'srp_snapshot',side_effect=snapshot),patch.object(updater,'srp_compose',side_effect=RuntimeError),patch.object(updater,'srp_restore',side_effect=restore):
    updater.srp_update64('install')
   self.assertEqual(updater.srp_version((app/'proxy.py').read_bytes()),'1.2')
   self.assertIn('restored',json.loads((root/'srp64.status').read_text())['message'])
 def test_code_mode_and_private_backup(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp); code=root/'proxy.py'; secret=root/'.env'
   updater.atomic(code,b"VERSION='1.2'",mode=0o644)
   updater.atomic(secret,b'fixture')
   self.assertEqual(code.stat().st_mode & 0o777,0o644)
   self.assertEqual(secret.stat().st_mode & 0o777,0o600)
