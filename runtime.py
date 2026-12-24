"""Alpha 3: finite foreground trial over an existing pair, never a business scheduler."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import time

from channel import check, response


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def plan(root, state):
    check(state['localGate'] == 'MANUAL', 'PAUSE_OR_STOP')
    return baseline(root, state)


def baseline(root, state):
    """Rebuild historical inputs even when dispatch is paused or stopped."""
    check(state.get('channel') == 'HANDSHAKE_VERIFIED' and state['home'] == str(root), '需原目录和完整双角色绑定')
    sid, mid = state['sid'], state['mid']
    scope = state['instance']+' '+state['seal']
    folder = root/'bootstrap'
    pins = {}

    def load(name):
        p = folder/name
        check(p.resolve()==p and p.is_file(), '不可信账本路径')
        raw = p.read_text(encoding='utf-8')
        pins[name] = sha(raw)
        item = json.loads(raw)
        check(all(item[k]==state[k] for k in ('instance','seal','home')), '账本错配')
        return item

    verified = load('verified.json')
    n = verified['nonce']
    pair = f'{n} {sid} {mid} {scope}'
    replies = [f'REQUEST_MAIN {n} {scope}', f'READY {sid} {n} {scope}',
               'TEST '+pair, 'ACK '+pair+' RESULT OK', 'VERIFIED '+pair]
    rows = []
    for i, reply in enumerate(replies,1):
        role, uid = ('sup',sid) if i%2 else ('main',mid)
        q,t,a = [load(f'{i:02}.{suffix}') for suffix in ('request','thread','receipt')]
        check(q['role']==role and q['challenge']==n and q['target']==(uid if i>2 else None)
              and t['thread']==a['thread']==uid and a['reply']==reply, '握手链异常')
        rows.append([role,int(q['target'] is not None)])
    return dict(version='alpha3-trial-1',instance=state['instance'],seal=state['seal'],sid=sid,mid=mid,
                ledger=sha(json.dumps(pins)),rows=rows,ac=['MAIN_COUNT','RESUME_COUNT'],
                maxCalls=7,intervalSeconds=15,scope='一次前台只读账本复算，三次唤醒；不重发、不安装服务、不执行业务')


def trial_prompt(spec, run_id, body):
    return (f'OSAS Alpha3 独立只读试验 {run_id}，不修改原目标。禁止使用工具、代理和文件。'
            '仅按本轮格式输出一行纯文本，不加说明。账本每行=[角色,是否恢复]：'
            f"{json.dumps(spec['rows'])}。MAIN_COUNT=角色为main的行数；RESUME_COUNT=第二列之和。"+body)


def supervisor_request(key, pending, previous):
    review = (f'独立复算上次交回的 {previous}，不接受则仅回复 HOLD。' if previous else '')
    prefix = ('VERIFIED '+sha(previous)+' ' if previous else '')
    choices = [prefix+f'DISPATCH {key} {ac}' for ac in pending] or [prefix+f'DONE {key}']
    options = choices
    if previous:
        value = previous.split()[-1]
        options = [x.replace(prefix,prefix+'N ',1) for x in choices]
        review += '将 N 替换为你的独立计算值。'
        choices = [x.replace(prefix,prefix+value+' ',1) for x in choices]
    return review+'你是监督者，授权内自主选择剩余一项，无剩余则结束。只选以下一行：\n'+'\n'.join(options), choices


def ack_request(decision):
    return f'你是主控，只确认此决定，下一轮再计算。原样回复：\nACK {decision}'


def result_request(decision, ac):
    return f'你是主控，计算 {ac}。用十进制整数替换 N：\nRESULT {decision} N'


def trial(root, inspect, approve, adapt=False):
    directory = root/('trial31' if adapt else 'trial')
    check(not os.path.lexists(root/'trial31'), '试验已登记，禁止重放')
    check(not os.path.lexists(directory), '试验已登记，禁止重放；请查 status')
    spec = plan(root, inspect())
    pin = sha(json.dumps(spec,sort_keys=True))
    pair = None
    if adapt:
        from transport import LocalPair, safe
        old = root/'trial'
        if os.path.lexists(old):
            check({x.name for x in old.iterdir()}=={'owner.json','plan.json','wake-1.json','01-request.json'},'前次存在在途或交回记录')
            owner=json.loads(safe(old/'owner.json').read_bytes())
            check(owner['reason']=='CLI_ERROR' and owner['calls']==1 and owner['approval']==pin and owner['state']=='RECONCILE','未核对前次失败')
        pair = LocalPair(root,spec)
        routes = pair.routes()
        pin = sha('linux-local-31:'+pin)
    if approve is None:
        return dict(mode='PREVIEW_ONLY',routes=routes if adapt else None,approval=pin,plan=spec,cost='确认后使用模型额度，可能计费；须独占两会话')
    check(approve==pin, '试验许可或输入已变化')
    exe = shutil.which('codex')
    check(exe, '未找到 codex')
    exe = str(Path(exe).absolute())
    directory.mkdir(mode=0o700)
    pending = list(spec['ac'])
    run_id = secrets.token_hex(12)
    calls = 0

    def log(name, **data):
        check(directory.resolve()==directory, '账本路径变化')
        with (directory/(name+'.json')).open('x',encoding='utf-8') as f:
            json.dump(dict(run=run_id,approval=pin,at=time.time_ns(),**data),f,ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())

    def gate():
        check(plan(root,inspect())==spec, 'BASELINE_CHANGED')

    def ask(uid, body):
        nonlocal calls
        gate()
        calls += 1
        check(calls<=spec['maxCalls'],'CALL_LIMIT')
        key = f'{calls:02}'
        prompt = trial_prompt(spec, run_id, body)
        log(key+'-request',thread=uid,prompt=prompt)
        gate()
        if pair:
            text=pair.send(exe,uid,prompt,lambda name,**v:log(key+'-'+name,**v),gate)
        else:
            p = subprocess.run([exe,'exec','--sandbox','read-only','--json','resume',uid,'-'],cwd=root,
                               input=prompt.encode(),capture_output=True,timeout=120)
            if p.returncode:
                raise ValueError('RATE_LIMITED' if b'429' in p.stderr+p.stdout else 'CLI_ERROR')
            _, text = response(p.stdout,uid,lambda t: log(key+'-thread',thread=t))
        log(key+'-reply',thread=uid,reply=text)
        gate()
        return text

    try:
        log('plan',plan=spec)
        previous = ''
        for tick in (1,2,3):
            if tick>1:
                time.sleep(spec['intervalSeconds'])
            gate()
            log(f'wake-{tick}',remaining=pending)
            key = f'{run_id}-{tick}'
            body, choices = supervisor_request(key, pending, previous)
            answer = ask(spec['sid'], body)
            check(answer in choices, 'OWNERSHIP_FAILURE' if 'OWNER' in answer else 'HOLD_OR_INVALID_DECISION')
            if previous:
                log(f'verified-{tick-1}',resultSha=sha(previous),supervisor=spec['sid'])
            if not pending:
                break
            ac = answer.split()[-1]
            decision = f"{key} {ac} {spec['mid']} {sha(pin+answer)}"
            log(f'decision-{tick}',decision=decision)
            ack = ask(spec['mid'], ack_request(decision))
            check(ack=='ACK '+decision,'STALE_OR_INVALID_ACK')
            result = ask(spec['mid'], result_request(decision, ac))
            expected = sum(role=="main" if ac=='MAIN_COUNT' else resumed for role,resumed in spec['rows'])
            check(result==f'RESULT {decision} {expected}','STALE_OR_INVALID_RESULT')
            log(f'computed-{tick}',ac=ac,expected=expected,resultSha=sha(result))
            previous = result
            pending.remove(ac)
        gate()
        if pair: pair.routes()
        outcome = dict(state='TRIAL_VERIFIED',calls=calls,checks=2,unattended='NOT_ASSESSED')
        log('complete',**outcome)
        return outcome
    except Exception as exc:
        reason = str(exc) if type(exc) is ValueError else type(exc).__name__
        log('owner',state='RECONCILE',reason=reason,calls=calls,remaining=pending,action='核对原线程和试验记录；勿重发')
        raise
