"""Browser export -> isolated CLI lifecycle -> synthetic event replay."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent


class Bootstrap(unittest.TestCase):
    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
            root = Path(folder).resolve()
            browser = pw.chromium.launch(args=['--no-sandbox'])
            page = browser.new_page()
            page.on('dialog',lambda dialog:dialog.accept())
            page.goto((BASE/'start.html').as_uri())
            page.click('#apply')
            page.fill('#source','只读测试样例 🧪')
            page.check('#approved')
            page.click('#freeze')
            with page.expect_download() as download:
                page.click('#save')
            download.value.save_as(root/'project.json')
            page.click('#unlock')
            page.fill('#version','v2')
            page.click('#permit')
            page.check('#approved')
            page.click('#freeze')
            with page.expect_download() as second:
                page.click('#save')
            second.value.save_as(root/'auto.json')
            browser.close()

            def cli(*args, code=0):
                r = subprocess.run([sys.executable,'-B',BASE/'osas.py',*args],cwd=root,capture_output=True)
                self.assertEqual(r.returncode,code,r.stderr.decode())
                if code!=2:
                    return json.loads(r.stdout)

            if os.name=='posix':
                fake=root/'codex'
                fake.write_text(r'''#!/usr/bin/env python3
import sys,json
from pathlib import Path
if '--help' in sys.argv:
    print('SESSION_ID --json read-only --sandbox')
    sys.exit(0)
ids=['11111111-1111-4111-8111-111111111111','22222222-2222-4222-8222-222222222222']
uid=sys.argv[-2] if 'resume' in sys.argv else ids[int(Path('sup.json').exists())]
answer=sys.stdin.read().splitlines()[-1]
for e in [dict(type='thread.started',thread_id=uid),dict(type='turn.started'),dict(type='item.completed',item=dict(type='agent_message',text=answer)),dict(type='turn.completed')]:
    print(json.dumps(e))
''')
                fake.write_text(fake.read_text().replace('/usr/bin/env python3',sys.executable))
                fake.chmod(0o700)
                opts=['--dir','auto-run']
                plan=cli(*opts,'start','auto.json')
                self.assertEqual(cli(*opts,'bootstrap')['plan'],'PREVIEW_ONLY')
                from unittest.mock import patch
                with patch.dict(os.environ,{'PATH':str(root)}):
                    self.assertEqual(cli(*opts,'bootstrap','--confirm',plan['instance'])['channel'],'HANDSHAKE_VERIFIED')
                self.assertEqual(cli(*opts,'status')['online'],'UNKNOWN')

            data=json.loads((root/'project.json').read_bytes())
            def put(name,obj):
                (root/name).write_text(json.dumps(obj),encoding='utf-8')
            cli('doctor')
            put('bad',dict(data,seal='x'))
            cli('start','bad',code=2)
            events=json.loads((BASE/'example.json').read_bytes())
            sid,mid=events['sid'],events['mid']
            put('bad',dict(data,runtime={'sid':sid}))
            cli('start','bad',code=2)
            info=cli('start','project.json')
            cli('start','project.json',code=2)
            cli('bind','main',mid,code=2)
            cli('bind','sup',sid)
            cli('bind','main',sid,code=2)
            cli('bind','main',mid)
            cli('bind','sup',mid,code=2)
            cli('pause')
            cli('probe',code=2)
            cli('resume')
            msg=cli('probe')['toSupervisor']
            cli('probe',code=2)
            put('wrong','D-05')
            cli('check-echo','wrong',code=2)
            (root/'reply').write_text(msg.split('仅回复一行：')[1],encoding='utf-8')
            self.assertEqual(cli('check-echo','reply')['echo'],'TEXT_MATCH_ONLY')
            cli('check-echo','reply',code=2)
            events['seal']=info['seal']
            put('log',events)
            cli('verify','log',code=2)
            events['instance']=info['instance']
            put('log',events)
            self.assertTrue(cli('verify','log')['history']['historyPass'])
            events['events'].pop()
            put('log',events)
            self.assertFalse(cli('verify','log',code=1)['history']['historyPass'])
            self.assertEqual(cli('status')['online'],'UNKNOWN')
            (root/'.osas/GOAL.md').write_text('changed')
            cli('status',code=2)
