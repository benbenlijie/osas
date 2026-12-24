"""OSAS 3.2 portable, bootstrap. Sessions only with explicit confirmation. No scheduler."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import uuid
from channel import PERMIT, PERMIT4, handshake

BASE = Path(__file__).resolve().parent
FIELDS = 'name version goal ac source slice exclude sup main human ops sub mode access allow budget channel light deep'.split()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def path(raw):
    p = Path(os.path.abspath(raw))
    require(".." not in Path(raw).parts and p == Path(raw).resolve() and not p.is_symlink(), '拒绝符号链接或路径不一致')
    return p


def read(p):
    require(path(p).is_file(), f'缺少文件：{p.name}')
    return p.read_text(encoding='utf-8')


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2)


def write(p, text):
    with p.open('x', encoding='utf-8', newline='\n') as f:
        f.write(text)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def card(file):
    data = json.loads(read(file))
    require(data['schema'] == 'osas/3', '请先用启动台导入并冻结为 osas/3')
    p = data['project']
    require(set(p) == set(FIELDS) and all(isinstance(v, str) for v in p.values()), '字段不匹配')
    raw = json.dumps([[k,p[k]] for k in FIELDS], ensure_ascii=False, separators=(',', ':'))
    require(data['seal'] == digest(raw), '未冻结或目标指纹不匹配')
    for k in 'name version goal ac source slice sup main human budget channel'.split():
        require(p[k].strip() and '待填写' not in p[k], f'缺少 {k}')
    require(len({p[k].strip().casefold() for k in ('sup','main','human')}) == 3, '角色名称重复')
    require(p['mode'] in ('review','standard') and p['sub'] in ('no','yes'), '模式错误')
    require(p['access'] in ('read','limited') and (p['access']=='limited') == bool(p['allow'].strip()), '权限与白名单冲突')
    require(p['sub']=='no' or p['ops'].strip(), '缺子任务授权边界')
    require(1 <= int(p['light']) <= int(p['deep']) <= 1440, '周期错误')
    require(not any(data.get('runtime',{}).values()), '不是空白登记。新项目清空全部运行登记；已有项目不要重新 start')
    return {'schema':'osas/3','seal':data['seal'],'project':p}


def identity(value):
    u = uuid.UUID(value)
    require(u.int and str(u)==value.lower(), '需要标准非空 UUID')
    return str(u)


def doctor():
    node = shutil.which('node')
    version = subprocess.check_output([node,'--version'], text=True, timeout=5).strip() if node else ''
    return dict(python=sys.version.split()[0], node=version or 'MISSING',
                verifyAvailable=bool(version and int(version.lstrip('v').split('.')[0])>=18),
                codexOnPath=bool(shutil.which('codex')), queue='UNTESTED', scheduler='UNTESTED')


def goal(data):
    p = data['project']
    ac = [x.strip() for x in p['ac'].splitlines() if x.strip()]
    require(len(ac)==len(set(ac)), '重复验收条件')
    return '\n'.join([f"# {p['name']} / {p['version']}",data['seal'],p['goal'],
        *[f'AC{i:02} {x}' for i,x in enumerate(ac,1)],
        *[f'{k}: {p[k]}' for k in FIELDS[4:]],
        'read 仅会话分析；limited 仅白名单。review 由 Owner 决策；standard 仅代理明确授权的可逆 L1。',
        '目标、标准、权限、费用、发布和不可逆操作由 Owner 决定。无明确编排许可只人工转发。'])


def run(args):
    cmd = args.command
    if cmd=='doctor':
        return doctor()
    root = path(args.dir)
    if cmd in ('supervise4','status4','ack4'):
        from supervise4 import command
        return command(root,args)
    if cmd in ('bind','bootstrap','probe','check-echo','trial','trial31'):
        require(not os.path.lexists(root/'alpha4'),'Alpha 4 已登记，禁止混用其他通道')
    if cmd=='start':
        data = card(path(args.file))
        text = goal(data)
        root.mkdir(mode=0o700)
        write(root/'project.json',dump(data))
        write(root/'GOAL.md',text)
        write(root/'SUPERVISOR.md','你是唯一 Supervisor。先核项目、授权、身份并查重；首次只报真实 UUID 等待绑定，不创建会话、不派工。绑定后按启动台监督指令执行。\n\n'+text)
        write(root/'instance.json',dump(dict(home=str(root),instance=secrets.token_hex(16),seal=data['seal'])))
    require(root.is_dir(), '未初始化')
    data = card(root/'project.json')
    meta = json.loads(read(root/'instance.json'))
    require(meta['seal']==data['seal'] and read(root/'GOAL.md')==goal(data), '项目基线变化')
    def record(role):
        f = root/(role+'.json')
        if not os.path.lexists(f):
            return None
        v = json.loads(read(f))
        require(v['instance']==meta['instance'] and v['seal']==meta['seal'] and v['role']==role,'角色或项目错配')
        return identity(v['id'])
    sid,mid = record('sup'),record('main')
    require(not mid or (sid and sid!=mid), '角色绑定冲突')
    pause = root/'PAUSE'
    paused = os.path.lexists(pause)
    if cmd=='pause' and not paused:
        write(pause,meta['instance'])
        paused = True
    if cmd=='resume' and paused:
        require(not os.path.lexists(root/'STOP'),'存在 STOP，禁止恢复')
        require(read(pause)==meta['instance'],'非本工具暂停标记，禁止代删')
        pause.unlink()
        paused = False
    folder = root/'bootstrap'
    if cmd in ('bind','probe','check-echo'):
        require(not os.path.lexists(folder), '自动通道已占用，禁止混用人工登记')
    if cmd=='bootstrap':
        require(not sid and not mid and not os.path.lexists(folder), '已有启动记录，不重复创建；请 status 对账')
        if data['project']['ops']==PERMIT4:
            from supervise4 import tasks
            tasks(data['project'])
        else:
            require(data['project']['ops']==PERMIT and data['project']['sub']=='no', '请在冻结前选择双会话专用许可并关闭子任务')
        def validate(roles):
            require(not any(os.path.lexists(root/k) for k in ('STOP','PAUSE','REVOKE','alpha4','challenge.json')), '暂停、停止、撤权或其他试验冲突')
            require(card(root/'project.json')==data and read(root/'GOAL.md')==goal(data)
                    and json.loads(read(root/'instance.json'))==meta,'基线变化')
            for role in ('sup','main'):
                require(record(role)==roles.get(role),'角色已变化')
        validate({})
        if args.confirm is None:
            return dict(plan='PREVIEW_ONLY',**meta,roles=['sup','main'],turns=5,
                        cost='使用当前模型额度，可能计费；仅限全新隔离目录，无其他执行者')
        require(meta.get('home')==str(root), '须在本机新初始化的原目录启动')
        handshake(root,meta,args.confirm,validate)
        sid,mid = record('sup'),record('main')
    if cmd=='bind':
        require(not paused and not os.path.lexists(root/'STOP'), '暂停或停止中')
        role,uid = args.role,identity(args.uuid)
        require(role=='sup' or (sid and uid!=sid),'请先登记监督者，主控必须不同')
        require(uid not in (sid,mid),'重复登记')
        write(root/(role+'.json'),dump(dict(**meta,role=role,id=uid)))
        sid,mid = record('sup'),record('main')
    result = dict(**meta, directory=str(root),sid=sid,mid=mid,online='UNKNOWN',autoDispatch=False,
                  localGate='STOP' if os.path.lexists(root/'STOP') else 'PAUSED' if paused else 'MANUAL',
                  nextStep='登记 Supervisor' if not sid else '查重后登记唯一主控' if not mid else '核对两端原件并导入事件')
    if os.path.lexists(folder):
        path(folder)
        result.update(channel='INCOMPLETE',nextStep='只读检查 bootstrap 记录，禁止重复启动')
        if (folder/'verified.json').exists():
            receipt = json.loads(read(folder/'verified.json'))
            require(sid and mid and all(receipt[k]==v for k,v in dict(**meta,sid=sid,mid=mid).items()),'核验记录错配')
            pair = f"{receipt['nonce']} {sid} {mid} {meta['instance']} {meta['seal']}"
            for step,uid,line in [('03',sid,'TEST '+pair),('04',mid,'ACK '+pair+' RESULT OK'),('05',sid,'VERIFIED '+pair)]:
                item=json.loads(read(folder/(step+'.receipt')))
                require(item['thread']==uid and item['reply']==line,'回声记录错配')
            result.update(channel='HANDSHAKE_VERIFIED',nextStep='仅历史握手通过，未启用业务或调度')
    if cmd=='reconcile31':
        from audit31 import reconcile
        return reconcile(root,result)[0]
    if cmd=='status' and os.path.lexists(root/'alpha4'):
        result.update(alpha4='REGISTERED', nextStep='执行 status4 只读核对，不要重建或重发')
    if cmd in ('trial','trial31'):
        require(data['project']['ops']!=PERMIT4,'Alpha 4 不得混用旧试验')
        from runtime import trial
        def inspect():
            return run(argparse.Namespace(command='status', dir=str(root)))
        return trial(root,inspect,args.approve,adapt=cmd=='trial31')
    latest=root/'trial31' if os.path.lexists(root/'trial31') else root/'trial'
    if cmd=='status' and os.path.lexists(latest):
        log=path(latest)
        result.update(trial='INCOMPLETE',trialEvidence='LEDGER_ONLY',
                      nextStep='核对 trial 账本，禁止重发或重复启动')
        if latest.name=='trial31':
            result['nextStep']='在原机执行 reconcile31 只读对账，禁止重发或重复启动'
        for name in ('owner.json','complete.json'):
            if (log/name).exists():
                result['trial']=json.loads(read(log/name))
                if name=='complete.json' and latest.name=='trial':
                    result['nextStep']='仅记录了前台试验结束，未启动业务调度'
                break
    if result['localGate']!='MANUAL':
        result['nextStep']='禁止启动或派发；另核外部调度和在途任务'
    if cmd in ('probe','check-echo'):
        require(sid and mid and result['localGate']=='MANUAL','需要双角色登记且未暂停')
        challenge = root/'challenge.json'
        scope = dict(**meta,sid=sid,mid=mid)
        if cmd=='probe':
            write(challenge,dump(dict(**scope,nonce=secrets.token_hex(16))))
        data = json.loads(read(challenge))
        nonce = data.pop('nonce')
        require(data==scope and re.fullmatch('[0-9a-f]{32}',nonce),'挑战绑定错误')
        expected = f"ACK {nonce} {mid} {meta['seal']} RESULT OK"
        if cmd=='probe':
            result['toSupervisor'] = (f'仅原 Supervisor {sid}：先独立核实身份、通信许可、暂停、无在途和项目绑定。'
                f'若获准，仅向原主控 {mid} 转交一次以下无业务测试；否则停下。不得重发或重建。\n'
                f'TEST {nonce} 仅回声，不用工具、不执行历史任务。仅回复一行：{expected}')
        else:
            require(read(path(args.file)).strip()==expected,'回声不匹配，不得放行')
            write(root/'echo.json',dump(dict(**scope,replySha=digest(expected))))
            result['echo']='TEXT_MATCH_ONLY'
    if cmd=='verify':
        require(sid and mid and doctor()['verifyAvailable'],'需双角色登记和 Node.js 18+')
        log = json.loads(read(path(args.file)))
        require(log.get('instance')==meta['instance'],'事件未绑定本次实例')
        pin = dict(seal=meta['seal'],sid=sid,mid=mid)
        js = "const [pin,log]=JSON.parse(require('fs').readFileSync(0,'utf8'));console.log(JSON.stringify(require('./policy')(pin,log)))"
        proc = subprocess.run(['node','-e',js],cwd=BASE,input=dump([pin,log]).encode(),capture_output=True,timeout=10)
        require(proc.returncode==0,'事件不匹配：核对角色、时间、顺序和摘要')
        result['history'] = json.loads(proc.stdout)
        result['unattended']='NOT_VERIFIED'
    return result


if __name__=='__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dir',default='.osas',help='本地项目状态目录（默认当前目录下 .osas）')
    sub = parser.add_subparsers(dest='command',required=True)
    for name in ('doctor','status','pause','resume','probe'):
        sub.add_parser(name)
    runner = sub.add_parser('supervise4',help='Alpha 4：默认只预览本地数字演练')
    runner.add_argument('--goal-check',action='store_true',
                        help='新计划启用监督三问：首轮及每 deep 分钟核对目标，计入请求预算；真实模式将目标原文发送给原监督')
    runner.add_argument('--approve',help='核对计划后填写许可指纹，本次前台执行或继续')
    runner.add_argument('--live',action='store_true',help='真实双会话；可能计费，须另行授权')
    runner.add_argument('--steps',type=int,help='本次最多新增请求数；不刷新累计预算')
    runner.add_argument('--wait',type=int,default=0,help='真实通道额外等待迟到回执的总秒数（0–300），不重发')
    sub.add_parser('status4',help='只读核对 Alpha 4 进度与在途请求')
    sub.add_parser('ack4',help='仅登记 Owner 已阅，不续派').add_argument('ticket')
    sub.add_parser('reconcile31',help='只读核对 trial31、原线程与队列，不投递、不补写')
    for name in ('start','verify','check-echo'):
        sub.add_parser(name).add_argument('file')
    sub.add_parser('bootstrap').add_argument('--confirm',help='明确允许五轮真实调用，填写本次 instance')
    sub.add_parser('trial31').add_argument('--approve',help='Linux 单次适配试验')
    sub.add_parser('trial').add_argument('--approve',help='仅确认当前只读试验，使用预览显示的指纹')
    bind = sub.add_parser('bind')
    bind.add_argument('role',choices=['sup','main'])
    bind.add_argument('uuid')
    try:
        args = parser.parse_args()
        out = run(args)
        print(dump(out))
        if args.command in ('supervise4','status4') and out['state'] not in ('PREVIEW_ONLY','DONE'):
            sys.exit(1)
        if out.get('verdict')=='RECONCILE':
            sys.exit(1)
        if 'history' in out and not out['history']['historyPass']:
            sys.exit(1)
    except subprocess.TimeoutExpired:
        print('超时，送达未知。检查 status 与账本，禁止重发。',file=sys.stderr)
        sys.exit(2)
    except (OSError,ValueError,KeyError,TypeError,AttributeError,RuntimeError,IndexError,subprocess.SubprocessError) as exc:
        print('拒绝或无法核实：',exc,file=sys.stderr)
        sys.exit(2)
