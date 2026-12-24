"""Read-only reconciliation of a local trial31, including interrupted prefixes."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys

from channel import check
import osas
from runtime import baseline, sha, trial_prompt, supervisor_request, ack_request, result_request
from transport import history, read_sql, restricted, safe


def stamp_ms(value):
    """Codex timestamps are UTC with millisecond precision, unlike ledger ns."""
    check(value.endswith('Z'), 'INVALID_TIME')
    delta = datetime.fromisoformat(value[:-1]+'+00:00') - datetime(1970,1,1,tzinfo=timezone.utc)
    return (delta.days*86400 + delta.seconds)*1000 + delta.microseconds//1000


def original_turns(home, root, sid, mid, *, max_turns=12):
    threads = read_sql(home/'state_5.sqlite',
                       'select id, rollout_path, sandbox_policy from threads where cwd=?', (str(root),))
    check(len(threads)==2 and {r[0] for r in threads}=={sid,mid}, 'PAIR_CHANGED')
    turns = []
    for uid, file, policy in threads:
        path = Path(file)
        check(path.is_relative_to(home/'sessions') and restricted(json.loads(policy)), 'UNSAFE_PROFILE')
        for t in history(path,uid,root):
            t['thread'] = uid
            turns.append(t)
    check(5 <= len(turns) <= max_turns and len({t['id'] for t in turns})==len(turns), 'TURN_COUNT')

    turns.sort(key=lambda t:stamp_ms(t['start']))
    for i,t in enumerate(turns):
        check(osas.identity(t['id'])==t['id'] and t['readonly'], 'INVALID_TURN_CONTEXT')
        if t['done']:
            check(stamp_ms(t['start']) <= stamp_ms(t['end']), 'INVALID_TIME')
        if i:
            prev = turns[i-1]
            check(prev['done'] and stamp_ms(prev['end']) <= stamp_ms(t['start']), 'OVERLAP')
    for i,t in enumerate(turns[:5],1):
        folder = root/'bootstrap'
        req = json.loads(safe(folder/f'{i:02}.request').read_bytes())
        receipt = json.loads(safe(folder/f'{i:02}.receipt').read_bytes())
        inputs = [s for s in t['inputs'] if s.startswith('OSAS 3.2 ')]
        check(t['done'] and t['thread']==receipt['thread'] and t['reply']==receipt['reply']
              and len(inputs)==1 and sha(inputs[0])==req['promptSha'], 'BOOTSTRAP_MISMATCH')
    return turns


class Incomplete(Exception):
    """A missing suffix is not a pass, but can still be explained."""


def reconcile(root, state):
    spec = baseline(root,state)
    pin = sha('linux-local-31:'+sha(json.dumps(spec,sort_keys=True)))
    folder = root/'trial31'
    check(folder.resolve()==folder and folder.is_dir(), 'NO_TRIAL31')
    records = {}
    for file in folder.iterdir():
        check(file.suffix=='.json', 'UNEXPECTED_FILE')
        records[file.stem] = json.loads(safe(file).read_bytes())
    check('plan' in records, 'NO_PLAN')
    run = records['plan']['run']
    check(re.fullmatch('[0-9a-f]{24}',run), 'INVALID_RUN')
    for row in records.values():
        check(row['run']==run and row['approval']==pin and type(row['at']) is int, 'LEDGER_BINDING')
    owner = records.pop('owner',None)
    last_at = 0

    def take(name, **expected):
        nonlocal last_at
        if name not in records:
            raise Incomplete(name)
        row = records.pop(name)
        check(row['at'] >= last_at and all(type(row[k]) is type(v) and row[k]==v
                                          for k,v in expected.items()), 'MISMATCH: '+name)
        last_at = row['at']
        return row

    take('plan',plan=spec)
    sid, mid = spec['sid'], spec['mid']
    home = Path(os.environ.get('CODEX_HOME', Path.home()/'.codex'))
    turns = original_turns(home,root,sid,mid)
    check(stamp_ms(turns[4]['end']) <= last_at//1_000_000, 'PLAN_BEFORE_HANDSHAKE')
    queue = read_sql(home/'queue_1.sqlite',
                     'select id, thread_id from queued_items where thread_id in (?,?)', (sid,mid))
    counts = {'MAIN_COUNT':sum(t['thread']==mid for t in turns[:5]),
              'RESUME_COUNT':5-len({t['thread'] for t in turns[:5]})}
    actual = turns[5:]
    rows = []
    queue_ids = set()
    report = dict(run=run, verdict='RECONCILE', observation='NO_REQUEST', requests=0,
                  matchedReplies=0, localGate=state['localGate'], autoDispatch=False,
                  unattended='NOT_ASSESSED', nextStep='只读核对原线程和账本，禁止重发或重新启动')

    def match(uid, body):
        i = len(rows)
        key = f'{i+1:02}'
        prompt = trial_prompt(spec,run,body)
        take(key+'-request',thread=uid,prompt=prompt)
        report.update(requests=i+1,observation='DELIVERY_UNKNOWN')
        t = actual[i] if i<len(actual) else None
        if t:
            check(t['thread']==uid and t['inputs']==[prompt], 'INPUT_MISMATCH')
            check(key+'-route' in records, 'MISSING_ROUTE')
            if t['done']:
                check(t['reply'], 'EMPTY_REPLY')
            report['observation'] = 'TURN_REPLIED' if t['done'] else 'TURN_ACTIVE'
        route = take(key+'-route',thread=uid)['route']
        check(route in ('queue','exec'), 'INVALID_ROUTE')
        if t:
            check(last_at//1_000_000 <= stamp_ms(t['start']), 'TURN_BEFORE_ROUTE')
        evidence = dict(route=route)
        if route=='queue':
            queued = take(key+'-queued',thread=uid)
            qid = queued['queueId']
            check(osas.identity(qid)==qid and qid not in queue_ids and type(queued['warning']) is bool,
                  'INVALID_QUEUE_RECEIPT')
            queue_ids.add(qid)
            evidence.update(queueId=qid,stderrPresent=queued['warning'])
            if not t:
                if queue==[(qid,uid)]:
                    report['observation'] = 'QUEUED_PENDING'
                else:
                    report['observation'] = 'QUEUED_UNCONFIRMED'
        if not t or not t['done']:
            raise Incomplete(key+'-thread')
        take(key+'-thread',thread=uid,turn=t['id'])
        check(stamp_ms(t['end']) <= last_at//1_000_000, 'PREMATURE_RECEIPT')
        take(key+'-reply',thread=uid,reply=t['reply'])
        rows.append(dict(thread=uid,id=t['id'],start=t['start'],sandbox='read-only',
                         end=t['end'],reply=t['reply'],**evidence))
        report['matchedReplies'] = len(rows)
        return t['reply']

    previous = prefix = ''
    try:
        for tick in (1,2,3):
            take(f'wake-{tick}',remaining=list(counts))
            tag = f'{run}-{tick}'
            body, _ = supervisor_request(tag,list(counts),previous)
            answer = match(sid,body)
            if counts:
                check(answer in [prefix+f'DISPATCH {tag} {ac}' for ac in counts], 'INVALID_DISPATCH')
            else:
                check(answer==prefix+f'DONE {tag}', 'INVALID_FINAL')
            if previous:
                take(f'verified-{tick-1}',resultSha=sha(previous),supervisor=sid)
            if not counts:
                break
            ac = answer.split()[-1]
            value = counts.pop(ac)
            decision = f'{tag} {ac} {mid} {sha(pin+answer)}'
            take(f'decision-{tick}',decision=decision)
            check(match(mid,ack_request(decision))=='ACK '+decision, 'INVALID_ACK')
            previous = match(mid,result_request(decision,ac))
            check(previous==f'RESULT {decision} {value}', 'INVALID_RESULT')
            take(f'computed-{tick}',ac=ac,expected=value,resultSha=sha(previous))
            prefix = f'VERIFIED {sha(previous)} {value} '
        take('complete',state='TRIAL_VERIFIED',calls=7,checks=2,unattended='NOT_ASSESSED')
    except Incomplete as gap:
        report['missing'] = str(gap)
        calls = report['requests']
        failure = f'{calls:02}-failure'
        if failure in records and calls>len(rows):
            take(failure)
        if owner is not None:
            check(owner['state']=='RECONCILE' and owner['calls']==calls and owner['at']>=last_at, 'OWNER_MISMATCH')
    else:
        check(owner is None and len(rows)==7, 'CONFLICTING_COMPLETION')
        report.update(verdict='TRIAL_VERIFIED',observation='COMPLETE',nextStep='仅前台试验通过，禁止重放；未验收无人值守')
    check(not records and len(actual)<=report['requests'], 'LEDGER_GAP_OR_EXTRA_TURN')
    check(not queue or report['observation']=='QUEUED_PENDING', 'QUEUE_CONFLICT')
    return report, dict(run=run,approval=pin,turns=rows,verdict=report['verdict'],unattended='NOT_ASSESSED')


def audit(root):
    state = osas.run(argparse.Namespace(command='status',dir=str(root)))
    report, detail = reconcile(root,state)
    check(report['verdict']=='TRIAL_VERIFIED', 'INCOMPLETE: '+report['observation'])
    return detail


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    try:
        print(json.dumps(audit(parser.parse_args().root),indent=2))
    except (OSError,ValueError,KeyError,TypeError,AttributeError) as exc:
        print('拒绝或无法核实：',exc,file=sys.stderr)
        sys.exit(2)
