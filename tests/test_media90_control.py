import base64
import concurrent.futures
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import dashboard
import updater


class MediaControlTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for module, name, value in [(updater, 'S', self.root), (updater, 'R', self.root),
                                    (dashboard, 'ROOT', self.root), (dashboard, 'DB', self.root/'api.sqlite'),
                                    (dashboard, 'TOKEN', self.root/'admin.token')]:
            stack.enter_context(patch.object(module, name, value))
        dashboard.TOKEN.write_text('fixture')
        (self.root/'observer.token').write_text('observer-fixture')
        self.row = dict(id='sonarr', type='sonarr', name='Sonarr', enabled=True,
                        url='http://192.168.1.94:8989', token='private-key')
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), dashboard.Handler60)
        stack.callback(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        stack.callback(self.server.shutdown)

    def send(self, payload=None, auth='admin:fixture', origin=None):
        client = HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        try:
            headers = {'Authorization': 'Basic '+base64.b64encode(auth.encode()).decode(),
                       'Content-Type': 'application/json'}
            if origin:headers['Origin'] = origin
            client.request('GET' if payload is None else 'POST', '/api/media90',
                           json.dumps(payload) if payload else None, headers)
            response = client.getresponse()
            body = response.read()
            return response.status, json.loads(body) if body else {}
        finally:
            client.close()

    def test_auth_csrf_queue_and_audit(self):
        payload = {'instance':self.row,'confirm':True}
        self.assertEqual(self.send(payload,auth='observer:observer-fixture')[0],403)
        self.assertEqual(self.send(payload,auth='admin:wrong')[0],401)
        self.assertEqual(self.send(payload,origin='https://example.invalid')[0],403)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            codes=list(pool.map(lambda _:self.send(payload)[0],range(12)))
        self.assertEqual(codes.count(202),1)
        self.assertEqual(codes.count(409),11)
        self.assertEqual((self.root/'media90.request').stat().st_mode & 0o777,0o600)
        with sqlite3.connect(dashboard.DB) as db:
            audit=db.execute('SELECT path FROM audit87').fetchall()
        self.assertEqual(set(audit),{('/api/media90 save',)})
        self.assertNotIn(self.row['token'], str(self.send()))

    def test_save_credential_change_failure_and_delete(self):
        self.assertEqual(self.send({'instance':self.row,'confirm':True})[0],202)
        with patch.object(updater,'media90_health',return_value={}):
            updater.media90_apply()
        self.assertEqual(updater.media90_registry(),[self.row])
        for url,token in [(self.row['url'],'new-key'),('http://192.168.1.95:8989','')]:
            self.assertEqual(self.send({'instance':dict(self.row,url=url,token=token),'confirm':True})[0],202)
            with patch.object(updater,'media90_health',side_effect=TimeoutError):
                updater.media90_apply()
            self.assertEqual(updater.media90_registry(),[self.row])
        updater.atomic(self.root/'media90-control.json',b'{"containers":["sonarr"]}')
        with patch.object(updater,'media90_docker',return_value=('a'*64,'running','now',{})) as action:
            for i,name in enumerate(('unknown','sonarr','sonarr')):
                self.assertEqual(self.send({'operation':'docker','action':'restart','container':name,'confirm':True,'request_id':f'{i:032x}'})[0],202)
                updater.media90_apply()
            action.assert_called_once_with('sonarr','restart')
        self.assertEqual(self.send({'operation':'delete','id':'sonarr','confirm':True})[0],202)
        updater.media90_apply()
        self.assertEqual(updater.media90_registry(),[])

    def test_recovery_and_limits(self):
        policy={'sonarr':{'container':'sonarr','recover':True}}
        before=('a'*64,'running','before',{})
        after=('a'*64,'running','after',{})
        def tick(now,state='error',reason='connection',blocked=False):
            probe={'id':'sonarr','state':state,'error':reason}
            result={'t':now,'services':[probe],'host':{},'dependencies':[dict(probe,state='blocked' if blocked else state)]}
            return updater.media90_recovery([self.row],result,policy)[0]
        with patch.object(updater,'media90_container',return_value=before) as inspect,patch.object(updater,'media90_binding',return_value=True),patch.object(updater,'media90_health',side_effect=ConnectionRefusedError),patch.object(updater,'media90_docker',return_value=after) as restart:
            for now in range(1000,1180,60):tick(now,blocked=True)
            for now in range(1180,1360,60):tick(now,reason='authorization')
            restart.assert_not_called()
            for now in (1360,1420):self.assertEqual(tick(now)['state'],'watching')
            self.assertEqual(tick(1480)['state'],'restarted')
            inspect.return_value=after
            self.assertEqual(tick(1540,'ok')['state'],'recovery_confirmed')
            for now in (1600,1660,1720):item=tick(now)
            self.assertEqual(item['state'],'cooldown')
            restart.assert_called_once()

    def test_pwa_assets(self):
        for path,kind in [('/manifest.webmanifest','application/manifest+json'),
                          ('/sw.js','application/javascript'),('/icon.svg','image/svg+xml')]:
            client=HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
            try:
                client.request('GET',path,headers={'Authorization':'Basic '+base64.b64encode(b'admin:fixture').decode()})
                response=client.getresponse()
                self.assertEqual(response.status,200)
                self.assertEqual(response.getheader('Content-Type'),kind)
                self.assertTrue(response.read())
            finally:client.close()

    def test_dependency_attribution(self):
        rows=[self.row,dict(self.row,id='prowlarr',type='prowlarr')]
        probes=[{'id':i,'state':'error','error':'connection'} for i in ('sonarr','prowlarr')]
        graph={x['id']:x for x in updater.media90_dependencies(rows,probes,{'docker_error':'Unavailable'},
            {'sonarr':{'requires':['prowlarr']},'prowlarr':{'requires':['@docker']}})}
        self.assertEqual(graph['sonarr']['causes'],['@docker'])
        self.assertEqual(graph['prowlarr']['state'],'blocked')
        self.assertEqual(graph['@docker']['state'],'error')

    def test_poll_parallelism_and_cache(self):
        rows=[dict(self.row,id=f'service{i}') for i in range(24)]
        active=peak=0
        lock=threading.Lock()
        def probe(row):
            nonlocal active,peak
            with lock:
                active+=1
                peak=max(active,peak)
            time.sleep(.01)
            with lock:active-=1
            return {'id':row['id'],'state':'ok','ms':10}
        with patch.object(updater,'media90_probe',side_effect=probe) as request,patch.object(updater,'media90_host',return_value={}),patch.object(updater,'media90_checks',return_value={}):
            self.assertEqual(len(updater.media90_poll(rows,1000)['services']),24)
            updater.media90_poll(rows,1059)
        self.assertEqual(request.call_count,24)
        self.assertEqual(peak,4)

    def test_playback_projections(self):
        jellyfin=dict(self.row,type='jellyfin')
        with patch.object(updater,'media90_get',side_effect=[[{'NowPlayingItem':{'Name':'Film'},'Client':'TV','PlayState':{'IsPaused':True},'TranscodingInfo':{'IsVideoDirect':False}}],[{'Name':'Movies','CollectionType':'movies'}]]):
            playback=updater.media90_playback(jellyfin)
        self.assertEqual(playback['sessions'][0],{'title':'Film','client':'TV','state':'paused','transcoding':True})
        import xml.etree.ElementTree as ET
        response=updater.media90_plex_xml(ET.fromstring('<MediaContainer size="1"><Video title="Film"><Player title="TV" state="playing"/><TranscodeSession videoDecision="transcode"/></Video></MediaContainer>'))
        with patch.object(updater,'media90_get',side_effect=[response,{'size':'1','Directory':[{'title':'Movies','type':'movie'}]}]):
            playback=updater.media90_playback(dict(self.row,type='plex'))
        self.assertEqual(playback['sessions'][0],{'title':'Film','client':'TV','state':'playing','transcoding':True})

    def test_incidents_and_acknowledgment(self):
        def tick(t,state):
            snapshot={'t':t,'dependencies':[{'id':'sonarr','state':state}],'host':{}}
            updater.media90_incidents(snapshot,{})
            return snapshot
        with patch.object(updater,'media90_notify') as notify:
            first=tick(100,'error')
            self.assertEqual(len(tick(160,'error')['incidents']),1)
            updater.media90_ack(first['notifications'][0]['id'])
            final=tick(220,'ok')
            self.assertEqual(final['notifications'][1]['seen'],1)
            self.assertEqual(final['reliability'][0]['mttr'],120)
            self.assertEqual(notify.call_count,2)


class QBittorrentTests(unittest.TestCase):
    def test_cookie_and_control_requests(self):
        commands=[]
        class Service(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_POST(self):
                body=self.rfile.read(int(self.headers['Content-Length']))
                if self.path.endswith('/login'):
                    self.send_response(200)
                    self.send_header('Set-Cookie','SID=fixture; Path=/')
                    self.end_headers();self.wfile.write(b'Ok.')
                elif self.headers.get('Cookie')=='SID=fixture':
                    commands.append((self.path,body))
                    self.send_response(200);self.end_headers()
                else:
                    self.send_response(403);self.end_headers()
        with ThreadingHTTPServer(('127.0.0.1',0),Service) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            row={'url':f'http://127.0.0.1:{server.server_port}','token':'user:fixture','enabled':True,'type':'qbittorrent'}
            try:
                # The actual registry denies loopback. Permit this local HTTP fixture only.
                with patch.object(updater,'media90_validate',return_value=[row]):
                    updater.media90_qbit(row,command=('delete','a'*40))
            finally:server.shutdown()
        self.assertEqual(commands[0],('/api/v2/torrents/delete',('hashes='+'a'*40+'&deleteFiles=false').encode()))
        self.assertEqual(commands[1][0],'/api/v2/auth/logout')
