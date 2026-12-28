"""Two-file development pilot with a separate offline scoring pass."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import engines5
from bench_engineering_cases import CASES
from project5 import Manager
from workspace8 import run_snapshot

MODEL = 'gpt-6.3-astra'
LIMITS = '仅修改两个实现文件，不改 test_public.py，不新增文件。仅用 Python 标准库；固定测试只选 test_public.py。'


def check(files, test):
    return run_snapshot(files | {'test_public.py': test}, ['test_public.py'], profiles=['pytest'])


def setup(path, case):
    path.mkdir(mode=0o700)
    for name, text in (case['files'] | {'test_public.py': case['public']}).items():
        (path / name).write_text(text)
    for args in (['init', '-q', '-b', 'main'], ['add', '--', *case['files'], 'test_public.py'],
                 ['commit', '-qm', 'Freeze public fixture']):
        subprocess.run(['git', *args], cwd=path, check=True)


def supervised(root, case, stats):
    state = root / 'state'
    state.mkdir(mode=0o700)
    manager = Manager(state)
    try:
        info = manager.select_repo(str(root / 'repo'))
        if info['blocked']:
            raise ValueError(info['blocked'])
        form = dict(name='Engineering pilot', goal=case['goal'], criteria=case['spec'],
                    source=case['spec'], limits=LIMITS, supervisor='codex', main='codex',
                    supervisorModel=MODEL, mainModel=MODEL, strict=True, authority='auto',
                    consent=True, desktop=False, share=True, treeWrite=True, continuous=True,
                    autoRecover=True, autoRework=True, maxCalls=20, minutes=20, interval=15,
                    requestMinutes=20, repository={'token': info['token'], 'limit': 2},
                    allowCreate=False, allowDocs=False, allowMove=False, allowDelete=False,
                    allowMerge=False, target='', historyPack='', paced=False)
        manager.start(form, None)
        for _ in range(60):
            if not manager.step():
                break
        project = manager.view()['project']
        kind = (project.get('ticket') or {}).get('kind')
        stats.update(ticket=kind, status=project['status'])
        if kind == 'execute' and project['status'] == 'OWNER':
            return project['draft']
    finally:
        if manager.active:
            stats['calls'] = manager.projects[manager.active]['calls']
        manager.close()


def direct(root, case, stats, deadline):
    prompt = '\n'.join([case['goal'], case['spec'], LIMITS,
                        '仅回 JSON 对象，键为两个实现文件名，值是完整源码字符串。系统会隔离执行公开测试，失败可返工。',
                        json.dumps(case['files'] | {'test_public.py': case['public']})])
    sid = None
    for _ in range(20):
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError
        stats['calls'] += 1
        sid, raw = engines5.turn(root / 'repo', 'codex', MODEL, sid, prompt, left, lambda: False)
        try:
            files = json.loads(raw)
        except ValueError:
            files = None
        if valid(case, files):
            if check(files, case['public']) == 'PASS':
                return files
            prompt = '公开测试未通过。修复后按原格式返回两个文件。'
        else:
            prompt = '格式不符。请只返回两个实现文件的 JSON 对象，值为完整源码。'


def valid(case, files):
    return (isinstance(files, dict) and files.keys() == case['files'].keys()
            and all(isinstance(v, str) and len(v.encode()) <= 131072 for v in files.values()))


def preflight():
    for case in CASES.values():
        for test in ('public', 'hidden'):
            if check(case['files'], case[test]) != 'FAIL' or check(case['reference'], case[test]) != 'PASS':
                raise RuntimeError('invalid fixture')
        if len(case['spec']) > 300:
            raise ValueError('oversized criterion')


def trial(root, key, arm):
    root.mkdir(mode=0o700)
    case = CASES[key]
    setup(root / 'repo', case)
    stats = dict(task=key, arm=arm, calls=0, success=False)
    started = time.monotonic()
    try:
        files = (supervised(root, case, stats) if arm == 'V0'
                 else direct(root, case, stats, started + 1200))
        stats['seconds'] = time.monotonic() - started
        if valid(case, files):
            data = json.dumps(files, sort_keys=True).encode()
            (root / 'candidate.json').write_bytes(data)
            stats['sha256'] = hashlib.sha256(data).hexdigest()
            for test in ('public','hidden'):
                stats[test] = check(files, case[test])
            stats['success'] = (stats['seconds'] <= 1200 and stats['calls'] <= 20
                                and stats['public'] == stats['hidden'] == 'PASS')
    except Exception as exc:
        stats['error'] = type(exc).__name__
        stats.setdefault('seconds', time.monotonic() - started)
        if not stats['calls']:
            raise
    finally:
        (root / 'stats.json').write_text(json.dumps(stats))
        print(stats, flush=True)


if __name__ == '__main__':
    os.umask(0o077)
    preflight()
    if len(sys.argv) == 3 and sys.argv[1] == '--live':
        base = Path(sys.argv[2]).resolve()
        base.mkdir(mode=0o700)
        order = [('orders','V0'), ('orders','V1'), ('batches','V1'), ('batches','V0')]
        plan = dict(order=order, model=MODEL, calls=20, seconds=1200,
                    fixtures=hashlib.sha256(json.dumps(CASES, sort_keys=True).encode()).hexdigest())
        (base / 'plan.json').write_text(json.dumps(plan))
        for task, arm in order:
            trial(base / f'{task}-{arm}', task, arm)
