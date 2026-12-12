import unittest,copy
from unittest.mock import patch
import updater

BASE='http://192.168.1.94:8090'
def row(i,url,key='old',implementation='Torznab'):
 return {'id':i,'implementation':implementation,'fields':[{'name':'baseUrl','value':url},{'name':'apiPath','value':'/api'},{'name':'apiKey','value':key}], 'priority':25}
class RotationTests(unittest.TestCase):
 def test_scope(self):
  a=row(1,BASE+'/3')
  self.assertEqual(updater.rotation82_targets([a,row(2,'http://192.168.1.94:9696/3'),row(3,BASE+'/4',implementation='Newznab')],BASE,'old'),[a])
 def test_mismatch(self):
  with self.assertRaises(ValueError):updater.rotation82_targets([row(1,BASE+'/3','other')],BASE,'old')
 def test_set(self):
  a=row(1,BASE+'/3');b=copy.deepcopy(a);b['fields'][2]['value']='new'
  with patch.object(updater,'rotation82_api',side_effect=[{},b]) as api:
   updater.rotation82_set({},a,'new')
   api.assert_any_call({},'/api/v3/indexer/1',b)
   self.assertEqual(a['fields'][2]['value'],'old')
 def test_verify_failure(self):
  a=row(1,BASE+'/3')
  with patch.object(updater,'rotation82_api',side_effect=[{},a]):
   with self.assertRaises(RuntimeError):updater.rotation82_set({},a,'new')
 def test_restore(self):
  a=row(1,BASE+'/3');b=row(2,BASE+'/4')
  with patch.object(updater,'rotation82_set',side_effect=[RuntimeError(),None]) as fn:
   self.assertEqual(updater.rotation82_restore({},[a,b],'old'),1)
   self.assertEqual(fn.call_count,2)
