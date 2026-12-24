"""One bounded handshake. Never schedules, retries or executes generated commands."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import time
import uuid

PERMIT = '仅限 OSAS Alpha 2 创建一对新会话和五轮只读通信测试；不执行业务、不调度。'
PERMIT4 = '仅限 OSAS Alpha 4 隔离数字复算；真实双会话握手及后续试验须分别确认，不授权业务或后台调度。'


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def response(raw, target, note):
    thread = None
    stage = 'thread.started'
    for line in raw.splitlines():
        event = json.loads(line)
        kind = event['type']
        if kind == 'thread.started' and stage == kind:
            thread = str(uuid.UUID(event['thread_id']))
            check(thread == event['thread_id'] and uuid.UUID(thread).int, '线程 UUID 无效')
            note(thread)
            check(not target or thread == target, '恢复线程不符')
            stage = 'turn.started'
        elif kind == 'turn.started' and stage == kind:
            stage = 'answer'
        elif kind == 'item.completed' and stage == 'answer':
            item = event['item']
            if item['type'] == 'reasoning':
                continue
            check(item['type']=='agent_message', '非消息活动')
            reply = item['text'].strip()
            stage = 'turn.completed'
        elif kind == 'turn.completed' and stage == kind:
            stage = 'done'
        else:
            raise ValueError('不支持的事件、工具活动或失败轮次；请核对账本')
    check(stage=='done', '轮次未完整结束')
    return thread, reply


def parse(raw, target, expected, note):
    thread, reply = response(raw, target, note)
    check(reply == expected, '回执不匹配')
    return thread


def handshake(root, meta, confirm, validate):
    scope = meta['instance']+' '+meta['seal']
    check(confirm == meta['instance'], '请确认本次实例编号')
    exe = shutil.which('codex')
    check(exe, '未找到 codex')
    exe = str(Path(exe).absolute())
    for flags, words in [([], ['--sandbox','read-only','--json']), (['resume'], ['SESSION_ID','--json'])]:
        help_run = subprocess.run([exe,'exec',*flags,'--help'],cwd=root,capture_output=True,timeout=8)
        check(not help_run.returncode and all(w.encode() in help_run.stdout for w in words), 'CLI 能力不足，未创建会话')
    validate({})
    folder = root/'bootstrap'
    folder.mkdir(mode=0o700)  # retained even on timeout: never start a second pair
    roles = {}
    nonce = secrets.token_hex(16)

    def save(name, **fields):
        with (folder/name).open('x',encoding='utf-8') as f:
            json.dump(dict(**meta,at=time.time_ns(),**fields),f)
            f.flush()
            os.fsync(f.fileno())

    def turn(step, role, request, expected):
        validate(roles)
        target = roles.get(role)
        prompt = (f'OSAS 3.2 角色 {role}，实例及目标摘要 {scope}。仅一次通信测试，非业务授权。'
                  '禁止使用任何工具、调用代理、读写文件、调度或开展业务。后续业务须另核 GOAL 和授权。'
                  f'{request} 若一致仅原样回复下一行，不加格式；否则回复 HOLD。\n{expected}')
        cmd = [exe,'exec','--sandbox','read-only','--json']
        if target:
            cmd.extend(['resume',target])
        save(step+'.request',role=role,target=target,challenge=nonce,
             promptSha=hashlib.sha256(prompt.encode()).hexdigest())
        proc = subprocess.run(cmd+['-'],cwd=root,input=prompt.encode(),capture_output=True,timeout=120)
        if proc.returncode:
            save(step+'.failure',exit=proc.returncode,reason='RATE_LIMITED' if b'429' in proc.stderr+proc.stdout else 'CLI_ERROR')
            raise ValueError('CLI 失败，保留现场，不自动重试')
        uid = parse(proc.stdout,target,expected,lambda t:save(step+'.thread',thread=t))
        validate(roles)
        if not target:
            check(uid not in roles.values(), '两个角色使用相同线程')
            with (root/(role+'.json')).open('x',encoding='utf-8') as f:
                json.dump(dict(**meta,role=role,id=uid),f)
            roles[role] = uid
        save(step+'.receipt',thread=uid,reply=expected)
        return expected

    try:
        request = turn('01','sup','你是唯一 Supervisor。由启动器代建主控一次，确认请求。',f'REQUEST_MAIN {nonce} {scope}')
        sid = roles['sup']
        ready = turn('02','main',f'你是唯一主控。监督 {sid} 请求：{request}。确认接入。',f'READY {sid} {nonce} {scope}')
        mid = roles['main']
        pair = f'{nonce} {sid} {mid} {scope}'
        probe = turn('03','sup',f'主控 {mid} 回传 {ready}。核对并发起挑战。',f'TEST {pair}')
        echo = turn('04','main',f'原监督挑战：{probe}。核对后确认。',f'ACK {pair} RESULT OK')
        turn('05','sup',f'主控回声：{echo}。核对前次挑战，结束测试。',f'VERIFIED {pair}')
        validate(roles)
        save('verified.json',sid=sid,mid=mid,nonce=nonce)
    except Exception:
        save('reconcile.json',completed=len(list(folder.glob('*.receipt'))))
        raise
