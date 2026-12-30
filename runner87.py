"""Pinned test profiles. No project command line, host fallback, pip or npm execution."""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from isolate71 import _HEAD
from channel import check
import fault84
import macsandbox
from supervise4 import unique_fields

# Only the named test runtime and its dependencies, never a whole environment.
PYTEST = (
    "pytest",
    "_pytest",
    "py",
    "pluggy",
    "packaging",
    "iniconfig",
    "pygments",
    "tomli",
    "exceptiongroup",
    "typing_extensions",
)


def dependencies(engine):
    found = []
    for name in PYTEST if engine == "pytest" else ("_quickjs",):
        spec = importlib.util.find_spec(name)
        if spec is None and name == "exceptiongroup" and sys.version_info >= (3, 11):
            continue
        check(spec and spec.origin, "测试依赖不可用")
        path = Path(spec.origin)
        package = bool(spec.submodule_search_locations)
        if package or path.name == "__init__.py":
            path = path.parent
        check(
            path.is_absolute()
            and path.resolve(strict=True) == path
            and path.parent.name in ("site-packages", "dist-packages")
            and path.name.split(".")[0] == name
            and not path.stat().st_mode & 0o022,
            "依赖须在可信 Python 安装目录",
        )
        found.append((name, path, package))
    return found


def mounts(engine):
    args = []
    for name, path, package in dependencies(engine):
        args.extend(["--ro-bind", str(path), "/vendor/" + (name if package else path.name)])
    return args


_BOOT = """import json,os,sys
channel=os.dup(1)
os.dup2(2,1)
sys.path.insert(0,os.environ.get('OSAS_VENDOR','/vendor'))
paths=sys.argv[1:]
def finish(status,rows=None):
    os.write(channel,json.dumps([status,rows or []]).encode())
    sys.exit(0)
"""
_PYTEST = """
os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD']='1'
import pytest
work=os.environ.get('OSAS_WORK','/work')
tmp=os.environ.get('OSAS_TMP','/tmp')
sys.path[:0]=[work,work+'/src']
class Observer:
    def __init__(self):
        self.done=set();self.incomplete=False;self.errors=[]
    def pytest_collectreport(self,report):
        if report.skipped:self.incomplete=True
    def pytest_deselected(self,items):
        if items:self.incomplete=True
    def pytest_runtest_logreport(self,report):
        if report.skipped or hasattr(report,'wasxfail'):self.incomplete=True
        if report.when=='call' and report.passed:self.done.add(report.nodeid.split('::')[0])
        if report.failed and len(self.errors)<4:
            failure=getattr(report.longrepr,'reprcrash',None)
            if failure and failure.path.startswith(work+'/'):
                self.errors.append(dict(path=failure.path[len(work)+1:],line=failure.lineno,kind='Other'))
obs=Observer()
with open(os.path.join(tmp,'osas.ini'),'x') as f:f.write('[pytest]\\n')
code=pytest.main(['-s','-q','-p','no:cacheprovider','-p','no:logging','-c',os.path.join(tmp,'osas.ini'),'--rootdir='+work,'--confcutdir='+work,'--import-mode=importlib','--',*paths],plugins=[obs])
if code==5:finish('EMPTY')
if code not in (0,1):finish('UNAVAILABLE')
if obs.incomplete:finish('INCOMPLETE')
if code:finish('FAIL',obs.errors)
finish('PASS' if obs.done==set(paths) else 'INCOMPLETE')
"""

# Pure, synchronous CommonJS. No Node APIs, JS-to-host callbacks or file handles.
_HARNESS = r"""(function(sources, path){
  'use strict';
  const cache=Object.create(null);
  let count=0,failed=false;
  function load(id){
    if(cache[id])return cache[id].exports;
    if(!Object.prototype.hasOwnProperty.call(sources,id))throw Error('missing module');
    const module=cache[id]={exports:{}};
    const require=name=>{
      if(name==='node:assert/strict'||name==='assert/strict')return assert;
      if(!/^\.\.?\//.test(name))throw Error('relative modules only');
      const parts=id.split('/').slice(0,-1);
      for(const p of name.split('/')){
        if(p==='..'){if(!parts.length)throw Error('invalid path');parts.pop()}
        else if(p!=='.')parts.push(p);
      }
      const key=parts.join('/');return load(/\.c?js$/.test(key)?key:key+'.js');
    };
    const run=(name,fn,suite)=>{
      if(id!==path||typeof name!=='string'||!name.trim()||typeof fn!=='function'||fn.length||
         Object.prototype.toString.call(fn)!=='[object Function]'){
        failed=true;throw Error('invalid synchronous test');
      }
      const before=count;
      if(!suite)count++;
      try{
        const value=fn();
        if((value&&typeof value.then==='function')||(suite&&count===before))failed=true;
      }catch(e){failed=true}
    };
    const test=(name,fn)=>run(name,fn,false);
    const describe=(name,fn)=>run(name,fn,true);
    // An inner CommonJS function permits local declarations of injected test helpers.
    Function('test','it','describe','assert',
      'return function(require,module,exports){\n'+sources[id]+'\n}')(test,test,describe,assert)(
        require,module,module.exports);
    return module.exports;
  }
  const assert=x=>{if(!x)throw Error('assertion failed')};
  assert.ok=assert;
  assert.equal=assert.strictEqual=(a,b)=>assert(Object.is(a,b));
  assert.notStrictEqual=(a,b)=>assert(!Object.is(a,b));
  Object.freeze(assert);
  load(path);return failed?'FAIL':count?'PASS':'EMPTY';
})"""
_JS = """
from pathlib import Path
import _quickjs
src={str(p):p.read_text() for p in Path('.').rglob('*') if p.suffix in ('.js','.cjs')}
for name in paths:
    try:
        ctx=_quickjs.Context();ctx.set_memory_limit(48*1024*1024);ctx.set_time_limit(3)
        result=ctx.eval(HARNESS)(ctx.parse_json(json.dumps(src)),name)
        if result!='PASS':finish(result)
    except _quickjs.JSException:finish('FAIL')
finish('PASS')
"""


def isolated(root, engine, names, files, timeout):
    check(engine in ("pytest", "quickjs") and names and all(n in files for n in names), "未授权测试")
    script = _BOOT + (_PYTEST if engine == "pytest" else "HARNESS=" + repr(_HARNESS) + "\n" + _JS)
    if macsandbox.available():
        try:
            with tempfile.TemporaryDirectory(prefix="osas-vendor-", dir="/private/tmp") as tmp:
                vendor = Path(tmp).resolve()
                targets = []
                for name, path, package in dependencies(engine):
                    (vendor / (name if package else path.name)).symlink_to(path)
                    targets.append(path)
                extra = [str(vendor)]
                extra.extend({str(path.parent) for path in targets})
                code, raw = macsandbox.run_python(
                    root,
                    script,
                    names,
                    timeout=timeout,
                    read_extra=extra,
                    env_extra={"OSAS_VENDOR": str(vendor)},
                    capture=True,
                )
            if code:
                return "UNAVAILABLE", []
            return _decode(raw, engine, files)
        except subprocess.TimeoutExpired:
            return "TIMEOUT", []
        except (ValueError, TypeError, KeyError, ImportError, OSError, RecursionError):
            return "UNAVAILABLE", []
    try:
        cmd = [
            *_HEAD[:-1],
            *mounts(engine),
            "--ro-bind",
            str(root),
            "/work",
            "--chdir",
            "/work",
            "--tmpfs",
            "/tmp",
            "--remount-ro",
            "/",
            "--",
            "/usr/bin/prlimit",
            "--nproc=1:1",
            "--as=268435456:268435456",
            "--cpu=8:8",
            "--fsize=2097152:2097152",
            "--core=0:0",
            "--",
            "/usr/bin/python3.10",
            "-ISB",
            "-c",
            script,
            *names,
        ]
        with tempfile.TemporaryFile() as output:
            ret = subprocess.run(
                cmd,
                cwd=root,
                env={},
                timeout=timeout,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
            if ret.returncode:
                return "UNAVAILABLE", []
            output.seek(0)
            raw = output.read(4097)
        return _decode(raw, engine, files)
    except subprocess.TimeoutExpired:
        return "TIMEOUT", []
    except (ValueError, TypeError, KeyError, ImportError, OSError, RecursionError):
        return "UNAVAILABLE", []


def _decode(raw, engine, files):
    check(len(raw) <= 4096, "回执过长")
    status, rows = json.loads(raw, object_pairs_hook=unique_fields)
    check(
        status in ("PASS", "FAIL", "EMPTY", "INCOMPLETE", "UNAVAILABLE") and type(rows) is list,
        "回执异常",
    )
    if rows:
        check(status == "FAIL" and engine == "pytest", "异常定位不匹配")
        fault84.validate(rows, files, nested=True)
    return status, rows


def run(root, files, tests, engines):
    import testbox8

    check(
        len(engines) == len(tests) and 1 <= len(tests) <= 8 and len(set(tests)) == len(tests), "测试数量错误"
    )
    deadline = time.monotonic() + 15
    for engine in dict.fromkeys(engines):
        names = [p for p, k in zip(tests, engines) if k == engine]
        left = deadline - time.monotonic()
        if left <= 0:
            return "TIMEOUT", []
        if engine == "unittest":
            status, rows = testbox8.run_suite(root, names, trace_files=files, timeout=left)
        else:
            status, rows = isolated(root, engine, names, files, left)
        if status != "PASS":
            return status, rows
    return "PASS", []


def probe(engine):
    samples = {
        "pytest": ("test_probe.py", "def test_ok(): assert 1+1==2\n"),
        "quickjs": ("probe.test.js", "test('ok',()=>assert.strictEqual(1+1,2));"),
    }
    name, body = samples[engine]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        check(root.resolve() == root, "临时目录异常")
        (root / name).write_text(body)
        return isolated(root, engine, [name], {name: body}, 10)[0] == "PASS"
