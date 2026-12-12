import contextlib,io,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
import updater

class TitleTests(unittest.TestCase):
 def test_resolve(self):
  mod=types.ModuleType('proxy')
  mod.resolve=lambda q:'Чернобыль: Зона отчуждения' if q['q']=='Chernobyl Zone of Exclusion' else None
  for query,state in [('Chernobyl Zone of Exclusion','ok'),('Unknown','not_found')]:
   out=io.StringIO()
   with patch.dict(sys.modules,{'proxy':mod}),patch.object(sys,'argv',['-c',query]),contextlib.redirect_stdout(out):
    exec(updater.TITLE62_CODE,{})
   self.assertEqual(json.loads(out.getvalue())['state'],state)
 def test_invalid_title(self):
  for title in [None,'','x'*201,'x\n']:
   self.assertFalse(updater.valid_title62(title))
 def test_argument_and_filter(self):
  with tempfile.TemporaryDirectory() as tmp,patch.object(updater,'R',Path(tmp)),patch.object(updater.subprocess,'check_output',return_value='{"state":"ok","title":"Русский","ms":1,"secret":"hidden"}') as run:
   title="x'; echo test"
   updater.title62(title)
   self.assertEqual(run.call_args.args[0][-1],title)
   self.assertEqual(run.call_args.args[0][-2],updater.TITLE62_CODE)
   r=json.loads((Path(tmp)/'title62.status').read_text())
   self.assertEqual(r['title'],'Русский')
   self.assertNotIn('secret',r)
