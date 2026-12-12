"""Real Docker lifecycle tests; run only on a disposable CI runner as root."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch
import urllib.request
import urllib.error
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import updater
import github_updates

def run(*args):
    subprocess.run(args,check=True,timeout=300)

def request(path, payload=None, key='ci-proxy'):
    headers={'X-Api-Key':key,'Content-Type':'application/json'}
    req=urllib.request.Request('http://127.0.0.1:8090'+path,headers=headers,
        data=None if payload is None else json.dumps(payload).encode())
    with urllib.request.urlopen(req,timeout=10) as r:
        return r.read()

def verify(version):
    updater.srp_health(version)
    assert request('/health')==b'ok'
    assert json.loads(request('/stats?apikey=ci-proxy'))['version']==version
    try:
        request('/stats?apikey=wrong')
    except urllib.error.HTTPError as e:
        assert e.code==403
    else:
        raise AssertionError('Unauthenticated stats accepted')

def main():
    source=Path(__file__).resolve().parents[1]/'russian-search'
    candidate=(source/'proxy.py').read_bytes()
    target=updater.srp_version(candidate)
    previous=os.environ.get('SRP_BASELINE')
    old=Path(previous).read_bytes() if previous else re.sub(rb"^VERSION\s*=.*$",b"VERSION='0.0.1'",candidate,count=1,flags=re.M)
    baseline=updater.srp_version(old)
    assert target!=baseline
    with tempfile.TemporaryDirectory(prefix='srp-ci-') as tmp:
        root=Path(tmp); root.chmod(0o755)
        app=root/'app';app.mkdir()
        state=root/'status';state.mkdir()
        releases=root/'releases';releases.mkdir()
        for name in ('Dockerfile','compose.yaml'):
            shutil.copyfile(source/name,app/name)
        compose=app/'compose.yaml'
        compose.write_text(compose.read_text().replace('192.168.1.94:8090:8090','127.0.0.1:8090:8090'))
        env=b'PROWLARR_KEY=ci-prowlarr\nSONARR_KEY=ci-sonarr\nTMDB_TOKEN=ci-tmdb\nPROXY_KEY=ci-proxy\nTMDB_PROXY=http://127.0.0.1:9\n'
        (app/'.env').write_bytes(env)
        (app/'proxy.py').write_bytes(old)
        data=app/'data';data.mkdir();os.chown(data,65534,65534)
        updater.SRP_DIR=app;updater.R=state;updater.S=releases
        def status():
            return json.loads((state/'srp64.status').read_text())
        def release_fixture(code,version,bad_hash=False):
            archive=io.BytesIO()
            with zipfile.ZipFile(archive,'w') as z:z.writestr('proxy.py',code)
            blob=archive.getvalue()
            name='sonarr-russian-proxy-'+version+'.zip'
            base='https://github.com/punisher89/Dashboard/releases/download/v6.4/'
            metadata={'draft':False,'prerelease':False,'assets':[{'name':n,'browser_download_url':base+n} for n in (name,name+'.sha256')]}
            def fetch(url,limit):
                if url.endswith('/releases/latest'):return json.dumps(metadata).encode()
                if url==base+name:return blob
                if url==base+name+'.sha256':return (('0'*64 if bad_hash else hashlib.sha256(blob).hexdigest())+'  '+name).encode()
                raise AssertionError(url)
            return patch.object(github_updates,'fetch',side_effect=fetch)
        def check_data():
            assert (app/'proxy.py').stat().st_mode & 0o777 == 0o644
            assert (app/'.env').read_bytes()==env
            assert json.loads(request('/admin',{'action':'overview'}))['overrides']==[['123','Тестовый сериал']]
        try:
            print('INSTALL',flush=True)
            updater.srp_compose('up','-d','--build','--force-recreate')
            verify(baseline)
            assert json.loads(request('/admin',{'action':'override','id':'123','title':'Тестовый сериал'}))['ok']
            previous_settings=request('/admin',{'action':'save_settings','cache_hours':24})
            assert json.loads(previous_settings)['settings']['cache_hours']==24
            print('UPDATE',flush=True)
            with release_fixture(candidate,target):updater.srp_update64('install')
            assert status()['message']=='Update successful',status()
            verify(target);check_data()
            settings=json.loads(request('/admin',{'action':'settings'}))['settings']
            assert settings['cache_hours']==24
            if 'lookup_seconds' in settings:
                assert settings['lookup_seconds']==0 and settings['result_cache_seconds']==0
                tuned=request('/admin',{'action':'save_settings','lookup_seconds':3,'result_cache_seconds':15})
                assert json.loads(tuned)['settings']['result_cache_seconds']==15
            health_state,instance=updater.checked88()
            assert health_state=='ok' and instance
            print('HEALTH AFTER RESTART',flush=True)
            updater.recovery85_control({'operation':'on'})
            with patch.object(updater,'recovery85_probe',return_value='failed'):
                for now in (100000,100060,100120):
                    updater.recovery85_tick(now)
            assert updater.recovery85_config()['event']=='restarted'
            verify(target)
            updater.recovery85_tick(100180)
            assert updater.recovery85_config()['event']=='recovery_confirmed'
            updater.srp_compose('stop')
            updater.recovery85_tick(100240)
            assert updater.recovery85_config()['event']=='skipped'
            assert updater.running88() is None
            updater.recovery85_control({'operation':'off'})
            updater.srp_compose('start')
            verify(target);check_data()
            backup=releases/'srp/previous'
            assert (backup/'.env').read_bytes()==env
            assert (backup/'.env').stat().st_mode & 0o777 == 0o600
            assert (backup/'proxy.py').stat().st_mode & 0o777 == 0o600
            with sqlite3.connect(backup/'cache.db') as db:
                assert db.execute('SELECT title FROM overrides WHERE id=?',('123',)).fetchone()==('Тестовый сериал',)
            print('MANUAL ROLLBACK',flush=True)
            updater.srp_update64('rollback')
            assert status()['message']=='Rollback successful',status()
            verify(baseline);check_data()
            assert json.loads(request('/admin',{'action':'settings'}))['settings']['cache_hours']==24
            print('BAD CHECKSUM',flush=True)
            with release_fixture(candidate,target,True):updater.srp_update64('install')
            assert status()['message']=='Error: ValueError',status()
            verify(baseline);check_data()
            print('AUTOMATIC ROLLBACK AFTER STARTUP FAILURE',flush=True)
            broken=candidate.replace(b"if __name__=='__main__':",b"if __name__=='__main__':\n raise SystemExit('CI failure injection')",1)
            assert broken!=candidate
            updater.srp_update64('auto_on')
            with release_fixture(broken,target):updater.srp_update64('check')
            assert status()['message']=='Update failed; previous version restored',status()
            assert not status()['auto']
            verify(baseline);check_data()
            print('MEDIA CENTER DOCKER CONTROL',flush=True)
            image=subprocess.check_output(['docker','inspect','--format','{{.Image}}',updater.SRP_CONTAINER],text=True).strip()
            control='dashboard-media-lifecycle'
            run('docker','create','--name',control,image,'python','-c','import time; time.sleep(120)')
            try:
                first=updater.media90_docker(control,'start')
                assert first[1]=='running'
                second=updater.media90_docker(control,'restart',first)
                assert first[0]==second[0] and first[2]!=second[2]
                assert updater.media90_docker(control,'stop',second)[1]=='exited'
                try:updater.media90_docker(control,'restart')
                except ValueError:pass
                else:raise AssertionError('Stopped container restarted')
            finally:run('docker','rm','-f',control)
            print('ALL LIFECYCLE CHECKS PASSED',flush=True)
        finally:
            subprocess.run(['docker','logs','--tail','50',updater.SRP_CONTAINER],check=False)
            updater.srp_compose('down','--remove-orphans')

if __name__=='__main__':
    main()
