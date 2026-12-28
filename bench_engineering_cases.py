"""Development fixtures for paired multi-file experiments. Keep outside model workspaces."""

CASES = {
    'orders': dict(
        goal='修复跨店订单流水的增量重放及结算，保持两个函数签名。',
        spec='''输入均为 list；订单记录为 (店,订单号,版本,状态,实付分,退款分) 的 tuple，店和订单号为非空字符串，版本及金额非负整数（拒绝 bool），状态 paid 或 void，退款不超过实付。ledger.latest(rows) 返回以 (店,订单号) 为键、原记录为值的字典，最大版本生效；同键同版本完全重复幂等，内容冲突即使是历史版本也抛 ValueError。非法输入一律 ValueError。report.totals(rows) 必须调用 latest，按店返回 (有效订单数,净分)，排除 void 和仅有 void 的店，全退计数；不改输入。''',
        files={'ledger.py': 'def latest(rows):\n    return {r[1]: r for r in rows}\n',
               'report.py': 'from ledger import latest\n\ndef totals(rows):\n    return sum(r[4] for r in latest(rows).values())\n'},
        public='''from ledger import latest
from report import totals
def test_orders():
    new = ('a','x',2,'paid',80,5)
    rows = [new, ('a','x',1,'paid',10,0), ('b','x',1,'void',90,0)]
    assert latest(rows)['a','x'] == new
    assert totals(rows) == {'a':(1,75)}
''',
        hidden='''import pytest
from report import totals
from ledger import latest
from itertools import permutations
def test_owner_replay_8102():
    a=('a','1',3,'paid',900,900)
    rows=[a, ('a','1',1,'void',0,0), ('b','1',0,'paid',80,29), ('c','2',0,'void',0,0)]
    for p in permutations(rows):
        seq=list(p)+[a]; old=seq.copy()
        assert totals(seq)=={'a':(1,0),'b':(1,51)} and seq==old
    assert totals([])=={}
def test_owner_conflict():
    old=('a','x',1,'paid',5,0)
    with pytest.raises(ValueError): latest([old,('a','x',3,'paid',7,0),old[:-1]+(1,)])
def test_owner_bad():
    for v in [None,{}, [()], ['abcdef'], [('a','',0,'void',0,0)], [('x','y',True,'paid',5,0)], [('x','y',1,'paid',3,4)], [('x','y',0,'void',True,0)], [('x','y',0,'bad',1,0)]]:
        with pytest.raises(ValueError): totals(v)
''',
        reference={'ledger.py':'''def latest(rows):
    if type(rows)!=list: raise ValueError
    seen={}; out={}
    for r in rows:
        if type(r)!=tuple or len(r)!=6: raise ValueError
        a,b,v,s,p,f=r
        if not all(type(x)==str and x for x in (a,b)) or not all(type(x)==int and x>=0 for x in (v,p,f)) or f>p or s not in ('paid','void'): raise ValueError
        if seen.setdefault(r[:3],r)!=r: raise ValueError
        if r[:2] not in out or out[r[:2]][2]<v: out[r[:2]]=r
    return out
''', 'report.py':'''from ledger import latest
def totals(rows):
    out={}
    for a,b,v,s,p,f in latest(rows).values():
        if s=='paid':
            n,t=out.get(a,(0,0)); out[a]=(n+1,t+p-f)
    return out
'''}),
    'batches': dict(
        goal='修复带依赖图和资源约束的确定性分批调度，实现完整输入验证。',
        spec='''graph.validate(tasks) 校验 list，每项为 tuple (id,依赖id列表,资源名列表,权重)，列表均为 list；名称和 id 为非空字符串。禁止重复任务、单列表重复、未知依赖、自依赖和环，允许前向引用。权重及 capacity 为正整数（拒 bool）。合法返回 None。scheduler.batches(tasks,capacity) 调用 validate，返回分批的 id 列表的列表。每批按原序扫描一遍，只接收依赖已在之前批次完成、资源与本批不相交、加入后不超总容量的任务，不合适跳过继续扫描。单任务超容量或其他非法输入一律 ValueError。不改输入。''',
        files={'graph.py':'def validate(tasks):\n    return None\n',
               'scheduler.py':'from graph import validate\n\ndef batches(tasks, capacity):\n    validate(tasks)\n    return [[t[0]] for t in tasks]\n'},
        public='''from scheduler import batches
def test_group():
    assert batches([('d',['a'],[],1),('a',[],['x'],1),('b',[],['x'],1),('c',[],[],1)],2)==[['a','c'],['d','b']]
''',
        hidden='''import pytest,copy
from scheduler import batches
from graph import validate
def test_owner_dag_9012():
    t=[('z',['x','y'],[],1),('a',[],['r'],2),('x',[],['q'],2),('y',[],['s'],1),('b',[],['r'],1)]
    old=copy.deepcopy(t)
    assert validate(t) is None and batches(t,3)==[['a','y'],['x','b'],['z']] and old==t
    assert batches([],1)==[]
def test_owner_validation():
    a=('a',[],[],1)
    for x in [None, [a,a], [('a',['b'],[],1)], [('a',['b'],[],1),('b',['a'],[],1)], [a,('b',['a','a'],[],1)], [('a',[],['r','r'],1)], [('a',[],[],True)], [('a',[],'r',1)], [(1,[],[],1)], [([],[],[],1)], [tuple()]]:
        with pytest.raises(ValueError): validate(x)
    for c in [True,0,-1,1.5,None]:
        with pytest.raises(ValueError): batches([],c)
    with pytest.raises(ValueError): batches([('x',[],[],5)],4)
''',
        reference={'graph.py':'''def validate(tasks):
    if type(tasks)!=list: raise ValueError
    todo={}
    for t in tasks:
        if type(t)!=tuple or len(t)!=4: raise ValueError
        i,d,r,w=t
        if type(i)!=str or not i or i in todo or type(w)!=int or w<=0: raise ValueError
        for v in (d,r):
            if type(v)!=list or not all(type(s)==str and s for s in v) or len(set(v))!=len(v): raise ValueError
        todo[i]=set(d)
    done=set()
    while len(done)<len(todo):
        ready={i for i,d in todo.items() if d<=done}-done
        if not ready: raise ValueError
        done.update(ready)
''','scheduler.py':'''from graph import validate
def batches(tasks,capacity):
    validate(tasks)
    if type(capacity)!=int or capacity<=0 or any(t[3]>capacity for t in tasks): raise ValueError
    done=set(); out=[]
    while len(done)<len(tasks):
        group=[]; used=set(); left=capacity
        for i,d,r,w in tasks:
            if i not in done and set(d)<=done and used.isdisjoint(r) and w<=left:
                group.append(i); used.update(r); left-=w
        done.update(group); out.append(group)
    return out
'''})
}
