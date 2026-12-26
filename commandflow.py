"""Freeze Main command requests and resolve single-use Owner decisions."""

import json
import math
import re

import commandgate
from supervise4 import digest


def _timestamp(value):
    if type(value) not in (int, float) or value < 0:
        raise ValueError('invalid command timestamp')
    try:
        if not math.isfinite(value):
            raise ValueError('non-finite command timestamp')
    except OverflowError as exc:
        raise ValueError('command timestamp out of range') from exc
    return value


def _policy(s):
    if type(s) is not dict or type(s.get('config')) is not dict:
        raise ValueError('invalid command state')
    config = s['config']
    if 'seal' in s and digest(config) != s['seal']:
        raise ValueError('configuration seal mismatch')
    policy = commandgate.verify_policy(config.get('commandPolicy'))
    if not policy['enabled']:
        raise ValueError('command tool disabled')
    if type(s.get('events')) is not list:
        raise ValueError('invalid event log')
    return policy


def _validate_call(policy, used, call):
    return commandgate.validate_call(
        policy, {'role': 'main', 'phase': 'WORK', 'used': used}, call
    )


def _question(policy, req):
    argv = json.dumps(req['argv'], ensure_ascii=False)
    cwd = req['cwd'] or '/'
    network = '允许' if policy['network'] else '禁止'
    return (
        '此命令需 Owner 单独批准。批准后仅在只读快照沙箱中执行一次。\n'
        f'argv：{argv}\n工作目录：{cwd}\n时限：{req["seconds"]} 秒\n网络：{network}'
    )


def begin(s, tag, call, files, *, now):
    import project5

    policy = _policy(s)
    if type(tag) is not str or not tag.strip():
        raise ValueError('missing command tag')
    if (
        s.get('status') not in ('RUNNING', 'PAUSED')
        or s.get('phase') != 'WORK'
        or s.get('commandPending') is not None
        or s.get('ticket') is not None
        or 'commandClaim' in s
        or type(s['config'].get('desktop')) is not bool
    ):
        raise ValueError('command request unavailable')
    deadline = _timestamp(s.get('deadline'))
    if _timestamp(now) >= deadline:
        raise ValueError('project deadline reached')
    req = _validate_call(policy, s.get('commandUsed', 0), call)
    snapshot_sha = commandgate.snapshot_digest(files)
    expires = min(deadline, now + project5.APPROVAL_SECONDS)
    if expires <= now:
        raise ValueError('invalid approval window')
    pending = dict(tag=tag, request=req, snapshotSha=snapshot_sha, requestedAt=now)
    command_sha = digest(pending)
    question = _question(policy, req)

    project5.ask(s, 'command', question)
    s['ticket'].update(issuedAt=now, expiresAt=expires, commandSha=command_sha)
    s['commandPending'] = pending
    project5.log(s, 'command', '已冻结命令请求，等待 Owner 单独批准：' + req['requestSha'])
    return pending


def _check_ticket(s, ticket, now, approval_seconds):
    t = s.get('ticket')
    pending = s.get('commandPending')
    if (
        s.get('status') != 'OWNER'
        or s.get('phase') != 'WORK'
        or s.get('pending') is not None
        or s.get('result') is not None
        or 'commandClaim' in s
        or type(t) is not dict
        or t.get('kind') != 'command'
        or type(ticket) is not str
        or not ticket
        or t.get('id') != ticket
        or type(t.get('question')) is not str
        or type(pending) is not dict
        or set(pending) != {'tag', 'request', 'snapshotSha', 'requestedAt'}
        or type(pending['tag']) is not str
        or not pending['tag'].strip()
        or type(pending['request']) is not dict
        or set(pending['request']) != {'argv', 'cwd', 'seconds', 'requestSha'}
        or type(pending['snapshotSha']) is not str
        or not re.fullmatch('[0-9a-f]{64}', pending['snapshotSha'])
    ):
        raise ValueError('invalid or already claimed command ticket')
    issued = _timestamp(t.get('issuedAt'))
    expires = _timestamp(t.get('expiresAt'))
    deadline = _timestamp(s.get('deadline'))
    if (
        _timestamp(pending['requestedAt']) != issued
        or not issued <= _timestamp(now) < expires
        or expires != min(deadline, issued + approval_seconds)
        or t.get('commandSha') != digest(pending)
    ):
        raise ValueError('expired or altered command ticket')
    for key in ('activeTools', 'decisions', 'commandResults'):
        if key in s and type(s[key]) is not list:
            raise ValueError('invalid command history')
    return t, pending


def _check_receipt(receipt, job, execution_ticket, policy_sha, snapshot_sha, req):
    if (
        type(receipt) is not dict
        or receipt.get('job') != job
        or receipt.get('ticket') != execution_ticket
        or receipt.get('policySha') != policy_sha
        or receipt.get('snapshotSha') != snapshot_sha
        or receipt.get('requestSha') != req['requestSha']
        or receipt.get('status') not in ('finished', 'failed', 'timeout', 'unavailable')
        or type(receipt.get('receiptSha')) is not str
        or not re.fullmatch('[0-9a-f]{64}', receipt['receiptSha'])
        or 'exitCode' not in receipt
        or (receipt['exitCode'] is not None and type(receipt['exitCode']) is not int)
        or type(receipt.get('timedOut')) is not bool
        or type(receipt.get('stdout')) is not str
        or type(receipt.get('stderr')) is not str
        or type(receipt.get('truncated')) is not bool
    ):
        raise ValueError('invalid command receipt')


def control(s, action, ticket, files=None, *, now, commit=None):
    import project5

    if type(action) is not str or action not in ('command', 'deny'):
        raise ValueError('unsupported command decision')
    policy = _policy(s)
    t, pending = _check_ticket(s, ticket, now, project5.APPROVAL_SECONDS)
    req = pending['request']
    snapshot_sha = pending['snapshotSha']
    if t['question'] != _question(policy, req):
        raise ValueError('command question mismatch')

    if action == 'command':
        used = s.get('commandUsed', 0)
        if type(used) is not int or not 0 <= used < policy['max_calls']:
            raise ValueError('command budget exhausted')
        call = dict(tool='run_command', argv=req['argv'], cwd=req['cwd'], seconds=req['seconds'])
        checked = _validate_call(policy, used, call)
        if checked != req:
            raise ValueError('frozen command mismatch')
        if type(files) is not dict:
            raise ValueError('missing command snapshot')
        files = files.copy()
        if commandgate.snapshot_digest(files) != snapshot_sha:
            raise ValueError('command snapshot changed')
        job = s.get('id')
        if type(job) is not str or not re.fullmatch('[0-9a-f]{24}', job):
            raise ValueError('invalid command job')

        # A saved claim blocks both decisions even if execution never returns.
        # Keep the Owner ticket in place until a bound receipt is available.
        s['commandClaim'] = dict(
            ticket=ticket, requestSha=checked['requestSha'], snapshotSha=snapshot_sha, claimedAt=now
        )
        if callable(commit):
            commit(s)
        approval = commandgate.issue_approval(policy, job, snapshot_sha, checked, now=now)
        execution_ticket = approval['ticket']
        receipt = commandgate.run_approved(
            policy, job, files, checked, approval, now=now, consumed=False
        )
        _check_receipt(receipt, job, execution_ticket, policy['policySha'], snapshot_sha, req)
        outcome = {key: receipt[key] for key in ('status', 'exitCode', 'timedOut', 'receiptSha')}
        output = {key: receipt[key] for key in ('stdout', 'stderr', 'truncated')}
        answer = '仅批准执行当前命令一次'
        kind = 'command'
    else:
        outcome = dict(status='denied', exitCode=None, timedOut=False)
        output = dict(stdout='', stderr='', truncated=False)
        answer = 'Owner 拒绝执行'
        kind = 'decision'

    binding = dict(requestSha=req['requestSha'], argv=req['argv'], cwd=req['cwd'])
    row = dict(
        tag=pending['tag'], tool='run_command', at=now, seconds=req['seconds'],
        sha=req['requestSha'], **binding, **outcome
    )
    result = {**outcome, **output, **binding}
    if action == 'command':
        s['commandUsed'] = used + 1
        s.setdefault('commandResults', []).append(receipt)
        del s['commandClaim']
    del s['commandPending']
    s.update(status='RUNNING', ticket=None, notification='')
    s.setdefault('activeTools', []).append(row)
    s['toolResults'] = [dict(tool='run_command', path=None, result=result)]
    s.setdefault('decisions', []).append(dict(kind='command', question=t['question'], answer=answer))
    project5.log(s, kind, answer + ' · ' + outcome['status'] + ' · ' + req['requestSha'])
    return row
