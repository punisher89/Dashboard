import json, re, hashlib, urllib.request, urllib.parse, time, os, subprocess, tempfile, stat
from pathlib import Path
REPO=re.compile(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z')
def version(s):
 m=re.fullmatch(r'v?(\d+)\.(\d+)(?:\.(\d+))?',s)
 if not m: raise ValueError('Invalid stable version')
 return tuple(int(x or 0) for x in m.groups())
class Redirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  u=urllib.parse.urlsplit(newurl)
  if u.scheme!='https' or u.hostname not in ('github.com','api.github.com','release-assets.githubusercontent.com','objects.githubusercontent.com'): raise ValueError('Untrusted redirect')
  return super().redirect_request(req,fp,code,msg,headers,newurl)
def fetch(url,limit):
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}),Redirect())
 with op.open(urllib.request.Request(url,headers={'User-Agent':'VLESS-Dashboard-Updater','Accept':'application/vnd.github+json' if 'api.github.com' in url else '*/*'}),timeout=30) as r:
  b=r.read(limit+1)
 if len(b)>limit: raise ValueError('Download too large')
 return b
def check(cfg,current,download=False):
 repo=cfg['repo']
 if not REPO.fullmatch(repo): raise ValueError('Invalid repository')
 d=json.loads(fetch('https://api.github.com/repos/'+repo+'/releases/latest',1000000)); tag=d['tag_name']
 if d.get('draft') or d.get('prerelease'): raise ValueError('Not stable release')
 result={'repository':repo,'latest':tag,'current':current,'available':version(tag)>version(current),'notes':str(d.get('body') or '')[:8000],'checked':time.time()}
 if not download or not result['available']: return result,None
 name='vless-dashboard-'+tag.lstrip('v')+'.zip'; assets={a['name']:a for a in d['assets']}
 def asset(n,limit):
  a=assets[n]; url=a['browser_download_url']; u=urllib.parse.urlsplit(url)
  if u.scheme!='https' or u.netloc!='github.com' or not u.path.startswith('/'+repo+'/releases/download/'): raise ValueError('Invalid asset URL')
  return fetch(url,limit)
 checksum=asset(name+'.sha256',4096).decode().split()[0].lower()
 if not re.fullmatch('[0-9a-f]{64}',checksum): raise ValueError('Invalid checksum')
 data=asset(name,20000000)
 if hashlib.sha256(data).hexdigest()!=checksum: raise ValueError('Checksum mismatch')
 def signature():
  result['_signature']=asset(name+'.sig',8192)
  return result['_signature']
 verify_signature(data,signature)
 return result,data

def verify_signature(data,signature):
 key=Path('/etc/vless-dashboard/releases/trusted-release.pem')
 try:st=key.lstat()
 except FileNotFoundError:return False
 if not stat.S_ISREG(st.st_mode) or st.st_uid!=0 or st.st_mode&0o022:raise ValueError('Unsafe trusted key')
 with tempfile.TemporaryDirectory() as tmp:
  p=Path(tmp);(p/'archive').write_bytes(data);(p/'signature').write_bytes(signature())
  subprocess.run(['openssl','dgst','-sha256','-verify',str(key),'-signature',str(p/'signature'),str(p/'archive')],check=True,timeout=15,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 return True
