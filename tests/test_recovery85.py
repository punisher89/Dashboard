import unittest
from unittest.mock import patch
import updater

class RecoveryTests(unittest.TestCase):
 def setUp(self):
  p=patch.object(updater,'incident881');p.start();self.addCleanup(p.stop)
 def run_case(self,states,enabled=True,attempts=None,failures=2):
  d=dict(instance=["a"*64,"start"],enabled=enabled,last=0,failures=failures,attempts=attempts or [],event='failed')
  with patch.object(updater,'running88',return_value=d['instance']),patch.object(updater,'recovery85_config',return_value=d),patch.object(updater,'recovery85_probe',side_effect=states),patch.object(updater,'recovery85_save'),patch.object(updater,'recovery85_notify'),patch.object(updater.subprocess,'check_output') as restart:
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
 def test_confirm_on_next_tick_only(self):
  before=['a'*64,'start']
  after=['a'*64,'again']
  for state,instance,elapsed,event in [
      ('ok',after,60,'recovery_confirmed'),
      ('failed',after,60,'recovery_failed'),
      ('skipped',None,60,'recovery_unknown'),
      ('ok',['b'*64,'again'],60,'recovery_unknown'),
      ('ok',after,301,'recovery_unknown')]:
   with self.subTest(event=event,state=state):
    d=dict(enabled=True,instance=before,last=0,failures=2,attempts=[],event='failed')
    with patch.object(updater,'recovery85_config',return_value=d),patch.object(updater,'recovery85_save'),patch.object(updater,'recovery85_notify'),patch.object(updater,'history86_event') as log,patch.object(updater,'checked88',side_effect=[('failed',before),('failed',before),(state,instance)]),patch.object(updater,'running88',side_effect=[before,after]),patch.object(updater.subprocess,'check_output') as restart:
     updater.recovery85_tick(100000)
     self.assertEqual(d['event'],'restarted')
     self.assertEqual(d['expected'],after)
     updater.recovery85_tick(100010)
     self.assertEqual(d['event'],'restarted')
     updater.recovery85_tick(100000+elapsed)
     self.assertEqual(d['event'],event)
     self.assertEqual(restart.call_count,1)
     self.assertEqual([x.args[1] for x in log.call_args_list],['restarted',event])

 def test_stop_before_restart(self):
  before=['a'*64,'start']
  d=dict(enabled=True,instance=before,last=0,failures=2,attempts=[],event='failed')
  with patch.object(updater,'recovery85_config',return_value=d),patch.object(updater,'recovery85_save'),patch.object(updater,'history86_event'),patch.object(updater,'checked88',return_value=('failed',before)),patch.object(updater,'running88',return_value=None),patch.object(updater.subprocess,'check_output') as restart:
   updater.recovery85_tick(100000)
   restart.assert_not_called()
   self.assertEqual(d['attempts'],[])
   self.assertEqual(d['event'],'skipped')
