import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import updater

class AdminTests(unittest.TestCase):
 def test_compare_contract(self):
  with tempfile.TemporaryDirectory() as tmp,patch.object(updater,'R',Path(tmp)),patch.object(updater.subprocess,'check_output',return_value='{"original":1,"russian":2}') as run:
   updater.srp63({'operation':'compare','id':'12','title':'Example','season':'1'})
   args=run.call_args.args[0]
   self.assertEqual(args[:5],['docker','exec','sonarr-russian-search','python','-c'])
   self.assertEqual(json.loads(args[-1]),{'action':'compare','id':'12','title':'Example','season':'1'})
   self.assertEqual(json.loads((Path(tmp)/'srp63.status').read_text())['data']['russian'],2)
 def test_extended_settings_contract(self):
  with tempfile.TemporaryDirectory() as tmp,patch.object(updater,'R',Path(tmp)),patch.object(updater.subprocess,'check_output',return_value='{}') as run:
   settings={'strategy':'combined','max_variants':4,'budget_seconds':45,'lookup_seconds':7,
             'result_cache_seconds':20,'indexer_parallelism':2,'movie_strategy':'original','tv_strategy':'inherit'}
   updater.srp63({'operation':'save_settings',**settings})
   self.assertEqual(json.loads(run.call_args.args[0][-1]),{'action':'save_settings',**settings})
 def test_invalid_operation(self):
  with tempfile.TemporaryDirectory() as tmp,patch.object(updater,'R',Path(tmp)),patch.object(updater.subprocess,'check_output') as run:
   updater.srp63({'operation':'rm'})
   run.assert_not_called()
   self.assertEqual(json.loads((Path(tmp)/'srp63.status').read_text())['error'],'ValueError')
