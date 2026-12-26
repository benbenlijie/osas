"""Owner-launched, single-use Codex text pilot; never approves an OSAS ticket."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time

import engines5
from project5 import Manager


def candidate(packet, root, stats):
    model = packet['model']
    budget = packet['budget']
    minutes, calls = budget['minutes'], budget['max_calls']
    if (model != 'gpt-6.3-astra' or type(minutes) is not int or not 1 <= minutes <= 15
            or type(calls) is not int or not 8 <= calls <= 15):
        raise ValueError('outside pilot limits')
    goal = packet['goal']
    criteria = '\n'.join(ac['text'] for ac in packet['criteria'])
    limits = '最终交付仅为一个 JSON 对象，不含 Markdown 围栏或解释。'
    if packet['variant'] == 'V1':
        subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
        stats['calls'] = 1
        _, text = engines5.turn(root, 'codex', model, None, '\n'.join([goal, criteria, limits]),
                                minutes * 60, lambda: False)
        return text
    if packet['variant'] != 'V0':
        raise ValueError('unknown variant')
    manager = Manager(root)
    try:
        manager.start(dict(name='JSON pilot', goal=goal, criteria=criteria, limits=limits,
                           source=goal, supervisor='codex', main='codex', supervisorModel=model,
                           mainModel=model, strict=True, authority='auto', desktop=False,
                           consent=True, minutes=minutes, interval=15, maxCalls=calls), None)
        for _ in range(calls + 5):
            if not manager.step():
                break
        project = manager.view()['project']
        kind = (project.get('ticket') or {}).get('kind')
        stats.update(calls=project['calls'], status=project['status'], ticket=kind)
        if kind != 'final' or project['status'] != 'OWNER':
            raise RuntimeError('no reviewed candidate')
        return project['draft']
    finally:
        manager.close()


def main(directory, arm):
    os.umask(0o077)
    packet = json.load(sys.stdin)
    if arm != packet['variant']:
        raise ValueError('wrong adapter')
    root = Path(directory).resolve()
    root.mkdir(mode=0o700)
    started = time.monotonic()
    stats = {'variant': arm, 'task_id': packet['task_id']}
    try:
        text = candidate(packet, root, stats)
        (root / 'candidate.txt').write_text(text, encoding='utf-8')
        sys.stdout.buffer.write(text.encode('utf-8'))
    finally:
        stats['seconds'] = time.monotonic() - started
        (root / 'usage.json').write_text(json.dumps(stats), encoding='utf-8')


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] != '--live-codex':
        raise SystemExit('requires --live-codex NEW_PRIVATE_DIRECTORY V0|V1')
    main(sys.argv[2], sys.argv[3])
