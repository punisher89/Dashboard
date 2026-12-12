import unittest
import updater

class ConfigTests(unittest.TestCase):
 def test_urls(self):
  self.assertEqual(updater.config81_validate({'SONARR_URL':'http://192.168.1.94:8989/'}),{'SONARR_URL':'http://192.168.1.94:8989'})
  for url in ('http://127.0.0.1:80','http://169.254.169.254:80','http://example.com:80','http://192.168.1.94:80/?x=1','http://user:pass@192.168.1.94:80','http://192.168.1.94:80/a'):
   with self.assertRaises(ValueError):updater.config81_validate({'SONARR_URL':url})
 def test_secret(self):
  for key in ('abc\nOTHER=1','${HOME}','abc #comment'):
   with self.assertRaises(ValueError):updater.config81_validate({'SONARR_KEY':key})
  self.assertEqual(updater.config81_validate({'SONARR_KEY':''}),{})
  self.assertNotIn('secret',str(updater.config81_public({'SONARR_KEY':'secret'})))
 def test_merge(self):
  raw=b'# comment\nSONARR_KEY=old\nOTHER=keep\nSONARR_KEY=duplicate\n'
  self.assertEqual(updater.config81_merge(raw,{'SONARR_KEY':'new'}),b'# comment\nSONARR_KEY=new\nOTHER=keep\n')
