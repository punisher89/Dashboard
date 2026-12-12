import ssl,logging
import re,uuid,shutil,socket,os,json,time,subprocess,threading,ipaddress,hmac,sqlite3
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(os.getenv('DASHBOARD_DATA','/data')); DB=ROOT/'history.sqlite'; CONF=ROOT/'vless.conf'; TOKEN=ROOT/'admin.token'
try: INTERVAL=max(30,min(600,int(os.getenv('CHECK_INTERVAL','60'))))
except ValueError: INTERVAL=60
HOST=os.getenv('PROXY_HOST','192.168.1.94'); lock=threading.Lock(); wake=threading.Event(); state={}
def db(): return sqlite3.connect(DB,timeout=10)
def curl(port,scheme,url):
    args=['curl','-q','-fsS','--max-time','12','--noproxy','','--proxy',f'{scheme}://{HOST}:{port}']
    if os.getenv('PROXY_USER'): args+=['--proxy-user',os.environ['PROXY_USER']+':'+os.getenv('PROXY_PASS','')]
    return subprocess.check_output(args+[url],stderr=subprocess.DEVNULL,text=True,timeout=14)
def check(port,scheme):
    t=time.monotonic()
    try: return dict(ok=True,ip=str(ipaddress.ip_address(curl(port,scheme,'https://api.ipify.org').strip())),ms=round((time.monotonic()-t)*1000))
    except Exception: return dict(ok=False,ip=None,ms=None)
def worker():
    geo={}; lastgeo=0; lastip=None
    while True:
        with ThreadPoolExecutor(2) as pool:
            a=pool.submit(check,1080,'socks5h'); b=pool.submit(check,9000,'http'); s=a.result(); h=b.result()
        now=int(time.time()); ip=h['ip'] or s['ip']; ok=s['ok'] and h['ok']
        if ip and (ip!=lastip or now-lastgeo>3600):
            try:
                g=json.loads(curl(9000 if h['ok'] else 1080,'http' if h['ok'] else 'socks5h',f'https://ipwho.is/{ip}')); geo={k:g.get(k) for k in ('country','city')}; geo['isp']=g.get('connection',{}).get('isp'); lastip=ip; lastgeo=now
            except Exception: geo={}; lastgeo=now; lastip=ip
        with db() as c:
            c.execute('insert into samples values (?,?,?,?,?)',(now,int(ok),s['ms'],h['ms'],ip)); c.execute('delete from samples where t<?',(now-86400,)); rows=c.execute('select * from samples order by t').fetchall()
        events=[{'t':r[0],'ok':bool(r[1])} for i,r in enumerate(rows) if i and r[1]!=rows[i-1][1]]
        with lock: state.update(interval=INTERVAL,socks=s,http=h,ip=ip,geo=geo if ip==lastip else {},updated=now,availability=round(100*sum(r[1] for r in rows)/len(rows),1),history=rows,events=events[-50:])
        wake.wait(INTERVAL); wake.clear()
APPS={'Prowlarr':9696,'Jellyfin':8096,'Sonarr':8989,'Radarr':7878,'Lidarr':8686,'Byparr':8192}
SITES={'Google':'https://www.google.com/generate_204','GitHub':'https://github.com','YouTube':'https://www.youtube.com','Cloudflare':'https://www.cloudflare.com','TMDB':'https://www.themoviedb.org'}
probe_lock=threading.Lock()
def system_info():
    root=Path('/host-proc') if Path('/host-proc/meminfo').exists() else Path('/proc')
    m={k:int(v.split()[0])*1024 for k,v in (line.split(':',1) for line in (root/'meminfo').read_text().splitlines()) if k in ('MemTotal','MemAvailable','SwapTotal','SwapFree')}
    def cpu(): return list(map(int,(root/'stat').read_text().splitlines()[0].split()[1:9]))
    a=cpu(); time.sleep(.2); b=cpu(); d=[y-x for x,y in zip(a,b)]; total=sum(d)
    disk=shutil.disk_usage(ROOT)
    return dict(memory=m,cpu=round(100*(total-d[3]-d[4])/total,1) if total else None,uptime=float((root/'uptime').read_text().split()[0]),disk=dict(total=disk.total,free=disk.free),scope='host mount' if root.name=='host-proc' else 'Linux /proc (not container quota)')
def probe(url,mode):
    args=['curl','-q','-sS','-o','/dev/null','-w','%{http_code}','--max-time','10','--noproxy','*' if mode=='direct' else '']
    if mode!='direct':
        args+=['--proxy',f'{"http" if mode=="http" else "socks5h"}://{HOST}:{9000 if mode=="http" else 1080}']
        if os.getenv('PROXY_USER'): args+=['--proxy-user',os.environ['PROXY_USER']+':'+os.getenv('PROXY_PASS','')]
    t=time.monotonic()
    try: return dict(code=subprocess.check_output(args+[url],text=True,stderr=subprocess.DEVNULL,timeout=12),ms=round((time.monotonic()-t)*1000))
    except Exception: return dict(code='error',ms=None)
PROFILE=ROOT/'profiles.json'
profile_lock=threading.Lock()
def profiles():
    return json.loads(PROFILE.read_text()) if PROFILE.exists() else {}
def valid_link(link):
    u=urlsplit(link)
    if u.scheme!='vless' or not u.hostname or not u.port or any(c.isspace() for c in link): raise ValueError()
    uuid.UUID(u.username or '')
    return link

def save_profiles(data):
    tmp=PROFILE.with_suffix('.tmp')
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(fd,'w') as f: json.dump(data,f); f.flush(); os.fsync(f.fileno())
    os.replace(tmp,PROFILE)

def init_undo87():
 # Run inside the container as the dashboard user after installing the public certificate.
 cert=ROOT/'backup87.crt'
 subprocess.run(['openssl','x509','-in',str(cert),'-noout'],check=True,timeout=10)
 if not any(os.path.lexists(ROOT/n) for n in ('undo87.key','undo87.crt','backup87.enabled')):
  with tempfile.TemporaryDirectory(dir=ROOT) as td:
   key,crt=Path(td)/'undo87.key',Path(td)/'undo87.crt'
   subprocess.run(['openssl','req','-x509','-newkey','rsa:3072','-nodes','-days','3650',
                   '-subj','/CN=Local undo','-keyout',str(key),'-out',str(crt)],
                  check=True,timeout=90,stderr=subprocess.DEVNULL)
   key.chmod(0o600)
   for p in (key,crt):os.link(p,ROOT/p.name)
 if undo87(undo87(b'test'),True)!=b'test':raise ValueError('Undo key mismatch')
 (ROOT/'backup87.enabled').touch(mode=0o600)
 plain=ROOT/'vless.conf.previous'
 if plain.exists():
  if plain.is_symlink() or (ROOT/'vless.conf.previous.cms').exists():raise ValueError('Undo conflict')
  save_previous87(plain.read_bytes())

def web_credentials87():
 # Only the public archive certificate is shared with the host. The undo
 # key is separate because the dashboard must be able to undo a link change.
 cert=ROOT/'backup87.crt'
 undo=ROOT/'undo87.crt'
 key=ROOT/'undo87.key'
 if not any(os.path.lexists(p) for p in (cert,undo,key,ROOT/'backup87.enabled')):return None
 import stat
 for p,mask in ((cert,0o022),(undo,0o022),(key,0o077)):
  st=p.lstat()
  if not stat.S_ISREG(st.st_mode) or st.st_mode&mask or st.st_uid not in (0,os.geteuid()):
   raise ValueError('Unsafe backup credentials')
 return cert,undo,key

def undo87(data,decrypt=False):
 _,cert,key=web_credentials87()
 args=(['-decrypt','-inform','DER','-recip',str(cert),'-inkey',str(key),'-passin','pass:']
       if decrypt else ['-encrypt','-aes-256-gcm','-outform','DER',str(cert)])
 return subprocess.run(['openssl','cms','-binary',*args],input=data,stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL,timeout=15,check=True).stdout

def save_previous87(data):
 plain=ROOT/'vless.conf.previous'
 target=plain
 if web_credentials87():
  encrypted=undo87(data)
  if undo87(encrypted,True)!=data:raise ValueError('Backup verification failed')
  data=encrypted
  target=ROOT/'vless.conf.previous.cms'
 with tempfile.TemporaryDirectory(dir=ROOT) as td:
  tmp=Path(td)/'undo'
  with tmp.open('xb') as f:
   os.fchmod(f.fileno(),0o600)
   f.write(data);f.flush();os.fsync(f.fileno())
  os.replace(tmp,target)
  if target!=plain:plain.unlink(missing_ok=True)

def previous87():
 p=ROOT/'vless.conf.previous.cms'
 if web_credentials87() and p.exists():return undo87(p.read_bytes(),True).decode().strip()
 return (ROOT/'vless.conf.previous').read_text().strip()

def archive87():
 credentials=web_credentials87()
 with tempfile.TemporaryDirectory(dir=ROOT) as td:
  snap=Path(td)/'history.sqlite'
  from contextlib import closing
  with closing(db()) as src,closing(sqlite3.connect(snap)) as dst:src.backup(dst)
  archive=Path(td)/'backup.zip'
  with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
   z.write(snap,'history.sqlite')
   for name in ('vless.conf','profiles.json','settings50.json',settings_path.name,'admin.token','observer.token','dashboard.py','index.html'):
    p=ROOT/name
    if p.is_symlink():raise ValueError('Invalid source')
    if p.is_file():z.write(p,name)
  if credentials:
   encrypted=Path(td)/'backup.zip.cms'
   with archive.open('rb') as src,encrypted.open('xb') as dst:
    subprocess.run(['openssl','cms','-binary','-encrypt','-aes-256-gcm','-outform','DER','-stream',str(credentials[0])],
                   stdin=src,stdout=dst,stderr=subprocess.DEVNULL,check=True,timeout=120)
   archive=encrypted
  archive.chmod(0o600)
  with archive.open('rb') as f:os.fsync(f.fileno())
  name='backup50-'+secrets.token_hex(12)+'.zip'+('.cms' if credentials else '')
  os.replace(archive,ROOT/name)
  return {'file':name,'warning':'Encrypted CMS' if credentials else 'Contains secrets; private local backup'}

def activate(link):
    valid_link(link)
    old=CONF.read_bytes(); save_previous87(old)
    with CONF.open('r+b') as f:
        try: f.seek(0); f.write((link+'\n').encode()); f.truncate(); f.flush(); os.fsync(f.fileno())
        except OSError:
            f.seek(0); f.write(old); f.truncate(); raise

def temperature():
    result=[]
    root=Path('/host-thermal') if Path('/host-thermal').exists() else Path('/sys/class/thermal')
    for zone in root.glob('thermal_zone*'):
        try: result.append({'name':(zone/'type').read_text().strip(),'c':round(int((zone/'temp').read_text())/1000,1)})
        except (OSError,ValueError): pass
    return result

class Handler(BaseHTTPRequestHandler):
    def reply(self,obj,status=200,html=False):
        data=obj if html else json.dumps(obj).encode(); self.send_response(status); self.send_header('Content-Type','text/html; charset=utf-8' if html else 'application/json'); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if self.path=='/': self.reply((ROOT/'index.html').read_bytes(),html=True)
        elif self.path=='/api/system':
            try: self.reply(dict(system_info(), temperatures=temperature()))
            except Exception: self.reply({'error':'System metrics unavailable'},503)
        elif self.path=='/api/apps':
            def test(item):
                name,port=item
                try:
                    with socket.create_connection((HOST,port),timeout=1): ok=True
                except OSError: ok=False
                return dict(name=name,port=port,ok=ok)
            with ThreadPoolExecutor(3) as pool: self.reply(list(pool.map(test,APPS.items())))
        elif self.path=='/api/status':
            with lock: self.reply(state)
        else: self.reply({},404)
    def do_POST(self):
        if self.path not in ('/api/check','/api/link','/api/restore','/api/probe','/api/profiles','/api/dns'): return self.reply({},404)
        try: authorized=hmac.compare_digest(self.headers.get('Authorization','').encode(),b'Bearer '+TOKEN.read_bytes().strip()) and bool(TOKEN.read_bytes().strip())
        except OSError: authorized=False
        if not authorized: return self.reply({'error':'Неверный токен'},403)
        if self.path in ('/api/profiles','/api/dns'):
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=16384: raise ValueError()
                data=json.loads(self.rfile.read(n))
                if self.path=='/api/dns':
                    host=data['host']
                    if host not in [urlsplit(v).hostname for v in SITES.values()]: raise ValueError()
                    if not probe_lock.acquire(False): return self.reply({'error':'Диагностика занята'},429)
                    try:
                        out=subprocess.check_output(['getent','ahosts',host],text=True,timeout=8)
                        return self.reply({'addresses':sorted(set(line.split()[0] for line in out.splitlines() if line.split()))})
                    finally: probe_lock.release()
                with profile_lock:
                    items=profiles(); action=data.get('action','list'); name=data.get('name','').strip()
                    if action!='list' and not (0<len(name)<=80): raise ValueError()
                    if action=='save':
                        if name not in items and len(items)>=30: raise ValueError()
                        items[name]=valid_link(data['link'].strip()); save_profiles(items)
                    elif action=='capture':
                        if name not in items and len(items)>=30: raise ValueError()
                        items[name]=valid_link(CONF.read_text().strip()); save_profiles(items)
                    elif action=='delete': del items[name]; save_profiles(items)
                    elif action=='activate':
                        with lock: activate(items[name])
                    elif action!='list': raise ValueError()
                    return self.reply({'names':sorted(items),'message':'Сохранено в конфигурацию. Перезапусти прокси вручную.' if action=='activate' else 'Готово'})
            except Exception: return self.reply({'error':'Операция не выполнена: проверь данные и права доступа'},400)
        if self.path=='/api/check': wake.set(); return self.reply({'ok':True})
        if self.path=='/api/probe':
            if not probe_lock.acquire(False): return self.reply({'error':'Диагностика уже выполняется'},429)
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=1024: raise ValueError()
                name=json.loads(self.rfile.read(n))['site']; url=SITES[name]
                return self.reply({mode:probe(url,mode) for mode in ('direct','http','socks')})
            except Exception: return self.reply({'error':'Неверный запрос'},400)
            finally: probe_lock.release()
        try:
            n=int(self.headers.get('Content-Length','0')); 
            if not 0<n<=16384: raise ValueError()
            payload=json.loads(self.rfile.read(n)); link=previous87() if self.path=='/api/restore' else payload['link'].strip(); u=urlsplit(link)
            if u.scheme!='vless' or not u.hostname or not u.username or not u.port or any(x.isspace() for x in link): raise ValueError()
            with lock:
                activate(link)
            self.reply({'ok':True,'message':'Сохранено. Перезапусти контейнер vless-to-http через ZimaOS.'})
        except Exception: self.reply({'error':'Не удалось сохранить ссылку. Проверь формат и права файла.'},400)
import urllib.request,urllib.parse,http.cookiejar,secrets,base64
# Imported into dashboard namespace before startup.
settings_path=ROOT/'settings42.json'
def settings():
 try:return json.loads(settings_path.read_text())
 except FileNotFoundError:return {}
def write_settings(v):
 p=settings_path.with_suffix('.tmp'); p.write_text(json.dumps(v)); p.chmod(0o600); p.replace(settings_path)
def read_agent(name):
 try:
  j=json.loads((ROOT/name).read_text()); return j if -5<=time.time()-j['t']<120 else {}
 except Exception:return {}
def request_restart():
 if not read_agent('agent-stats.json'):raise XUIError('Системный агент недоступен или данные устарели')
 (ROOT/'restart.request').touch()
def telegram(message):
 s=settings(); token=s.get('telegram_token'); chat=s.get('telegram_chat')
 if token and chat:
  try:urllib.request.urlopen('https://api.telegram.org/bot'+token+'/sendMessage',urllib.parse.urlencode({'chat_id':chat,'text':message}).encode(),timeout=8).close()
  except Exception:return False
  return True
 return False
def monitor42():
 prev=None; last_sample=None; last_action=0; failures=0; seen=0
 while True:
  try:
   a=read_agent('agent-stats.json')
   if a and a['t']!= (last_sample or {}).get('t'):
    if last_sample and a['epoch']==last_sample['epoch'] and a['rx']>=last_sample['rx'] and a['tx']>=last_sample['tx']:
     dt=a['t']-last_sample['t']; rx=a['rx']-last_sample['rx']; tx=a['tx']-last_sample['tx']
     if 0<dt<120:
      with db() as c:c.execute('insert into traffic42 values (?,?,?,?)',(a['t'],rx,tx,dt)); c.execute('delete from traffic42 where t<?',(time.time()-92*86400,))
    last_sample=a
   with lock: v=dict(state)
   if v.get('updated',0)!=seen:
    seen=v['updated']; ok=v['http']['ok'] or v['socks']['ok']; failures=0 if ok else failures+1
    if prev is not None and prev!=ok:telegram('VLESS: '+('восстановлен' if ok else 'недоступен'))
    prev=ok; s=settings()
    if failures>=3 and time.time()-last_action>900 and read_agent('agent-stats.json') and (s.get('auto_restart') or (s.get('backup') and failures>=6)):
     last_action=time.time()
     if s.get('backup') and failures>=6:
      with profile_lock:
       link=profiles().get(s['backup'])
       if link and CONF.read_text().strip()!=link:
        with lock:activate(link)
     if s.get('auto_restart') or (s.get('backup') and failures>=6):request_restart()
  except Exception as exc: logging.warning('Monitor: %s',type(exc).__name__)
  time.sleep(15)
def traffic():
 with db() as c:
  rows=[dict(zip(('rx','tx'),c.execute('select coalesce(sum(rx),0),coalesce(sum(tx),0) from traffic42 where t>?',(time.time()-d*86400,)).fetchone())) for d in (1,7,30)]
  r=c.execute('select t,rx,tx,dt from traffic42 order by t desc limit 1').fetchone()
 a=read_agent('agent-stats.json')
 return dict(updated=a.get('t'),periods=rows,speed=[r[1]/r[3],r[2]/r[3]] if r and time.time()-r[0]<120 else None,agent=bool(a))
class XUIError(Exception): pass

def api3():
 s=settings(); base=s.get('xui_url','').strip().rstrip('/')
 try: u=urlsplit(base); port=u.port
 except ValueError: raise XUIError('3x-ui: неверный адрес или порт')
 if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment: raise XUIError('3x-ui: укажи HTTP- или HTTPS-адрес с Web Base Path, без логина, пароля и параметров URL')
 if u.scheme=='http' and s.get('xui_allow_http') is not True: raise XUIError('3x-ui: HTTP запрещён. Разреши HTTP в настройках и сохрани их; учётные данные передаются без шифрования')
 mode=s.get('xui_mode','password')
 token=s.get('xui_token','').strip()
 if mode=='token':
  if not token or any(ord(c)<33 or ord(c)>126 for c in token): raise XUIError('3x-ui: сохрани корректный API-токен')
 elif mode=='password':
  if not s.get('xui_user') or not s.get('xui_pass'): raise XUIError('3x-ui: сохрани логин и пароль перед проверкой')
 else: raise XUIError('3x-ui: неизвестный режим авторизации')
 if u.path.rstrip('/').endswith(('/panel','/login','/inbounds')): raise XUIError('3x-ui: убери /panel, /login или /inbounds из конца адреса')
 class NoRedirect(urllib.request.HTTPRedirectHandler):
  def redirect_request(self,*args,**kwargs): return None
 jar=http.cookiejar.CookieJar()
 opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPCookieProcessor(jar))
 origin=u.scheme+'://'+u.netloc
 referer=base+'/'
 def call(path,stage,data=None,html=False):
  headers={'User-Agent':'VLESS-Dashboard/4.2.4','Referer':referer,'Accept':'text/html,application/xhtml+xml' if html else 'application/json, text/plain, */*'}
  if not html: headers.update({'X-Requested-With':'XMLHttpRequest','Origin':origin})
  if mode=='token': headers['Authorization']='Bearer '+token
  if data is not None: headers['Content-Type']='application/x-www-form-urlencoded'
  req=urllib.request.Request(base+path,data=data,headers=headers)
  try:
   with opener.open(req,timeout=10) as r:
    raw=r.read(2097153)
    if len(raw)>2097152: raise XUIError('3x-ui: слишком большой ответ')
    if html:return raw
    j=json.loads(raw)
  except urllib.error.HTTPError as e:
   hint='Проверь Web Base Path, права и версию API'
   if e.code==403:hint='Доступ запрещён сервером; проверь журнал x-ui, ограничения IP, CSRF и версию панели'
   elif 300<=e.code<400:hint='Перенаправление не выполнено; укажи конечный адрес панели'
   raise XUIError(f'3x-ui ({stage}): HTTP {e.code}. {hint}') from None
  except urllib.error.URLError as e:
   reason=e.reason
   if isinstance(reason,ssl.SSLCertVerificationError): msg='сертификат TLS не прошёл проверку; используй домен и доверенный сертификат'
   elif isinstance(reason,socket.gaierror): msg='ошибка DNS'
   elif isinstance(reason,ConnectionRefusedError): msg='соединение отклонено'
   elif isinstance(reason,TimeoutError): msg='тайм-аут соединения'
   else: msg='сетевая ошибка ('+type(reason).__name__+')'
   raise XUIError(f'3x-ui ({stage}): {msg}') from None
  except TimeoutError: raise XUIError(f'3x-ui ({stage}): тайм-аут') from None
  except (ValueError,UnicodeError): raise XUIError(f'3x-ui ({stage}): ответ не JSON; проверь адрес панели') from None
  if not isinstance(j,dict) or not j.get('success'): raise XUIError(f'3x-ui ({stage}): запрос отклонён; проверь учётные данные, 2FA и совместимость API')
  return j
 if mode=='password':
  call('/','страница входа',html=True)
  call('/login','вход',urllib.parse.urlencode({'username':s['xui_user'],'password':s['xui_pass']}).encode())
 j=call('/panel/api/inbounds/list','API inbounds')
 if not isinstance(j.get('obj'),list): raise XUIError('3x-ui: неожиданный формат списка inbounds')
 return [{'remark':x.get('remark'),'up':x.get('up'),'down':x.get('down'),'enable':x.get('enable')} for x in j['obj']]
class Handler42(Handler):
 def authorized(self):
  try:
   raw=self.headers.get('Authorization',''); expected=TOKEN.read_text().strip()
   if not expected:return False
   if raw.startswith('Basic '):return hmac.compare_digest(base64.b64decode(raw[6:]).decode(),'admin:'+expected)
   return False
  except Exception:return False
 def gate(self):
  if self.authorized():return True
  self.send_response(401);self.send_header('WWW-Authenticate','Basic realm="VLESS Dashboard"');self.send_header('Cache-Control','no-store');self.end_headers();return False
 def do_GET(self):
  if not self.gate():return
  self.path=urlsplit(self.path).path
  if self.path=='/favicon.ico': self.path='/icon.svg'
  if self.path=='/api/settings42':return self.reply({k:v for k,v in settings().items() if k not in ('telegram_token','xui_pass','xui_token')})
  if self.path=='/api/traffic':return self.reply(traffic())
  if self.path=='/api/xray':return self.reply(read_agent('agent-logs.json'))
  if self.path=='/manifest.webmanifest':
   manifest={'name':'VLESS Dashboard','short_name':'Dashboard','id':'/','scope':'/','start_url':'/','display':'standalone',
             'icons':[{'src':'/icon.svg','sizes':'any','type':'image/svg+xml','purpose':'any'}]}
   data=json.dumps(manifest).encode()
   self.send_response(200)
   self.send_header('Content-Type','application/manifest+json')
   self.send_header('Content-Length',str(len(data)))
   self.send_header('Cache-Control','no-store')
   self.end_headers();self.wfile.write(data);return
  if self.path in ('/icon.svg','/sw.js'):
   p=ROOT/self.path[1:]
   if p.is_file():data=p.read_bytes()
   elif self.path=='/sw.js':
    data=b"self.addEventListener('install',()=>self.skipWaiting());self.addEventListener('activate',event=>event.waitUntil(self.clients.claim()));self.addEventListener('fetch',()=>{});"
   else:
    data=b'<svg xmlns="http://www.w3.org/2000/svg" width="192" height="192" viewBox="0 0 192 192"><rect width="192" height="192" rx="38" fill="#087af5"/><path d="M38 113h25l17-49 27 68 16-37h31" fill="none" stroke="#fff" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/></svg>'
   self.send_response(200)
   self.send_header('Content-Type','image/svg+xml' if self.path.endswith('svg') else 'application/javascript')
   self.send_header('Cache-Control','no-store')
   self.end_headers();self.wfile.write(data);return
  super().do_GET()
 def do_POST(self):
  if not self.gate():return
  self.path=urlsplit(self.path).path
  if self.headers.get('Origin') and urlsplit(self.headers['Origin']).netloc != self.headers.get('Host'):return self.reply({'error':'Invalid origin'},403)
  if self.headers.get('Sec-Fetch-Site') not in (None,'same-origin','none') or self.headers.get('Content-Type','').split(';')[0]!='application/json':return self.reply({'error':'Invalid origin or content type'},403)
  if self.path not in ('/api/settings42','/api/restart','/api/speed','/api/xui','/api/qr','/api/telegram'):
   self.headers.replace_header('Authorization','Bearer '+TOKEN.read_text().strip());return super().do_POST()
  try:
   n=int(self.headers.get('Content-Length','0')); 
   if not 0<n<=16384: raise ValueError('Invalid request length')
   d=json.loads(self.rfile.read(n))
   if self.path=='/api/settings42':
    s=settings()
    for k in ('telegram_token','telegram_chat','backup','xui_url','xui_user','xui_pass','xui_token','xui_mode','auto_restart','xui_allow_http'):
     if k in d and (k not in ('telegram_token','xui_pass','xui_token') or d[k]):
      if k in ('auto_restart','xui_allow_http') and not isinstance(d[k],bool):raise ValueError()
      if k not in ('auto_restart','xui_allow_http') and (not isinstance(d[k],str) or len(d[k])>2048):raise ValueError()
      if k=='xui_mode' and d[k] not in ('token','password'):raise ValueError()
      s[k]=d[k]
    write_settings(s);return self.reply({'ok':True})
   if self.path=='/api/restart':request_restart();return self.reply({'ok':True})
   if self.path=='/api/telegram':return self.reply({'ok':telegram('VLESS Dashboard: тест')})
   if self.path=='/api/xui':return self.reply(api3())
   if self.path=='/api/qr':
    import sys; sys.path.insert(0,str(ROOT/'vendor')); import qrcode,qrcode.image.svg,io
    img=qrcode.make(valid_link(CONF.read_text().strip()),image_factory=qrcode.image.svg.SvgPathImage); b=io.BytesIO();img.save(b);return self.reply({'svg':base64.b64encode(b.getvalue()).decode()})
   if not probe_lock.acquire(False):return self.reply({'error':'Busy'},429)
   try:
    args=['curl','-q','-fsS','--noproxy','','--proxy',f'http://{HOST}:9000','--max-time','25','-o','/dev/null','-w','%{speed_download}','https://speed.cloudflare.com/__down?bytes=5000000']; speed=float(subprocess.check_output(args,text=True,timeout=28));return self.reply({'download_mbps':round(speed*8/1e6,2)})
   finally:probe_lock.release()
  except XUIError as exc:return self.reply({'error':str(exc)},400)
  except ModuleNotFoundError:return self.reply({'error':'QR: отсутствует библиотека vendor/qrcode; распакуй архив с сохранением каталогов'},503)
  except Exception as exc:
   logging.warning('Operation %s failed: %s',self.path,type(exc).__name__)
   return self.reply({'error':'Операция не выполнена ('+type(exc).__name__+'); проверь настройки и журнал'},400)

class Handler50(Handler42):
 def do_GET(self):
  path=urlsplit(self.path).path
  if path not in ('/api/v50/summary','/api/v50/traffic'):return super().do_GET()
  if not self.gate():return
  if path.endswith('/summary'):
   a=read_agent('agent-stats.json'); t=a.get('t'); return self.reply({'version':'5.0 Preview','agent_age_seconds':round(time.time()-t) if isinstance(t,(int,float)) else None,'system':system_info(),'traffic':traffic()})
  with db() as c:
   rows=c.execute("select date(t,'unixepoch'),sum(rx),sum(tx) from traffic42 group by 1 order by 1 desc limit 90").fetchall()
  return self.reply({'days':[dict(date=r[0],rx=r[1],tx=r[2]) for r in rows]})

# Extended administration; all routes inherit Basic authentication.
import tempfile, zipfile, io
class NoRedirect50(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*a,**k): return None

def remote50(base,path,headers,allow=False,data=None):
 u=urlsplit(base)
 if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment or (u.scheme=='http' and not allow): raise ValueError('URL or HTTP permission invalid')
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect50())
 with op.open(urllib.request.Request(base.rstrip('/')+path,headers=headers,data=data),timeout=10) as r:
  raw=r.read(4194305)
  if len(raw)>4194304: raise ValueError('Response too large')
  return json.loads(raw)

def config50():
 try:return json.loads((ROOT/'settings50.json').read_text())
 except FileNotFoundError:return {'servers':{},'prowlarr':{}}

def atomic50(name,obj):
 fd,p=tempfile.mkstemp(dir=ROOT)
 with os.fdopen(fd,'w') as f:json.dump(obj,f)
 os.replace(p,ROOT/name)

def event50(action):
 with db() as c:
  c.execute('create table if not exists events50(t real, action text)');c.execute('insert into events50 values (?,?)',(time.time(),action));c.execute('delete from events50 where t<?',(time.time()-90*86400,))

def xui50(d,path,data=None):
 name=d.get('server','default'); a=settings() if name=='default' else config50()['servers'][name]
 token=a.get('xui_token','');
 if not token or any(ord(c)<33 or ord(c)>126 for c in token):raise ValueError('API token required')
 j=remote50(a['xui_url'],path,{'Authorization':'Bearer '+token,'Accept':'application/json','Content-Type':'application/json'},a.get('xui_allow_http') is True,data)
 if not j.get('success'):raise ValueError('3x-ui rejected request')
 return j.get('obj')

class HandlerPlus(Handler50):
 def do_POST(self):
  path=urlsplit(self.path).path
  if path!='/api/v50/action':return super().do_POST()
  if not self.gate():return
  if self.headers.get('Origin') and urlsplit(self.headers['Origin']).netloc!=self.headers.get('Host'):return self.reply({'error':'Origin'},403)
  if self.headers.get('Sec-Fetch-Site') not in (None,'same-origin','none') or self.headers.get('Content-Type','').split(';')[0]!='application/json':return self.reply({'error':'Origin or content type'},403)
  try:
   n=int(self.headers.get('Content-Length',0));assert 0<n<=32768
   d=json.loads(self.rfile.read(n)); a=d['action']; c=config50()
   if a=='servers': result=['default']+list(c['servers'])
   elif a=='save_server':
    name=d['server'];assert re.fullmatch(r'[A-Za-z0-9_-]{1,40}',name) and name!='default' and len(c['servers'])<30 or name in c['servers']
    c['servers'][name]={'xui_url':d['url'],'xui_token':d['token'],'xui_allow_http':d.get('allow') is True};atomic50('settings50.json',c);result='Saved'
   elif a=='clients':
    rows=xui50(d,'/panel/api/inbounds/list');result=[]
    for r in rows:
     for client in json.loads(r.get('settings') or '{}').get('clients',[]):
      result.append({'inbound':r['id'],**{k:client.get(k) for k in ('email','enable','expiryTime','totalGB')},'traffic':next(({k:t.get(k) for k in ('up','down','lastOnline')} for t in r.get('clientStats',[]) or [] if t.get('email')==client.get('email')),None)})
   elif a=='vps':result=xui50(d,'/panel/api/server/status')
   elif a=='online':result=xui50(d,'/panel/api/inbounds/onlines',b'{}')
   elif a=='save_prowlarr':
    c['prowlarr']={'url':d['url'],'token':d['token'],'allow':d.get('allow') is True};atomic50('settings50.json',c);result='Saved'
   elif a=='prowlarr':
    q=c['prowlarr'];result={}
    for endpoint in ('system/status','health','indexer'):
     v=remote50(q['url'],'/api/v1/'+endpoint,{'X-Api-Key':q['token']},q['allow']);result[endpoint]=[{k:x.get(k) for k in ('id','name','enable','message','type')} for x in v] if isinstance(v,list) else {k:v.get(k) for k in ('version','appName','startTime')}
   elif a=='docker':result=read_agent('docker50.json')
   elif a=='container':
    assert d.get('confirm') is True and d['container'] in ('vless-to-http','prowlarr','byparr','flaresolverr') and d['operation'] in ('start','stop','restart')
    assert read_agent('docker50.json');atomic50('docker50.request',{'container':d['container'],'operation':d['operation'],'t':time.time()});result='Queued; check Docker status'
   elif a=='network':
    result={m:probe('https://api.ipify.org',m) for m in ('direct','http','socks')}
    for m in ('direct','http','socks'):
     try:result[m]['ip']=subprocess.check_output(['curl','-q','-fsS','--max-time','8','--noproxy','*' if m=='direct' else '',* ([] if m=='direct' else ['--proxy',f'{"http" if m=="http" else "socks5h"}://{HOST}:{9000 if m=="http" else 1080}']),'https://api.ipify.org'],text=True,timeout=10).strip()
     except Exception:result[m]['ip']=None
   elif a=='events':
    event50('events viewed')
    with db() as con:result=con.execute('select t,action from events50 order by t desc limit 100').fetchall()
   elif a=='backup':
    if d.get('confirm') is not True:raise ValueError()
    result=archive87()
   else:raise ValueError('Unknown action')
   event50(a);return self.reply({'result':result})
  except urllib.error.HTTPError as ex:return self.reply({'error':'Remote HTTP '+str(ex.code)},400)
  except Exception as ex:return self.reply({'error':type(ex).__name__+'; check configuration and API compatibility'},400)

def update_status54(name):
 try:
  d=json.loads((ROOT/name).read_text()); return d if isinstance(d,dict) else {}
 except Exception:return {}

def update_history57():
 try:
  p=ROOT/'update-history.json'
  if p.stat().st_size>262144:return []
  rows=json.loads(p.read_text())
  return [r for r in rows[-200:] if isinstance(r,dict)] if isinstance(rows,list) else []
 except (OSError,ValueError,TypeError):return []

class Handler51(HandlerPlus):
 def do_GET(self):
  if urlsplit(self.path).path!='/api/update51':return super().do_GET()
  if not self.gate():return
  return self.reply(dict(update_status54('update51.status'),github=update_status54('github52.status'),history=update_history57()))
 def do_POST(self):
  if urlsplit(self.path).path!='/api/update51':return super().do_POST()
  if not self.gate():return
  if self.headers.get('Origin') and urlsplit(self.headers['Origin']).netloc!=self.headers.get('Host'):return self.reply({'error':'Origin'},403)
  if self.headers.get('Sec-Fetch-Site') not in (None,'same-origin','none') or self.headers.get('Content-Type','').split(';')[0]!='application/json':return self.reply({'error':'Origin or content type'},403)
  try:
   n=int(self.headers.get('Content-Length',0))
   if not 0<n<=1024:raise ValueError()
   d=json.loads(self.rfile.read(n))
   if d.get('action') not in ('install','rollback','github_check','github_download','update_now','auto_on','auto_off') or d.get('confirm') is not True:raise ValueError()
   atomic50('update51.request',{'action':d['action'],'t':time.time()});return self.reply({'message':'Запрос поставлен в очередь'})
  except Exception:return self.reply({'error':'Invalid request'},400)

CI65_REPO='punisher89/Dashboard'
CI65_WORKFLOWS=('tests.yml','release.yml','proxy-lifecycle.yml','proxy-release.yml')
ci65_lock=threading.Lock()
ci65_cache={}
ci65_attempt=0
def ci65_fetch(path):
 url='https://api.github.com/repos/'+CI65_REPO+path
 raw=subprocess.check_output(['curl','-q','-fsS','--max-time','8','--max-filesize','524288','--noproxy','*','-H','Accept: application/vnd.github+json','-H','User-Agent: VLESS-Dashboard-CI',url],timeout=10,stderr=subprocess.DEVNULL)
 if len(raw)>524288:raise ValueError('Response too large')
 return json.loads(raw)
def ci65_workflow(name):
 rows=ci65_fetch('/actions/workflows/'+name+'/runs?branch=main&per_page=1').get('workflow_runs',[])
 if not rows:return {'workflow':name,'status':'not_found'}
 r=rows[0];rid=r['id']
 if type(rid) is not int or rid<=0:raise ValueError('Invalid run ID')
 out={k:str(r.get(k) or '')[:100] for k in ('status','conclusion','created_at','updated_at','head_sha')}
 out.update(workflow=name,id=rid)
 try:
  jobs=ci65_fetch('/actions/runs/'+str(rid)+'/jobs?per_page=20').get('jobs',[])
  out['jobs']=[dict(name=str(j.get('name',''))[:150],status=str(j.get('status') or ''),conclusion=str(j.get('conclusion') or ''),steps=[{k:str(t.get(k) or '')[:150] for k in ('name','status','conclusion')} for t in (j.get('steps') or [])[:50]]) for j in jobs[:20]]
 except Exception as ex:out['jobs_error']=type(ex).__name__
 return out
def ci65_status():
 global ci65_attempt,ci65_cache
 if not ci65_lock.acquire(False):return dict(ci65_cache,refreshing=True)
 try:
  if time.monotonic()-ci65_attempt<300 and ci65_cache:return ci65_cache
  ci65_attempt=time.monotonic()
  old={r['workflow']:r for r in ci65_cache.get('runs',[])}
  def safe(name):
   try:return ci65_workflow(name)
   except Exception as ex:return dict(old.get(name,{'workflow':name,'status':'unknown'}),stale=True,error=type(ex).__name__)
  with ThreadPoolExecutor(4) as pool:rows=list(pool.map(safe,CI65_WORKFLOWS))
  ci65_cache={'checked':time.time(),'runs':rows}
  return ci65_cache
 finally:ci65_lock.release()

class Handler60(Handler51):
 def observer87(self):
  try:
   raw=self.headers.get('Authorization','')
   token=(ROOT/'observer.token').read_text().strip()
   return bool(token) and raw.startswith('Basic ') and hmac.compare_digest(base64.b64decode(raw[6:],validate=True).decode(),'observer:'+token)
  except Exception:return False
 def do_GET(self):
  if self.observer87():
   if urlsplit(self.path).path=='/api/history86':return self.reply(update_status54('history86.status'))
   return self.reply({'error':'Observer: only /api/history86 is available'},403)
  if urlsplit(self.path).path=='/api/media90':
   if not self.gate():return
   try:
    with (ROOT/'media90.status').open('rb') as stream:
     raw=stream.read(4194305)
    if len(raw)>4194304:raise ValueError()
    snapshot=json.loads(raw)
    if not isinstance(snapshot,dict):raise ValueError()
    return self.reply(snapshot)
   except FileNotFoundError:return self.reply({})
   except (OSError,ValueError):return self.reply({'error':'Media status unavailable'},503)
  if urlsplit(self.path).path=='/api/audit87':
   if not self.gate():return
   with db() as c:
    c.execute('CREATE TABLE IF NOT EXISTS audit87(t REAL,path TEXT)')
    rows=c.execute('SELECT t,path FROM audit87 ORDER BY t DESC LIMIT 200').fetchall()
   return self.reply({'events':rows})
  if urlsplit(self.path).path=='/api/history86':
   if not self.gate():return
   return self.reply(update_status54('history86.status'))
  if urlsplit(self.path).path!='/api/srp60':return super().do_GET()
  if not self.gate():return
  return self.reply(dict(read_agent('srp60.status'),tmdb=update_status54('tmdb61.status'),title_test=update_status54('title62.status'),admin=update_status54('srp63.status'),proxy_update=update_status54('srp64.status'),sync=update_status54('sync71.status'),sync_auto=update_status54('sync72.status'),config=update_status54('config81.status'),diagnostics=update_status54('diag83.status'),recovery=update_status54('recovery85.status')))
 def media90_post(self):
  if not self.gate():return
  try:
   origin=self.headers.get('Origin')
   if origin:
    parsed=urlsplit(origin)
    if parsed.scheme not in ('http','https') or parsed.netloc!=self.headers.get('Host') or parsed.path or parsed.query or parsed.fragment:
     return self.reply({'error':'Origin'},403)
   if self.headers.get('Sec-Fetch-Site') not in (None,'same-origin','none') or self.headers.get('Content-Type','').split(';')[0]!='application/json':
    return self.reply({'error':'Origin or content type'},403)
   n=int(self.headers.get('Content-Length',0))
   if not 0<n<=4096:raise ValueError()
   data=json.loads(self.rfile.read(n))
   if not isinstance(data,dict) or data.pop('confirm',None) is not True:raise ValueError()
   operation=data.get('operation','save')
   fields={'save':{'instance'},'delete':{'id'},'docker':{'container','action'},
           'torrent':{'id','action','hash'},'read':{'id'},'refresh_media':{'id','media_id'}}
   request_id=data.pop('request_id',secrets.token_hex(16))
   if not isinstance(request_id,str) or not re.fullmatch(r'[a-f0-9]{32}',request_id):raise ValueError()
   if set(data)-{'operation'}!=fields.get(operation):raise ValueError()
   if operation=='save':
    row=data['instance']
    if not isinstance(row,dict) or set(row)!={'id','type','name','url','token','enabled'}:raise ValueError()
    if any(not isinstance(row[k],str) or len(row[k])>2048 for k in ('id','type','name','url','token')) or type(row['enabled']) is not bool:raise ValueError()
   elif any(not isinstance(v,str) or len(v)>128 for v in data.values()):raise ValueError()
   with db() as c:
    c.execute('CREATE TABLE IF NOT EXISTS audit87(t REAL,path TEXT)')
    c.execute('INSERT INTO audit87 VALUES (?,?)',(time.time(),'/api/media90 '+operation))
    c.execute('DELETE FROM audit87 WHERE t<?',(time.time()-30*86400,))
   data.update(operation=operation,t=time.time(),request_id=request_id)
   fd,tmp=tempfile.mkstemp(dir=ROOT)
   try:
    with os.fdopen(fd,'w') as stream:
     json.dump(data,stream);stream.flush();os.fsync(stream.fileno())
    os.link(tmp,ROOT/'media90.request')
   finally:os.unlink(tmp)
   return self.reply({'queued':True,'request_id':request_id},202)
  except FileExistsError:return self.reply({'error':'Request pending'},409)
  except (ValueError,TypeError,KeyError):return self.reply({'error':'Invalid request'},400)
  except (OSError,sqlite3.Error):return self.reply({'error':'Request unavailable'},503)
 def do_POST(self):
  if self.observer87():return self.reply({'error':'Read only'},403)
  if urlsplit(self.path).path=='/api/media90':return self.media90_post()
  if self.authorized():
   path=urlsplit(self.path).path
   if path in ('/api/srp60','/api/update51','/api/v50/action','/api/settings42','/api/check','/api/link','/api/restore','/api/profiles','/api/dns','/api/probe','/api/restart','/api/speed','/api/xui','/api/qr','/api/telegram'):
    with db() as c:
     c.execute('CREATE TABLE IF NOT EXISTS audit87(t REAL,path TEXT)')
     c.execute('INSERT INTO audit87 VALUES (?,?)',(time.time(),path))
     c.execute('DELETE FROM audit87 WHERE t<?',(time.time()-30*86400,))
  if urlsplit(self.path).path!='/api/srp60':return super().do_POST()
  if not self.gate():return
  if self.headers.get('Origin') and urlsplit(self.headers['Origin']).netloc!=self.headers.get('Host'):return self.reply({'error':'Origin'},403)
  if self.headers.get('Sec-Fetch-Site') not in (None,'same-origin','none') or self.headers.get('Content-Type','').split(';')[0]!='application/json':return self.reply({'error':'Origin'},403)
  try:
   n=int(self.headers.get('Content-Length',0))
   if not 0<n<=4096:raise ValueError()
   d=json.loads(self.rfile.read(n))
   if d.get('action') not in ('start','stop','restart','tmdb_check','title_check','srp_admin','srp_update','srp_sync','srp_sync_auto','srp_config','srp_diag','srp_recovery') or d.get('confirm') is not True:raise ValueError()
   req={'action':d['action'],'t':time.time()}
   if d['action']=='title_check':
    title=d.get('title')
    if not isinstance(title,str) or not 0<len(title.strip())<=200 or any(ord(c)<32 or ord(c)==127 for c in title):raise ValueError()
    req['title']=title.strip()
   if d['action']=='srp_admin':
    if d.get('operation') not in ('overview','compare','delete','refresh','override','remove_override','logs','settings','save_settings','indexer_settings','save_indexer_settings','analytics'):raise ValueError()
    req['operation']=d['operation']
    if req['operation']=='save_settings':
     if type(d.get('translation')) is not bool or type(d.get('cache_hours')) is not int or not 1<=d['cache_hours']<=720 or type(d.get('result_limit')) is not int or not 10<=d['result_limit']<=500:raise ValueError()
     req.update(translation=d['translation'],cache_hours=d['cache_hours'],result_limit=d['result_limit'])
     if 'strategy' in d:
      if d['strategy'] not in ('original','fallback','combined','russian'):raise ValueError()
      req['strategy']=d['strategy']
     for key,lo,hi in (('max_variants',1,4),('budget_seconds',10,60),('lookup_seconds',0,30),('result_cache_seconds',0,120),('indexer_parallelism',1,4)):
      if key in d:
       if type(d[key]) is not int or not lo<=d[key]<=hi:raise ValueError()
       req[key]=d[key]
     for key in ('movie_strategy','tv_strategy'):
      if key in d:
       if d[key] not in ('inherit','original','fallback','combined','russian'):raise ValueError()
       req[key]=d[key]
    if req['operation']=='compare':
     if 'kind' in d:
      if d['kind'] not in ('tvsearch','movie'):raise ValueError()
      req['kind']=d['kind']
     if 'episode' in d:
      if not isinstance(d['episode'],str) or not re.fullmatch(r'[0-9]{0,3}',d['episode']):raise ValueError()
      req['episode']=d['episode']
    if req['operation']=='save_indexer_settings':
     if d.get('strategy') not in ('inherit','original','fallback','combined','russian'):raise ValueError()
     req['strategy']=d['strategy']
    for k in ('id','title','season'):
     if k in d:
      if not isinstance(d[k],str) or len(d[k])>200:raise ValueError()
      req[k]=d[k]
   if d['action']=='srp_recovery':
    if d.get('operation') not in ('on','off'):raise ValueError()
    req['operation']=d['operation']
   if d['action']=='srp_diag':
    if d.get('operation') not in ('on','off','now'):raise ValueError()
    req['operation']=d['operation']
    if req['operation']=='on':
     if d.get('interval') not in (300,900,1800,3600):raise ValueError()
     req['interval']=d['interval']
   if d['action']=='srp_config':
    if d.get('operation') not in ('read','test','save'):raise ValueError()
    req['operation']=d['operation']
    if req['operation']=='save':
     values=d.get('values')
     if not isinstance(values,dict) or not set(values)<=set(('PROWLARR_URL','SONARR_URL','TMDB_PROXY','PROWLARR_KEY','SONARR_KEY','TMDB_TOKEN','PROXY_KEY')) or any(not isinstance(v,str) or len(v)>2048 for v in values.values()):raise ValueError()
     req['values']=values
   if d['action']=='srp_sync_auto':
    if d.get('target','sonarr') not in ('sonarr','radarr'):raise ValueError()
    if d.get('target')=='radarr':req['target']='radarr'
    if d.get('operation') not in ('on','off','now'):raise ValueError()
    req['operation']=d['operation']
    if req['operation']=='on':
     if d.get('interval') not in (900,1800,3600,21600,86400):raise ValueError()
     req['interval']=d['interval']
     ids=d.get('ids')
     if not isinstance(ids,list) or not 1<=len(ids)<=200 or any(type(i) is not int or i<=0 for i in ids):raise ValueError()
     req['ids']=sorted(set(ids))
   if d['action']=='srp_sync':
    if d.get('target','sonarr') not in ('sonarr','radarr'):raise ValueError()
    if d.get('target')=='radarr':req['target']='radarr'
    if d.get('operation') not in ('preview','apply'):raise ValueError()
    req['operation']=d['operation']
    if req['operation']=='apply':
     ids=d.get('ids')
     if not isinstance(ids,list) or not 1<=len(ids)<=20 or any(type(i) is not int or i<=0 for i in ids):raise ValueError()
     req['ids']=ids
   if d['action']=='srp_update':
    if d.get('operation') not in ('check','install','rollback','auto_on','auto_off'):raise ValueError()
    req['operation']=d['operation']
   atomic50('srp60.request',req)
   return self.reply({'message':'Queued'})
  except Exception:return self.reply({'error':'Invalid request'},400)

if __name__=='__main__':
    with db() as c: c.execute('create table if not exists samples(t integer,ok integer,socks integer,http integer,ip text)')
    with db() as c: c.execute('create table if not exists traffic42(t real,rx integer,tx integer,dt real)')
    threading.Thread(target=monitor42,daemon=True).start()
    threading.Thread(target=worker,daemon=True).start(); ThreadingHTTPServer(('0.0.0.0',9001),Handler60).serve_forever()
