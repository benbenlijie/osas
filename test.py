from pathlib import Path
import json
from playwright.sync_api import sync_playwright, expect
with sync_playwright() as pw:
 b=pw.chromium.launch(args=['--no-sandbox']);t=b.new_page();t.set_default_timeout(2000);t.on('pageerror',lambda e:print('error',e));t.on('dialog',lambda d:d.accept());t.goto(Path('start.html').resolve().as_uri());
 def put(k,v): t.fill('#'+k,v)
 def dl(k):
  with t.expect_download() as d:t.click('#'+k)
  return d.value.path().read_text()
 t.click('#apply');put('source','test');t.check('#approved');t.click('#freeze');expect(t.locator('#goal')).to_be_disabled();h=t.inner_text('#seal').split()[-1];a='11111111-1111-1111-1111-111111111111';m=a.replace('1','2');
 for k,v in dict(sid=a,mid=m,progress='blocked',next='review',seen='D-00',actual=a,pin=h,eventNo='D-00',recipient=m).items():put(k,v)
 t.check('#approved');print(t.inner_text('#gate'));assert t.is_disabled('#recover');put('recipient',a);assert '重复' in t.inner_text('#gate');put('eventNo','');put('recipient','');assert '只恢复 Supervisor' in dl('recover');put('actual',m);assert t.is_disabled('#recover');t.select_option('#role','mid');assert '只恢复 主 Agent' in dl('recover');put('pin','bad');assert t.is_disabled('#recover');data=json.loads(dl('save'));assert 'GOAL.md' in dl('all');
 assert '不得只汇报' in t.input_value('#preview');assert '禁止自动调度或续派' in t.input_value('#preview')
 log=json.loads(Path('example.json').read_text());log['seal']=h
 t.set_input_files('#ledger',dict(name='events.json',mimeType='application/json',buffer=json.dumps(log).encode()));expect(t.locator('#grade')).to_contain_text('历史 S5');assert not json.loads(dl('pinfile'))['allowGuard'];put('mid',m.replace('2','5'));expect(t.locator('#grade')).to_contain_text('UNKNOWN');put('mid',m);t.check('#approved')
 def load(): t.set_input_files('#file',dict(name='project.json',mimeType='application/json',buffer=json.dumps(data).encode()))
 load();expect(t.locator('#approved')).not_to_be_checked();assert t.input_value('#mid')==m;data['project']['goal']='wrong';load();expect(t.locator('#notice')).to_contain_text('未导入');t.click('#unlock');assert not t.input_value('#sid');t.check('#approved');assert t.is_disabled('#freeze');put('version','v4');t.select_option('#sub','yes');put('ops','允许主控委派单次检查');t.check('#approved');t.click('#freeze');expect(t.locator('#goal')).to_be_disabled();t.locator('#tabs button').nth(2).click();assert t.is_disabled('#copy');
 for k,v in dict(sid=a,mid=m,cid=a.replace('1','3'),scope='AC1 只读').items():put(k,v)
 t.check('#approved');assert t.is_enabled('#copy');print('role tests OK');t.set_viewport_size({'width':375,'height':812});print(t.evaluate('document.documentElement.scrollWidth'));b.close()
