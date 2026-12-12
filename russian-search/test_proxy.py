import unittest,tempfile,json,os
from unittest.mock import patch
import proxy
class Tests(unittest.TestCase):
 def test_merge(self):
  a=b'<rss><channel><item><guid>1</guid></item></channel></rss>';b=b'<rss><channel><item><guid>1</guid></item><item><guid>2</guid></item></channel></rss>'
  self.assertEqual(proxy.count(proxy.merge(a,b,100)),2)
 def test_cache(self):
  with tempfile.TemporaryDirectory() as d,patch.object(proxy,'DB',d+'/cache.db'),patch.object(proxy,'TK','test'),patch.object(proxy,'fetch',side_effect=[json.dumps({'tv_results':[{'id':1}]}).encode(),json.dumps({'name':'Чернобыль'}).encode()]) as f:
   self.assertEqual(proxy.resolve({'tvdbid':'123'}),'Чернобыль');self.assertEqual(proxy.resolve({'tvdbid':'123'}),'Чернобыль');self.assertEqual(f.call_count,2)
 def test_route(self):
  with patch.object(proxy,'tmdb_opener') as t,patch.object(proxy,'opener') as l:
   for m in (t,l): m.open.return_value.__enter__.return_value.read.return_value=b'ok'
   proxy.fetch('https://api.themoviedb.org/3/configuration');proxy.fetch('http://192.168.1.94:8989/api/v3/series');self.assertEqual(t.open.call_count,1);self.assertEqual(l.open.call_count,1)
 def test_settings(self):
  with tempfile.TemporaryDirectory() as d,patch.object(proxy,'DB',d+'/cache.db'):
   self.assertEqual(proxy.settings(),proxy.DEFAULT_SETTINGS)
   v={'translation':False,'cache_hours':24,'result_limit':100}
   self.assertEqual(proxy.admin(dict(v,action='save_settings'))['settings'],v)
   self.assertEqual(proxy.admin({'action':'settings'})['settings'],v)
   with self.assertRaises(ValueError):proxy.save_settings(dict(v,cache_hours=0))
   self.assertEqual(proxy.settings(),v)
if __name__=='__main__': unittest.main()
