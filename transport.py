"""Local Linux Codex adapter. No database writes, no retries, no forced unlock."""
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import time
from contextlib import closing
from pathlib import Path
from channel import check, response


def safe(p):
    check(p.is_absolute() and p.resolve()==p and p.is_file(), 'UNKNOWN_LOCAL_PATH')
    return p


def locked(file):
    import fcntl
    with safe(file).open('rb') as stream:
        try:
            fcntl.flock(stream,fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def restricted(policy):
    fs = policy.get('file_system',{})
    return (policy.get('type')=='managed' and policy.get('network')=='restricted'
            and fs.get('type')=='restricted' and bool(fs.get('entries'))
            and all(e['access']=='read' for e in fs['entries']))


def history(file, uid, root):
    turns = []
    with safe(file).open('rb') as stream:
        meta = json.loads(stream.readline())['payload']
        check(meta['id']==uid and meta['cwd']==str(root),'WRONG_THREAD')
        for raw in stream:
            check(raw.endswith(b'\n'),'PARTIAL_EVENT')
            a = json.loads(raw)
            d = a['payload']
            k = d.get('type')
            if k=='thread_settings_applied':
                settings=d['thread_settings']
                check(settings['cwd']==str(root) and restricted(settings['permission_profile']),'SETTINGS_CHANGED')
            if k in ('function_call','custom_tool_call','web_search_call','turn_aborted'):
                raise ValueError('TOOL_OR_ABORT')
            if k=='task_started':
                check(not turns or turns[-1]['done'],'OVERLAP')
                t=dict(id=d['turn_id'],done=False,inputs=[],readonly=False,start=a['timestamp'])
                turns.append(t)
            elif not turns:
                check(k!='task_complete' and a['type']!='turn_context' and d.get('role')!='user','TURN_MISMATCH')
                continue
            elif a['type']=='turn_context':
                check(not t['done'] and d['turn_id']==t['id'] and d['cwd']==str(root) and d['sandbox_policy']['type']=='read-only','NOT_READ_ONLY')
                t['readonly']=True
            elif d.get('role')=='user':
                check(not t['done'],'TURN_MISMATCH')
                t['inputs'].extend(x.get('text','') for x in d['content'])
            elif k=='task_complete':
                check(t['id']==d['turn_id'] and not t['done'],'TURN_MISMATCH')
                check(not d.get('error'),'RATE_LIMITED' if '429' in str(d.get('error')) else 'TURN_ERROR')
                t.update(done=True,reply=(d.get('last_agent_message') or '').strip(),end=a['timestamp'])
    return turns


def read_sql(file, query, args):
    uri = safe(file).as_uri()+'?mode=ro'
    try:
        with closing(sqlite3.connect(uri,uri=True,timeout=2)) as db:
            return db.execute(query,args).fetchall()
    except sqlite3.Error as exc:
        raise ValueError('LOCAL_STATE_UNKNOWN') from exc


def cli(cmd,root,log,stdin=None):
    try:
        p=subprocess.run(cmd,cwd=root,input=stdin,capture_output=True,timeout=120)
    except subprocess.TimeoutExpired:
        log('failure',reason='TIMEOUT_UNKNOWN')
        raise
    if p.returncode:
        body=(p.stderr+p.stdout).lower()
        reason=next((v for k,v in [(b'429','RATE_LIMITED'),(b'active writer','WRITER_BUSY'),
                      (b'not found','NOT_FOUND'),(b'permission denied','ACCESS_DENIED')] if k in body),'CLI_ERROR')
        log('failure',reason=reason,exit=p.returncode,stderrSha=hashlib.sha256(p.stderr).hexdigest())
        raise ValueError(reason)
    return p


class LocalPair:
    def __init__(self, root, spec):
        self.root=root
        self.home=Path(os.environ.get('CODEX_HOME',Path.home()/'.codex'))
        self.ids=(spec['sid'],spec['mid'])
        self.seen={u:[] for u in self.ids}
        for i in range(1,6):
            u=self.ids[(i-1)%2]
            folder=root/'bootstrap'
            req=json.loads(safe(folder/f'{i:02}.request').read_bytes())
            receipt=json.loads(safe(folder/f'{i:02}.receipt').read_bytes())
            t=self.turns(u)[len(self.seen[u])]
            inputs=[x for x in t['inputs'] if x.startswith('OSAS 3.2 ')]
            check(t['done'] and t['readonly'] and len(inputs)==1 and hashlib.sha256(inputs[0].encode()).hexdigest()==req['promptSha'] and t['reply']==receipt['reply'],'BOOTSTRAP_MISMATCH')
            self.seen[u].append(t['id'])

    def sql(self,file,query,args):
        return read_sql(self.home/file,query,args)

    def turns(self,uid):
        rows=self.sql('state_5.sqlite','select id,rollout_path,sandbox_policy from threads where cwd=? and archived=0',(str(self.root),))
        check(len(rows)==2 and {r[0] for r in rows}==set(self.ids),'PAIR_CHANGED')
        _,file,policy=next(r for r in rows if r[0]==uid)
        check(restricted(json.loads(policy)) and Path(file).is_relative_to(self.home/'sessions'),'UNSAFE_PROFILE')
        return history(Path(file),uid,self.root)

    def routes(self):
        check(not self.sql('sqlite/codex.db',"select id from automations where status='ACTIVE' and target_thread_id in (?,?)",self.ids),'SCHEDULE_CONFLICT')
        check(not self.sql('queue_1.sqlite','select id from queued_items where thread_id in (?,?)',self.ids),'PENDING_QUEUE')
        out={}
        for uid in self.ids:
            ts=self.turns(uid)
            check(all(t['done'] for t in ts),'ACTIVE_TURN')
            check([t['id'] for t in ts]==self.seen[uid],'EXTERNAL_TURN')
            out[uid]='queue' if locked(self.home/'thread-writer-locks'/(uid+'.lock')) else 'exec'
        return out

    def send(self,exe,uid,prompt,log,gate):
        route=self.routes()[uid]
        log('route',route=route,thread=uid)
        gate()
        check(route==self.routes()[uid],'ROUTE_CHANGED')
        reply=None
        if route=='queue':
            p=cli([exe,'queue','--resume','--thread',uid,'--message',prompt],self.root,log)
            match=re.search(r'Queued message ([a-f0-9-]{36}) for thread '+re.escape(uid)+r'\.',p.stdout.decode())
            check(match,'QUEUE_RECEIPT_UNKNOWN')
            log('queued',queueId=match[1],thread=uid,warning=bool(p.stderr))
        else:
            p=cli([exe,'exec','--sandbox','read-only','--json','resume',uid,'-'],self.root,log,prompt.encode())
            _,reply=response(p.stdout,uid,lambda t:None)
        deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            gate()
            turns=self.turns(uid)
            old=self.seen[uid]
            check([t['id'] for t in turns[:len(old)]]==old and len(turns)<=len(old)+1,'HISTORY_CONFLICT')
            if len(turns)>len(old) and turns[-1]['done']:
                t=turns[-1]
                check(t['readonly'] and t['inputs']==[prompt] and t['id'] not in old,'INPUT_MISMATCH')
                check(reply is None or reply==t['reply'],'REPLY_MISMATCH')
                log('thread',thread=uid,turn=t['id'])
                old.append(t['id'])
                return t['reply']
            time.sleep(1)
        raise ValueError('DELIVERY_UNKNOWN')
