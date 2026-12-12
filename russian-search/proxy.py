from contextlib import closing
from collections import OrderedDict, deque
import logging,threading,csv,io
import os,json,re,time,sqlite3,hmac,urllib.request,urllib.parse,urllib.error,xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from threading import BoundedSemaphore
from concurrent.futures import Future, ThreadPoolExecutor
P=os.environ.get('PROWLARR_URL','http://192.168.1.94:9696').rstrip('/')
S=os.environ.get('SONARR_URL','http://192.168.1.94:8989').rstrip('/')
PK=os.environ.get('PROWLARR_KEY',''); SK=os.environ.get('SONARR_KEY',''); TK=os.environ.get('TMDB_TOKEN',''); KEY=os.environ.get('PROXY_KEY','')
R=os.getenv('RADARR_URL','http://192.168.1.94:7878').rstrip('/'); RK=os.getenv('RADARR_KEY','')
DB=os.environ.get('CACHE_DB','/data/cache.db'); NS='http://torznab.com/schemas/2015/feed'; ET.register_namespace('torznab',NS)
slots=BoundedSemaphore(4)
VERSION='2.0'
logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
log=logging.getLogger('russian-search')
lock=threading.Lock()
stats=dict(searches=0,cache_hits=0,cache_misses=0,translations=0,errors=0,original_results=0,russian_results=0,returned_results=0)
def bump(**values):
 with lock:
  for k,v in values.items(): stats[k]+=v
def parse_xml(b):
 if re.search(br'<!\s*(?:DOCTYPE|ENTITY)',b,re.I):raise ValueError('Unsafe XML')
 return ET.fromstring(b)
def count(b):
 return len(parse_xml(b).findall('./channel/item'))
def status():
 with lock:  result=dict(stats,version=VERSION,tmdb_proxy=bool(os.getenv('TMDB_PROXY','http://192.168.1.94:9000')))
 result['performance']=performance()
 return result

class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*a,**k): return None
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
tmdb_proxy=os.getenv('TMDB_PROXY','http://192.168.1.94:9000').strip()
tmdb_opener=urllib.request.build_opener(urllib.request.ProxyHandler({'https':tmdb_proxy} if tmdb_proxy else {}),NoRedirect())
budget=threading.local()
latencies = {name: deque(maxlen=128) for name in ('tmdb', 'sonarr', 'radarr', 'prowlarr')}
performance_counters = {'cache_hits': 0, 'shared_requests': 0}

def performance():
 with lock:
  snapshot = {name:sorted(values) for name,values in latencies.items()}
  counters = dict(performance_counters)
 for name,values in snapshot.items():
  snapshot[name] = {'samples':len(values), 'p50_ms':round((values[(len(values)-1)//2]+values[len(values)//2])/2) if values else None,
                    'p95_ms':values[(95*len(values)+99)//100-1] if values else None}
 return {'services':snapshot, **counters}

def fetch(url,headers=None):
 start=time.monotonic()
 remaining=getattr(budget,'end',start+15)-start
 if remaining<=0:raise TimeoutError('Search budget')
 host=urllib.parse.urlsplit(url).hostname
 service=('tmdb' if host=='api.themoviedb.org' else 'sonarr' if url.startswith(S+'/api/v3/series')
          else 'radarr' if url.startswith(R+'/api/v3/movie') else 'prowlarr')
 active=tmdb_opener if service=='tmdb' else opener
 try:
  with active.open(urllib.request.Request(url,headers=headers or {}),timeout=min(15,remaining)) as r:
   b=r.read(4*1024*1024+1)
   if len(b)>4*1024*1024:raise ValueError('Response too large')
   return b
 finally:
  with lock:latencies[service].append(round((time.monotonic()-start)*1000))

def norm(s): return ''.join(c for c in s.casefold().replace('ё','е') if c.isalnum())
def transliterate(s):
 table=dict(zip('абвгдежзийклмнопрстуфхцчшщъыьэюя','a b v g d e zh z i y k l m n o p r s t u f kh ts ch sh shch _ y _ e yu ya'.split()))
 return ''.join(table.get(c,c).replace('_','') for c in s.casefold().replace('ё','е'))
def aliases_from(data):
 rows=data.get('alternative_titles',{})
 return [r.get('title','') for r in rows.get('titles',rows.get('results',[])) if r.get('iso_3166_1') in ('RU','BY','KZ') and isinstance(r.get('title'),str) and re.search('[А-Яа-яЁё]',r['title'])][:10]
def store_aliases(c,key,data):
 c.execute('CREATE TABLE IF NOT EXISTS aliases(id TEXT PRIMARY KEY,value TEXT)')
 c.execute('INSERT OR REPLACE INTO aliases VALUES(?,?)',(key,json.dumps(aliases_from(data))))
def variants(q,title):
 title=title or ''
 key=q.get('tmdbid','') if is_movie(q) else q.get('tvdbid','')
 if key and is_movie(q):key='movie:'+key
 with closing(database()) as c,c:
  c.execute('CREATE TABLE IF NOT EXISTS aliases(id TEXT PRIMARY KEY,value TEXT)')
  c.execute('CREATE TABLE IF NOT EXISTS manual_aliases(id TEXT PRIMARY KEY,value TEXT)')
  rows=[c.execute('SELECT value FROM '+table+' WHERE id=?',(key,)).fetchone() for table in ('manual_aliases','aliases')]
 candidates=[title]+[v for row in rows if row for v in json.loads(row[0])]+[title.replace('ё','е').replace('Ё','Е'),transliterate(title)]
 seen={q.get('q','').casefold()};out=[]
 for v in candidates:
  v=v.strip()
  if 0<len(v)<=200 and v.casefold() not in seen:
   seen.add(v.casefold());out.append(v)
 return out

DEFAULT_SETTINGS={'translation':True,'cache_hours':168,'result_limit':500,'strategy':'fallback','max_variants':2,'budget_seconds':30,'lookup_seconds':0,'result_cache_seconds':0,'indexer_parallelism':4,'movie_strategy':'inherit','tv_strategy':'inherit'}
STRATEGIES=('original','fallback','combined','russian')
def settings():
 with closing(database()) as c,c:
  c.execute('CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY CHECK(id=1), value TEXT)')
  row=c.execute('SELECT value FROM settings WHERE id=1').fetchone()
  return dict(DEFAULT_SETTINGS,**json.loads(row[0])) if row else dict(DEFAULT_SETTINGS)
def save_settings(d):
 with closing(database()) as c,c:
  c.execute('CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY CHECK(id=1), value TEXT)')
  c.execute('BEGIN IMMEDIATE')
  current=c.execute('SELECT value FROM settings WHERE id=1').fetchone()
  v=dict(DEFAULT_SETTINGS)
  if current:v.update(json.loads(current[0]))
  v.update({k:d[k] for k in DEFAULT_SETTINGS if k in d})
  if v['strategy'] not in STRATEGIES or any(v[k] not in (*STRATEGIES,'inherit') for k in ('movie_strategy','tv_strategy')):
   raise ValueError('Strategy')
  ranges={'max_variants':(1,4),'budget_seconds':(10,60),'lookup_seconds':(0,30),
          'result_cache_seconds':(0,120),'indexer_parallelism':(1,4),
          'cache_hours':(1,720),'result_limit':(10,500)}
  if type(v['translation']) is not bool or any(type(v[k]) is not int or not lo<=v[k]<=hi for k,(lo,hi) in ranges.items()):
   raise ValueError('Settings')
  c.execute('INSERT OR REPLACE INTO settings VALUES(1,?)',(json.dumps(v),))
  if current and json.loads(current[0]).get('result_cache_seconds',0)!=v['result_cache_seconds']:
   with lock:result_cache.clear()
 return v
library_lock=threading.Lock()
library_cache=(0,[])
def series_rows():
 global library_cache
 with library_lock:
  now=time.monotonic()
  if now<library_cache[0]:return library_cache[1]
  rows=json.loads(fetch(S+'/api/v3/series',{'X-Api-Key':SK}))
  if not isinstance(rows,list):raise ValueError('Invalid series list')
  library_cache=(time.monotonic()+60,rows)
  return rows

movie_lock=threading.Lock()
movie_cache=(0,[])
def movie_rows():
 global movie_cache
 with movie_lock:
  if time.monotonic()<movie_cache[0]:return movie_cache[1]
  rows=json.loads(fetch(R+'/api/v3/movie',{'X-Api-Key':RK}))
  if not isinstance(rows,list):raise ValueError('Invalid movie list')
  movie_cache=(time.monotonic()+60,rows)
  return rows

def movie_id(q):
 tid=q.get('tmdbid','')
 if re.fullmatch(r'[1-9][0-9]{0,11}',tid):return tid
 imdb=q.get('imdbid','').removeprefix('tt')
 if re.fullmatch(r'[0-9]{1,12}',imdb):
  found=json.loads(fetch('https://api.themoviedb.org/3/find/tt'+imdb.zfill(7)+'?external_source=imdb_id',{'Authorization':'Bearer '+TK})).get('movie_results',[])
  if len(found)==1:return str(int(found[0]['id']))
  return None
 if not RK:return None
 term=q.get('q',''); year=q.get('year','')
 if not year:
  m=re.fullmatch(r'(.*?)[ .(]+((?:19|20)[0-9]{2})\)?',term)
  if m:term,year=m.groups()
 if not term:return None
 matches=[r for r in movie_rows() if norm(term) in (norm(r.get('title','')),norm(r.get('originalTitle',''))) and (not year or str(r.get('year'))==year)]
 if len(matches)==1:return str(matches[0].get('tmdbId',''))
 return None

def resolve_movie(q,cfg=None):
 tid=movie_id(q)
 if tid:q['tmdbid']=tid
 if not tid or not re.fullmatch(r'[1-9][0-9]{0,11}',tid):return None
 key='movie:'+tid
 with closing(database()) as c,c:
  manual=c.execute('SELECT title FROM overrides WHERE id=?',(key,)).fetchone()
  if manual:return manual[0]
  row=c.execute('SELECT title,ts FROM titles WHERE id=?',(key,)).fetchone()
  if row and c.execute('SELECT 1 FROM aliases WHERE id=?',(key,)).fetchone() and time.time()-row[1]<(cfg or settings())['cache_hours']*3600:
   bump(cache_hits=1);return row[0] or None
  if not TK:return None
  bump(cache_misses=1)
  data=json.loads(fetch('https://api.themoviedb.org/3/movie/'+tid+'?language=ru-RU&append_to_response=alternative_titles',{'Authorization':'Bearer '+TK}))
  title=data.get('title','')
  title=title if re.search('[А-Яа-яЁё]',title) else ''
  store_aliases(c,key,data)
  year=str(data.get('release_date',''))[:4]
  if year.isdigit():c.execute('INSERT OR REPLACE INTO media_year VALUES(?,?)',(key,year))
  c.execute('INSERT OR REPLACE INTO titles VALUES(?,?,?)',(key,title,time.time()))
  return title or None

def is_movie(q):
 if q.get('t')=='movie':return True
 cats=q.get('cat','').split(',')
 return q.get('t')=='search' and bool(cats) and all(c.isdigit() and 2000<=int(c)<3000 for c in cats)

def resolve(q,cfg=None):
 if is_movie(q):return resolve_movie(q,cfg)
 with closing(sqlite3.connect(DB)) as c, c:
  c.execute('CREATE TABLE IF NOT EXISTS titles (id TEXT PRIMARY KEY, title TEXT, ts REAL)')
  c.execute('CREATE TABLE IF NOT EXISTS aliases(id TEXT PRIMARY KEY,value TEXT)')
  vid=q.get('tvdbid',''); term=q.get('q','')
  if not vid:
   if not SK:return None
   rows=series_rows()
   matches=[r for r in rows if norm(r.get('title',''))==norm(term) or (q.get('imdbid') and str(r.get('imdbId','')).removeprefix('tt').lstrip('0')==q['imdbid'].removeprefix('tt').lstrip('0'))]
   if len(matches)!=1: return None
   vid=str(matches[0].get('tvdbId',''))
  if not vid.isdigit(): return None
  q['tvdbid']=vid
  c.execute('CREATE TABLE IF NOT EXISTS overrides(id TEXT PRIMARY KEY,title TEXT)')
  manual=c.execute('SELECT title FROM overrides WHERE id=?',(vid,)).fetchone()
  if manual:return manual[0]
  row=c.execute('SELECT title,ts FROM titles WHERE id=?',(vid,)).fetchone()
  if row and c.execute('SELECT 1 FROM aliases WHERE id=?',(vid,)).fetchone() and time.time()-row[1]<(cfg or settings())['cache_hours']*3600:
   bump(cache_hits=1); log.info('Title cache hit'); return row[0] or None
  bump(cache_misses=1); log.info('Title cache miss')
  if not TK:return None
  headers={'Authorization':'Bearer '+TK}
  found=json.loads(fetch('https://api.themoviedb.org/3/find/'+vid+'?external_source=tvdb_id',headers)).get('tv_results',[])
  if len(found)!=1: return None
  data=json.loads(fetch('https://api.themoviedb.org/3/tv/'+str(int(found[0]['id']))+'?language=ru-RU&append_to_response=alternative_titles',headers))
  title=data.get('name',''); title=title if re.search('[А-Яа-яЁё]',title) else ''
  store_aliases(c,vid,data)
  c.execute('INSERT OR REPLACE INTO titles VALUES (?,?,?)',(vid,title,time.time()))
  return title or None

def upstream_budget(idx,q,end):
 previous=getattr(budget,'end',None)
 budget.end=end
 try:return upstream(idx,q)
 finally:
  if previous is None:del budget.end
  else:budget.end=previous

def upstream(idx,q):
 return fetch(P+'/'+idx+'/api?'+urllib.parse.urlencode(dict(q,apikey=PK)))
result_cache = OrderedDict()
in_flight = {}
indexer_active = {}
indexer_capacity = threading.Condition(lock)
CACHE_LIMIT = 4*1024*1024

def search_upstream(idx,q,end,ttl,parallelism):
 # XML is reused only for the same indexer and complete Torznab query.
 key=(idx,tuple(sorted(q.items())))
 with lock:
  now=time.monotonic()
  cached=result_cache.get(key)
  if ttl and cached and now-cached[0]<ttl:
   performance_counters['cache_hits']+=1
   result_cache.move_to_end(key)
   return cached[1]
  flight=in_flight.get(key)
  shared=flight is not None
  if shared:
   performance_counters['shared_requests']+=1
  else:
   flight=in_flight[key]=Future()
 if shared:return flight.result(timeout=max(0,end-time.monotonic()))
 acquired=False
 try:
  with indexer_capacity:
   while indexer_active.get(idx,0)>=parallelism:
    remaining=end-time.monotonic()
    if remaining<=0:raise TimeoutError('Indexer busy')
    indexer_capacity.wait(remaining)
   indexer_active[idx]=indexer_active.get(idx,0)+1
   acquired=True
  raw=upstream_budget(idx,q,end)
  if ttl and len(raw)<=CACHE_LIMIT//4:
   try:
    root=parse_xml(raw)
    valid=root.tag=='rss' and root.find('channel') is not None and root.find('.//error') is None
   except (ValueError,ET.ParseError):valid=False
   if valid:
    with lock:
     result_cache[key]=(time.monotonic(),raw)
     result_cache.move_to_end(key)
     while len(result_cache)>64 or sum(len(entry[1]) for entry in result_cache.values())>CACHE_LIMIT:
      result_cache.popitem(last=False)
  flight.set_result(raw)
  return raw
 except BaseException as ex:
  flight.set_exception(ex)
  raise
 finally:
  with indexer_capacity:
   in_flight.pop(key,None)
   if acquired:
    indexer_active[idx]-=1
    if not indexer_active[idx]:del indexer_active[idx]
    indexer_capacity.notify_all()

def item_keys(item):
 keys=set()
 for tag in ('guid','link'):
  value=item.findtext(tag)
  if value:keys.add(tag+':'+value)
 for attr in item.findall('{'+NS+'}attr'):
  if attr.get('name','').lower() in ('infohash','info_hash') and re.fullmatch('[a-fA-F0-9]{40}',attr.get('value','')):
   keys.add('hash:'+attr.get('value').lower())
 if not keys and item.findtext('title'):keys.add('title:'+item.findtext('title'))
 return keys

def incomplete_page(ch):
 for e in ch.findall('{http://www.newznab.com/DTD/2010/feeds/attributes/}response')+ch.findall('{'+NS+'}response'):
  try:
   if int(e.get('total','0'))>len(ch.findall('item')) or int(e.get('offset','0'))>0:return True
  except ValueError:return True
 return False

def unique_items(channels,limit):
 seen=set()
 selected=[]
 for source in channels:
  for item in source.iterfind('item'):
   if len(selected)>=limit:break
   keys=item_keys(item)
   if keys & seen:continue
   seen.update(keys)
   selected.append(item)
  if len(selected)>=limit:break
 return selected

def merge(a,b,limit):
 x=parse_xml(a); y=parse_xml(b); ch=x.find('channel'); other=y.find('channel')
 if ch is None or other is None: return a
 if incomplete_page(ch) or incomplete_page(other):return a
 selected=unique_items((ch,other),limit)
 ch[:]=[node for node in ch if node.tag!='item']+selected
 for e in ch.findall('{http://www.newznab.com/DTD/2010/feeds/attributes/}response')+ch.findall('{'+NS+'}response'): e.set('total',str(len(selected)))
 return ET.tostring(x,encoding='utf-8',xml_declaration=True)
def database():
 c=sqlite3.connect(DB,timeout=10)
 c.execute('CREATE TABLE IF NOT EXISTS titles(id TEXT PRIMARY KEY,title TEXT,ts REAL)')
 c.execute('CREATE TABLE IF NOT EXISTS overrides(id TEXT PRIMARY KEY,title TEXT)')
 c.execute('CREATE TABLE IF NOT EXISTS aliases(id TEXT PRIMARY KEY,value TEXT)')
 c.execute('CREATE TABLE IF NOT EXISTS media_year(id TEXT PRIMARY KEY,year TEXT)')
 c.execute('CREATE TABLE IF NOT EXISTS searches(t REAL,idx TEXT,q TEXT,ru TEXT,original INTEGER,russian INTEGER,ms INTEGER,error TEXT)')
 return c

def record(idx,q,ru,n,rn,start,error):
 try:
  with closing(database()) as c,c:
   c.execute('INSERT INTO searches VALUES(?,?,?,?,?,?,?,?)',(time.time(),idx,q[:200],ru[:200],n,rn,round((time.monotonic()-start)*1000),error))
   c.execute('DELETE FROM searches WHERE rowid NOT IN (SELECT rowid FROM searches ORDER BY rowid DESC LIMIT 1000)')
   c.execute('DELETE FROM titles WHERE ts<?',(time.time()-720*3600,))
   c.execute('DELETE FROM titles WHERE id IN (SELECT id FROM titles ORDER BY ts DESC LIMIT -1 OFFSET 10000)')
   for table in ('aliases','media_year'):c.execute('DELETE FROM '+table+' WHERE id NOT IN (SELECT id FROM titles)')
 except sqlite3.Error:log.warning('History write failed')

def indexer_settings(idx,query=None):
 cfg=settings()
 if query is not None:
  media_strategy=cfg['movie_strategy' if is_movie(query) else 'tv_strategy']
  if media_strategy!='inherit':cfg['strategy']=media_strategy
 with closing(database()) as c,c:
  c.execute('CREATE TABLE IF NOT EXISTS indexer_settings(id TEXT PRIMARY KEY,value TEXT)')
  row=c.execute('SELECT value FROM indexer_settings WHERE id=?',(idx,)).fetchone()
  if row:cfg.update(json.loads(row[0]))
 return cfg

def admin(d):
 a=d.get('action')
 if a=='indexer_settings':
  idx=str(d.get('id',''))
  if not re.fullmatch('[1-9][0-9]{0,11}',idx):raise ValueError('Indexer ID')
  return {'settings':indexer_settings(idx)}
 if a=='save_indexer_settings':
  idx=str(d.get('id','')); strategy=d.get('strategy')
  if not re.fullmatch('[1-9][0-9]{0,11}',idx) or strategy not in (*STRATEGIES,'inherit'):raise ValueError('Indexer settings')
  with closing(database()) as c,c:
   c.execute('CREATE TABLE IF NOT EXISTS indexer_settings(id TEXT PRIMARY KEY,value TEXT)')
   if strategy=='inherit':c.execute('DELETE FROM indexer_settings WHERE id=?',(idx,))
   else:c.execute('INSERT OR REPLACE INTO indexer_settings VALUES(?,?)',(idx,json.dumps({'strategy':strategy})))
  return {'settings':indexer_settings(idx)}
 if a=='settings':return {'settings':settings(),'connections':{'prowlarr':bool(PK),'sonarr':bool(SK),'radarr':bool(RK),'tmdb':bool(TK),'proxy':bool(KEY),'tmdb_proxy':bool(tmdb_proxy)}}
 if a=='aliases':
  key=str(d.get('id','')); values=d.get('titles')
  if not re.fullmatch(r'(?:movie:)?[0-9]{1,12}',key) or not isinstance(values,list) or len(values)>10 or any(not isinstance(v,str) or not 0<len(v.strip())<=200 for v in values):raise ValueError('Aliases')
  with closing(database()) as c,c:
   c.execute('CREATE TABLE IF NOT EXISTS manual_aliases(id TEXT PRIMARY KEY,value TEXT)')
   c.execute('INSERT OR REPLACE INTO manual_aliases VALUES(?,?)',(key,json.dumps(values)))
  return {'ok':True}
 if a=='save_settings':return {'settings':save_settings(d)}
 if a=='analytics':
  with closing(database()) as c,c:
   return {'indexers':c.execute("SELECT idx,count(*),sum(original),sum(russian),round(avg(ms)),sum(error!='') FROM searches GROUP BY idx").fetchall(),'history':c.execute('SELECT * FROM searches ORDER BY rowid DESC LIMIT 1000').fetchall()}
 if a=='overview':
  with closing(database()) as c,c:
   return {'version':VERSION,'history':c.execute('SELECT * FROM searches ORDER BY rowid DESC LIMIT 50').fetchall(),'indexers':c.execute('SELECT idx,count(*),sum(error!=\'\'),round(avg(ms)),sum(original),sum(russian) FROM searches GROUP BY idx').fetchall(),'cache':c.execute('SELECT * FROM titles ORDER BY ts DESC LIMIT 200').fetchall(),'overrides':c.execute('SELECT * FROM overrides ORDER BY id LIMIT 200').fetchall()}
 if a in ('delete','override','remove_override','refresh'):
  vid=str(d.get('id',''))
  if not re.fullmatch('(?:movie:)?[0-9]{1,12}',vid):raise ValueError('Media ID')
  with closing(database()) as c,c:
   if a in ('delete','refresh'):c.execute('DELETE FROM titles WHERE id=?',(vid,))
   elif a=='remove_override':c.execute('DELETE FROM overrides WHERE id=?',(vid,))
   else:
    title=d.get('title','').strip()
    if not 0<len(title)<=200 or not re.search('[А-Яа-яЁё]',title):raise ValueError('Russian title')
    c.execute('INSERT OR REPLACE INTO overrides VALUES (?,?)',(vid,title))
  return {'title':resolve({'t':'movie','tmdbid':vid[6:]} if vid.startswith('movie:') else {'tvdbid':vid})} if a=='refresh' else {'ok':True}
 if a=='compare':
  idx=str(d.get('id','')); q=d.get('title','').strip()
  season=str(d.get('season','')).strip(); episode=str(d.get('episode','')).strip()
  kind=d.get('kind','tvsearch')
  if not re.fullmatch('[0-9]{1,12}',idx) or not 0<len(q)<=200 or kind not in ('tvsearch','movie'):
   raise ValueError('Invalid search')
  if any(value and not re.fullmatch('[0-9]{1,3}',value) for value in (season,episode)) or (kind=='movie' and (season or episode)):
   raise ValueError('Invalid episode')
  start=time.monotonic();ru='';n=rn=0;error=''
  timings={}
  def timed(name,call):
   began=time.monotonic()
   try:return call()
   finally:timings[name]=round((time.monotonic()-began)*1000)
  try:
   params={'t':kind,'q':q,'limit':'100'}
   if season:params['season']=season
   if episode:params['ep']=episode
   cfg=indexer_settings(idx,params)
   end=start+cfg['budget_seconds']
   original=timed('original',lambda:search_upstream(idx,params,end,0,cfg['indexer_parallelism']))
   n=count(original)
   lookup=dict(params)
   budget.end=min(end,time.monotonic()+cfg['lookup_seconds']) if cfg['lookup_seconds'] else end
   warning=None
   try:ru=timed('lookup',lambda:resolve(lookup,cfg)) or ''
   except Exception as ex:
    warning='lookup'
    error=type(ex).__name__
   finally:del budget.end
   channels=[parse_xml(original).find('channel')]
   if ru and norm(ru)!=norm(q):
    translated=dict(params,q=ru)
    year=re.search(r'(?:^|[ .(])((?:19|20)[0-9]{2})\)?$',q) if kind=='movie' else None
    if year:translated['q']+=' '+year[1]
    try:
     russian=timed('russian',lambda:search_upstream(idx,translated,end,0,cfg['indexer_parallelism']))
     rn=count(russian)
     channels.append(parse_xml(russian).find('channel'))
    except Exception as ex:
     warning='russian'
     error=type(ex).__name__
   unique=len(unique_items([item for item in channels if item is not None],200))
   original_unique=len(unique_items(channels[:1],100)) if channels[0] is not None else 0
   return {'original':n,'russian':rn,'unique':unique,'extra':max(0,unique-original_unique),'title':ru,
           'ms':round((time.monotonic()-start)*1000),'timings':timings,'warning':warning}
  except Exception as e:error=type(e).__name__;raise
  finally:record(idx,q,ru,n,rn,start,error)
 raise ValueError('Invalid action')

class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a): pass
 def reply(self,status,b,kind='text/plain'):
  self.send_response(status); self.send_header('Content-Type',kind); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
 def do_POST(self):
  if self.path!='/admin' or not KEY or not hmac.compare_digest(self.headers.get('X-Api-Key',''),KEY):return self.reply(403,b'Forbidden')
  if not slots.acquire(False):return self.reply(503,b'Busy')
  try:
   n=int(self.headers.get('Content-Length',0))
   if not 0<n<=4096:raise ValueError()
   result=admin(json.loads(self.rfile.read(n)))
   self.reply(200,json.dumps(result).encode(),'application/json')
  except Exception as e:self.reply(400,json.dumps({'error':type(e).__name__}).encode(),'application/json')
  finally:slots.release()
 def do_GET(self):
  u=urllib.parse.urlsplit(self.path)
  if u.path=='/health': return self.reply(200,b'ok')
  if len(self.path)>8192:return self.reply(414,b'URI too long')
  q=dict(urllib.parse.parse_qsl(u.query,max_num_fields=64)); m=re.fullmatch(r'/([0-9]+)/api',u.path)
  if not KEY or not hmac.compare_digest(q.pop('apikey',''),KEY): return self.reply(403,b'Forbidden')
  if u.path=='/stats': return self.reply(200,json.dumps(status()).encode(),'application/json')
  if u.path=='/analytics.csv':
   with closing(database()) as c:
    rows=c.execute('SELECT t,idx,q,ru,original,russian,ms,error FROM searches ORDER BY rowid DESC LIMIT 1000').fetchall()
   out=io.StringIO(); w=csv.writer(out);w.writerow(['timestamp','indexer','query','translated','original','translated_results','duration_ms','error'])
   safe=lambda v:('\\u200b'+str(v)) if isinstance(v,str) and v[:1] in ('=','+','-','@','\\t','\\r') else v
   w.writerows([[safe(v) for v in row] for row in rows])
   return self.reply(200,out.getvalue().encode('utf-8-sig'),'text/csv; charset=utf-8')
  caps=re.fullmatch(r'/([0-9]+)/caps',u.path)
  if caps:
   try:return self.reply(200,upstream(caps[1],{'t':'caps'}),'application/xml')
   except Exception:return self.reply(502,b'Capabilities unavailable')
  if not m: return self.reply(404,b'Not found')
  if not slots.acquire(False): return self.reply(503,b'Busy')
  try:
   idx=m[1]; start=time.monotonic(); original=None
   if q.get('t') in ('tvsearch','search','movie') and (q.get('q') or q.get('tvdbid') or q.get('imdbid') or q.get('tmdbid')) and q.get('offset','0')=='0':
    n=rn=0;title=None;error=''
    bump(searches=1)
    log.info('Search indexer=%s',idx)
    try:
     cfg=indexer_settings(idx,q)
     end=start+cfg['budget_seconds']
     ttl=cfg['result_cache_seconds']
     parallelism=cfg['indexer_parallelism']
     if cfg['strategy']=='original':cfg['translation']=False
     with ThreadPoolExecutor(max_workers=1) as pool:
      pending=pool.submit(search_upstream,idx,dict(q),end,ttl,parallelism)
      try:
       lookup=dict(q)
       budget.end=min(end,time.monotonic()+cfg['lookup_seconds']) if cfg['lookup_seconds'] else end
       try:title=resolve(lookup,cfg) if cfg['translation'] else None
       except Exception as e:log.warning('Title lookup failed: %s',type(e).__name__)
      finally:
       budget.end=end
       original=pending.result()
     n=count(original); bump(original_results=n)
     current_count=n
     limit=min(cfg['result_limit'],max(1,int(q.get('limit','100'))))
     for variant in variants(lookup,title)[:cfg['max_variants']] if cfg['translation'] else []:
      if time.monotonic()>=budget.end:break
      translated={k:v for k,v in q.items() if k not in ('tvdbid','imdbid','rid','tvmazeid','tmdbid')}; translated['q']=variant
      if is_movie(q) and not q.get('year'):
       year=re.search(r'(?:^|[ .(])((?:19|20)[0-9]{2})\)?$',q.get('q',''))
       if year:translated['q']=variant+' '+year[1]
       elif lookup.get('tmdbid'):
        with closing(database()) as c:
         row=c.execute('SELECT year FROM media_year WHERE id=?',('movie:'+lookup['tmdbid'],)).fetchone()
        if row:translated['q']=variant+' '+row[0]
      log.info('Russian query indexer=%s',idx)
      before=current_count
      russian=search_upstream(idx,translated,end,ttl,parallelism)
      translated_count=count(russian); rn+=translated_count
      if cfg['strategy']=='russian':
       if translated_count>0:
        original=russian
        current_count=translated_count
      else:
       merged=merge(original,russian,limit)
       if merged is not original:current_count=count(merged)
       original=merged
      bump(translations=1,russian_results=translated_count)
      log.info('Results original=%s russian=%s merged=%s',n,rn,current_count)
      if cfg['strategy']=='russian' and translated_count>0:break
      if current_count>=limit or (cfg['strategy']=='fallback' and current_count>before):break
    except Exception as e:
     if original is None:raise
     error=type(e).__name__; bump(errors=1); log.warning('Translation fallback: %s',type(e).__name__)
    record(idx,q.get('q',''),title or '',n,rn,start,error)
    try: bump(returned_results=count(original))
    except ET.ParseError: pass
   if original is None:
    if q.get('t') in ('tvsearch','search','movie'):
     cfg=indexer_settings(idx,q)
     original=search_upstream(idx,q,start+cfg['budget_seconds'],cfg['result_cache_seconds'],cfg['indexer_parallelism'])
    else:original=upstream(idx,q)
   self.reply(200,original,'application/xml')
  except urllib.error.HTTPError as e:
   bump(errors=1); log.warning('Upstream HTTP %s',e.code); self.reply(e.code,b'Upstream HTTP error')
  except Exception as e:
   bump(errors=1); log.warning('Upstream failure: %s',type(e).__name__); self.reply(502,b'Upstream unavailable')
  finally:
   if hasattr(budget,'end'):del budget.end
   slots.release()
if __name__=='__main__':
 if not all((PK,KEY)) or not (SK or RK): raise SystemExit('Configure Prowlarr, TMDB, proxy and Sonarr or Radarr keys')
 log.info('Russian Search Proxy %s started; TMDB proxy=%s',VERSION,bool(tmdb_proxy))
 ThreadingHTTPServer(('0.0.0.0',8090),Handler).serve_forever()
