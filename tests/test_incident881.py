import unittest,tempfile,pathlib
from unittest.mock import patch
import updater

class IncidentTests(unittest.TestCase):
 def test_incidents(self):
  with tempfile.TemporaryDirectory() as tmp,patch.object(updater,'S',pathlib.Path(tmp)),patch.object(updater,'torznab881',return_value='error'):
   d={'attempts':[120]}
   updater.incident881(d,100,'failed',None,'failed')
   updater.incident881(d,120,'failed',None,'restart_pending')
   updater.incident881(d,120,'failed',None,'restarted')
   updater.incident881(d,180,'ok',None,'recovery_confirmed')
   updater.incident881({},240,'failed',None,'failed')
   updater.incident881({},300,'ok',None,'ok')
   with updater.history86_db() as db:
    result=updater.incident_summary881(db,0)
    self.assertEqual(result['mttr'],70)
    self.assertEqual(result['mtbf'],60)
    self.assertEqual(result['success'],100)
    self.assertEqual(result['rows'][1][5],'error')
    self.assertEqual(result['rows'][1][4],1)
 def test_unknown_not_success(self):
  with tempfile.TemporaryDirectory() as tmp,patch.object(updater,'S',pathlib.Path(tmp)):
   updater.incident881({},100,'failed',None,'failed')
   updater.incident881({},120,'skipped',None,'skipped')
   with updater.history86_db() as db:
    result=updater.incident_summary881(db,0)
    self.assertIsNone(result['mttr'])
    self.assertIsNone(result['success'])
    self.assertEqual(result['rows'][0][3],'unknown')
