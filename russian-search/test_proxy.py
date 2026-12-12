import unittest,tempfile,json,os
from unittest.mock import patch
import proxy
class Tests(unittest.TestCase):
 def test_merge(self):
  a=b'<rss><channel><item><guid>1</guid></item></channel></rss>';b=b'<rss><channel><item><guid>1</guid></item><item><guid>2</guid></item></channel></rss>'
  self.assertEqual(proxy.count(proxy.merge(a,b,100)),2)
 def test_merge_limits_and_metadata(self):
  a=b'<rss xmlns:t="http://torznab.com/schemas/2015/feed"><channel><title>Channel</title><t:response total="3" offset="0"/><item><guid>1</guid></item><item><guid>1</guid></item><item><link>2</link></item></channel></rss>'
  b=b'<rss><channel><item><link>2</link></item><item><title>3</title></item><item><guid>4</guid></item></channel></rss>'
  result=proxy.ET.fromstring(proxy.merge(a,b,3)).find('channel')
  self.assertEqual(result.findtext('title'),'Channel')
  self.assertEqual(result.find('{'+proxy.NS+'}response').get('total'),'3')
  self.assertEqual([item[0].text for item in result.findall('item')],['1','2','3'])
  self.assertEqual(proxy.count(proxy.merge(a,b,1)),1)
  self.assertEqual(proxy.merge(a,b'<rss/>',10),a)
  partial=a.replace(b'total="3"',b'total="99"')
  self.assertEqual(proxy.merge(partial,b,3),partial)
 def test_untitled_items_do_not_collapse(self):
  a=b'<rss><channel><item><size>1</size></item></channel></rss>'
  b=b'<rss><channel><item><size>2</size></item></channel></rss>'
  self.assertEqual(proxy.count(proxy.merge(a,b,10)),2)
 def test_search_privacy_and_episode(self):
  from unittest.mock import Mock
  handler=object.__new__(proxy.Handler)
  handler.path='/12/api?t=tvsearch&q=PrivateShow&season=3&ep=1&tvdbid=987654&apikey=fixture'
  handler.reply=Mock()
  def rss(i):return ('<rss><channel><item><guid>%s</guid></item></channel></rss>'%i).encode()
  with tempfile.TemporaryDirectory() as d,patch.object(proxy,'DB',d+'/cache.db'),patch.object(proxy,'KEY','fixture'),patch.object(proxy,'TK','token'),patch.object(proxy,'upstream',side_effect=[rss(1),rss(2)]) as search,patch.object(proxy,'fetch',side_effect=[b'{"tv_results":[{"id":42}]}',json.dumps({'name':'Сериал'}).encode()]),self.assertLogs(proxy.log,level='INFO') as logs:
   handler.do_GET()
   self.assertEqual(handler.reply.call_args.args[0],200)
   self.assertEqual(proxy.count(handler.reply.call_args.args[1]),2)
   self.assertEqual(search.call_args.args[1],{'t':'tvsearch','q':'Сериал','season':'3','ep':'1'})
   for text in ['PrivateShow','Сериал','987654','fixture','token']:
    self.assertNotIn(text,str(logs.output))
   self.assertEqual(proxy.admin({'action':'overview'})['history'][0][2:4],('PrivateShow','Сериал'))
 def test_cache(self):
  with tempfile.TemporaryDirectory() as d,patch.object(proxy,'DB',d+'/cache.db'),patch.object(proxy,'TK','test'),patch.object(proxy,'fetch',side_effect=[json.dumps({'tv_results':[{'id':1}]}).encode(),json.dumps({'name':'Чернобыль'}).encode()]) as f:
   self.assertEqual(proxy.resolve({'tvdbid':'123'}),'Чернобыль');self.assertEqual(proxy.resolve({'tvdbid':'123'}),'Чернобыль');self.assertEqual(f.call_count,2)
 def test_library_cache(self):
  with patch.object(proxy,'library_cache',(0,[])),patch.object(proxy,'fetch',return_value=b'[{"title":"Test","tvdbId":1}]') as f:
   self.assertEqual(proxy.series_rows(),proxy.series_rows())
   self.assertEqual(f.call_count,1)
 def test_movie_cache_and_namespace(self):
  with tempfile.TemporaryDirectory() as d,patch.object(proxy,'DB',d+'/cache.db'),patch.object(proxy,'TK','token'),patch.object(proxy,'fetch',return_value=json.dumps({'title':'Фильм'}).encode('utf-8')) as f:
   self.assertEqual(proxy.resolve({'t':'movie','tmdbid':'123'}),'Фильм')
   self.assertEqual(proxy.resolve({'t':'movie','tmdbid':'123'}),'Фильм')
   self.assertEqual(f.call_count,1)
   self.assertIn('/movie/123?',f.call_args.args[0])
   self.assertEqual(proxy.admin({'action':'overview'})['cache'][0][0],'movie:123')
 def test_movie_year_and_ambiguity(self):
  rows=[{'title':'Test','year':2000,'tmdbId':1},{'title':'Test','year':2020,'tmdbId':2}]
  with patch.object(proxy,'RK','key'),patch.object(proxy,'movie_rows',return_value=rows):
   self.assertIsNone(proxy.movie_id({'q':'Test'}))
   self.assertEqual(proxy.movie_id({'q':'Test (2020)'}),'2')
   self.assertEqual(proxy.movie_id({'q':'Test','year':'2000'}),'1')
  self.assertTrue(proxy.is_movie({'t':'search','cat':'2000,2040'}))
  self.assertFalse(proxy.is_movie({'t':'search','cat':'2000,5000'}))
 def test_movie_search_preserves_year(self):
  from unittest.mock import Mock
  h=object.__new__(proxy.Handler);h.path='/12/api?t=movie&q=Test+2020&tmdbid=123&cat=2000&apikey=fixture';h.reply=Mock()
  rss=b'<rss><channel><item><guid>1</guid></item></channel></rss>'
  with tempfile.TemporaryDirectory() as d,patch.object(proxy,'DB',d+'/cache.db'),patch.object(proxy,'KEY','fixture'),patch.object(proxy,'resolve',return_value='Фильм'),patch.object(proxy,'upstream',return_value=rss) as search:
   h.do_GET()
   self.assertEqual(h.reply.call_args.args[0],200)
   self.assertEqual(search.call_args_list[1].args[1],{'t':'movie','q':'Фильм 2020','cat':'2000'})
 def test_alias_variants(self):
  with tempfile.TemporaryDirectory() as d,patch.object(proxy,'DB',d+'/cache.db'):
   proxy.admin({'action':'aliases','id':'123','titles':['Другое название']})
   self.assertEqual(proxy.variants({'tvdbid':'123','q':'Original'},'Ёлки')[:2],['Ёлки','Другое название'])
   self.assertEqual(len(proxy.variants({'tvdbid':'123','q':'Original'},'Ёлки')),4)
   self.assertEqual(proxy.norm('Ёлки!'),proxy.norm('елки'))
   self.assertEqual(proxy.transliterate('Фильм'),'film')
 def test_tmdb_alias_filter(self):
  self.assertEqual(proxy.aliases_from({'alternative_titles':{'titles':[{'iso_3166_1':'RU','title':'Фильм'},{'iso_3166_1':'US','title':'Movie'}]}}),['Фильм'])
 def test_manual_alias_without_translation(self):
  with tempfile.TemporaryDirectory() as d,patch.object(proxy,'DB',d+'/cache.db'):
   proxy.admin({'action':'aliases','id':'movie:123','titles':['Ручное название']})
   self.assertEqual(proxy.variants({'t':'movie','tmdbid':'123'},None),['Ручное название'])
   proxy.admin({'action':'override','id':'movie:123','title':'Фильм'})
   self.assertEqual(proxy.resolve({'t':'movie','tmdbid':'123'}),'Фильм')
 def test_imdb_padding(self):
  with patch.object(proxy,'fetch',return_value=b'{"movie_results":[{"id":42}]}') as f:
   self.assertEqual(proxy.movie_id({'imdbid':'123'}),'42')
   self.assertIn('tt0000123?',f.call_args.args[0])
 def test_search_strategies_and_limits(self):
  with tempfile.TemporaryDirectory() as d,patch.object(proxy,'DB',d+'/cache.db'):
   v=proxy.save_settings({'strategy':'combined','max_variants':4,'budget_seconds':45})
   self.assertEqual(v['strategy'],'combined');self.assertEqual(v['max_variants'],4)
   self.assertEqual(v['budget_seconds'],45)
   with self.assertRaises(ValueError):proxy.save_settings({'strategy':'invalid'})
   proxy.admin({'action':'save_indexer_settings','id':'12','strategy':'russian'})
   self.assertEqual(proxy.indexer_settings('12')['strategy'],'russian')
   proxy.admin({'action':'save_indexer_settings','id':'12','strategy':'inherit'})
   self.assertEqual(proxy.indexer_settings('12')['strategy'],'combined')
 def test_caps_csv_routes(self):
  from unittest.mock import Mock
  h=object.__new__(proxy.Handler);h.path='/12/caps?apikey=fixture';h.headers={}
  h.reply=Mock()
  with patch.object(proxy,'KEY','fixture'),patch.object(proxy,'PK','prowlarr'),patch.object(proxy,'fetch',return_value=b'<caps/>') as f:
   h.do_GET()
   self.assertEqual(h.reply.call_args.args[:2],(200,b'<caps/>'))
   self.assertIn('/12/api?t=caps',f.call_args.args[0])
  h.path='/analytics.csv?apikey=fixture';h.reply=Mock()
  with tempfile.TemporaryDirectory() as d,patch.object(proxy,'DB',d+'/cache.db'),patch.object(proxy,'KEY','fixture'):
   h.do_GET()
   self.assertIn(b'timestamp,indexer,query',h.reply.call_args.args[1])
 def test_pagination_preserves_nonzero_offset(self):
  from unittest.mock import Mock
  h=object.__new__(proxy.Handler);h.path='/12/api?t=tvsearch&q=Show&offset=100&apikey=fixture';h.reply=Mock()
  rss=b'<rss><channel><item><guid>1</guid></item></channel></rss>'
  with tempfile.TemporaryDirectory() as d,patch.object(proxy,'DB',d+'/cache.db'),patch.object(proxy,'KEY','fixture'),patch.object(proxy,'resolve',return_value='Шоу'),patch.object(proxy,'upstream',return_value=rss) as up:
   h.do_GET()
   self.assertEqual(h.reply.call_args.args[0],200)
   self.assertEqual(up.call_count,1)
   self.assertEqual(up.call_args.args[1]['offset'],'100')
 def test_route(self):
  with patch.object(proxy,'tmdb_opener') as t,patch.object(proxy,'opener') as l:
   for m in (t,l): m.open.return_value.__enter__.return_value.read.return_value=b'ok'
   proxy.fetch('https://api.themoviedb.org/3/configuration');proxy.fetch('http://192.168.1.94:8989/api/v3/series');self.assertEqual(t.open.call_count,1);self.assertEqual(l.open.call_count,1)
 def test_settings(self):
  with tempfile.TemporaryDirectory() as d,patch.object(proxy,'DB',d+'/cache.db'):
   self.assertEqual(proxy.settings(),proxy.DEFAULT_SETTINGS)
   v={'translation':False,'cache_hours':24,'result_limit':100}
   saved=proxy.admin(dict(v,action='save_settings'))['settings']
   self.assertEqual(saved['translation'],False);self.assertEqual(saved['cache_hours'],24);self.assertEqual(saved['result_limit'],100)
   self.assertEqual(proxy.admin({'action':'settings'})['settings'],saved)
   with self.assertRaises(ValueError):proxy.save_settings(dict(v,cache_hours=0))
   self.assertEqual({k:proxy.settings()[k] for k in v},v)
if __name__=='__main__': unittest.main()
