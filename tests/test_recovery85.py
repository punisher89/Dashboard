import unittest
from unittest.mock import patch
import updater

class RecoveryTests(unittest.TestCase):
 def run_case(self,states,enabled=True,attempts=None,failures=2):
  d=dict(enabled=enabled,last=0,failures=failures,attempts=attempts or [],event='failed')
  with patch.object(updater,'recovery85_config',return_value=d),patch.object(updater,'recovery85_probe',side_effect=states),patch.object(updater,'recovery85_save'),patch.object(updater,'recovery85_notify'),patch.object(updater.subprocess,'check_output') as restart:
   updater.recovery85_tick(100000)
   return d,restart.call_count
 def test_disabled(self):
  self.assertEqual(self.run_case([],enabled=False)[1],0)
 def test_confirmed(self):
  d,n=self.run_case(['failed','failed'])
  self.assertEqual(n,1)
  self.assertEqual(d['event'],'restarted')
  self.assertEqual(d['attempts'],[100000])
 def test_transient(self):
  self.assertEqual(self.run_case(['failed','ok'])[1],0)
 def test_stopped(self):
  self.assertEqual(self.run_case(['skipped'])[1],0)
 def test_cooldown(self):
  self.assertEqual(self.run_case(['failed'],attempts=[99900])[1],0)
 def test_daily_limit(self):
  self.assertEqual(self.run_case(['failed'],attempts=[90000,92000,94000])[1],0)
 def test_threshold(self):
  self.assertEqual(self.run_case(['failed'],failures=1)[1],0)
