import json,os,tempfile,unittest,contextlib,io
from pathlib import Path
from unittest.mock import patch,MagicMock
import urllib.request,urllib.error
import updater

class TMDBTests(unittest.TestCase):
 def probe(self,env,op=None):
  out=io.StringIO()
  with patch.dict(os.environ,env,clear=True),patch.object(urllib.request,'build_opener',return_value=op) as build,contextlib.redirect_stdout(out):
   exec(updater.TMDB61_CODE,{})
  return json.loads(out.getvalue()),build
 def test_no_proxy_no_request(self):
  r,b=self.probe({'TMDB_TOKEN':'secret'})
  self.assertEqual(r['state'],'proxy_missing')
  b.assert_not_called()
 def test_success(self):
  op=MagicMock()
  response=op.open.return_value.__enter__.return_value
  response.status=200;response.read.return_value=b'{"images":{}}'
  r,b=self.probe({'TMDB_PROXY':'http://localhost:9000','TMDB_TOKEN':'secret'},op)
  self.assertEqual(r['state'],'ok')
  self.assertEqual(op.open.call_args.args[0].get_header('Authorization'),'Bearer secret')
  self.assertNotIn('secret',json.dumps(r))
 def test_unauthorized(self):
  op=MagicMock()
  op.open.side_effect=urllib.error.HTTPError('https://api.themoviedb.org',401,'Unauthorized',{},None)
  r,b=self.probe({'TMDB_PROXY':'http://localhost:9000','TMDB_TOKEN':'secret'},op)
  self.assertEqual((r['state'],r['http']),('unauthorized',401))
 def test_agent_filters(self):
  with tempfile.TemporaryDirectory() as tmp,patch.object(updater,'R',Path(tmp)),patch.object(updater.subprocess,'check_output',return_value='{"state":"ok","http":200,"ms":42,"token":"secret"}'):
   updater.tmdb61()
   r=json.loads((Path(tmp)/'tmdb61.status').read_text())
   self.assertEqual(r['http'],200)
   self.assertNotIn('token',r)
