#!/usr/bin/env python3
# Host-only updater. Never executes scripts from release archives.
import base64, hashlib, json, os, pathlib, shutil, stat, subprocess, sys, tempfile, time, urllib.request, zipfile, fcntl
R=pathlib.Path('/DATA/AppData/vless-to-http'); S=pathlib.Path('/etc/vless-dashboard/releases'); C='custom__xkw5u9rn-dashboard-1'; NAMES=('dashboard.py','index.html')
UPDATER_VERSION='6.3'
HOST_NAMES=('updater.py','github_updates.py')
def atomic(p,b):
 fd,tmp=tempfile.mkstemp(dir=p.parent); os.fchmod(fd,0o644 if p.parent==R and p.name in ('update51.status','github52.status','update-history.json','srp60.status','tmdb61.status','title62.status','srp63.status') else 0o600)
 with os.fdopen(fd,'wb') as f:f.write(b);f.flush();os.fsync(f.fileno())
 os.replace(tmp,p)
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
     if path=='/api/status':assert isinstance(json.loads(body),dict)
     else:assert hashlib.sha256(body).digest()==hashlib.sha256(files['index.html']).digest()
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
  subprocess.run([sys.executable,'-m','py_compile',*(str(S.parent/n) for n in HOST_NAMES)],check=True,timeout=20)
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
   atomic(S/'candidate.zip',data);contents(S/'candidate.zip');os.replace(S/'candidate.zip',S/'stage.zip');atomic(S/'stage-version',result['latest'].encode())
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
  elif a in ('overview','compare','delete','refresh','override','remove_override'):
   payload={k:d[k] for k in ('id','title','season') if k in d}
   payload['action']=a
   raw=subprocess.check_output(['docker','exec','sonarr-russian-search','python','-c',SRP63_CODE,json.dumps(payload)],timeout=70,text=True,stderr=subprocess.DEVNULL)
   result['data']=json.loads(raw)
  else:raise ValueError()
 except Exception as ex:result['error']=type(ex).__name__
 result['t']=time.time()
 atomic(R/'srp63.status',json.dumps(result).encode())

def srp60():
 # Fixed container and command allowlist; never pass user arguments to a shell.
 c='sonarr-russian-search'; q=R/'srp60.request'; result={'t':time.time()}
 try:
  if q.exists() or q.is_symlink():
   try:
    if q.is_symlink() or q.stat().st_size>4096:raise ValueError('Invalid request')
    d=json.loads(q.read_text())
   finally:q.unlink(missing_ok=True)
   if d.get('action') not in ('start','stop','restart','tmdb_check','title_check','srp_admin') or not 0<=time.time()-d.get('t',0)<120:raise ValueError('Invalid request')
   if d['action']=='tmdb_check':tmdb61()
   elif d['action']=='title_check':title62(d.get('title'))
   elif d['action']=='srp_admin':srp63(d)
   else:subprocess.check_output(['docker',d['action'],c],timeout=35,stderr=subprocess.DEVNULL)
   result['action']=d['action']
  result['state']=subprocess.check_output(['docker','inspect','--format','{{.State.Status}}',c],timeout=5,text=True,stderr=subprocess.DEVNULL).strip()
  if result['state']=='running':
   code="import os,urllib.request,urllib.parse; print(urllib.request.urlopen('http://127.0.0.1:8090/stats?'+urllib.parse.urlencode({'apikey':os.environ['PROXY_KEY']}),timeout=5).read(16384).decode())"
   raw=json.loads(subprocess.check_output(['docker','exec',c,'python','-c',code],timeout=10,text=True,stderr=subprocess.DEVNULL))
   result['stats']={k:raw[k] for k in ('searches','cache_hits','cache_misses','translations','errors','original_results','russian_results','returned_results') if type(raw.get(k)) is int}
   result['stats']['version']=str(raw.get('version',''))[:20]
   result['stats']['tmdb_proxy']=raw.get('tmdb_proxy') is True
 except Exception as ex:result['error']=type(ex).__name__
 result['t']=time.time()
 atomic(R/'srp60.status',json.dumps(result).encode())

def main():
 S.mkdir(mode=0o700,parents=True,exist_ok=True)
 with (S/'lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  if len(sys.argv)>1 and sys.argv[1]=='stage':
   p=pathlib.Path(sys.argv[2]); data=p.read_bytes()
   if len(data)>20_000_000 or hashlib.sha256(data).hexdigest()!=sys.argv[3].lower():raise ValueError('SHA256 mismatch or size limit')
   atomic(S/'candidate.zip',data);contents(S/'candidate.zip');os.replace(S/'candidate.zip',S/'stage.zip');(S/'stage-version').unlink(missing_ok=True);status('Release staged by host administrator');return
  try:srp60()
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
   files=contents(source); snapshot(S/'transaction.zip')
  except Exception:
   history(action,before,target,'validation_failed');raise
  status('Installing; dashboard will restart')
  try:deploy(files)
  except Exception:
   (S/'auto-install').unlink(missing_ok=True)
   if action=='install':
    (S/'stage.zip').unlink(missing_ok=True);(S/'stage-version').unlink(missing_ok=True)
   try:deploy(contents(S/'transaction.zip'));status('Update failed; previous files restored');history(action,before,target,'restored')
   except Exception:status('Rollback health check failed; manual recovery required');history(action,before,target,'recovery_failed')
   return
  os.replace(S/'transaction.zip',S/'previous.zip')
  if action=='install':
   source.unlink()
   if (S/'stage-version').exists():
    atomic(S/'previous-version',((S/'version').read_text() if (S/'version').exists() else '5.2').encode());os.replace(S/'stage-version',S/'version')
  elif (S/'previous-version').exists():
   v=(S/'version').read_bytes() if (S/'version').exists() else b'5.2';atomic(S/'version',(S/'previous-version').read_bytes());atomic(S/'previous-version',v)
  history(action,before,target,'success')
  status('Update successful' if action=='install' else 'Rollback successful')
if __name__=='__main__':main()
