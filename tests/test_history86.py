import unittest,tempfile,pathlib,json
from unittest.mock import patch
import updater

class HistoryTests(unittest.TestCase):
 def test_history(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=pathlib.Path(tmp)
   with patch.object(updater,'S',p),patch.object(updater,'R',p):
    now=3000000
    for t,state,ms in [(now-31*86400,'error',None),(now-100,'ok',20),(now-50,'error',None),(now-20,'skipped',None)]:
     r={'checked':t,'chain':[{'name':'Sonarr','state':state,'ms':ms}]}
     updater.history86_record(r)
     updater.history86_record(r)
    updater.history86_event(now-10,'restarted')
    updater.history86_event(now-5,'recovery_confirmed')
    updater.history86_publish(now)
    d=json.loads((p/'history86.status').read_text())
    for period in ('1','7','30'):
     r=d['periods'][period]['services'][0]
     self.assertEqual(r['total'],3)
     self.assertEqual(r['availability'],50)
     self.assertEqual(r['ms'],20)
     self.assertEqual(d['periods'][period]['counts']['restart_commands_ok'],1)
     self.assertEqual(d['periods'][period]['counts']['recovery_confirmed'],1)
     self.assertEqual(d['periods'][period]['counts']['recovery_failed'],0)
    with updater.history86_db() as db:
     self.assertEqual(db.execute('SELECT count(*) FROM samples').fetchone()[0],3)
