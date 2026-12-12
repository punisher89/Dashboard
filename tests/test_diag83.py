import unittest
from unittest.mock import patch
import updater

class DiagnosticsTests(unittest.TestCase):
 def test_states(self):
  rows=[{'id':i,'name':str(i),'enableInteractiveSearch':i!=4,'fields':[{'name':'apiKey','value':'SECRET'}]} for i in range(1,5)]
  statuses=[{'indexerId':1,'disabledTill':'2030-01-01T00:00:00Z'},{'indexerId':2,'mostRecentFailure':'2020-01-01T00:00:00Z'}]
  result=updater.diag83_rows(rows,statuses,1700000000)
  self.assertEqual([r['state'] for r in result],['blocked','failure_recorded','no_failure_reported','disabled'])
  self.assertNotIn('SECRET',str(result))
 def test_invalid_date(self):
  result=updater.diag83_rows([{'id':1,'enableRss':True}],[{'indexerId':1,'disabledTill':'bad'}],1700000000)
  self.assertEqual(result[0]['state'],'no_failure_reported')
 def test_schedule(self):
  with patch.object(updater,'diag83_config',return_value={'enabled':True,'interval':900,'last':1000}),patch.object(updater,'config81_read') as read:
   updater.diag83_tick(1001)
   read.assert_not_called()
 def test_api_failure(self):
  with patch.object(updater,'diag83_config',return_value={'enabled':True,'interval':900,'last':0}),patch.object(updater,'diag83_save'),patch.object(updater,'config81_read',side_effect=RuntimeError('SECRET')),patch.object(updater,'diag83_publish') as publish:
   updater.diag83_tick(1000)
   self.assertEqual(publish.call_args.args[1]['error'],'RuntimeError')
   self.assertNotIn('SECRET',str(publish.call_args))
