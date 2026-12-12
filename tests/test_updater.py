import hashlib
import json
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch, MagicMock
import updater

class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.r, self.s = root/'app', root/'releases'
        self.r.mkdir(); self.s.mkdir()
        self.old = {'dashboard.py': b'x=1\n', 'index.html': b'<html>old</html>'}
        self.new = {'dashboard.py': b'x=2\n', 'index.html': b'<html>new</html>'}
        for n,b in self.old.items(): (self.r/n).write_bytes(b)
        (self.r/'admin.token').write_text('test-only')
        (self.s/'version').write_text('5.4')
        for p in (patch.object(updater,'R',self.r), patch.object(updater,'S',self.s), patch.object(sys,'argv',['updater.py']), patch.object(updater.time,'sleep'), patch.object(updater,'srp60'), patch.object(updater,'diag83_tick')):
            p.start(); self.addCleanup(p.stop)
        self.restart = patch.object(updater.subprocess,'run').start()
        self.addCleanup(patch.stopall)
        self.op = patch.object(updater.urllib.request,'build_opener').start().return_value
        self.op.open.side_effect = self.response

    def response(self, request, **kwargs):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{}' if request.full_url.endswith('/api/status') else (self.r/'index.html').read_bytes()
        return response

    def stage(self, files=None):
        with zipfile.ZipFile(self.s/'stage.zip','w') as z:
            for n,b in (files or self.new).items(): z.writestr(n,b)
        (self.s/'stage-version').write_text('v5.5')

    def request(self, action):
        (self.r/'update51.request').write_text(json.dumps({'action':action,'t':time.time()}))
        updater.main()

    def status(self):
        return json.loads((self.r/'update51.status').read_text())

    def assert_files(self, expected):
        for n,b in expected.items(): self.assertEqual((self.r/n).read_bytes(),b)

    def test_install_and_rollback(self):
        self.stage()
        inode = (self.r/'index.html').stat().st_ino
        self.request('install')
        self.assert_files(self.new)
        self.assertEqual(self.status()['message'],'Update successful')
        self.assertEqual(self.status()['current'],'v5.5')
        self.assertTrue(self.status()['rollback'])
        self.assertFalse(self.status()['staged'])
        self.assertEqual((self.r/'index.html').stat().st_ino,inode)
        self.assertEqual(updater.contents(self.s/'previous.zip'),self.old)
        self.request('rollback')
        self.assert_files(self.old)
        self.assertEqual(self.status()['current'],'5.4')
        self.assertEqual(self.status()['message'],'Rollback successful')
        self.assertEqual(self.restart.call_count,2)

    def test_failed_health_restores_previous(self):
        self.stage()
        (self.s/'auto-install').touch()
        def fail_new(request, **kwargs):
            if (self.r/'index.html').read_bytes()==self.new['index.html']:
                raise OSError('simulated outage')
            return self.response(request, **kwargs)
        self.op.open.side_effect=fail_new
        self.request('install')
        self.assert_files(self.old)
        self.assertEqual(self.status()['message'],'Update failed; previous files restored')
        self.assertFalse(self.status()['auto'])
        self.assertFalse(self.status()['staged'])
        self.assertEqual(self.status()['current'],'5.4')

    def test_invalid_archive(self):
        self.stage({'dashboard.py':b'not valid python !','index.html':b'<html>bad</html>'})
        with self.assertRaises(SyntaxError): self.request('install')
        self.assert_files(self.old)
        self.restart.assert_not_called()

    def test_bad_checksum(self):
        self.stage()
        with patch.object(sys,'argv',['updater.py','stage',str(self.s/'stage.zip'),'0'*64]):
            with self.assertRaises(ValueError): updater.main()
        self.assert_files(self.old)
        self.restart.assert_not_called()

    def test_history_persists_install_and_rollback(self):
        self.stage()
        self.request('install')
        self.request('rollback')
        rows=json.loads((self.r/'update-history.json').read_text())
        self.assertEqual([(r['action'],r['from'],r['to'],r['result']) for r in rows],
                         [('install','5.4','v5.5','success'),('rollback','v5.5','5.4','success')])
        self.assertTrue(all(r['time']>0 for r in rows))

    def test_history_records_failed_install(self):
        self.stage()
        self.op.open.side_effect=OSError('outage')
        self.request('install')
        rows=json.loads((self.r/'update-history.json').read_text())
        self.assertEqual(rows[-1]['result'],'recovery_failed')

    def full_stage(self):
        for n in updater.HOST_NAMES:
            (self.s.parent/n).write_bytes(b'# old host\n')
        with zipfile.ZipFile(self.s/'stage.zip','w') as z:
            for n,b in self.new.items(): z.writestr(n,b)
            for n in updater.HOST_NAMES: z.writestr(n,b'# new host\n')
            z.writestr('components.json',json.dumps({'schema':1,'components':list(updater.NAMES+updater.HOST_NAMES)}))
        (self.s/'stage-version').write_text('v5.8')

    def test_full_component_install_and_rollback(self):
        self.full_stage()
        self.request('install')
        for n in updater.HOST_NAMES:
            self.assertEqual((self.s.parent/n).read_bytes(),b'# new host\n')
        self.request('rollback')
        for n in updater.HOST_NAMES:
            self.assertEqual((self.s.parent/n).read_bytes(),b'# old host\n')
        self.assert_files(self.old)

    def test_incompatible_manifest(self):
        self.stage()
        with zipfile.ZipFile(self.s/'stage.zip','a') as z:
            z.writestr('components.json',json.dumps({'schema':99}))
        with self.assertRaises(ValueError): self.request('install')
        self.assert_files(self.old)
        self.restart.assert_not_called()

    def test_interrupted_transaction(self):
        updater.snapshot(self.s/'transaction.zip')
        digest=hashlib.sha256((self.s/'transaction.zip').read_bytes()).hexdigest()
        (self.s/'transaction87.json').write_text(json.dumps({'before':'5.4','target':'8.7','sha256':digest}))
        (self.s/'auto-install').touch()
        for n,b in self.new.items(): (self.r/n).write_bytes(b)
        self.assertTrue(updater.recover87())
        self.assert_files(self.old)
        self.assertFalse((self.s/'transaction87.json').exists())
        self.assertFalse((self.s/'auto-install').exists())

    def test_auto_switch(self):
        self.request('auto_on')
        self.assertTrue(self.status()['auto'])
        self.request('auto_off')
        self.assertFalse(self.status()['auto'])

    def test_failed_check_does_not_install_stale_archive(self):
        self.stage()
        with patch.object(updater,'github',return_value=False):
            self.request('update_now')
        self.assert_files(self.old)
        self.restart.assert_not_called()

if __name__=='__main__': unittest.main()
