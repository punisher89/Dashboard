import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import updater

class MediaRegistryTests(unittest.TestCase):
 def row(self,**changes):
  return dict(dict(id='sonarr1',type='sonarr',name='Sonarr',url='http://192.168.1.94:8989',token='fixture',enabled=True),**changes)
 def test_multiple(self):
  rows=updater.media90_validate([self.row(),self.row(id='sonarr2')])
  self.assertEqual(len(rows),2)
  self.assertNotIn('fixture',json.dumps(updater.media90_public(rows)))
 def test_reject(self):
  for changes in ({'url':'http://8.8.8.8:80'},{'url':'http://localhost:80'},{'url':'http://user@192.168.1.94:80'},{'enabled':1},{'type':'unknown'},{'id':'../bad'}):
   with self.subTest(changes=changes),self.assertRaises(ValueError):updater.media90_validate([self.row(**changes)])
  with self.assertRaises(ValueError):updater.media90_validate([self.row(),self.row()])
 def test_private_file(self):
  with tempfile.TemporaryDirectory() as d,patch.object(updater,'S',Path(d)),patch.object(updater,'R',Path(d)):
   p=Path(d)/'media90.json'
   p.write_text(json.dumps([self.row()]))
   p.chmod(0o600)
   updater.media90_tick()
   public=json.loads((Path(d)/'media90.status').read_text())
   self.assertEqual(public['instances'][0]['id'],'sonarr1')
   self.assertNotIn('fixture',json.dumps(public))
   p.chmod(0o644)
   with self.assertRaises(ValueError):updater.media90_registry()
