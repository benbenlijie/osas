"""Offline end-to-end: frozen browser card -> separate CLI processes -> snapshot."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from playwright.sync_api import expect, sync_playwright

BASE = Path(__file__).resolve().parent


class Launch4(unittest.TestCase):
    def test_card_resume_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            root = Path(tmp).resolve()
            browser = pw.chromium.launch()
            page = browser.new_page()
            page.set_default_timeout(4000)
            page.on('dialog',lambda d:d.accept())
            page.goto((BASE/'start.html').as_uri())
            page.click('#load4')
            page.check('#approved')
            page.click('#freeze')
            expected = json.loads((BASE/'example4.json').read_bytes())
            expect(page.locator('#seal')).to_contain_text(expected['seal'])
            with page.expect_download() as download:
                page.click('#save')
            download.value.save_as(root/'card.json')

            def cli(*args,code=0):
                proc = subprocess.run([sys.executable,'-B',BASE/'osas.py','--dir','.demo4',*args],
                                      cwd=root,capture_output=True,timeout=8)
                self.assertEqual(proc.returncode,code,proc.stderr)
                return json.loads(proc.stdout)

            def display(data):
                page.set_input_files('#snapshotFile4',dict(name='status4.json',mimeType='application/json',
                                                           buffer=json.dumps(data).encode()))

            cli('start','card.json')
            pin = cli('supervise4')['approval']
            cli('supervise4','--approve',pin,'--steps','3',code=1)
            halfway = cli('status4',code=1)
            self.assertEqual((halfway['phase'],halfway['calls']),('REVIEW',3))
            display(halfway)
            expect(page.locator('#snapshot4')).to_contain_text('CHECKPOINT')
            cli('supervise4','--approve',pin)
            result = cli('status4')
            self.assertEqual((result['state'],result['calls']),('DONE',10))
            display(result)
            expect(page.locator('#snapshot4')).to_contain_text('本地模拟 · DONE')
            expect(page.locator('#snapshot4')).to_contain_text('AC02 = 4')
            page.set_viewport_size(dict(width=375,height=812))
            self.assertEqual(page.evaluate('document.documentElement.scrollWidth'),375)
            # An independent instance is required; never add paid steps to an existing plan.
            cli('--dir','.goal4','start','card.json')
            watch = cli('--dir','.goal4','supervise4','--goal-check')
            checked = cli('--dir','.goal4','supervise4','--goal-check','--approve',watch['approval'])
            self.assertEqual(checked['calls'],11)
            display(checked)
            expect(page.locator('#snapshot4')).to_contain_text('目标三问 · 每 5 分钟')
            expect(page.locator('#snapshot4')).to_contain_text('未发现偏离')
            expect(page.locator('#snapshot4')).to_contain_text('建议（未执行）')
            self.assertEqual(page.evaluate('document.documentElement.scrollWidth'),375)
            page.check('#approved')
            for name in ('监督指令','执行心跳'):
                page.locator('#tabs button').get_by_text(name,exact=True).click()
                for question in ('当前的根本目标是什么？','当前有没有发生目标偏离的错误？','如何解决？'):
                    self.assertIn(question,page.input_value('#preview'))
            checked['goalCheck']['latest']['goal']='other'
            display(checked)
            expect(page.locator('#snapshot4')).to_contain_text('未展示')
            display(result)
            expect(page.locator('#snapshot4')).to_contain_text('本地模拟 · DONE')
            display(dict(result,seal='a'*64))
            expect(page.locator('#snapshot4')).to_contain_text('未展示')
            page.click('#reset')
            expect(page.locator('#snapshot4')).to_be_empty()
            browser.close()
