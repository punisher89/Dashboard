import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import dashboard
import updater


class Backups(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.keys.cleanup)
        with patch.object(updater, 'S', Path(cls.keys.name)):
            updater.backup_command87(['backup-init'])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.s = Path(tmp.name)/'state'
        self.r = Path(tmp.name)/'web'
        self.r.mkdir()
        shutil.copytree(self.keys.name, self.s)
        for obj, attr, val in [(updater,'S',self.s),(dashboard,'ROOT',self.r),
                               (dashboard,'DB',self.r/'history.sqlite')]:
            p = patch.object(obj, attr, val)
            p.start()
            self.addCleanup(p.stop)

    def test_migration(self):
        src = self.s/'srp-rotation.previous'
        src.write_bytes(b'old secret')
        updater.backup_command87(['backup-migrate'])
        updater.backup_command87(['backup-migrate'])
        self.assertFalse(src.exists())
        encrypted = self.s/(src.name+'.cms')
        self.assertNotIn(b'old secret', encrypted.read_bytes())
        with patch('builtins.print'):
            updater.backup_command87(['backup-open',str(encrypted)])
        dest = next(self.s.glob('restore-*/verified'))
        self.assertEqual(dest.read_bytes(),b'old secret')
        self.assertEqual(dest.stat().st_mode & 0o777,0o600)

    def test_tampering(self):
        path = self.s/'srp-env.previous'
        updater.secret87_backup(path,os.urandom(100000))
        encrypted = self.s/(path.name+'.cms')
        data = bytearray(encrypted.read_bytes())
        data[-50] ^= 1
        encrypted.write_bytes(data)
        with self.assertRaises(subprocess.CalledProcessError):
            updater.backup_command87(['backup-open',str(encrypted)])
        self.assertFalse(list(self.s.glob('restore-*')))

    def test_no_downgrade(self):
        key = self.s/'backup87.key'
        key.chmod(0o644)
        with self.assertRaises(ValueError):updater.secret87_backup(self.s/'old',b'x')
        key.unlink()
        with self.assertRaises(FileNotFoundError):updater.secret87_backup(self.s/'old',b'x')
        self.assertFalse((self.s/'old').exists())

    def test_web(self):
        shutil.copyfile(self.s/'backup87.crt',self.r/'backup87.crt')
        dashboard.init_undo87()
        dashboard.save_previous87(b'secret')
        self.assertEqual(dashboard.previous87(),'secret')
        self.assertFalse((self.r/'vless.conf.previous').exists())
        (self.r/'admin.token').write_bytes(b'token')
        db=sqlite3.connect(dashboard.DB)
        db.execute('create table data(a)')
        db.close()
        name = dashboard.archive87()['file']
        self.assertTrue(name.endswith('.zip.cms'))
        with patch('builtins.print'):
            updater.backup_command87(['backup-open',str(self.r/name)])
        with zipfile.ZipFile(next(self.s.glob('restore-*/verified'))) as z:
            self.assertEqual(z.read('admin.token'),b'token')
            self.assertNotIn('undo87.key',z.namelist())
            self.assertIn('history.sqlite',z.namelist())
        shutil.copyfile(self.r/'undo87.crt',self.s/'backup87.crt')
        p=self.s/'srp-env.previous'
        p.write_bytes(b'original')
        with self.assertRaises(subprocess.CalledProcessError):updater.secret87_backup(p,b'new')
        self.assertEqual(p.read_bytes(),b'original')
