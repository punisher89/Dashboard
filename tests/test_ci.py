import unittest
from unittest.mock import patch
import dashboard

class CITests(unittest.TestCase):
 def test_workflow(self):
  with patch.object(dashboard,'ci65_fetch',side_effect=[{'workflow_runs':[{'id':123,'status':'completed','conclusion':'success','secret':'hidden'}]},{'jobs':[{'name':'Docker','steps':[{'name':'Install','conclusion':'success','secret':'hidden'}]}]}]):
   r=dashboard.ci65_workflow('proxy-lifecycle.yml')
  self.assertEqual(r['jobs'][0]['steps'][0]['conclusion'],'success')
  self.assertNotIn('secret',str(r))
 def test_no_runs(self):
  with patch.object(dashboard,'ci65_fetch',return_value={'workflow_runs':[]}):
   self.assertEqual(dashboard.ci65_workflow('tests.yml')['status'],'not_found')
 def test_cache(self):
  with patch.object(dashboard,'ci65_cache',{}),patch.object(dashboard,'ci65_attempt',0),patch.object(dashboard,'ci65_workflow',side_effect=lambda n:{'workflow':n,'status':'completed'}) as fetch:
   first=dashboard.ci65_status()
   self.assertEqual(first,dashboard.ci65_status())
   self.assertEqual(fetch.call_count,4)
 def test_stale(self):
  with patch.object(dashboard,'ci65_cache',{'runs':[{'workflow':'tests.yml','status':'completed','conclusion':'success'}]}),patch.object(dashboard,'ci65_attempt',-1000),patch.object(dashboard,'ci65_workflow',side_effect=OSError):
   r=dashboard.ci65_status()['runs'][0]
   self.assertTrue(r['stale'])
   self.assertEqual(r['conclusion'],'success')
