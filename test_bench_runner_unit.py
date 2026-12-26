"""Single-process acceptance for the paired runner. Real processes tested separately."""

import json
import subprocess

import pytest

from bench_runner import run_plan
from bench_plan import freeze_plan
from test_bench_plan import manifest


def test_runner_boundary(monkeypatch):
    tasks = [manifest(name) for name in ('a','b','c','d')]
    plan = freeze_plan(tasks, [0], 'test-model', 'b'*40)
    commands = {'V0': ['first'], 'V1': ['second']}
    checks = {t['id']: {'AC01': {'answer': 7}} for t in tasks}
    seen = []

    def adapter(argv, *, input, stdout, timeout, shell=False, **kwargs):
        packet = json.loads(input)
        seen.append((argv, packet))
        assert not shell and timeout == 2
        key = packet['task_id'],packet['variant']
        if key == ('b','V0'):
            raise subprocess.TimeoutExpired(argv, timeout)
        if key == ('b','V1'):
            return subprocess.CompletedProcess(argv, 2)
        if key == ('c','V0'):
            raise FileNotFoundError()
        stdout.write({('a','V1'): b'{"answer":true}', ('c','V1'): b'x',
                      ('d','V0'): b' '*65537}.get(key, b'{"answer":7}'))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(subprocess, 'run', adapter)
    report = run_plan(plan, tasks, checks, commands, 2)
    assert len(seen) == 8
    for (argv,packet), run in zip(seen,plan['runs']):
        assert argv == commands[run['variant']]
        assert packet == dict(task_id=run['task_id'], seed=0, variant=run['variant'],
                              model='test-model', goal='repair', criteria=[{'id':'AC01','text':'works'}],
                              initial_state=manifest(run['task_id'])['initial_state'], budget=run['budget'])
    assert [(r['status'],r['success']) for r in report['rows']] == [
        ('finished',True), ('finished',False), ('crash',False), ('timeout',False),
        ('crash',False), ('finished',False), ('finished',True), ('crash',False)]
    assert report['pairing']['both_fail'] == 2
    assert report['pairing']['delta'] == 0


@pytest.mark.parametrize('bad', ['checks','command','plan','timeout'])
def test_preflight(monkeypatch, bad):
    tasks = [manifest('a'),manifest('b')]
    plan = freeze_plan(tasks,[0],'test-model','b'*40)
    commands = {'V0':['first'],'V1':['second']}
    checks = {t['id']:{'AC01':{'x':1}} for t in tasks}
    if bad=='checks': checks['b']={'other':{'x':1}}
    if bad=='command': commands['V1']='not argv'
    if bad=='plan': tasks[1]['goal']='changed'
    monkeypatch.setattr(subprocess,'run',lambda *a,**kw: pytest.fail('unexpected launch'))
    with pytest.raises(ValueError):
        run_plan(plan,tasks,checks,commands,False if bad=='timeout' else 1)
