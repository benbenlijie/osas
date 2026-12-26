"""Acceptance for the pilot runner, with replaceable model processes."""

import json
import sys

import pytest

from bench_plan import freeze_plan
from bench_runner import run_plan
from test_bench_plan import manifest


def plan_for(two=False):
    manifests = [manifest('alpha')] + ([manifest('beta')] if two else [])
    plan = freeze_plan(manifests, [0], 'trial-model', 'b'*40)
    return plan, manifests, {m['id']: {'AC01': {'result': 4}} for m in manifests}


def cmd(src):
    return [sys.executable, '-I', '-c', src]


def test_both_processes_receive_only_public_packet_and_run_in_frozen_order():
    plan, manifests, checks = plan_for(two=True)
    script = '''import json,sys
p=json.load(sys.stdin)
assert set(p)=={'task_id','seed','variant','model','goal','criteria','initial_state','budget'}
assert p['criteria']==[{'id':'AC01','text':'works'}]
assert p['goal']=='repair' and p['model']=='trial-model'
assert 'private-check' not in json.dumps(p)
assert p['initial_state']['sha']=='a'*40
print(json.dumps({'result':int(sys.argv[1])}))
'''
    report = run_plan(plan, manifests, checks, {'V0': cmd(script)+['4'], 'V1': cmd(script)+['5']}, 2)
    assert [(r['task_id'], r['variant']) for r in report['rows']] == [
        ('alpha','V0'), ('alpha','V1'), ('beta','V1'), ('beta','V0')]
    assert report['pairing']['delta'] == 1
    assert report['missing'] == []


def test_process_failures_are_counted_without_retries():
    plan, manifests, checks = plan_for()
    report = run_plan(plan, manifests, checks, {'V0': cmd('import time; time.sleep(10)'),
                                               'V1': cmd('raise SystemExit(2)')}, 0.3)
    assert [(r['status'], r['success']) for r in report['rows']] == [('timeout',False), ('crash',False)]
    assert report['pairing']['both_fail'] == 1


def test_bad_candidate_is_observed_as_failed_completion():
    plan, manifests, checks = plan_for()
    report = run_plan(plan, manifests, checks, {'V0': cmd('print("not JSON")'),
                                               'V1': cmd('print("{}")')}, 2)
    assert all(r['status']=='finished' and r['false_completion'] for r in report['rows'])


@pytest.mark.parametrize('which', ['checks', 'variants', 'argv', 'timeout', 'drift'])
def test_fails_preflight_before_launching_any_process(which, tmp_path):
    plan, manifests, checks = plan_for()
    marker = tmp_path/'ran'
    action = cmd(f'from pathlib import Path; Path({str(marker)!r}).touch()')
    commands, timeout = {'V0': action, 'V1': action}, 2
    if which == 'checks': checks['alpha'] = {'bogus': {'result':4}}
    if which == 'variants': commands.pop('V1')
    if which == 'argv': commands['V1'] = 'echo invalid'
    if which == 'timeout': timeout = True
    if which == 'drift': manifests[0]['goal'] = 'different'
    with pytest.raises(ValueError):
        run_plan(plan, manifests, checks, commands, timeout)
    assert not marker.exists()
