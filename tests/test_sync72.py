import unittest,tempfile,pathlib
from unittest.mock import patch
import updater

class PeriodicSyncTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory()
  self.addCleanup(self.tmp.cleanup)
  root=pathlib.Path(self.tmp.name)
  for name in ('R','S'):
   p=root/name;p.mkdir()
   mock=patch.object(updater,name,p);mock.start();self.addCleanup(mock.stop)
 def test_disabled_default(self):
  with patch.object(updater,'sync71') as run:
   updater.sync72_tick(10000)
   run.assert_not_called()
 def test_schedule_and_failure(self):
  updater.sync72_control({'operation':'on','interval':900,'ids':[4,7]})
  with patch.object(updater,'sync71',return_value={'t':10000,'error':'HTTPError'}) as run:
   updater.sync72_tick(10000)
   updater.sync72_tick(10001)
   self.assertEqual(run.call_count,1)
   run.assert_called_with({'operation':'auto','ids':[4,7]})
   self.assertEqual(updater.sync72_config()['last'],10000)
   updater.sync72_tick(10900)
   self.assertEqual(run.call_count,2)
   updater.sync72_control({'operation':'off'})
   updater.sync72_tick(20000)
   self.assertEqual(run.call_count,2)
 def test_invalid_interval(self):
  with self.assertRaises(ValueError):updater.sync72_control({'operation':'on','interval':1})
 def test_manual_trigger(self):
  updater.sync72_control({'operation':'on','interval':3600,'ids':[4]})
  with patch.object(updater,'sync71',return_value={'t':10000,'rows':[]}) as run:
   updater.sync72_tick(10000)
   updater.sync72_control({'operation':'now'})
   updater.sync72_tick(10001)
   self.assertEqual(run.call_count,2)
 def test_empty_selection(self):
  with self.assertRaises(ValueError):updater.sync72_control({'operation':'on','interval':900,'ids':[]})
 def test_legacy_config_disabled(self):
  updater.sync72_save({'enabled':True,'interval':900,'last':0})
  self.assertFalse(updater.sync72_config()['enabled'])
  with patch.object(updater,'sync71') as run:
   updater.sync72_tick(10000)
   run.assert_not_called()
