import unittest
from unittest.mock import patch
import urllib.error
import updater

class ActiveDiagnosticsTests(unittest.TestCase):
 def test_probe_success(self):
  r=updater.diag84_probe('API',lambda:'OK')
  self.assertEqual(r['state'],'ok')
  self.assertGreaterEqual(r['ms'],0)
 def test_probe_error(self):
  def fail():raise urllib.error.HTTPError('http://secret',503,'secret',{},None)
  r=updater.diag84_probe('API',fail)
  self.assertEqual(r['http'],503)
  self.assertEqual(r['state'],'error')
  self.assertNotIn('secret',str(r))
 def test_independent_checks(self):
  cfg={'SONARR_URL':'http://192.168.1.94:8989','PROWLARR_URL':'http://192.168.1.94:9696','SONARR_KEY':'secret','PROWLARR_KEY':'secret','PROXY_KEY':'secret'}
  with patch.object(updater,'diag84_http',side_effect=[TimeoutError(), 'OK','OK']),patch.object(updater,'rotation82_base',return_value='http://192.168.1.94:8090'):
   r=updater.diag84_chain(cfg,[])
  self.assertEqual([x['state'] for x in r],['error','ok','ok','skipped'])
  self.assertNotIn('secret',str(r))
 def test_proxy_health_is_plain_text(self):
  with patch('urllib.request.build_opener') as build:
   response=build.return_value.open.return_value.__enter__.return_value
   response.read.return_value=b'ok'
   self.assertIn('OK',updater.diag84_http('http://localhost/health'))
   response.read.return_value=b'{}'
   with self.assertRaises(ValueError):updater.diag84_http('http://localhost/health')
