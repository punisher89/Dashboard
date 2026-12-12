import unittest
import updater

class SyncTests(unittest.TestCase):
 def setUp(self):
  ns={'__name__':'test'}
  exec(updater.SYNC71_CODE,ns)
  self.sync=ns['sync']
  self.existing=[]
  self.created=[]
  self.sources=[dict(id=4,name='TV',enable=True,protocol='torrent',capabilities={'categories':[{'id':5000},{'id':2000}]}),dict(id=5,name='Disabled',enable=False,protocol='torrent'),dict(id=6,name='Movies',enable=True,protocol='torrent',capabilities={'categories':[{'id':2000}]})]
  self.schema={'implementation':'Torznab','fields':[{'name':n,'value':None} for n in ('baseUrl','apiPath','apiKey','categories')]}
 def call(self,service,path,body=None):
  if body is not None:
   self.created.append(body);self.existing.append(body);return {}
  if service=='prowlarr':return self.sources
  if path.endswith('/schema'):return [self.schema]
  return self.existing
 def test_preview(self):
  rows=self.sync(self.call,'http://192.168.1.94:8090','secret')
  self.assertEqual([r['id'] for r in rows],[4])
  self.assertEqual(rows[0]['state'],'ready')
  self.assertNotIn('secret',str(rows))
  self.assertFalse(self.created)
 def test_apply_and_duplicate(self):
  rows=self.sync(self.call,'http://192.168.1.94:8090','secret',[4])
  self.assertEqual(rows[0]['state'],'created')
  self.assertTrue(self.created[0]['enableInteractiveSearch'])
  self.assertFalse(self.created[0]['enableRss'])
  self.assertFalse(self.created[0]['enableAutomaticSearch'])
  self.assertEqual(self.sync(self.call,'http://192.168.1.94:8090','secret',[4])[0]['state'],'connected')
  self.assertEqual(len(self.created),1)
 def test_unselected(self):
  self.sync(self.call,'http://192.168.1.94:8090','secret',[99])
  self.assertFalse(self.created)
