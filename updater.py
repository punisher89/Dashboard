#!/usr/bin/env python3
# Host-only updater. Never executes scripts from release archives.
import base64, hashlib, json, os, pathlib, shutil, stat, subprocess, sys, tempfile, time, urllib.request, zipfile, fcntl
R=pathlib.Path('/DATA/AppData/vless-to-http'); S=pathlib.Path('/etc/vless-dashboard/releases'); C='custom__xkw5u9rn-dashboard-1'; NAMES=('dashboard.py','index.html')
UPDATER_VERSION='9.1'
HOST_NAMES=('updater.py','github_updates.py')
def atomic(p,b,mode=None):
 fd,tmp=tempfile.mkstemp(dir=p.parent); os.fchmod(fd,mode if mode is not None else 0o644 if p.parent==R and p.name in ('update51.status','github52.status','update-history.json','srp60.status','tmdb61.status','title62.status','srp63.status','srp64.status','sync71.status','sync72.status','config81.status','diag83.status','recovery85.status','history86.status') else 0o600)
 with os.fdopen(fd,'wb') as f:f.write(b);f.flush();os.fsync(f.fileno())
 os.replace(tmp,p)
 sync_dir(p.parent)
def sync_dir(directory):
 fd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY)
 try:os.fsync(fd)
 finally:os.close(fd)
def installed_updater_version():
 try:
  import re
  m=re.search(r"^UPDATER_VERSION='([0-9.]+)'$", (S.parent/'updater.py').read_text(),re.M)
  return m.group(1) if m else 'legacy'
 except OSError:return UPDATER_VERSION
def status(msg):atomic(R/'update51.status',json.dumps({'updater_version':installed_updater_version(),'current':(S/'version').read_text().strip() if (S/'version').exists() else '5.2','auto':(S/'auto-install').exists(),'message':msg,'staged':(S/'stage.zip').exists(),'rollback':(S/'previous.zip').exists(),'time':time.time()}).encode())
def history(action, before, target, result):
 p=R/'update-history.json'
 try:
  rows=json.loads(p.read_text()) if p.exists() else []
  if not isinstance(rows,list): rows=[]
  rows.append({'time':time.time(),'action':action,'from':before,'to':target,'result':result})
  atomic(p,json.dumps(rows[-200:]).encode())
 except (OSError,ValueError,TypeError) as ex:
  print('Update history write failed: '+type(ex).__name__,file=sys.stderr)

def contents(p):
 with zipfile.ZipFile(p) as z:
  result={}
  names=NAMES
  if 'components.json' in z.namelist():
   if z.namelist().count('components.json')!=1 or z.getinfo('components.json').file_size>4096:raise ValueError('Invalid manifest')
   manifest=json.loads(z.read('components.json'))
   if manifest.get('schema')!=1 or manifest.get('components')!=list(NAMES+HOST_NAMES):raise ValueError('Incompatible components')
   names=NAMES+HOST_NAMES
  for n in names:
   matches=[i for i in z.infolist() if i.filename==n]
   if len(matches)!=1 or matches[0].file_size>2_000_000 or stat.S_ISLNK(matches[0].external_attr>>16):raise ValueError('Invalid release member')
   result[n]=z.read(matches[0])
  for n in names:
   if n.endswith('.py'):compile(result[n],n,'exec')
  if b'<html' not in result['index.html'].lower():raise ValueError('Invalid HTML')
  return result
def snapshot(p):
 with zipfile.ZipFile(p,'w',zipfile.ZIP_DEFLATED) as z:
  for n in NAMES:z.writestr(n,(R/n).read_bytes())
  present=[(S.parent/n).is_file() for n in HOST_NAMES]
  if any(present) and not all(present):raise ValueError('Incomplete host installation')
  if all(present):
   z.writestr('components.json',json.dumps({'schema':1,'components':list(NAMES+HOST_NAMES)}))
   for n in HOST_NAMES:z.writestr(n,(S.parent/n).read_bytes())
def deploy(files):
 for n,b in files.items():
  if n in HOST_NAMES:continue
  p=R/n
  if not p.is_file() or p.is_symlink():raise ValueError('Invalid target')
  # Preserve inode for existing Docker file bind mounts.
  with p.open('r+b') as f:f.seek(0);f.write(b);f.truncate();f.flush();os.fsync(f.fileno())
 subprocess.run(['docker','restart',C],check=True,timeout=60,stdout=subprocess.DEVNULL)
 token=(R/'admin.token').read_text().strip(); auth='Basic '+base64.b64encode(('admin:'+token).encode()).decode()
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
 for _ in range(20):
  try:
   for path in ('/','/api/status'):
    with op.open(urllib.request.Request('http://192.168.1.94:9001'+path,headers={'Authorization':auth}),timeout=3) as r:
     body=r.read(2000000)
     if path=='/api/status':
      if not isinstance(json.loads(body),dict):raise ValueError('Invalid status')
     elif body!=files['index.html']:raise ValueError('Unexpected HTML')
   break
  except Exception:time.sleep(2)
 else:raise RuntimeError('Health check failed')
 # Host modules are replaced only after the web health check.
 for n in HOST_NAMES:
  if n in files:atomic(S.parent/n,files[n])
 if any(n in files for n in HOST_NAMES):
  for n in HOST_NAMES:
   for cached in (S.parent/'__pycache__').glob(n[:-3]+'.*.pyc'):cached.unlink()
 if all(n in files for n in HOST_NAMES):
  subprocess.run([sys.executable,'-I','-B','-c',
   'import sys; sys.path.insert(0,sys.argv[1]); import github_updates,updater',
   str(S.parent)],check=True,timeout=20,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def stage87(data,version,signature):
 atomic(S/'candidate.zip',data)
 contents(S/'candidate.zip')
 (S/'stage.zip').unlink(missing_ok=True)
 sync_dir(S)
 for name,b in [('stage-version',version.encode() if version else None),('stage.sig',signature)]:
  if b is None:(S/name).unlink(missing_ok=True)
  else:atomic(S/name,b)
 sync_dir(S)
 os.replace(S/'candidate.zip',S/'stage.zip')
 sync_dir(S)

def github(force=False,download=False):
 from github_updates import check
 cfgpath=S/'github.json'
 if not cfgpath.exists():status('GitHub configuration missing');return False
 cfg=json.loads(cfgpath.read_text()); last=S/'github-status.json'
 old=json.loads(last.read_text()) if last.exists() else {}
 if not force and time.time()-old.get('checked',0)<max(900,int(cfg.get('interval',3600))):return
 data=None
 try:
  current=(S/'version').read_text().strip() if (S/'version').exists() else '5.2'
  result,data=check(cfg,current,download or cfg.get('auto_download',False))
  if data is not None:
   signature=result.pop('_signature',None)
   stage87(data,result['latest'],signature)
  result['message']='GitHub check complete'
 except Exception as ex:result={'checked':time.time(),'message':'GitHub: '+type(ex).__name__}
 atomic(last,json.dumps(result).encode());atomic(R/'github52.status',json.dumps(result).encode());status(result['message']);return result.get('message')=='GitHub check complete' and data is not None
TMDB61_CODE="import os,json,time,urllib.request,urllib.error,urllib.parse\nt=time.monotonic()\nout={}\nproxy=os.getenv('TMDB_PROXY','').strip()\ntoken=os.getenv('TMDB_TOKEN','').strip()\nclass NoRedirect(urllib.request.HTTPRedirectHandler):\n def redirect_request(self,*args,**kwargs):return None\ntry:\n if not proxy:out['state']='proxy_missing'\n elif urllib.parse.urlsplit(proxy).scheme!='http' or not urllib.parse.urlsplit(proxy).hostname:out['state']='proxy_invalid'\n elif not token:out['state']='token_missing'\n else:\n  op=urllib.request.build_opener(urllib.request.ProxyHandler({'https':proxy}),NoRedirect())\n  req=urllib.request.Request('https://api.themoviedb.org/3/configuration',headers={'Authorization':'Bearer '+token,'Accept':'application/json'})\n  try:\n   with op.open(req,timeout=12) as r:\n    out['http']=r.status\n    body=json.loads(r.read(262144))\n    out['state']='ok' if r.status==200 and isinstance(body,dict) and 'images' in body else 'unexpected_response'\n  except urllib.error.HTTPError as e:\n   out['http']=e.code\n   out['state']={401:'unauthorized',403:'forbidden',407:'proxy_auth',429:'rate_limit'}.get(e.code,'http_error')\n  except urllib.error.URLError as e:out['state']='network_error'\nexcept Exception:out['state']='unexpected_error'\nout['ms']=round((time.monotonic()-t)*1000)\nprint(json.dumps(out))\n"
def tmdb61():
 result={'t':time.time(),'state':'agent_error'}
 try:
  raw=json.loads(subprocess.check_output(['docker','exec','sonarr-russian-search','python','-c',TMDB61_CODE],timeout=20,text=True,stderr=subprocess.DEVNULL))
  if raw.get('state') in ('ok','proxy_missing','proxy_invalid','token_missing','unexpected_response','unauthorized','forbidden','proxy_auth','rate_limit','http_error','network_error','unexpected_error'):
   result['state']=raw['state']
  for k in ('http','ms'):
   if type(raw.get(k)) is int:result[k]=raw[k]
 except Exception:pass
 result['t']=time.time()
 atomic(R/'tmdb61.status',json.dumps(result).encode())

TITLE62_CODE="import sys,json,time,re,contextlib,urllib.error\nt=time.monotonic()\nout={'state':'error'}\ntry:\n with contextlib.redirect_stdout(sys.stderr):\n  from proxy import resolve\n  title=resolve({'q':sys.argv[1]})\n if isinstance(title,str) and re.search('[А-Яа-яЁё]',title):\n  out={'state':'ok','title':title[:300]}\n else:out={'state':'not_found'}\nexcept urllib.error.HTTPError as e:out={'state':'http_error','http':e.code}\nexcept urllib.error.URLError:out={'state':'network_error'}\nexcept Exception:pass\nout['ms']=round((time.monotonic()-t)*1000)\nprint(json.dumps(out))\n"
def valid_title62(title):
 return isinstance(title,str) and 0<len(title.strip())<=200 and not any(ord(c)<32 or ord(c)==127 for c in title)
def title62(title):
 if not valid_title62(title):raise ValueError('Invalid title')
 result={'t':time.time(),'query':title,'state':'agent_error'}
 try:
  raw=json.loads(subprocess.check_output(['docker','exec','sonarr-russian-search','python','-c',TITLE62_CODE,title],timeout=55,text=True,stderr=subprocess.DEVNULL))
  if raw.get('state') in ('ok','not_found','http_error','network_error','error'):result['state']=raw['state']
  if result['state']=='ok':
   if isinstance(raw.get('title'),str):result['title']=raw['title'][:300]
   else:result['state']='error'
  for k in ('http','ms'):
   if type(raw.get(k)) is int:result[k]=raw[k]
 except Exception:pass
 result['t']=time.time()
 atomic(R/'title62.status',json.dumps(result).encode())

SRP63_CODE="import os,sys,urllib.request\nreq=urllib.request.Request('http://127.0.0.1:8090/admin',data=sys.argv[1].encode(),headers={'X-Api-Key':os.environ['PROXY_KEY'],'Content-Type':'application/json'})\nwith urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=65) as r:print(r.read(524288).decode())\n"
def srp63(d):
 a=d.get('operation')
 result={'t':time.time(),'operation':a}
 try:
  if a=='logs':
   raw=subprocess.check_output(['docker','logs','--tail','100','sonarr-russian-search'],timeout=8,stderr=subprocess.STDOUT,text=True)
   result['data']={'logs':raw[-24000:]}
  elif a in ('overview','compare','delete','refresh','override','remove_override','settings','save_settings','indexer_settings','save_indexer_settings','analytics'):
   payload={k:d[k] for k in ('id','title','season','episode','kind','translation','cache_hours','result_limit','strategy','max_variants','budget_seconds','lookup_seconds','result_cache_seconds','indexer_parallelism','movie_strategy','tv_strategy') if k in d}
   payload['action']=a
   raw=subprocess.check_output(['docker','exec','sonarr-russian-search','python','-c',SRP63_CODE,json.dumps(payload)],timeout=70,text=True,stderr=subprocess.DEVNULL)
   result['data']=json.loads(raw)
  else:raise ValueError()
 except Exception as ex:result['error']=type(ex).__name__
 result['t']=time.time()
 atomic(R/'srp63.status',json.dumps(result).encode())

SRP_DIR=pathlib.Path('/DATA/AppData/sonarr-russian-proxy')
SRP_CONTAINER='sonarr-russian-search'
def srp_version(data):
 import re
 m=re.search(rb"^VERSION\s*=\s*['\"]([0-9]+\.[0-9]+(?:\.[0-9]+)?)['\"]",data,re.M)
 if not m:raise ValueError('Missing proxy version')
 return m.group(1).decode()
def srp_candidate(data,expected):
 import io
 with zipfile.ZipFile(io.BytesIO(data)) as z:
  matches=[i for i in z.infolist() if i.filename=='proxy.py']
  if len(matches)!=1 or matches[0].file_size>1000000 or stat.S_ISLNK(matches[0].external_attr>>16):raise ValueError('Invalid proxy archive')
  b=z.read(matches[0])
 compile(b,'proxy.py','exec')
 if srp_version(b)!=expected:raise ValueError('Version mismatch')
 return b
def srp_release(current,download=False):
 from github_updates import fetch,version
 import re
 repo='punisher89/Dashboard'
 release=json.loads(fetch('https://api.github.com/repos/'+repo+'/releases/latest',1000000))
 if release.get('draft') or release.get('prerelease'):raise ValueError('Not stable')
 assets={a['name']:a for a in release['assets']}
 versions=[]
 for name in assets:
  m=re.fullmatch(r'sonarr-russian-proxy-([0-9]+\.[0-9]+(?:\.[0-9]+)?)\.zip',name)
  if m and name+'.sha256' in assets:versions.append(m.group(1))
 if not versions:return None,None
 latest=max(versions,key=version)
 if not download or version(latest)<=version(current):return latest,None
 name='sonarr-russian-proxy-'+latest+'.zip'
 def asset(n,limit):
  url=assets[n]['browser_download_url']
  if not url.startswith('https://github.com/'+repo+'/releases/download/'):raise ValueError('Invalid asset')
  return fetch(url,limit)
 checksum=asset(name+'.sha256',4096).decode().split()[0].lower()
 data=asset(name,20000000)
 if hashlib.sha256(data).hexdigest()!=checksum:raise ValueError('Checksum mismatch')
 return latest,srp_candidate(data,latest)
def srp_compose(*args):
 subprocess.run(['docker','compose','--project-directory',str(SRP_DIR),'-f',str(SRP_DIR/'compose.yaml'),*args],check=True,timeout=240,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def srp_health(expected):
 code="import os,json,urllib.request,urllib.parse; u='http://127.0.0.1:8090'; assert urllib.request.urlopen(u+'/health',timeout=3).status==200; d=json.load(urllib.request.urlopen(u+'/stats?'+urllib.parse.urlencode({'apikey':os.environ['PROXY_KEY']}),timeout=3)); print(d['version'])"
 for _ in range(15):
  try:
   if subprocess.check_output(['docker','exec',SRP_CONTAINER,'python','-c',code],timeout=8,text=True,stderr=subprocess.DEVNULL).strip()==expected:return
  except Exception:pass
  time.sleep(2)
 raise RuntimeError('Proxy health check failed')
def backup_keys87():
 key,cert=S/'backup87.key',S/'backup87.crt'
 if not any(os.path.lexists(p) for p in (key,cert,S/'backup87.enabled')):return None
 for path,mask in ((key,0o077),(cert,0o022)):
  st=path.lstat()
  if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&mask:
   raise ValueError('Unsafe backup credentials')
 return key,cert

def cms87(source,dest,decrypt=False):
 key,cert=backup_keys87() or (None,None)
 if not key:raise ValueError('Encryption is not configured')
 args=(['-decrypt','-inform','DER','-recip',str(cert),'-inkey',str(key),'-passin','pass:']
       if decrypt else ['-encrypt','-aes-256-gcm','-outform','DER','-stream',str(cert)])
 subprocess.run(['openssl','cms','-binary',*args],stdin=source,stdout=dest,
                stderr=subprocess.DEVNULL,check=True,timeout=120)
 dest.flush()
 os.fsync(dest.fileno())
 dest.seek(0)

def digest87(stream):
 h=hashlib.sha256()
 stream.seek(0)
 for block in iter(lambda:stream.read(65536),b''):h.update(block)
 return h.digest()

def encrypt87(source,path):
 # Publish only after authenticated decryption and comparison with the source.
 with tempfile.TemporaryDirectory(dir=S) as td:
  encrypted=pathlib.Path(td)/'encrypted'
  with encrypted.open('w+b') as out,tempfile.TemporaryFile(dir=S) as check:
   os.fchmod(out.fileno(),0o600)
   cms87(source,out)
   cms87(out,check,True)
   if digest87(source)!=digest87(check):raise ValueError('Backup verification failed')
  os.replace(encrypted,path)
  sync_dir(path.parent)

def secret87_backup(p,data):
 if not backup_keys87():
  atomic(p,data)
  return
 with tempfile.TemporaryFile(dir=S) as src:
  src.write(data);src.seek(0)
  encrypt87(src,p.with_name(p.name+'.cms'))
 p.unlink(missing_ok=True)
 sync_dir(p.parent)

def backup_command87(args):
 if args==['backup-init']:
  if backup_keys87():raise ValueError('Keys already exist')
  with tempfile.TemporaryDirectory(dir=S) as td:
   key,crt=[pathlib.Path(td)/('backup87.'+ext) for ext in ('key','crt')]
   subprocess.run(['openssl','req','-x509','-newkey','rsa:3072','-nodes','-days','3650',
                   '-subj','/CN=Dashboard backup','-keyout',str(key),'-out',str(crt)],
                  check=True,timeout=90,stderr=subprocess.DEVNULL)
   atomic(S/key.name,key.read_bytes())
   atomic(S/crt.name,crt.read_bytes())
  args=['backup-check']
 if not backup_keys87():raise ValueError('Missing backup credentials')
 if args==['backup-check']:
  with tempfile.TemporaryDirectory(dir=S) as td:
   secret87_backup(pathlib.Path(td)/'test',os.urandom(64))
  atomic(S/'backup87.enabled',b'1')
 elif args==['backup-migrate']:
  paths=[S/'srp-env.previous',S/'srp-rotation.previous']
  for folder in ('previous','candidate'):
   base=S/'srp'/folder
   if base.is_symlink() or base.parent.is_symlink():raise ValueError('Unsafe backup directory')
   paths.extend(base/n for n in ('.env','compose.yaml','Dockerfile','cache.db'))
  for path in paths:
   if not os.path.lexists(path):continue
   target=path.with_name(path.name+'.cms')
   if os.path.lexists(target) or not stat.S_ISREG(path.lstat().st_mode):raise ValueError('Backup conflict')
   with path.open('rb') as src:encrypt87(src,target)
   path.unlink()
   sync_dir(path.parent)
 elif len(args)==2 and args[0] in ('backup-open','backup-seal'):
  # Always stage privately. Never extract archives or overwrite live files.
  path=pathlib.Path(args[1])
  if not stat.S_ISREG(path.lstat().st_mode):raise ValueError('Invalid source')
  folder=pathlib.Path(tempfile.mkdtemp(prefix='restore-',dir=S))
  try:
   with path.open('rb') as src:
    if args[0]=='backup-seal':encrypt87(src,folder/'backup.cms')
    else:
     with tempfile.TemporaryFile(dir=S) as tmp:
      cms87(src,tmp,True)
      with (folder/'verified').open('xb') as out:
       os.fchmod(out.fileno(),0o600)
       shutil.copyfileobj(tmp,out)
       out.flush();os.fsync(out.fileno())
   sync_dir(folder)
   print(folder)
  except Exception:
   shutil.rmtree(folder)
   raise
 else:raise ValueError('Unknown backup command')

def srp_snapshot(dest):
 import sqlite3
 dest.mkdir(mode=0o700,parents=True,exist_ok=True)
 for name in ('proxy.py','.env','compose.yaml','Dockerfile'):
  p=SRP_DIR/name
  if p.is_symlink() or not p.is_file():raise ValueError('Invalid proxy file')
  if name!='proxy.py':secret87_backup(dest/name,p.read_bytes())
  else:atomic(dest/name,p.read_bytes())
 db=SRP_DIR/'data/cache.db'
 if db.is_symlink():raise ValueError('Invalid cache')
 if db.exists():
  from contextlib import closing
  with tempfile.TemporaryDirectory(dir=S) as td:
   tmp=pathlib.Path(td)/'cache.db'
   with closing(sqlite3.connect(str(db))) as src,closing(sqlite3.connect(str(tmp))) as dst:src.backup(dst)
   os.chmod(tmp,0o600)
   if backup_keys87():
    with tmp.open('rb') as stream:encrypt87(stream,dest/'cache.db.cms')
   else:os.replace(tmp,dest/'cache.db')
   sync_dir(dest)
 image=subprocess.check_output(['docker','inspect','--format','{{.Image}}',SRP_CONTAINER],timeout=10,text=True).strip()
 tag='srp-dashboard-backup:'+image.removeprefix('sha256:')[:24]
 subprocess.run(['docker','tag',image,tag],check=True,timeout=15)
 atomic(dest/'image-tag',tag.encode())
 image_name=subprocess.check_output(['docker','inspect','--format','{{.Config.Image}}',SRP_CONTAINER],timeout=10,text=True).strip()
 atomic(dest/'image-name',image_name.encode())
def srp_restore(dest):
 # Only code/image is rolled back; live settings and database are retained.
 b=(dest/'proxy.py').read_bytes()
 atomic(SRP_DIR/'proxy.py',b,mode=0o644)
 subprocess.run(['docker','tag',(dest/'image-tag').read_text(),(dest/'image-name').read_text()],check=True,timeout=15)
 srp_compose('up','-d','--no-build','--force-recreate')
 srp_health(srp_version(b))
def srp_update64(action):
 from github_updates import version
 base=S/'srp';base.mkdir(mode=0o700,parents=True,exist_ok=True)
 marker=base/'auto'; backup=base/'previous'; state={'t':time.time(),'auto':marker.exists()}
 try:
  current=srp_version((SRP_DIR/'proxy.py').read_bytes());state['current']=current
  if action=='auto_on':atomic(marker,b'1')
  elif action=='auto_off':marker.unlink(missing_ok=True)
  elif action=='rollback':
   marker.unlink(missing_ok=True);srp_restore(backup);state['message']='Rollback successful'
  else:
   latest,data=srp_release(current,action=='install' or (action=='check' and marker.exists()))
   state['latest']=latest;state['available']=bool(latest and version(latest)>version(current))
   state['message']='Checked' if latest else 'No proxy asset in latest release'
   if data is not None:
    candidate=base/'candidate'
    if candidate.exists():shutil.rmtree(candidate)
    srp_snapshot(candidate)
    if backup.exists():shutil.rmtree(backup)
    os.replace(candidate,backup)
    try:
     atomic(SRP_DIR/'proxy.py',data,mode=0o644)
     srp_compose('up','-d','--build','--force-recreate')
     srp_health(latest);state['message']='Update successful'
    except Exception as ex:
     state['failure']=type(ex).__name__
     marker.unlink(missing_ok=True)
     srp_restore(backup);state['message']='Update failed; previous version restored'
  state['current']=srp_version((SRP_DIR/'proxy.py').read_bytes())
 except Exception as ex:
  marker.unlink(missing_ok=True);state['message']='Error: '+type(ex).__name__
 state.update(t=time.time(),auto=marker.exists(),rollback=(backup/'image-name').is_file() and (backup/'image-tag').is_file())
 atomic(R/'srp64.status',json.dumps(state).encode())
 atomic(base/'last-check',str(time.time()).encode())
def srp_auto64():
 base=S/'srp'
 if not (base/'auto').exists():return
 try:last=float((base/'last-check').read_text())
 except (OSError,ValueError):last=0
 if time.time()-last>=3600:srp_update64('check')


# Sonarr indexer provisioning: credentials stay inside the existing proxy container.
SYNC71_CODE=r"""
import os,json,sys,urllib.request,urllib.parse,urllib.error,copy
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
def api(base,key,path,body=None):
 req=urllib.request.Request(base.rstrip('/')+path,data=None if body is None else json.dumps(body).encode(),headers={'X-Api-Key':key,'Content-Type':'application/json'})
 with opener.open(req,timeout=12) as r:
  raw=r.read(4000001)
  if len(raw)>4000000:raise ValueError('Response limit')
  return json.loads(raw) if raw else {}
def field(row,name):
 return next((f.get('value') for f in row.get('fields',[]) if f.get('name')==name),None)
def sync(call,base,key,selected=None,target='sonarr'):
 from urllib.parse import urlsplit
 def normalized(url):
  p=urlsplit(str(url or ''))
  return (p.scheme.lower(),p.netloc.lower(),p.path.rstrip('/'))
 existing=call(target,'/api/v3/indexer')
 sources=call('prowlarr','/api/v1/indexer')
 schema=next((x for x in call(target,'/api/v3/indexer/schema') if x.get('implementation')=='Torznab'),None)
 if not schema:raise ValueError('Torznab schema unavailable')
 rows=[]
 attempted=0
 for src in sources:
  idx=src.get('id')
  if type(idx) is not int or idx<=0 or not src.get('enable') or str(src.get('protocol','')).lower()!='torrent':continue
  caps=src.get('capabilities') or {}
  categories=[x['id'] for x in caps.get('categories',[]) if isinstance(x,dict) and type(x.get('id')) is int and (2000<=x['id']<3000 if target=='radarr' else 5000<=x['id']<6000)]
  if not categories:continue
  url=base.rstrip('/')+'/'+str(idx)
  name='Russian Search - '+str(src.get('name',idx))[:140]
  present=any(normalized(field(x,'baseUrl'))==normalized(url) for x in existing)
  conflict=any(str(x.get('name','')).casefold()==name.casefold() for x in existing)
  row={'id':idx,'name':name,'categories':sorted(set(categories)),'state':'connected' if present else 'conflict' if conflict else 'ready'}
  rows.append(row)
  if selected is None or (selected!='all' and idx not in selected) or row['state']!='ready':continue
  if attempted>=20:continue
  attempted+=1
  obj=copy.deepcopy(schema);obj.pop('id',None)
  obj.update(name=name,enableRss=False,enableAutomaticSearch=False,enableInteractiveSearch=True,priority=25,tags=[])
  values={'baseUrl':url,'apiPath':'/api','apiKey':key,'categories':row['categories']}
  names={x.get('name') for x in obj.get('fields',[])}
  if not set(values)<=names:row['state']='schema_error';continue
  for f in obj['fields']:
   if f.get('name') in values:f['value']=values[f['name']]
  try:
   call(target,'/api/v3/indexer',obj)
   row['state']='created';existing.append(obj)
  except urllib.error.HTTPError as ex:row['state']='http_'+str(ex.code)
  except Exception:row['state']='failed'
 return rows
if __name__=='__main__':
 try:
  d=json.loads(sys.argv[1])
  def call(service,path,body=None):
   prefix={'sonarr':'SONARR','radarr':'RADARR','prowlarr':'PROWLARR'}[service]
   return api(os.environ[prefix+'_URL'],os.environ[prefix+'_KEY'],path,body)
  print(json.dumps({'rows':sync(call,d['base'],os.environ['PROXY_KEY'],d.get('ids'),d.get('target','sonarr'))}))
 except Exception as ex:print(json.dumps({'error':type(ex).__name__}))
"""
def sync71(d):
 result={'t':time.time(),'operation':d.get('operation')}
 try:
  # Derive published LAN address from Docker, not browser input.
  raw=subprocess.check_output(['docker','inspect','--format','{{json .NetworkSettings.Ports}}','sonarr-russian-search'],timeout=5,text=True)
  ports=json.loads(raw).get('8090/tcp') or []
  import ipaddress
  binding=next(x for x in ports if ipaddress.ip_address(x['HostIp']).version==4 and not ipaddress.ip_address(x['HostIp']).is_unspecified)
  base='http://'+str(ipaddress.ip_address(binding['HostIp']))+':'+str(int(binding['HostPort']))
  payload={'base':base}
  if d.get('target','sonarr') not in ('sonarr','radarr'):raise ValueError()
  if d.get('target')=='radarr':payload['target']='radarr'
  if d.get('operation')=='apply':
   ids=d.get('ids')
   if not isinstance(ids,list) or not 1<=len(ids)<=20 or any(type(i) is not int or i<=0 for i in ids):raise ValueError()
   payload['ids']=ids
  elif d.get('operation')=='auto':payload['ids']=d.get('ids',[])
  elif d.get('operation')!='preview':raise ValueError()
  raw=subprocess.check_output(['docker','exec','sonarr-russian-search','python','-c',SYNC71_CODE,json.dumps(payload)],timeout=300,text=True,stderr=subprocess.DEVNULL)
  result.update(json.loads(raw))
 except Exception as ex:result['error']=type(ex).__name__
 result['t']=time.time()
 if d.get('operation')!='auto':atomic(R/'sync71.status',json.dumps(result).encode())
 return result


def sync72_config():
 try:
  d=json.loads((S/'sync72.json').read_text())
  if d.get('interval') not in (900,1800,3600,21600,86400):raise ValueError()
  return {'enabled':d.get('enabled') is True and bool(d.get('ids')),'interval':d['interval'],'last':float(d.get('last',0)),'ids':[i for i in d.get('ids',[]) if type(i) is int and i>0][:200],**({'target':'radarr'} if d.get('target')=='radarr' else {})}
 except (OSError,ValueError,TypeError):return {'enabled':False,'interval':3600,'last':0,'ids':[]}
def sync72_save(d):
 atomic(S/'sync72.json',json.dumps(d).encode())
def sync72_status(d,result=None):
 try:old=json.loads((R/'sync72.status').read_text())
 except (OSError,ValueError):old={}
 state=dict(d,t=time.time(),next=d['last']+d['interval'] if d['enabled'] else None,result=result if result is not None else old.get('result',{}))
 atomic(R/'sync72.status',json.dumps(state).encode())
def sync72_control(req):
 d=sync72_config()
 op=req.get('operation')
 if op=='off':d['enabled']=False
 elif op=='on':
  if req.get('interval') not in (900,1800,3600,21600,86400):raise ValueError()
  ids=req.get('ids')
  if not isinstance(ids,list) or not 1<=len(ids)<=200 or any(type(i) is not int or i<=0 for i in ids):raise ValueError()
  d.update(enabled=True,interval=req['interval'],last=0,ids=sorted(set(ids)))
  if req.get('target')=='radarr':d['target']='radarr'
  else:d.pop('target',None)
 elif op=='now':
  if not d['enabled']:raise ValueError()
  d['last']=0
 else:raise ValueError()
 sync72_save(d);sync72_status(d)
def sync72_tick(now=None):
 now=time.time() if now is None else now
 d=sync72_config()
 if not d['enabled'] or not d['ids'] or (0<=now-d['last']<d['interval']):return
 # Persist attempt before network I/O; no rapid retries after failure.
 d['last']=now;sync72_save(d)
 result=sync71({'operation':'auto','ids':d['ids'],**({'target':'radarr'} if d.get('target')=='radarr' else {})})
 rows=result.get('rows',[])
 summary={'t':result['t'],'found':len(rows),'created':sum(r['state']=='created' for r in rows),'connected':sum(r['state']=='connected' for r in rows),'conflicts':sum(r['state']=='conflict' for r in rows),'pending':sum(r['state']=='ready' for r in rows),'failed':sum(r['state'] not in ('created','connected','conflict','ready') for r in rows),'error':result.get('error'),'rows':rows}
 sync72_status(d,summary)


CONFIG81_URLS=('PROWLARR_URL','SONARR_URL','TMDB_PROXY')
CONFIG81_KEYS=('PROWLARR_KEY','SONARR_KEY','TMDB_TOKEN','PROXY_KEY')
def config81_validate(values):
 import ipaddress,re
 from urllib.parse import urlsplit
 if not isinstance(values,dict) or not set(values)<=set(CONFIG81_URLS+CONFIG81_KEYS):raise ValueError()
 clean={}
 for k,v in values.items():
  if not isinstance(v,str) or len(v)>2048:raise ValueError()
  if not v:continue
  if k in CONFIG81_KEYS:
   if not re.fullmatch(r'[A-Za-z0-9._~+/=-]{1,2048}',v):raise ValueError()
  else:
   p=urlsplit(v)
   if p.scheme not in ('http','https') or p.username or p.password or p.query or p.fragment or not p.hostname or not p.port:raise ValueError()
   ip=ipaddress.ip_address(p.hostname)
   if ip.version!=4 or not any(ip in ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):raise ValueError()
   if p.path not in ('','/'):raise ValueError()
   v=p.scheme+'://'+str(ip)+':'+str(p.port)
  clean[k]=v
 return clean
def config81_merge(raw,changes):
 import re
 lines=raw.decode('utf-8').splitlines()
 seen=set();out=[]
 for line in lines:
  m=re.match(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=',line)
  if m and m[1] in changes:
   if m[1] in seen:continue
   seen.add(m[1]);out.append(m[1]+'='+changes[m[1]])
  else:out.append(line)
 out.extend(k+'='+v for k,v in changes.items() if k not in seen)
 return ('\n'.join(out)+'\n').encode()
CONFIG81_CHECK=r"""
import os,json,urllib.request,urllib.parse
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*a,**k):return None
def check(url,headers,proxy=None):
 try:
  op=urllib.request.build_opener(urllib.request.ProxyHandler(proxy or {}),NoRedirect())
  with op.open(urllib.request.Request(url,headers=headers),timeout=10) as r:
   return r.status==200
 except Exception:return False
print(json.dumps({'prowlarr':check(os.environ['PROWLARR_URL'].rstrip('/')+'/api/v1/system/status',{'X-Api-Key':os.environ['PROWLARR_KEY']}),'sonarr':check(os.environ['SONARR_URL'].rstrip('/')+'/api/v3/system/status',{'X-Api-Key':os.environ['SONARR_KEY']}),'tmdb':check('https://api.themoviedb.org/3/configuration',{'Authorization':'Bearer '+os.environ['TMDB_TOKEN']},{'https':os.environ.get('TMDB_PROXY','http://192.168.1.94:9000')})}))
"""
def config81_read():
 code="import os,json; print(json.dumps({k:os.environ.get(k,'') for k in ('PROWLARR_URL','SONARR_URL','TMDB_PROXY','PROWLARR_KEY','SONARR_KEY','TMDB_TOKEN','PROXY_KEY')}))"
 return json.loads(subprocess.check_output(['docker','exec',SRP_CONTAINER,'python','-c',code],timeout=10,stderr=subprocess.DEVNULL,text=True))
def config81_public(values):
 urls={}
 for k in CONFIG81_URLS:
  try:urls.update(config81_validate({k:values.get(k,'')}))
  except ValueError:pass
 return {'urls':urls,'keys':{k:bool(values.get(k)) for k in CONFIG81_KEYS}}

def rotation82_base():
 import ipaddress
 raw=subprocess.check_output(['docker','inspect','--format','{{json .NetworkSettings.Ports}}',SRP_CONTAINER],timeout=5,text=True)
 ports=json.loads(raw).get('8090/tcp') or []
 b=next(x for x in ports if ipaddress.ip_address(x['HostIp']).version==4 and not ipaddress.ip_address(x['HostIp']).is_unspecified)
 return 'http://'+str(ipaddress.ip_address(b['HostIp']))+':'+str(int(b['HostPort']))
def rotation82_api(config,path,body=None):
 import urllib.request
 class NoRedirect(urllib.request.HTTPRedirectHandler):
  def redirect_request(self,*a,**k):return None
 base=config81_validate({'SONARR_URL':config['SONARR_URL']})['SONARR_URL']
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
 req=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={'X-Api-Key':config['SONARR_KEY'],'Content-Type':'application/json'},method='GET' if body is None else 'PUT')
 with op.open(req,timeout=15) as r:
  raw=r.read(4000001)
  if len(raw)>4000000:raise ValueError()
  return json.loads(raw) if raw else {}
def rotation82_targets(rows,base,oldkey):
 import re
 from urllib.parse import urlsplit
 p=urlsplit(base)
 targets=[]
 for row in rows:
  if row.get('implementation')!='Torznab':continue
  fields={f.get('name'):f.get('value') for f in row.get('fields',[])}
  u=urlsplit(str(fields.get('baseUrl') or ''))
  if (u.scheme,u.netloc)!=(p.scheme,p.netloc) or u.query or u.fragment or not re.fullmatch(r'/[1-9][0-9]*/?',u.path) or fields.get('apiPath')!='/api':continue
  if fields.get('apiKey')!=oldkey:raise ValueError('Existing proxy key mismatch')
  if type(row.get('id')) is not int or row['id']<=0:raise ValueError()
  targets.append(row)
 if len(targets)>200:raise ValueError()
 return targets
def rotation82_set(config,row,key):
 import copy
 obj=copy.deepcopy(row)
 for f in obj['fields']:
  if f.get('name')=='apiKey':f['value']=key
 rotation82_api(config,'/api/v3/indexer/'+str(obj['id']),obj)
 actual=rotation82_api(config,'/api/v3/indexer/'+str(obj['id']))
 if not any(f.get('name')=='apiKey' and f.get('value')==key for f in actual.get('fields',[])):raise RuntimeError()
def rotation82_restore(config,rows,oldkey):
 failed=0
 for row in rows:
  try:rotation82_set(config,row,oldkey)
  except Exception:failed+=1
 return failed

def config81(d):
 result={'operation':d.get('operation')}
 try:
  current=config81_read()
  if d.get('operation')=='save':
   changes=config81_validate(d.get('values'))
   if not changes:raise ValueError()
   path=SRP_DIR/'.env'
   if path.is_symlink() or not path.is_file() or path.stat().st_size>65536:raise ValueError()
   old=path.read_bytes()
   expected=srp_version((SRP_DIR/'proxy.py').read_bytes())
   rotating='PROXY_KEY' in changes and changes['PROXY_KEY']!=current.get('PROXY_KEY')
   targets=[];attempted=[]
   if rotating:
    if any(k in changes and changes[k]!=current.get(k) for k in ('SONARR_URL','SONARR_KEY')):raise ValueError('Rotate separately from Sonarr connection changes')
    targets=rotation82_targets(rotation82_api(current,'/api/v3/indexer'),rotation82_base(),current['PROXY_KEY'])
    secret87_backup(S/'srp-rotation.previous',json.dumps({'sonarr':{k:current[k] for k in ('SONARR_URL','SONARR_KEY')},'rows':targets,'old_key':current['PROXY_KEY']}).encode())
   secret87_backup(S/'srp-env.previous',old)
   atomic(path,config81_merge(old,changes))
   try:
    srp_compose('up','-d','--no-build','--force-recreate')
    srp_health(expected)
    actual=config81_read()
    if any(actual.get(k)!=v for k,v in changes.items()):raise RuntimeError()
    checks=json.loads(subprocess.check_output(['docker','exec',SRP_CONTAINER,'python','-c',CONFIG81_CHECK],timeout=40,stderr=subprocess.DEVNULL,text=True))
    if not all(checks.get(k) is True for k in ('prowlarr','sonarr','tmdb')):raise RuntimeError()
    for row in targets:
     attempted.append(row)
     rotation82_set(actual,row,changes['PROXY_KEY'])
    current=actual;result['checks']=checks;result['message']='saved';result['rotated']=len(targets)
   except Exception:
    atomic(path,old)
    try:
     srp_compose('up','-d','--no-build','--force-recreate');srp_health(expected)
     failed=rotation82_restore(current,attempted,current['PROXY_KEY']) if attempted else 0
     result['message']='recovery_failed' if failed else 'restored';result['rollback_failed']=failed
    except Exception:result['message']='recovery_failed'
  elif d.get('operation')=='test':
   result['checks']=json.loads(subprocess.check_output(['docker','exec',SRP_CONTAINER,'python','-c',CONFIG81_CHECK],timeout=40,stderr=subprocess.DEVNULL,text=True))
  elif d.get('operation')!='read':raise ValueError()
  result.update(config81_public(current))
 except Exception as ex:result['error']=type(ex).__name__
 result['t']=time.time()
 atomic(R/'config81.status',json.dumps(result).encode())


def diag83_config():
 try:
  d=json.loads((S/'diag83.json').read_text())
  if d['interval'] not in (300,900,1800,3600):raise ValueError()
  return {'enabled':d['enabled'] is True,'interval':d['interval'],'last':float(d['last'])}
 except (OSError,ValueError,TypeError,KeyError):return {'enabled':True,'interval':900,'last':0}
def diag83_save(d):
 atomic(S/'diag83.json',json.dumps(d).encode())
def diag83_control(req):
 d=diag83_config()
 op=req.get('operation')
 if op=='off':d['enabled']=False
 elif op=='on':
  if req.get('interval') not in (300,900,1800,3600):raise ValueError()
  d.update(enabled=True,interval=req['interval'],last=0)
 elif op=='now':diag83_tick(force=True);return
 else:raise ValueError()
 diag83_save(d)
 diag83_publish(d)
def diag83_publish(d,result=None):
 try:old=json.loads((R/'diag83.status').read_text())
 except (OSError,ValueError):old={}
 atomic(R/'diag83.status',json.dumps(dict(d,t=time.time(),next=d['last']+d['interval'] if d['enabled'] else None,result=result if result is not None else old.get('result',{}))).encode())
def diag83_rows(indexers,statuses,now):
 import datetime
 from urllib.parse import urlsplit
 def timestamp(v):
  try:return datetime.datetime.fromisoformat(str(v).replace('Z','+00:00')).timestamp()
  except (ValueError,TypeError,OverflowError):return None
 byid={r.get('indexerId'):r for r in statuses if isinstance(r,dict)}
 rows=[]
 for x in indexers[:500]:
  if not isinstance(x,dict) or type(x.get('id')) is not int:continue
  st=byid.get(x['id'],{})
  until=timestamp(st.get('disabledTill'))
  first=timestamp(st.get('initialFailure'))
  last=timestamp(st.get('mostRecentFailure'))
  enabled=any(x.get(k) is True for k in ('enableRss','enableAutomaticSearch','enableInteractiveSearch'))
  state='disabled' if not enabled else 'blocked' if until and until>now else 'failure_recorded' if last and last>0 else 'no_failure_reported'
  rows.append({'id':x['id'],'name':str(x.get('name',''))[:160],'state':state,'until':until if until and until>now else None,'first_failure':first if first and first>0 else None,'last_failure':last if last and last>0 else None,'rss':x.get('enableRss') is True,'automatic':x.get('enableAutomaticSearch') is True,'interactive':x.get('enableInteractiveSearch') is True})
 return rows

def diag84_probe(name,call):
 start=time.monotonic()
 try:
  detail=call()
  return dict(name=name,state='ok',ms=round((time.monotonic()-start)*1000),detail=detail)
 except Exception as ex:
  import socket
  reason=getattr(ex,'reason',ex)
  kind='timeout' if isinstance(reason,TimeoutError) else 'dns' if isinstance(reason,socket.gaierror) else type(ex).__name__
  return dict(name=name,state='error',ms=round((time.monotonic()-start)*1000),detail=kind,http=getattr(ex,'code',None))
def diag84_http(url,key=None,proxy=None,xml=False):
 import urllib.request
 import xml.etree.ElementTree as ET
 class NoRedirect(urllib.request.HTTPRedirectHandler):
  def redirect_request(self,*a,**k):return None
 op=urllib.request.build_opener(urllib.request.ProxyHandler({'http':proxy,'https':proxy} if proxy else {}),NoRedirect())
 req=urllib.request.Request(url,headers={'X-Api-Key':key} if key else {})
 with op.open(req,timeout=5) as r:
  raw=r.read(1048577)
  if len(raw)>1048576:raise ValueError()
 if url.endswith('/health'):
  if raw!=b'ok':raise ValueError('Unexpected health response')
 elif xml:
  root=ET.fromstring(raw)
  if root.tag!='caps':raise ValueError('Unexpected Torznab response')
 else:
  data=json.loads(raw)
  if not isinstance(data,(dict,list)):raise ValueError()
 return 'HTTP / response OK'
def diag84_chain(cfg,indexers):
 from urllib.parse import urlencode
 rows=[]
 def add(name,fn):rows.append(diag84_probe(name,fn))
 def base(k):return config81_validate({k:cfg[k]})[k]
 add('Sonarr API',lambda:diag84_http(base('SONARR_URL')+'/api/v3/system/status',cfg['SONARR_KEY']))
 add('Prowlarr API',lambda:diag84_http(base('PROWLARR_URL')+'/api/v1/system/status',cfg['PROWLARR_KEY']))
 add('Russian Search Proxy',lambda:diag84_http(rotation82_base()+'/health'))
 if cfg.get('TMDB_PROXY'):
  add('VLESS / VPS egress',lambda:diag84_http('https://api.ipify.org?format=json',proxy=base('TMDB_PROXY')))
  add('TMDB via proxy',lambda:diag84_http('https://api.themoviedb.org/3/configuration?'+urlencode({'api_key':cfg['TMDB_TOKEN']}) if len(cfg['TMDB_TOKEN'])==32 else 'https://api.themoviedb.org/3/configuration',proxy=base('TMDB_PROXY')) if len(cfg['TMDB_TOKEN'])==32 else diag84_tmdb(cfg,base('TMDB_PROXY')))
 else:rows.append(dict(name='VLESS / TMDB',state='skipped',detail='Proxy not configured'))
 # Probe only configured SRP Torznab endpoints; caps does not contact trackers.
 try:
  targets=rotation82_targets(indexers,rotation82_base(),cfg['PROXY_KEY'])
 except Exception:targets=[]
 for x in [r for r in targets if any(r.get(k) is True for k in ('enableRss','enableAutomaticSearch','enableInteractiveSearch'))][:5]:
  fields={f.get('name'):f.get('value') for f in x.get('fields',[])}
  add(str(x.get('name','Indexer'))[:160]+' / Torznab caps',lambda:diag84_http(fields['baseUrl'].rstrip('/')+'/api?'+urlencode({'t':'caps','apikey':cfg['PROXY_KEY']}),xml=True))
 return rows
def diag84_tmdb(cfg,proxy):
 import urllib.request
 class NoRedirect(urllib.request.HTTPRedirectHandler):
  def redirect_request(self,*a,**k):return None
 op=urllib.request.build_opener(urllib.request.ProxyHandler({'https':proxy}),NoRedirect())
 req=urllib.request.Request('https://api.themoviedb.org/3/configuration',headers={'Authorization':'Bearer '+cfg['TMDB_TOKEN']})
 with op.open(req,timeout=5) as r:
  data=json.loads(r.read(1048576))
  if not isinstance(data.get('images'),dict):raise ValueError()
 return 'TMDB configuration OK'

def diag83_tick(now=None,force=False):
 now=time.time() if now is None else now
 d=diag83_config()
 if not force and (not d['enabled'] or 0<=now-d['last']<d['interval']):return
 d['last']=now;diag83_save(d)
 result={'checked':now}
 try:
  cfg=config81_read()
  try:indexers=rotation82_api(cfg,'/api/v3/indexer')
  except Exception:
   result['chain']=diag84_chain(cfg,[])
   raise
  result['chain']=diag84_chain(cfg,indexers)
  statuses=rotation82_api(cfg,'/api/v3/indexerstatus')
  if not isinstance(indexers,list) or not isinstance(statuses,list):raise ValueError()
  rows=diag83_rows(indexers,statuses,now)
  result.update(rows=rows,total=len(rows),counts={k:sum(r['state']==k for r in rows) for k in ('disabled','blocked','failure_recorded','no_failure_reported')})
 except Exception as ex:
  result['error']=type(ex).__name__
  if getattr(ex,'code',None) in (401,403,404,429,500,502,503,504):result['http']=ex.code
 diag83_publish(d,result)
 history86_record(result)



def history86_db():
 import sqlite3
 p=S/'diagnostics86.sqlite'
 db=sqlite3.connect(p,timeout=5)
 p.chmod(0o600)
 db.execute('CREATE TABLE IF NOT EXISTS samples(t REAL, name TEXT, state TEXT, ms INTEGER, http INTEGER, PRIMARY KEY(t,name))')
 db.execute('CREATE TABLE IF NOT EXISTS events(t REAL PRIMARY KEY, event TEXT)')
 db.execute('CREATE TABLE IF NOT EXISTS incidents88(id TEXT PRIMARY KEY, started REAL, ended REAL, outcome TEXT, attempts INTEGER DEFAULT 0, torznab TEXT DEFAULT \'not_checked\')')
 db.execute('CREATE TABLE IF NOT EXISTS attempts88(incident TEXT, t REAL, outcome TEXT, PRIMARY KEY(incident,t))')
 return db
def torznab881(instance):
 try:
  if not instance or running88()!=instance:return 'skipped'
  cfg=config81_read()
  targets=rotation82_targets(rotation82_api(cfg,'/api/v3/indexer'),rotation82_base(),cfg['PROXY_KEY'])
  targets=[r for r in targets if any(r.get(k) is True for k in ('enableRss','enableAutomaticSearch','enableInteractiveSearch'))][:1]
  if not targets:return 'skipped'
  from urllib.parse import urlencode
  fields={f.get('name'):f.get('value') for f in targets[0]['fields']}
  diag84_http(fields['baseUrl'].rstrip('/')+'/api?'+urlencode({'t':'caps','apikey':cfg['PROXY_KEY']}),xml=True)
  return 'ok' if running88()==instance else 'skipped'
 except Exception:return 'error'

def incident881(d,now,state,instance,event):
 # Analytics must never influence restart decisions.
 try:
  from contextlib import closing
  import uuid
  with closing(history86_db()) as db,db:
   row=db.execute("SELECT id,started FROM incidents88 WHERE ended IS NULL ORDER BY started DESC LIMIT 1").fetchone()
   if not row and state=='failed':
    row=(uuid.uuid4().hex,now)
    db.execute("INSERT INTO incidents88(id,started,outcome) VALUES(?,?,'open')",row)
   if not row:return
   ident=row[0]
   if event in ('restarted','restart_failed','restart_pending'):
    db.execute('INSERT OR REPLACE INTO attempts88 VALUES(?,?,?)',(ident,now,event))
   if event=='skipped':
    db.execute("UPDATE attempts88 SET outcome='cancelled' WHERE incident=? AND t=? AND outcome='restart_pending'",(ident,now))
   if event in ('recovery_confirmed','recovery_failed','recovery_unknown') and d.get('attempts'):
    db.execute('UPDATE attempts88 SET outcome=? WHERE incident=? AND t=?',(event,ident,d['attempts'][-1]))
   db.execute('UPDATE incidents88 SET attempts=(SELECT count(*) FROM attempts88 WHERE incident=?) WHERE id=?',(ident,ident))
   if state=='ok' or state=='skipped':
    outcome='restored' if state=='ok' else 'unknown'
    caps=torznab881(instance) if event=='recovery_confirmed' else 'not_checked'
    db.execute('UPDATE incidents88 SET ended=?,outcome=?,torznab=? WHERE id=?',(now,outcome,caps,ident))
 except Exception:pass

def incident_summary881(db,since):
 rows=db.execute('SELECT id,started,ended,outcome,attempts,torznab FROM incidents88 WHERE started>=? OR ended>=? OR ended IS NULL ORDER BY started DESC LIMIT 200',(since,since)).fetchall()
 restored=[r for r in rows if r[3]=='restored' and r[2] is not None and r[2]>=since]
 gaps=[b[1]-a[2] for a,b in zip(sorted(restored,key=lambda r:r[1]),sorted(restored,key=lambda r:r[1])[1:]) if b[1]>=a[2]]
 counts=dict(db.execute("SELECT outcome,count(*) FROM attempts88 WHERE t>=? GROUP BY outcome",(since,)).fetchall())
 ok=counts.get('recovery_confirmed',0); failed=counts.get('recovery_failed',0)+counts.get('restart_failed',0)
 return dict(rows=rows,mttr=round(sum(r[2]-r[1] for r in restored)/len(restored),1) if restored else None,mtbf=round(sum(gaps)/len(gaps),1) if gaps else None,success=round(100*ok/(ok+failed),1) if ok+failed else None,attempt_counts=counts)
def history86_record(result):
 try:
  with history86_db() as db:
   t=float(result['checked'])
   for r in result.get('chain',[])[:20]:
    db.execute('INSERT OR REPLACE INTO samples VALUES(?,?,?,?,?)',(t,str(r['name'])[:180],r['state'],r.get('ms'),r.get('http')))
 except Exception:pass
def history86_event(t,event):
 try:
  with history86_db() as db:db.execute('INSERT OR REPLACE INTO events VALUES(?,?)',(t,event))
 except Exception:pass
def history86_publish(now=None):
 now=time.time() if now is None else now
 with history86_db() as db:
  db.execute('DELETE FROM samples WHERE t<?',(now-30*86400,))
  db.execute('DELETE FROM events WHERE t<?',(now-30*86400,))
  db.execute('DELETE FROM attempts88 WHERE t<?',(now-30*86400,))
  db.execute('DELETE FROM incidents88 WHERE ended<?',(now-30*86400,))
  periods={}
  for days in (1,7,30):
   since=now-days*86400
   rows=db.execute("SELECT name,count(*),sum(state='ok'),sum(state='error'),avg(CASE WHEN state='ok' THEN ms END) FROM samples WHERE t>=? GROUP BY name ORDER BY name LIMIT 100",(since,)).fetchall()
   bucket=3600 if days==1 else 86400
   points=db.execute("SELECT CAST(t/? AS INTEGER)*?,name,count(*),sum(state='ok'),sum(state='error'),avg(CASE WHEN state='ok' THEN ms END) FROM samples WHERE t>=? GROUP BY 1,2 ORDER BY 1,2 LIMIT 4000",(bucket,bucket,since)).fetchall()
   events=db.execute('SELECT t,event FROM events WHERE t>=? ORDER BY t DESC LIMIT 200',(since,)).fetchall()
   counts=dict(db.execute('SELECT event,count(*) FROM events WHERE t>=? GROUP BY event',(since,)).fetchall())
   for event in ('recovery_confirmed','recovery_failed','recovery_unknown'):counts.setdefault(event,0)
   counts['restart_commands_ok']=counts.get('restarted',0)
   counts['restart_commands_failed']=counts.get('restart_failed',0)
   periods[str(days)]={'services':[dict(name=n,total=a,ok=b,errors=c,availability=round(100*b/(b+c),2) if b+c else None,ms=round(m,1) if m is not None else None) for n,a,b,c,m in rows],'points':points,'events':events,'counts':counts,'incidents':incident_summary881(db,since)}
 atomic(R/'history86.status',json.dumps(dict(t=now,periods=periods),ensure_ascii=False).encode())
def history86_tick():
 try:
  p=R/'history86.status'
  if p.exists() and time.time()-p.stat().st_mtime<300:return
  history86_publish()
 except Exception:pass

def recovery85_config():
 try:
  d=json.loads((S/'recovery85.json').read_text())
  return dict(instance=d.get('instance'),expected=d.get('expected'),enabled=d.get('enabled') is True,last=float(d.get('last',0)),failures=int(d.get('failures',0)),attempts=[float(x) for x in d.get('attempts',[])][-3:],event=str(d.get('event',''))[:100])
 except (OSError,ValueError,TypeError):return dict(enabled=False,last=0,failures=0,attempts=[],event='')
def recovery85_save(d):
 atomic(S/'recovery85.json',json.dumps(d).encode())
 atomic(R/'recovery85.status',json.dumps({k:v for k,v in dict(d,t=time.time()).items() if k not in ('instance','expected')}).encode())
def recovery85_control(req):
 d=recovery85_config()
 if req.get('operation') not in ('on','off'):raise ValueError()
 if d['event'] in ('restarted','restart_pending'):
  history86_event(time.time(),'recovery_unknown')
 d.update(expected=None,enabled=req['operation']=='on',failures=0,event='enabled' if req['operation']=='on' else 'disabled')
 recovery85_save(d)
def running88():
 import re
 raw=subprocess.check_output(['docker','inspect','--format','{{.Id}} {{.State.Status}} {{.State.StartedAt}}',SRP_CONTAINER],
                             timeout=5,text=True,stderr=subprocess.DEVNULL)
 cid,state,started=raw.strip().split()
 if state!='running' or not re.fullmatch('[a-f0-9]{64}',cid):return None
 return [cid,started]

def recovery85_probe(instance):
 if not instance:return 'skipped'
 code="import urllib.request,sys; r=urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:8090/health',timeout=3); sys.exit(0 if r.status==200 and r.read(3)==b'ok' else 1)"
 try:
  subprocess.check_output(['docker','exec',instance[0],'python','-c',code],timeout=8,stderr=subprocess.DEVNULL)
  return 'ok'
 except (subprocess.CalledProcessError,subprocess.TimeoutExpired):return 'failed'

def checked88():
 try:
  instance=running88()
  state=recovery85_probe(instance) if instance else 'skipped'
  if instance and running88()==instance:return state,instance
 except Exception:pass
 return 'skipped',None

def recovery85_notify(event):
 import re,urllib.parse
 try:
  p=R/'settings42.json'
  if p.is_symlink() or p.stat().st_size>65536:return
  d=json.loads(p.read_text());token=d.get('telegram_token','');chat=str(d.get('telegram_chat',''))
  if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+',token) or not re.fullmatch(r'-?[0-9]+|@[A-Za-z0-9_]+',chat):return
  class NoRedirect(urllib.request.HTTPRedirectHandler):
   def redirect_request(self,*a,**k):return None
  op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
  with op.open('https://api.telegram.org/bot'+token+'/sendMessage',urllib.parse.urlencode({'chat_id':chat,'text':'Dashboard SRP: '+event}).encode(),timeout=8):pass
 except Exception:pass

def recovery85_tick(now=None):
 now=time.time() if now is None else now
 d=recovery85_config()
 if not d['enabled'] or now-d['last']<60:return
 previous=d['event']
 d['last']=now
 d['attempts']=[x for x in d['attempts'] if 0<=now-x<86400]
 state,instance=checked88()
 if d.get('instance')!=instance:d['failures']=0
 d['instance']=instance
 d['failures']=min(3,d['failures']+1) if state=='failed' else 0
 d['event']=state
 if previous in ('restarted','restart_pending'):
  # Only the exact post-restart container generation may confirm an attempt.
  expected=d.pop('expected',None)
  if previous!='restarted' or not expected or expected!=instance or not d['attempts'] or now-d['attempts'][-1]>300:
   d['event']='recovery_unknown'
  else:d['event']='recovery_confirmed' if state=='ok' else 'recovery_failed'
 elif d['failures']>=3:
  if len(d['attempts'])>=3 or (d['attempts'] and now-d['attempts'][-1]<900):d['event']='rate_limited'
  else:
   confirmed,current=checked88()
   if confirmed=='failed' and current==instance:
    d['attempts'].append(now);d['failures']=0;d['event']='restart_pending'
    recovery85_save(d)
    incident881(d,now,state,instance,'restart_pending')
    try:
     if (R/'srp60.request').exists() or running88()!=instance:
      d['attempts'].pop()
      d['event']='skipped'
     else:
      subprocess.check_output(['docker','restart',instance[0]],timeout=35,stderr=subprocess.DEVNULL)
      d['event']='restarted'
    except Exception:d['event']='restart_failed'
    if d['event']=='restarted':
     try:after=running88()
     except Exception:after=None
     d['expected']=after if after and after[0]==instance[0] and after!=instance else None
   else:d['failures']=0;d['event']=confirmed if current==instance else 'skipped'
 recovery85_save(d)
 incident881(d,now,state,instance,d['event'])
 if d['event']!=previous or d['event'] in ('restarted','restart_failed'):history86_event(now,d['event'])
 if d['event'] in ('restarted','restart_failed','rate_limited','recovery_confirmed','recovery_failed','recovery_unknown') and d['event']!=previous:recovery85_notify(d['event'])
 elif d['event']=='ok' and previous in ('failed','restart_failed','rate_limited','recovery_failed'):recovery85_notify('health restored')

def srp60():
 # Fixed container and command allowlist; never pass user arguments to a shell.
 c='sonarr-russian-search'; q=R/'srp60.request'; result={'t':time.time()}
 try:
  if q.exists() or q.is_symlink():
   try:
    if q.is_symlink() or q.stat().st_size>4096:raise ValueError('Invalid request')
    d=json.loads(q.read_text())
   finally:q.unlink(missing_ok=True)
   if d.get('action') not in ('start','stop','restart','tmdb_check','title_check','srp_admin','srp_update','srp_sync','srp_sync_auto','srp_config','srp_diag','srp_recovery') or not 0<=time.time()-d.get('t',0)<120:raise ValueError('Invalid request')
   if d['action']=='tmdb_check':tmdb61()
   elif d['action']=='title_check':title62(d.get('title'))
   elif d['action']=='srp_admin':srp63(d)
   elif d['action']=='srp_sync':sync71(d)
   elif d['action']=='srp_sync_auto':sync72_control(d)
   elif d['action']=='srp_config':config81(d)
   elif d['action']=='srp_diag':diag83_control(d)
   elif d['action']=='srp_recovery':recovery85_control(d)
   elif d['action']=='srp_update':
    if d.get('operation') not in ('check','install','rollback','auto_on','auto_off'):raise ValueError()
    srp_update64(d['operation'])
   else:subprocess.check_output(['docker',d['action'],c],timeout=35,stderr=subprocess.DEVNULL)
   result['action']=d['action']
  result['state']=subprocess.check_output(['docker','inspect','--format','{{.State.Status}}',c],timeout=5,text=True,stderr=subprocess.DEVNULL).strip()
  if result['state']=='running':
   code="import os,urllib.request,urllib.parse; print(urllib.request.urlopen('http://127.0.0.1:8090/stats?'+urllib.parse.urlencode({'apikey':os.environ['PROXY_KEY']}),timeout=5).read(16384).decode())"
   raw=json.loads(subprocess.check_output(['docker','exec',c,'python','-c',code],timeout=10,text=True,stderr=subprocess.DEVNULL))
   result['stats']={k:raw[k] for k in ('searches','cache_hits','cache_misses','translations','errors','original_results','russian_results','returned_results') if type(raw.get(k)) is int}
   result['stats']['version']=str(raw.get('version',''))[:20]
   result['stats']['tmdb_proxy']=raw.get('tmdb_proxy') is True
   perf=raw.get('performance')
   if isinstance(perf,dict) and isinstance(perf.get('services'),dict):
    services={}
    for name in ('tmdb','sonarr','radarr','prowlarr'):
     row=perf['services'].get(name)
     if isinstance(row,dict):
      services[name]={k:row[k] for k in ('samples','p50_ms','p95_ms') if type(row.get(k)) is int and row[k]>=0}
    result['stats']['performance']={'services':services,**{k:perf[k] for k in ('cache_hits','shared_requests') if type(perf.get(k)) is int and perf[k]>=0}}
 except Exception as ex:result['error']=type(ex).__name__
 result['t']=time.time()
 atomic(R/'srp60.status',json.dumps(result).encode())

ROLLBACK_STATE=('previous.zip','previous-version','version')

def begin87(action,before,target):
 # Keep rollback metadata separate from the archive that becomes previous.zip.
 snapshot(S/'transaction.zip')
 with (S/'transaction.zip').open('rb') as f:os.fsync(f.fileno())
 contents(S/'transaction.zip')
 state={}
 for name in ROLLBACK_STATE:
  path=S/name
  state[name]=None
  if path.exists():
   data=path.read_bytes()
   atomic(S/('saved-'+name),data)
   state[name]=hashlib.sha256(data).hexdigest()
 journal=dict(action=action,before=before,target=target,state=state,
              sha256=hashlib.sha256((S/'transaction.zip').read_bytes()).hexdigest())
 atomic(S/'transaction87.json',json.dumps(journal).encode())

def finish87():
 (S/'transaction87.json').unlink()
 sync_dir(S)
 for name in ['transaction.zip',*('saved-'+n for n in ROLLBACK_STATE)]:
  (S/name).unlink(missing_ok=True)

def recover87(failed=False):
 marker=S/'transaction87.json'
 if not marker.exists():return True
 try:
  (S/'auto-install').unlink(missing_ok=True)
  sync_dir(S)
  d=json.loads(marker.read_text())
  p=S/'transaction.zip'
  if hashlib.sha256(p.read_bytes()).hexdigest()!=d['sha256']:raise ValueError('Snapshot mismatch')
  saved={}
  if 'state' in d:
   for name in ROLLBACK_STATE:
    digest=d['state'][name]
    saved[name]=None
    if digest is not None:
     data=(S/('saved-'+name)).read_bytes()
     if hashlib.sha256(data).hexdigest()!=digest:raise ValueError('Rollback mismatch')
     saved[name]=data
  else:saved['version']=d['before'].encode()
  deploy(contents(p))
  for name,data in saved.items():
   if data is None:(S/name).unlink(missing_ok=True)
   else:atomic(S/name,data)
  if d.get('action')=='install':
   for name in ('stage.zip','stage-version','stage.sig'):(S/name).unlink(missing_ok=True)
  sync_dir(S)
  finish87()
 except Exception:
  status('Interrupted update: manual recovery required')
  return False
 status('Update failed; previous files restored' if failed else 'Interrupted update restored')
 history(d.get('action','recovery') if failed else 'recovery',d['before'],d['target'],'restored')
 return True


# Media Center registry: host-admin configuration, read-only public projection.
MEDIA90_TYPES=('sonarr','radarr','prowlarr','qbittorrent','jellyfin','plex')
def media90_validate(raw):
 import re,ipaddress
 from urllib.parse import urlsplit
 if not isinstance(raw,list) or len(raw)>24:raise ValueError('Invalid registry')
 result=[];seen=set()
 for row in raw:
  if not isinstance(row,dict) or not set(row)<= {'id','type','name','url','token','enabled'}:raise ValueError('Invalid instance')
  ident=row.get('id','');kind=row.get('type');name=row.get('name','');url=row.get('url','');token=row.get('token','')
  if not isinstance(ident,str) or not re.fullmatch(r'[a-z0-9_-]{1,40}',ident) or ident in seen or kind not in MEDIA90_TYPES:raise ValueError('Invalid identity')
  if not isinstance(name,str) or not 1<=len(name)<=80 or any(ord(c)<32 for c in name):raise ValueError('Invalid name')
  if not isinstance(url,str) or len(url)>256 or any(ord(c)<33 or ord(c)>126 for c in url):raise ValueError('Invalid URL')
  p=urlsplit(url)
  if p.scheme not in ('http','https') or p.username is not None or p.password is not None or p.query or p.fragment or p.path not in ('','/') or not p.port:raise ValueError('Invalid endpoint')
  ip=ipaddress.ip_address(p.hostname)
  if ip.version!=4 or not any(ip in ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):raise ValueError('Endpoint must be private IPv4')
  if not isinstance(token,str) or len(token)>2048 or any(ord(c)<33 or ord(c)>126 for c in token):raise ValueError('Invalid token')
  enabled=row.get('enabled',False)
  if type(enabled) is not bool:raise ValueError('Invalid enabled flag')
  seen.add(ident);result.append(dict(id=ident,type=kind,name=name,url=p.scheme+'://'+str(ip)+':'+str(p.port),token=token,enabled=enabled))
 return result
def media90_registry():
 return media90_validate(media90_private('media90.json',[]))
def media90_public(rows):
 return [{k:r[k] for k in ('id','type','name','url','enabled')}|{'configured':bool(r['token'])} for r in rows]

MEDIA90_ROUTES={'sonarr':{'health':'/api/v3/system/status','library':'/api/v3/series','queue':'/api/v3/queue?page=1&pageSize=20','warnings':'/api/v3/health','command':'/api/v3/command'},'radarr':{'health':'/api/v3/system/status','library':'/api/v3/movie','queue':'/api/v3/queue?page=1&pageSize=20','warnings':'/api/v3/health','command':'/api/v3/command'},'prowlarr':{'health':'/api/v1/system/status','indexers':'/api/v1/indexer','indexer_status':'/api/v1/indexerstatus'},'jellyfin':{'health':'/System/Info','sessions':'/Sessions','libraries':'/Library/VirtualFolders'},'plex':{'health':'/identity','sessions':'/status/sessions','libraries':'/library/sections'}}
def media90_get(row,operation,body=None):
 from urllib.request import build_opener,ProxyHandler,HTTPRedirectHandler,Request
 class NoRedirect(HTTPRedirectHandler):
  def redirect_request(self,*a,**kw):return None
 row=media90_validate([row])[0]
 if not row['enabled']:raise ValueError('Disabled')
 path=MEDIA90_ROUTES[row['type']][operation] if operation!='calendar' else media90_calendar_path(row)
 headers={'Accept':'application/json'}
 data=None
 if body is not None:
  headers['Content-Type']='application/json'
  data=json.dumps(body).encode()
 if row['type']=='plex':headers['X-Plex-Token']=row['token']
 elif row['type']=='jellyfin':headers['X-Emby-Token']=row['token']
 else:headers['X-Api-Key']=row['token']
 with build_opener(ProxyHandler({}),NoRedirect()).open(Request(row['url']+path,headers=headers,data=data),timeout=4) as response:
  raw=response.read(4194305)
  if len(raw)>4194304:raise ValueError('Response limit')
  if row['type']=='plex':
   if raw.lstrip().startswith(b'{'):
    data=json.loads(raw)
    return data.get('MediaContainer',data)
   import xml.etree.ElementTree as ET
   if b'\x00' in raw or b'<!' in raw:raise ValueError('Unsafe XML')
   root=ET.fromstring(raw)
   if root.tag!='MediaContainer':raise ValueError('Invalid Plex response')
   return media90_plex_xml(root)
  return json.loads(raw)

def media90_library(row):
 data=media90_get(row,'library')
 if not isinstance(data,list):raise ValueError('Invalid library')
 rows=[x for x in data if isinstance(x,dict)]
 if row['type']=='sonarr':
  missing=sum(max(0,int(x.get('statistics',{}).get('episodeCount',0))-int(x.get('statistics',{}).get('episodeFileCount',0))) for x in rows if x.get('monitored'))
 else:missing=sum(x.get('monitored') is True and x.get('hasFile') is not True for x in rows)
 queue=media90_get(row,'queue')
 if not isinstance(queue,dict):raise ValueError('Invalid queue')
 return {'library':len(rows),'monitored':sum(x.get('monitored') is True for x in rows),'missing':missing,
  'queue':max(0,int(queue.get('totalRecords',0))),
  'library_items':[dict(media90_fields(row,x,{'title':'title','status':'status'}),id=x.get('id') if type(x.get('id')) is int else None,monitored=x.get('monitored') is True) for x in rows[:50]],
  'queue_items':[media90_fields(row,x,{'title':'title','state':'status','tracking':'trackedDownloadStatus','stage':'trackedDownloadState','protocol':'protocol'}) for x in queue.get('records',[])[:20] if isinstance(x,dict)]}


def media90_calendar_path(row):
 import datetime
 from urllib.parse import urlencode
 if row['type'] not in ('sonarr','radarr'):raise ValueError('Unsupported calendar')
 today=datetime.datetime.now(datetime.timezone.utc).date()
 return '/api/v3/calendar?'+urlencode({'start':today.isoformat(),'end':(today+datetime.timedelta(days=7)).isoformat()})
def media90_calendar(row):
 data=media90_get(row,'calendar')
 if not isinstance(data,list):raise ValueError('Invalid calendar')
 return [{'title':media90_text(row,x.get('seriesTitle') or x.get('title')),'date':str(x.get('airDateUtc') or x.get('digitalRelease') or x.get('physicalRelease') or x.get('inCinemas') or '')[:40]} for x in data[:100] if isinstance(x,dict)]
def media90_indexers(row):
 data=media90_get(row,'indexers')
 if not isinstance(data,list):raise ValueError('Invalid indexers')
 result={'total':len(data),'enabled':sum(x.get('enable') is True for x in data if isinstance(x,dict))}
 try:
  status=media90_get(row,'indexer_status')
  by_id={x.get('indexerId'):x for x in status[:200] if isinstance(x,dict)}
  result['items']=[dict(media90_fields(row,x,{'name':'name','protocol':'protocol'}),enabled=x.get('enable') is True,
    **media90_fields(row,by_id.get(x.get('id'),{}),{'blocked_until':'disabledTill','last_failure':'mostRecentFailure'})) for x in data[:50] if isinstance(x,dict)]
 except Exception as ex:result['status_error']=media90_error(ex)
 return result


def media90_qbit(row,health_only=False,command=None):
 from urllib.request import build_opener,ProxyHandler,HTTPRedirectHandler,HTTPCookieProcessor,Request
 from urllib.parse import urlencode
 from urllib.error import HTTPError
 from http.cookiejar import CookieJar
 import re
 class NoRedirect(HTTPRedirectHandler):
  def redirect_request(self,*a,**kw):return None
 row=media90_validate([row])[0]
 if not row['enabled']:raise ValueError('Disabled')
 user,sep,password=row['token'].partition(':')
 if not sep or not user or not password:raise PermissionError('Missing credentials')
 opener=build_opener(ProxyHandler({}),NoRedirect(),HTTPCookieProcessor(CookieJar()))
 headers={'Referer':row['url']+'/'}
 def api(path,body=None,limit=65536):
  data=urlencode(body).encode() if body is not None else None
  with opener.open(Request(row['url']+'/api/v2/'+path,data=data,headers=headers),timeout=4) as response:
   raw=response.read(limit+1)
   if len(raw)>limit:raise ValueError('qBittorrent response limit')
   return raw
 if api('auth/login',{'username':user,'password':password},64).strip()!=b'Ok.':raise PermissionError('Login failed')
 try:
  if command:
   action,ident=command
   if not re.fullmatch(r'[a-f0-9]{40}|[a-f0-9]{64}',ident):raise ValueError('Invalid hash')
   endpoint={'pause':'stop','resume':'start','delete':'delete'}[action]
   body={'hashes':ident}
   if action=='delete':body['deleteFiles']='false'
   try:api('torrents/'+endpoint,body)
   except HTTPError as ex:
    if action=='delete' or ex.code not in (404,405):raise
    api('torrents/'+action,body)
   return {}
  data=json.loads(api('transfer/info'))
  if not isinstance(data,dict):raise ValueError('Invalid transfer response')
  result={k:max(0,int(data.get(k,0))) for k in ('dl_info_speed','up_info_speed','dl_info_data','up_info_data')}
  if health_only:return result
  try:
   torrents=json.loads(api('torrents/info?limit=50&sort=added_on&reverse=true',limit=1048576))
   if not isinstance(torrents,list):raise ValueError('Invalid torrents')
   result['torrents']=[{'hash':x.get('hash') if re.fullmatch(r'[a-f0-9]{40}|[a-f0-9]{64}',str(x.get('hash',''))) else None,
    'name':media90_text(row,x.get('name')),'state':media90_text(row,x.get('state'),40),
    'progress':max(0,min(1,float(x.get('progress',0)))),'eta':int(x.get('eta',0)),
    'ratio':media90_finite(x.get('ratio',0)),'dl_speed':max(0,int(x.get('dlspeed',0))),
    'up_speed':max(0,int(x.get('upspeed',0)))} for x in torrents[:50] if isinstance(x,dict)]
  except Exception as ex:result['torrent_error']=media90_error(ex)
  return result
 finally:
  try:api('auth/logout',{},64)
  except Exception:pass

def media90_finite(value):
 import math
 n=float(value)
 return n if math.isfinite(n) else 0

def media90_text(row,value,limit=160):
 value=str(value or '')
 for secret in [row['token'],*(row['token'].split(':',1)[1:] if row['type']=='qbittorrent' else [])]:
  if secret:value=value.replace(secret,'[скрыто]')
 return value[:limit]

def media90_fields(row,data,keys):
 return {public:media90_text(row,data.get(raw)) for public,raw in keys.items()}

def media90_plex_xml(node,depth=0):
 result=dict(node.attrib)
 if depth>=3:return result
 for tag in ('Video','Track','Directory','Player','Session','TranscodeSession'):
  children=[media90_plex_xml(child,depth+1) for child in list(node.iterfind(tag))[:50]]
  if children:result[tag]=children
 return result

def media90_playback(row):
 sessions=media90_get(row,'sessions');libraries=media90_get(row,'libraries')
 if row['type']=='plex':
  if not isinstance(sessions,dict) or not isinstance(libraries,dict):raise ValueError('Invalid Plex response')
  active=(sessions.get('Metadata') or sessions.get('Video',[])+sessions.get('Track',[]))[:50]
  folders=(libraries.get('Directory') or libraries.get('Metadata',[]))[:50]
  def nested(item,key):
   v=item.get(key)
   return v[0] if isinstance(v,list) and v else v if isinstance(v,dict) else {}
  return {'active':int(sessions.get('size',len(active))),'libraries':int(libraries.get('size',len(folders))),
   'transcoding':sum(bool(x.get('TranscodeSession')) for x in active),
   'sessions':[dict(media90_fields(row,x,{'title':'title'}),**media90_fields(row,nested(x,'Player'),{'client':'title','state':'state'}),transcoding=bool(x.get('TranscodeSession'))) for x in active],
   'folders':[media90_fields(row,x,{'title':'title','type':'type'}) for x in folders]}
 if not isinstance(sessions,list) or not isinstance(libraries,list):raise ValueError('Invalid playback response')
 active=[x for x in sessions if isinstance(x,dict) and isinstance(x.get('NowPlayingItem'),dict)]
 return {'active':len(active),'libraries':len(libraries),'transcoding':sum(bool(x.get('TranscodingInfo')) for x in active),
  'sessions':[dict(media90_fields(row,x['NowPlayingItem'],{'title':'Name'}),client=media90_text(row,x.get('Client') or x.get('DeviceName')),state='paused' if (x.get('PlayState') or {}).get('IsPaused') else 'playing',transcoding=bool(x.get('TranscodingInfo'))) for x in active[:50]],
  'folders':[media90_fields(row,x,{'title':'Name','type':'CollectionType'}) for x in libraries[:50] if isinstance(x,dict)]}

def media90_probe(row):
 start=time.monotonic()
 result={'id':row['id'],'state':'disabled'}
 if not row['enabled']:return result
 if row['type']=='qbittorrent':
  try:result.update(state='ok',transfer=media90_qbit(row))
  except Exception as ex:result.update(state='error',error=media90_error(ex))
  result['ms']=round((time.monotonic()-start)*1000)
  return result
 if row['type'] not in MEDIA90_ROUTES:return dict(result,state='unsupported')
 try:
  data=media90_get(row,'health')
  if not isinstance(data,dict):raise ValueError('Invalid response')
  result.update(state='ok',version=media90_text(row,data.get('version',data.get('Version','')),40))
  if row['type'] in ('sonarr','radarr'):
   try:result['media']=media90_library(row)
   except Exception as ex:result['media_error']=media90_error(ex)
   try:result['calendar']=media90_calendar(row)
   except Exception as ex:result['calendar_error']=media90_error(ex)
   try:
    warnings=media90_get(row,'warnings')
    if not isinstance(warnings,list):raise ValueError('Invalid health response')
    # Never echo health messages or failure payloads. Some installations include API URLs.
    result['warnings']=[media90_fields(row,x,{'source':'source','severity':'type'}) for x in warnings[:30] if isinstance(x,dict)]
   except Exception as ex:result['warnings_error']=media90_error(ex)
  if row['type'] in ('jellyfin','plex'):
   try:result['playback']=media90_playback(row)
   except Exception as ex:result['media_error']=media90_error(ex)
  if row['type']=='prowlarr':
   try:result['indexers']=media90_indexers(row)
   except Exception as ex:result['media_error']=media90_error(ex)
 except Exception as ex:result.update(state='error',error=media90_error(ex))
 result['ms']=round((time.monotonic()-start)*1000)
 return result

def media90_events(old,result):
 previous={x['id']:x.get('state') for x in old.get('services',[])}
 events=[x for x in old.get('events',[]) if result['t']-x.get('t',0)<30*86400]
 for x in result['services']:
  before=previous.get(x['id'])
  after=x.get('state')
  if after in ('ok','error') and before!=after and (before is not None or after=='error'):
   events.append({'t':result['t'],'id':x['id'],'state':after,'previous':before})
 return events[-200:]


def media90_recovery(rows,result,policy):
 # Persist the attempt before executing Docker. A crash leaves it pending.
 now=result['t']
 journal=media90_private('media90-recovery-state.json',{},131072)
 services={x['id']:x for x in result['services']}
 graph={x['id']:x for x in result['dependencies']}
 updated={}
 attempted=False
 def save():atomic(S/'media90-recovery-state.json',json.dumps(journal).encode())
 for row in rows:
  ident=row['id']
  settings=policy.get(ident,{})
  container=settings.get('container')
  item=journal.setdefault(ident,{'attempts':[],'failures':0})
  binding=[row['url'],row['type'],container]
  if item.get('binding')!=binding:
   item.update(binding=binding,failures=0,pending=False,state='watching',checked=0)
  attempts=[t for t in item['attempts'] if 0<=now-t<86400]
  item['attempts']=attempts
  if not (row['enabled'] and container and settings.get('recover')):
   item.update(failures=0,pending=False,state='disabled')
   continue
  if 0<=now-item.get('checked',0)<55:
   updated[ident]={k:item[k] for k in ('attempts','failures','state')}
   continue
  item['checked']=now
  probe=services[ident]
  # Auth, protocol, and upstream dependency failures are ineligible.
  isolated=graph[ident]['state']=='error' and probe.get('error') in ('connection','timeout') and result['host'].get('docker_error') is None
  identity=None
  if isolated or item.get('pending'):
   try:identity=media90_container(container)
   except Exception:pass
  if isolated:
   if not identity or identity[1]!='running':
    isolated=False
   else:
    generation=list(identity[:3])
    if item.get('generation')!=generation:item['failures']=0
    item['generation']=generation
  if item.get('pending'):
   state='recovery_unknown'
   try:
    if identity and attempts and 0<=now-attempts[-1]<=300 and list(identity[:3])==item.get('expected'):
     state='recovery_confirmed' if probe['state']=='ok' else 'recovery_failed'
   except Exception:pass
   item.update(pending=False,state=state,failures=0)
   save()
   result.setdefault('recovery_events',[]).append((ident,state))
  else:
   item['failures']=min(20,item['failures']+1) if isolated else 0
   item['state']='watching'
   if item['failures']>=settings.get('failures',3):
    if len(attempts)>=settings.get('daily',3):item['state']='rate_limited'
    elif attempts and now-attempts[-1]<settings.get('cooldown',900):item['state']='cooldown'
    elif not attempted:
     try:
      before=identity
      if before[1]!='running' or not media90_binding(before,row) or (R/'media90.request').exists():
       item['state']='skipped'
      else:
       try:media90_health(row)
       except Exception as ex:
        if media90_error(ex) in ('timeout','connection') and media90_container(container)==before:
         attempted=True
         attempts.append(now)
         item.update(pending=True,expected=None,state='restart_pending',failures=0)
         save()
         try:
          after=media90_docker(container,'restart',before)
          item.update(expected=list(after[:3]),state='restarted')
         except Exception:
          item.update(pending=False,state='restart_failed')
         save()
         result.setdefault('recovery_events',[]).append((ident,item['state']))
       else:item['failures']=0
     except Exception:item['state']='skipped'
  updated[ident]={k:item[k] for k in ('attempts','failures','state')}
 # Keep attempt limits across temporary removal and re-addition.
 for ident in list(journal):
  if ident not in services and not any(0<=now-t<86400 for t in journal[ident]['attempts']):del journal[ident]
 if journal:save()
 return [dict(id=ident,**item) for ident,item in updated.items()]

def media90_dependencies(rows,services,host,policy):
 base={
  '@dashboard':{'name':'Dashboard','state':'ok','hint':'Проверьте HTTP и журнал Dashboard'},
  '@docker':{'name':'Docker','state':'error' if host.get('docker_error') else 'ok','hint':'Проверьте службу Docker на ZimaOS'},
 }
 checks=host.get('checks',{})
 for ident,name,hint in [
  ('@network','Сеть','Проверьте маршрут и доступность локальной сети'),
  ('@dns','DNS','Проверьте системный резолвер'),
  ('@proxy','VLESS HTTP','Проверьте прокси и профиль VLESS'),
  ('@srp','Russian Search Proxy','Проверьте SRP и его зависимости')]:
  base[ident]={'name':name,'state':checks.get(ident,'unknown'),'hint':hint}
 nodes={ident:dict(id=ident,requires=[],**node) for ident,node in base.items()}
 nodes['@srp']['requires']=['@docker']
 states={x['id']:x for x in services}
 for row in rows:
  ident=row['id']
  node=states[ident]
  nodes[ident]=dict(id=ident,name=row['name'],state=node['state'],error=node.get('error'),
                    requires=policy.get(ident,{}).get('requires',[]),
                    hint='Проверьте URL, порт и credentials интеграции')
 from functools import lru_cache
 @lru_cache(maxsize=64)
 def roots(ident):
  node=nodes.get(ident)
  if not node:return [ident]
  if node['state'] in ('ok','disabled'):return []
  if node.get('causes'):return node['causes']
  failed=[root for dep in node['requires'] for root in roots(dep)]
  return failed or [ident]
 causes={i:sorted({root for dep in node['requires'] for root in roots(dep)}) for i,node in nodes.items() if node['state']=='error'}
 for ident,node in nodes.items():
  node['impact']=[k for k,v in nodes.items() if ident in v['requires']]
  if node['state']=='error':
   upstream=causes[ident]
   if upstream:node.update(state='blocked',causes=upstream)
 return list(nodes.values())

def media90_checks():
 import socket
 def tcp(host,port):
  with socket.create_connection((host,port),timeout=2):pass
 def dns():socket.getaddrinfo('api.themoviedb.org',443,socket.AF_INET)
 def srp():diag84_http(rotation82_base()+'/health')
 routes={'@dns':dns,'@proxy':lambda:tcp('192.168.1.94',9000),'@srp':srp}
 result={key:diag84_probe(key,fn)['state'] for key,fn in routes.items()}
 return result

def media90_poll(rows,now):
 from concurrent.futures import ThreadPoolExecutor
 # One bounded batch per minute, no background workers between timer runs.
 p=S/'media90.poll'
 try:old=json.loads(p.read_text())
 except (OSError,ValueError):old={}
 if not old.get('force_refresh') and 0<=now-old.get('t',0)<60:return old
 with ThreadPoolExecutor(max_workers=4) as pool:
  result={'t':now,'services':list(pool.map(media90_probe,rows))}
 result['events']=media90_events(old,result)
 result['host']=media90_host()
 if rows:
  result['host']['checks']=media90_checks()
  result['host']['checks']['@network']='ok' if any(r['state']=='ok' for r in result['services']) else 'unknown'
 try:policy,allowed=media90_policy(rows)
 except (OSError,ValueError,TypeError):
  policy,allowed={},[]
  result['recovery_error']='Invalid host policy'
 result['host']['controllable']=allowed
 result['dependencies']=media90_dependencies(rows,result['services'],result['host'],policy)
 result['recovery']=media90_recovery(rows,result,policy)
 try:
  result['analytics']=media90_history(result)
  media90_incidents(result,old)
 except Exception:result['analytics_error']='History unavailable'
 atomic(p,json.dumps(result).encode())
 return result


def media90_command(args):
 if len(args)!=2 or args[0]!='media-config':raise ValueError('Usage: media-config FILE')
 p=pathlib.Path(args[1]);st=p.lstat()
 if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&0o077 or st.st_size>65536:raise ValueError('Unsafe input file')
 rows=media90_validate(json.loads(p.read_text()))
 atomic(S/'media90.json',json.dumps(rows).encode(),0o600)
 (S/'media90.poll').unlink(missing_ok=True)
 print('Media registry saved: '+str(len(rows)))



def media90_db():
 import sqlite3
 p=S/'media90.sqlite'
 fd=os.open(p,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
 os.close(fd)
 db=sqlite3.connect(p,timeout=3)
 db.execute('CREATE TABLE IF NOT EXISTS notifications(id TEXT PRIMARY KEY,t REAL,service TEXT,category TEXT,state TEXT,seen INTEGER DEFAULT 0)')
 db.execute('CREATE TABLE IF NOT EXISTS incidents(id TEXT PRIMARY KEY,service TEXT,started REAL,ended REAL,outcome TEXT)')
 if not any(row[1]=='outcome' for row in db.execute('PRAGMA table_info(incidents)')):
  db.execute('ALTER TABLE incidents ADD COLUMN outcome TEXT')
 db.execute('CREATE UNIQUE INDEX IF NOT EXISTS incident_open ON incidents(service) WHERE ended IS NULL')
 return db

def media90_ack(ident):
 from contextlib import closing
 import re
 if not isinstance(ident,str) or not re.fullmatch('[a-f0-9]{32}',ident):raise ValueError('Invalid notification ID')
 with closing(media90_db()) as db,db:db.execute('UPDATE notifications SET seen=1 WHERE id=?',(ident,))

def media90_notify(event):
 import re
 from urllib.request import build_opener,ProxyHandler,HTTPRedirectHandler,Request
 from urllib.parse import urlsplit,urlencode
 class NoRedirect(HTTPRedirectHandler):
  def redirect_request(self,*args,**kwargs):return None
 config=media90_private('media90-notify.json',{},8192)
 text='Dashboard '+event['service']+': '+event['state']
 opener=build_opener(ProxyHandler({}),NoRedirect())
 requests=[]
 telegram=config.get('telegram')
 if telegram:
  key=telegram.get('token','')
  chat=str(telegram.get('chat',''))
  if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+',key) or not re.fullmatch(r'-?[0-9]+|@[A-Za-z0-9_]+',chat):raise ValueError('Invalid Telegram credentials')
  requests.append(Request('https://api.telegram.org/bot'+key+'/sendMessage',urlencode({'chat_id':chat,'text':text}).encode()))
 url=config.get('webhook')
 if url:
  parts=urlsplit(url)
  if parts.scheme!='https' or not parts.hostname or parts.username or parts.password or parts.fragment:
   raise ValueError('Invalid webhook endpoint')
  headers={'Content-Type':'application/json'}
  token=config.get('webhook_token')
  if token:headers['Authorization']='Bearer '+token
  requests.append(Request(url,data=json.dumps(event).encode(),headers=headers))
 failed=False
 for request in requests:
  try:
   with opener.open(request,timeout=4) as response:response.read(64)
  except Exception:failed=True
 if failed:raise RuntimeError('Notification delivery failed')

def media90_incidents(result,old):
 from contextlib import closing
 import uuid
 now=result['t']
 events=[]
 with closing(media90_db()) as db,db:
  def log(service,category,state):
   event=dict(id=uuid.uuid4().hex,t=now,service=service,category=category,state=state)
   db.execute('INSERT INTO notifications(id,t,service,category,state) VALUES (:id,:t,:service,:category,:state)',event)
   events.append(event)
  for node in result['dependencies']:
   ident,state=node['id'],node['state']
   open_incident=db.execute('SELECT id FROM incidents WHERE service=? AND ended IS NULL',(ident,)).fetchone()
   if state=='error' and not open_incident:
    db.execute('INSERT INTO incidents(id,service,started) VALUES (?,?,?)',(uuid.uuid4().hex,ident,now))
    log(ident,'integration','unavailable')
   if open_incident and state=='ok':
    db.execute("UPDATE incidents SET ended=?,outcome='recovered' WHERE id=?",(now,open_incident[0]))
    log(ident,'integration','available')
  for ident,state in result.get('recovery_events',[]):log(ident,'recovery',state)
  previous={x['Names']:x['State'] for x in old.get('host',{}).get('containers',[])}
  for container in result['host'].get('containers',[]):
   name,state=container['Names'],container['State']
   if name in previous and previous[name]!=state:log(name,'docker',state)
  present={node['id'] for node in result['dependencies'] if node['state']!='disabled'}
  for ident,service in db.execute('SELECT id,service FROM incidents WHERE ended IS NULL').fetchall():
   if service not in present:db.execute("UPDATE incidents SET ended=?,outcome='removed' WHERE id=?",(now,ident))
  cutoff=now-30*86400
  db.execute('DELETE FROM notifications WHERE t<?',(cutoff,))
  db.execute('DELETE FROM incidents WHERE ended<?',(cutoff,))
  rows=db.execute('SELECT id,t,service,category,state,seen FROM notifications ORDER BY t DESC,rowid DESC LIMIT 200').fetchall()
  incidents=db.execute('SELECT id,service,started,ended,outcome FROM incidents ORDER BY started DESC LIMIT 200').fetchall()
  metrics=db.execute("""WITH history AS (
   SELECT service,started,ended,LAG(ended) OVER(PARTITION BY service ORDER BY started) AS prior_end
   FROM incidents WHERE ended IS NOT NULL AND COALESCE(outcome,'recovered')='recovered')
   SELECT service,AVG(ended-started),AVG(started-prior_end) FROM history GROUP BY service""").fetchall()
 result['notifications']=[dict(zip(('id','t','service','category','state','seen'),x)) for x in rows]
 result['incidents']=[dict(zip(('id','service','started','ended','outcome'),x)) for x in incidents]
 result['reliability']=[dict(zip(('id','mttr','mtbf'),x)) for x in metrics]
 # Limit synchronous deliveries per poll. All events remain in SQLite.
 important=sorted(events,key=lambda e:e['category']!='recovery')
 for event in important[:3]:
  try:media90_notify(event)
  except Exception:result['notification_error']='Delivery failed'

def media90_history(result):
 import sqlite3
 p=S/'media90.sqlite'
 fd=os.open(p,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);os.close(fd)
 with sqlite3.connect(p,timeout=3) as db:
  db.execute('CREATE TABLE IF NOT EXISTS samples(t INTEGER,id TEXT,state TEXT,ms INTEGER,PRIMARY KEY(t,id))')
  db.executemany('INSERT OR REPLACE INTO samples VALUES(?,?,?,?)',[(int(result['t']),x['id'],x['state'],x.get('ms')) for x in result['services']])
  db.execute('DELETE FROM samples WHERE t<?',(int(result['t'])-30*86400,))
  rows=db.execute("SELECT id,SUM(state='ok'),SUM(state='error'),AVG(CASE WHEN state='ok' THEN ms END) FROM samples WHERE t>=? GROUP BY id",(int(result['t'])-86400,)).fetchall()
 return [{'id':i,'ok':ok,'errors':err,'avg_ms':round(ms) if ms is not None else None} for i,ok,err,ms in rows]

def media90_host():
 import shutil
 result={}
 try:
  fields={}
  for line in pathlib.Path('/proc/meminfo').read_text().splitlines():
   k,v=line.split(':',1)
   if k in ('MemTotal','MemAvailable','SwapTotal','SwapFree'):fields[k]=int(v.split()[0])*1024
  result['memory']=fields
  result['load']=list(os.getloadavg())
  disk=shutil.disk_usage('/DATA')
  result['disk']={'total':disk.total,'used':disk.used,'free':disk.free}
 except (OSError,ValueError):result['error']='Host metrics unavailable'
 try:
  raw=subprocess.check_output(['docker','ps','-a','--format','{{json .}}'],timeout=5,text=True,stderr=subprocess.DEVNULL)
  result['containers']=[{k:str(x.get(k,''))[:160] for k in ('Names','State','Status')} for x in (json.loads(line) for line in raw.splitlines()[:100])]
 except Exception:result['docker_error']='Docker unavailable'
 return result
def media90_private(name, default, limit=65536):
 p=S/name
 try:
  fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 except FileNotFoundError:return default
 with os.fdopen(fd,'rb') as stream:
  st=os.fstat(stream.fileno())
  if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&0o077:raise ValueError('Unsafe host configuration')
  raw=stream.read(limit+1)
  if len(raw)>limit:raise ValueError('Host configuration too large')
  return json.loads(raw)

def media90_policy(rows):
 import re
 policy=media90_private('media90-control.json',{})
 if not isinstance(policy,dict) or set(policy)-{'services','containers'}:raise ValueError('Invalid policy')
 items=policy.get('services',{})
 containers=policy.get('containers',[])
 valid_name=lambda name:isinstance(name,str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',name) and name not in (C,'vless-to-http',SRP_CONTAINER)
 if not isinstance(containers,list) or len(containers)>24 or not all(map(valid_name,containers)):raise ValueError('Invalid container allowlist')
 known={r['id'] for r in rows}
 if not isinstance(items,dict) or len(items)>24:raise ValueError('Invalid services')
 names=set()
 for ident,item in items.items():
  if not isinstance(item,dict) or set(item)-{'container','requires','recover','failures','cooldown','daily'}:raise ValueError('Invalid service policy')
  name=item.get('container')
  if name is not None:
   if not valid_name(name) or name in names:raise ValueError('Invalid container binding')
   names.add(name)
  requires=item.get('requires',[])
  if not isinstance(requires,list) or len(requires)>24 or any(not isinstance(x,str) or x==ident for x in requires):raise ValueError('Invalid dependencies')
  if type(item.get('recover',False)) is not bool:raise ValueError('Invalid recovery flag')
  for key,default,low,high in [('failures',3,3,20),('cooldown',900,900,86400),('daily',3,1,3)]:
   value=item.get(key,default)
   if type(value) is not int or not low<=value<=high:raise ValueError('Invalid recovery limit')
 def visit(ident,chain,done):
  if ident in chain:raise ValueError('Dependency cycle')
  if ident not in done:
   for dep in items.get(ident,{}).get('requires',[]):visit(dep,chain|{ident},done)
   done.add(ident)
 done=set()
 for ident in known:visit(ident,set(),done)
 return items,containers

def media90_container(name):
 import re
 raw=subprocess.check_output(['docker','inspect','--type','container','--format',
  '{{.Id}} {{.State.Status}} {{.State.StartedAt}} {{json .NetworkSettings.Ports}}',name],
  timeout=5,text=True,stderr=subprocess.DEVNULL)
 cid,state,started,ports=raw.strip().split(maxsplit=3)
 if not re.fullmatch(r'[a-f0-9]{64}',cid):raise ValueError('Invalid container identity')
 return cid,state,started,json.loads(ports) or {}

def media90_binding(snapshot,row):
 from urllib.parse import urlsplit
 endpoint=urlsplit(row['url'])
 addresses=json.loads(subprocess.check_output(['ip','-j','-4','address','show'],timeout=3,stderr=subprocess.DEVNULL))
 if not any(addr.get('local')==endpoint.hostname for link in addresses for addr in link.get('addr_info',[])):return False
 return any(binding.get('HostPort')==str(endpoint.port) and binding.get('HostIp') in ('0.0.0.0',endpoint.hostname)
            for bindings in snapshot[3].values() for binding in (bindings or []))

def media90_docker(name,action,before=None):
 if action not in ('start','stop','restart'):raise ValueError('Invalid Docker action')
 current=media90_container(name)
 if before is not None and current!=before:raise ValueError('Container changed')
 if action=='restart' and current[1]!='running':raise ValueError('Container stopped')
 target='exited' if action=='stop' else 'running'
 if current[1]==target and action!='restart':return current
 subprocess.run(['docker',action,current[0]],check=True,timeout=35,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 after=media90_container(name)
 if after[0]!=current[0] or after[1]!=target or (action=='restart' and after[2]==current[2]):
  raise RuntimeError('Container state unconfirmed')
 return after

def media90_error(ex):
 import socket, urllib.error
 if isinstance(ex,PermissionError):return 'authorization'
 if isinstance(ex,urllib.error.HTTPError):
  if ex.code in (401,403):return 'authorization'
  if 300<=ex.code<400:return 'redirect'
  return 'http_'+str(ex.code)
 reason=getattr(ex,'reason',ex)
 if isinstance(reason,TimeoutError):return 'timeout'
 if isinstance(reason,socket.gaierror):return 'dns'
 if isinstance(ex,OSError) or isinstance(reason,OSError):return 'connection'
 return 'invalid_response'

def media90_health(row):
 if row['type']=='qbittorrent':return media90_qbit(row,health_only=True)
 data=media90_get(row,'health')
 if not isinstance(data,dict):raise ValueError('Invalid response')
 return data

def media90_claim(d):
 import re
 if not isinstance(d,dict) or not 0<=time.time()-d.get('t',0)<180:raise ValueError('Expired request')
 request_id=d.get('request_id')
 if request_id is None and 'instance' in d:
  request_id=hashlib.sha256(json.dumps(d,sort_keys=True).encode()).hexdigest()[:32]
 if not isinstance(request_id,str) or not re.fullmatch(r'[a-f0-9]{32}',request_id):raise ValueError('Invalid request ID')
 previous=media90_private('media90-commands.json',[])
 now=time.time()
 previous=[x for x in previous if 0<=now-x[0]<600][-127:]
 fingerprint=None
 if d.get('operation') in ('torrent','docker','refresh_media'):
  fingerprint=hashlib.sha256(json.dumps([d.get(k) for k in ('operation','action','id','hash','container','media_id')]).encode()).hexdigest()
 if any(x[1]==request_id or fingerprint and len(x)>2 and x[2]==fingerprint and now-x[0]<30 for x in previous):
  raise ValueError('Duplicate request')
 atomic(S/'media90-commands.json',json.dumps(previous+[[now,request_id,fingerprint]]).encode())
 return request_id

def media90_apply():
 import re
 p=R/'media90.request'
 try:
  fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 except FileNotFoundError:return
 except OSError:
  p.unlink(missing_ok=True)
  return
 result={'t':time.time(),'state':'failed'}
 try:
  with os.fdopen(fd,'rb') as stream:
   st=os.fstat(stream.fileno())
   if not stat.S_ISREG(st.st_mode) or st.st_mode&0o077:raise ValueError('Unsafe request')
   raw=stream.read(8193)
  if len(raw)>8192:raise ValueError('Request too large')
  d=json.loads(raw)
  result['request_id']=media90_claim(d)
  rows=media90_registry()
  operation=d.get('operation','save')
  if operation=='save':
   row=media90_validate([d['instance']])[0]
   old=next((x for x in rows if x['id']==row['id']),None)
   if old and not row['token']:
    if (row['url'],row['type'])!=(old['url'],old['type']):raise PermissionError('Explicit credentials required')
    row['token']=old['token']
   rows=media90_validate([x for x in rows if x['id']!=row['id']]+[row])
   if row['enabled']:media90_health(row)
   atomic(S/'media90.json',json.dumps(rows).encode(),0o600)
  elif operation=='delete':
   if not any(x['id']==d.get('id') for x in rows):raise ValueError('Unknown integration')
   atomic(S/'media90.json',json.dumps([x for x in rows if x['id']!=d['id']]).encode(),0o600)
  elif operation=='docker':
   policy,allowed=media90_policy(rows)
   if d.get('container') not in allowed:raise PermissionError('Container not allowed')
   after=media90_docker(d['container'],d.get('action'))
   result['container_state']=after[1]
   related={ident for ident,item in policy.items() if item.get('container')==d['container']}
   for _ in range(24):
    extended=related|{ident for ident,item in policy.items() if set(item.get('requires',[]))&related}
    if extended==related:break
    related=extended
   result['health']=[]
   for row in [row for row in rows if row['enabled'] and row['id'] in related][:6]:
    try:media90_health(row);health='ok'
    except Exception as ex:health=media90_error(ex)
    result['health'].append(dict(id=row['id'],state=health))
  elif operation=='refresh_media':
   row=next((x for x in rows if x['id']==d.get('id') and x['enabled'] and x['type'] in ('sonarr','radarr')),None)
   raw=d.get('media_id','')
   if not row or not isinstance(raw,str) or not re.fullmatch('[1-9][0-9]{0,9}',raw):raise ValueError('Invalid media identifier')
   kind,field=('RefreshSeries','seriesId') if row['type']=='sonarr' else ('RefreshMovie','movieId')
   reply=media90_get(row,'command',{'name':kind,field:int(raw)})
   if not isinstance(reply,dict) or not reply.get('id'):raise ValueError('Refresh unconfirmed')
  elif operation=='torrent':
   row=next((x for x in rows if x['id']==d.get('id') and x['enabled'] and x['type']=='qbittorrent'),None)
   if not row or d.get('action') not in ('pause','resume','delete') or not re.fullmatch(r'[a-f0-9]{40}|[a-f0-9]{64}',d.get('hash','')):raise ValueError('Invalid torrent action')
   media90_qbit(row,command=(d['action'],d['hash']))
  elif operation=='read':
   media90_ack(d.get('id'))
  else:raise ValueError('Invalid operation')
  result['state']='ok'
  if operation=='read':
   cached=media90_private('media90.poll',{},4194304)
   for event in cached.get('notifications',[]):
    if event['id']==d.get('id'):event['seen']=1
   if cached:atomic(S/'media90.poll',json.dumps(cached).encode())
  else:
   cached=media90_private('media90.poll',{},4194304)
   if cached:
    cached['force_refresh']=True
    atomic(S/'media90.poll',json.dumps(cached).encode())
 except Exception as ex:
  result['error']='forbidden' if isinstance(ex,PermissionError) else media90_error(ex)
 finally:
  atomic(S/'media90-action.json',json.dumps(result).encode())
  p.unlink(missing_ok=True)

def media90_tick():
 try:
  media90_apply()
  rows=media90_registry()
  state={'instances':media90_public(rows),'error':None}
  state['command']=media90_private('media90-action.json',None)
  state.update(media90_poll(rows,time.time()))
 except Exception as ex:state={'instances':[],'error':type(ex).__name__}
 atomic(R/'media90.status',json.dumps(state).encode(),0o644)

def main():
 S.mkdir(mode=0o700,parents=True,exist_ok=True)
 with (S/'lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  if (S/'transaction87.json').exists():
   if not recover87() and sys.argv[1:]==['recover']:raise SystemExit(1)
   return
  if sys.argv[1:]==['recover']:return
  if sys.argv[1:2]==['media-config']:
   media90_command(sys.argv[1:]);return
  if sys.argv[1:] and sys.argv[1].startswith('backup-'):
   backup_command87(sys.argv[1:]);return
  if len(sys.argv)>1 and sys.argv[1]=='stage':
   p=pathlib.Path(sys.argv[2]); data=p.read_bytes()
   if len(data)>20_000_000 or hashlib.sha256(data).hexdigest()!=sys.argv[3].lower():raise ValueError('SHA256 mismatch or size limit')
   from github_updates import verify_signature
   sig=p.with_name(p.name+'.sig')
   signature=sig.read_bytes() if verify_signature(data,sig.read_bytes) else None
   stage87(data,None,signature);status('Release staged by host administrator');return
  try:media90_tick()
  except Exception as ex:print('Media registry: '+type(ex).__name__,file=sys.stderr)
  try:srp60();srp_auto64();sync72_tick();diag83_tick();recovery85_tick();history86_tick()
  except Exception as ex:print('SRP bridge: '+type(ex).__name__,file=sys.stderr)
  q=R/'update51.request'
  if not q.exists():
   github()
   if not (S/'auto-install').exists() or not (S/'stage.zip').exists() or not (S/'stage-version').exists():return
   from github_updates import version
   if version((S/'stage-version').read_text().strip())<=version((S/'version').read_text().strip() if (S/'version').exists() else '5.2'):return
   d={'action':'install','t':time.time()}
  else:
   try:
    if q.is_symlink() or q.stat().st_size>1024:raise ValueError('Invalid request')
    d=json.loads(q.read_text())
   finally:q.unlink()
  if not 0<=time.time()-d['t']<180:return
  action=d['action']
  if action in ('github_check','github_download'):github(True,action=='github_download');return
  if action in ('auto_on','auto_off'):
   if action=='auto_on':atomic(S/'auto-install',b'1')
   else:(S/'auto-install').unlink(missing_ok=True)
   status('Automatic installation enabled' if action=='auto_on' else 'Automatic installation disabled');return
  if action=='update_now':
   if not github(True,True):return
   if not (S/'stage.zip').exists():return
   action='install'
  if action=='rollback':(S/'auto-install').unlink(missing_ok=True)
  source=S/('stage.zip' if action=='install' else 'previous.zip')
  if action not in ('install','rollback'):return
  if not source.exists():status('No prepared release');return
  before=(S/'version').read_text().strip() if (S/'version').exists() else '5.2'
  target_file=S/('stage-version' if action=='install' else 'previous-version')
  target=target_file.read_text().strip() if target_file.exists() else 'unknown'
  try:
   files=contents(source)
   if action=='install':
    from github_updates import verify_signature
    verify_signature(source.read_bytes(),lambda:(S/'stage.sig').read_bytes())
   begin87(action,before,target)
  except Exception:
   history(action,before,target,'validation_failed');raise
  try:
   status('Installing; dashboard will restart')
   deploy(files)
   atomic(S/'previous.zip',(S/'transaction.zip').read_bytes())
   atomic(S/'previous-version',before.encode())
   if target!='unknown':atomic(S/'version',target.encode())
   if action=='install':
    for name in ('stage.zip','stage-version','stage.sig'):(S/name).unlink(missing_ok=True)
   sync_dir(S)
  except Exception:
   if not recover87(failed=True):history(action,before,target,'recovery_failed')
   return
  finish87()
  history(action,before,target,'success')
  status('Update successful' if action=='install' else 'Rollback successful')
if __name__=='__main__':main()
