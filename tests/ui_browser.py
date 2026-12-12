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
    if path.endswith('/api/srp60'):
     if r.request.method=='POST':
      d=r.request.post_data_json;requests.append(d)
      if d.get('operation') in ('settings','save_settings'):
       state['admin']={'t':time.time()+1,'operation':d['operation'],'data':{'settings':{'translation':d.get('translation',True),'cache_hours':d.get('cache_hours',168),'result_limit':d.get('result_limit',500)}}}
     r.fulfill(json=state)
    else:r.fulfill(json={})
   page.route('**/api/**',route)
   page.on('dialog',lambda dialog:dialog.accept())
   page.goto(f'http://127.0.0.1:{server.server_port}/index.html')
   expect(page.locator('#nav')).to_be_visible()
   assert page.locator('[data-page="GitHub Actions"]').count()==0
   page.locator('#nav').get_by_text('Russian Search',exact=True).click()
   expect(page.locator('#srp80Load')).to_be_visible()
   page.locator('#srp80Load').click()
   expect(page.locator('#srp80Save')).to_be_enabled(timeout=10000)
   page.locator('#srp80Cache').fill('24')
   page.locator('#srp80Save').click()
   expect(page.locator('#srp80State')).to_have_text('Сохранено',timeout=10000)
   assert requests[-1]['cache_hours']==24
   assert not errors,errors
   page.screenshot(path=f'/tmp/dashboard-{width}.png',full_page=True)
   page.close()
  browser.close()
finally:server.shutdown()
