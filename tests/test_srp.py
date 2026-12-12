import json,time,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import updater

class BridgeTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory()
  self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name)
  p=patch.object(updater,'R',self.root);p.start();self.addCleanup(p.stop)
 def status(self):
  return json.loads((self.root/'srp60.status').read_text())
 def test_running_stats(self):
  with patch.object(updater.subprocess,'check_output',side_effect=['running',json.dumps({'searches':3,'version':'1.1','tmdb_proxy':True,'secret':'hidden'})]):
   updater.srp60()
  self.assertEqual(self.status()['stats']['searches'],3)
  self.assertNotIn('secret',self.status()['stats'])
  self.assertEqual((self.root/'srp60.status').stat().st_mode & 0o777,0o644)
 def test_restart(self):
  (self.root/'srp60.request').write_text(json.dumps({'action':'restart','t':time.time()}))
  with patch.object(updater.subprocess,'check_output',side_effect=[b'', 'running','{}']) as run:
   updater.srp60()
   self.assertEqual(run.call_args_list[0].args[0],['docker','restart','sonarr-russian-search'])
  self.assertFalse((self.root/'srp60.request').exists())
 def test_invalid_action(self):
  (self.root/'srp60.request').write_text(json.dumps({'action':'rm','t':time.time()}))
  with patch.object(updater.subprocess,'check_output') as run:
   updater.srp60()
   run.assert_not_called()
  self.assertEqual(self.status()['error'],'ValueError')
 def test_stopped(self):
  with patch.object(updater.subprocess,'check_output',return_value='exited') as run:
   updater.srp60()
   self.assertEqual(run.call_count,1)
  self.assertEqual(self.status()['state'],'exited')
 def test_missing(self):
  with patch.object(updater.subprocess,'check_output',side_effect=OSError):
   updater.srp60()
  self.assertEqual(self.status()['error'],'OSError')

 def test_radarr_periodic_target(self):
  with patch.object(updater,'S',self.root),patch.object(updater,'sync71',return_value={'t':1000,'rows':[]}) as run:
   updater.sync72_control({'operation':'on','target':'radarr','interval':900,'ids':[12]})
   self.assertEqual(updater.sync72_config()['target'],'radarr')
   updater.sync72_tick(1000)
   run.assert_called_once_with({'operation':'auto','ids':[12],'target':'radarr'})
   updater.sync72_tick(1001)
   self.assertEqual(run.call_count,1)
   updater.sync72_control({'operation':'off'})
   updater.sync72_tick(3000)
   self.assertEqual(run.call_count,1)
