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
   with patch.object(updater,'media90_poll',return_value={}):updater.media90_tick()
   public=json.loads((Path(d)/'media90.status').read_text())
   self.assertEqual(public['instances'][0]['id'],'sonarr1')
   self.assertNotIn('fixture',json.dumps(public))
   p.chmod(0o644)
   with self.assertRaises(ValueError):updater.media90_registry()

 def test_sonarr_summary(self):
  with patch.object(updater,'media90_get',side_effect=[[{'monitored':True,'statistics':{'episodeCount':12,'episodeFileCount':9}}],{'totalRecords':2}]):
   summary=updater.media90_library(self.row())
   self.assertEqual({k:summary[k] for k in ('library','monitored','missing','queue')},{'library':1,'monitored':1,'missing':3,'queue':2})
   self.assertEqual(summary['queue_items'],[])
 def test_radarr_summary(self):
  with patch.object(updater,'media90_get',side_effect=[[{'monitored':True,'hasFile':False},{'monitored':False,'hasFile':False}],{'totalRecords':0}]):
   self.assertEqual(updater.media90_library(self.row(type='radarr'))['missing'],1)
 def test_indexers(self):
  with patch.object(updater,'media90_get',return_value=[{'enable':True},{'enable':False}]):
   result=updater.media90_indexers(self.row(type='prowlarr'))
   self.assertEqual((result['total'],result['enabled']),(2,1))

 def test_events_deduplicate_and_recover(self):
  first={'t':100,'services':[{'id':'a','state':'error'}]}
  first['events']=updater.media90_events({},first)
  self.assertEqual(len(first['events']),1)
  second={'t':160,'services':first['services']}
  second['events']=updater.media90_events(first,second)
  self.assertEqual(second['events'],first['events'])
  third={'t':220,'services':[{'id':'a','state':'ok'}]}
  self.assertEqual([x['state'] for x in updater.media90_events(second,third)],['error','ok'])
