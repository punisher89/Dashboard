from functools import partial
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from threading import Thread
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
import json,time

root=Path(__file__).resolve().parents[1]
server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(root)))
Thread(target=server.serve_forever,daemon=True).start()
try:
 with sync_playwright() as p:
  browser=p.chromium.launch(executable_path=__import__('os').getenv('CHROMIUM_PATH'))
  for width in (1280,390):
   page=browser.new_page(viewport={'width':width,'height':900})
   errors=[];requests=[]
   page.on('pageerror',lambda error:errors.append(str(error)))
   state={}
   def route(r):
    path=r.request.url.split('?')[0]
    if path.endswith('/api/history86'):
     period={'counts':{'restart_commands_ok':2,'recovery_confirmed':1,'recovery_failed':1},
             'events':[[time.time(),'recovery_confirmed']],
             'services':[{'name':'=SRP','errors':1,'availability':50,'ms':12}],
             'points':[[time.time()-30,'=SRP',2,1,1,12]]}
     r.fulfill(json={'t':time.time(),'periods':{k:period for k in ('1','7','30')}})
    elif path.endswith('/api/media90'):
     if r.request.method=='POST':
      state['media_action']=r.request.post_data_json
      r.fulfill(status=202,json={'request_id':'a'*32})
     else:
      event={'id':'e'*32,'t':time.time(),'service':'qb','category':'recovery','state':'recovery_confirmed','seen':0}
      if state.get('media_action',{}).get('operation')=='read':event['seen']=1
      r.fulfill(json={'t':time.time(),'instances':[{'id':'qb','name':'Test qBittorrent','type':'qbittorrent','enabled':True}],
                      'services':[{'id':'qb','state':'ok','transfer':{'torrents':[{'name':'Fixture torrent','hash':'1'*40,'progress':0.5,'eta':120,'ratio':1,'state':'downloading','dl_speed':10,'up_speed':4}]}}],
                      'dependencies':[{'id':'qb','name':'qBittorrent','state':'blocked','causes':['@docker']},{'id':'@docker','name':'Docker','state':'error'}],
                      'incidents':[{'id':'i','service':'qb','started':time.time()-30,'ended':time.time()}],
                      'notifications':[event],'command':{'request_id':'a'*32,'state':'ok'}})
    elif path.endswith('/api/srp60'):
     if r.request.method=='POST':
      d=r.request.post_data_json;requests.append(d)
      if d.get('operation') in ('settings','save_settings'):
       state['admin']={'t':time.time()+1,'operation':d['operation'],'data':{'settings':{'translation':d.get('translation',True),'cache_hours':d.get('cache_hours',168),'result_limit':d.get('result_limit',500),'strategy':d.get('strategy','fallback'),'max_variants':d.get('max_variants',2),'budget_seconds':d.get('budget_seconds',30),'lookup_seconds':d.get('lookup_seconds',0),'result_cache_seconds':d.get('result_cache_seconds',0),'indexer_parallelism':d.get('indexer_parallelism',4),'movie_strategy':d.get('movie_strategy','inherit'),'tv_strategy':d.get('tv_strategy','inherit')}}}
       if state.get('legacy'):
        for key in ('lookup_seconds','result_cache_seconds','indexer_parallelism','movie_strategy','tv_strategy'):
         state['admin']['data']['settings'].pop(key,None)
      if d.get('operation')=='compare':
       state['admin']={'t':time.time()+1,'operation':'compare','data':{'original':1,'russian':2,'title':'Шоу','unique':2,'extra':1,'ms':70,'timings':{'original':15,'lookup':10,'russian':45}}}
     state['stats']={'performance':{'services':{'tmdb':{'samples':10,'p50_ms':15,'p95_ms':50}},'cache_hits':3,'shared_requests':2}}
     r.fulfill(json=state)
    else:r.fulfill(json={})
   page.route('**/api/**',route)
   page.on('dialog',lambda dialog:dialog.accept())
   page.goto(f'http://127.0.0.1:{server.server_port}/index.html')
   expect(page.locator('#nav')).to_be_visible()
   expect(page.locator('.home-overview section')).to_have_count(4)
   expect(page.locator('#homeMedia')).to_have_text('1 из 1 доступны')
   page.screenshot(path=f'/tmp/dashboard-overview-{width}.png', full_page=False)
   assert page.locator('[data-page="GitHub Actions"]').count()==0
   page.locator('#appearance882').click()
   page.locator('#plain882').check()
   page.locator('#motion882').check()
   assert page.locator('body').evaluate("e=>e.classList.contains('plain882')&&e.classList.contains('motion882')")
   page.locator('#appearance882').click()
   page.locator('#editWidgets').click()
   page.get_by_role('button',name='Размер: SOCKS5',exact=True).click()
   expect(page.locator('[data-widget="1"]')).to_have_attribute('data-wide','true')
   page.get_by_role('button',name='Выше: SOCKS5',exact=True).click()
   assert page.locator('#widgetGrid > section').first.get_attribute('data-widget')=='1'
   if width==1280:
    source=page.locator('[data-widget="1"] .drag882')
    target=page.locator('[data-widget="2"]')
    expect(source).to_be_visible()
    target.scroll_into_view_if_needed()
    source.scroll_into_view_if_needed()
    a=source.bounding_box();b=target.bounding_box()
    page.mouse.move(a['x']+a['width']/2,a['y']+a['height']/2)
    page.mouse.down()
    page.mouse.move(b['x']+20,b['y']+20,steps=12)
    page.mouse.up()
    expect(page.locator('#widgetGrid > section').first).to_have_attribute('data-widget','0')
   page.reload()
   expect(page.locator('[data-widget="1"]')).to_have_attribute('data-wide','true')
   assert page.locator('body').evaluate("e=>e.classList.contains('plain882')")
   page.locator('#bell882').click()
   expect(page.locator('#notificationRows882')).to_contain_text('Работа подтверждена')
   page.locator('#bell882').click()
   page.locator('#nav').get_by_text('Russian Search',exact=True).click()
   expect(page.locator('#srp80Load')).to_be_visible()
   page.locator('#srp80Load').click()
   expect(page.locator('#srp80Save')).to_be_enabled(timeout=10000)
   expect(page.locator('#srp20Fields')).to_be_visible()
   expect(page.locator('#srpPerformance')).to_contain_text('TMDB')
   page.locator('#srpProfile').select_option('fast')
   expect(page.locator('#srp20Budget')).to_have_value('12')
   page.locator('#srpAdvanced summary').click()
   expect(page.locator('#srpResultCache')).to_have_value('20')
   page.locator('#srpMovieStrategy').select_option('original')
   page.locator('#srp20Strategy').select_option('combined')
   page.locator('#srp20Variants').fill('4')
   page.locator('#srp20Budget').fill('45')
   page.locator('#srp80Cache').fill('24')
   page.locator('#srp80Save').click()
   expect(page.locator('#srp80State')).to_have_text('Сохранено',timeout=10000)
   assert requests[-1]['cache_hours']==24
   assert requests[-1]['strategy']=='combined' and requests[-1]['max_variants']==4 and requests[-1]['budget_seconds']==45
   assert requests[-1]['lookup_seconds']==3 and requests[-1]['result_cache_seconds']==20
   assert requests[-1]['movie_strategy']=='original'
   page.locator('#srp63Id').fill('12')
   page.locator('#srp63Title').fill('Show')
   page.locator('#srpCompareEpisode').fill('3')
   page.locator('[data-srp63="compare"]').click()
   expect(page.locator('#srp63Tables')).to_contain_text('Добавил перевод',timeout=12000)
   assert requests[-1]['episode']=='3'
   page.locator('#nav').get_by_text('Индексаторы Sonarr',exact=True).click()
   expect(page.locator('#history86Events')).to_contain_text('восстановлено 1 · сбой 1')
   expect(page.locator('#history86Events')).to_contain_text('Работа подтверждена')
   for period in ('1','7','30'):
    page.locator('#history86Period').select_option(period)
    assert page.locator('#history86Chart').evaluate('c=>c.getContext("2d").getImageData(0,20,640,140).data.some(x=>x)')
   with page.expect_download() as download:page.locator('#history86CSV').click()
   assert download.value.suggested_filename=='dashboard-history-30d.csv'
   assert "'=SRP" in download.value.path().read_text()
   page.locator('#nav').get_by_text('Media Center',exact=True).click()
   expect(page.locator('#media90Cards')).to_contain_text('Недоступна зависимость')
   expect(page.locator('#media90Cards')).to_contain_text('Причина: Docker')
   page.get_by_role('combobox',name='Статус уведомлений').select_option('unread')
   page.get_by_role('button',name='Прочитано',exact=True).click()
   expect(page.locator('#media90Cards')).to_contain_text('Нет записей',timeout=8000)
   page.get_by_text('Загрузки (1, до 50)',exact=True).click()
   page.get_by_role('button',name='Пауза',exact=True).click()
   assert state['media_action']['operation']=='torrent'
   assert state['media_action']['hash']=='1'*40
   with page.expect_download() as download:page.get_by_role('button',name='CSV инцидентов').click()
   assert download.value.suggested_filename=='dashboard-incidents.csv'
   state['legacy']=True
   page.locator('#nav').get_by_text('Russian Search',exact=True).click()
   page.locator('#srp80Load').click()
   expect(page.locator('#srp80State')).to_have_text('Настройки загружены',timeout=10000)
   expect(page.locator('#srp20Fields')).to_be_visible()
   expect(page.locator('#srpAdvanced')).to_be_hidden()
   page.locator('#srp80Save').click()
   expect(page.locator('#srp80State')).to_have_text('Сохранено',timeout=10000)
   assert 'result_cache_seconds' not in requests[-1]
   assert not errors,errors
   page.screenshot(path=f'/tmp/dashboard-{width}.png',full_page=True)
   page.close()
  browser.close()
finally:server.shutdown()
