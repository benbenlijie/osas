"""OSAS Alpha 7.1 · isolate71.py · 隔离测试执行"""
import re
import subprocess
import tempfile
from pathlib import Path

import macsandbox

_HEAD = """/usr/bin/bwrap --unshare-all --unshare-user --die-with-parent
--new-session --cap-drop ALL --clearenv
--ro-bind /usr/lib /usr/lib --ro-bind /usr/lib64 /usr/lib64
--ro-bind /usr/bin/python3.10 /usr/bin/python3.10
--ro-bind /usr/bin/prlimit /usr/bin/prlimit
--symlink usr/lib /lib --symlink usr/lib64 /lib64 --ro-bind""".split()
_TAIL = """/work --chdir /work --remount-ro / --
/usr/bin/prlimit --nproc=1:1 --as=268435456:268435456 --cpu=5:5
--fsize=0:0 --core=0:0 -- /usr/bin/python3.10 -ISB -c""".split()
_SCRIPT = """import unittest, sys
import os
work = os.environ.get('OSAS_WORK', '/work')
sys.path.append(work)
suite = unittest.defaultTestLoader.discover(work, pattern='test_*.py')
if not suite.countTestCases():
    sys.exit(43)
r = unittest.TextTestRunner().run(suite)
sys.exit(0 if r.wasSuccessful() and not (r.skipped or r.expectedFailures) else 42)
"""


def run_tests(draft) -> dict:
    """调用方须先确认授权；进程退出码不能代替独立验收。"""
    if type(draft) is not dict:
        raise ValueError
    files = draft.copy()
    if not 2 <= len(files) <= 4:
        raise ValueError
    for name, text in files.items():
        if (type(name) is not str
                or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*\.py', name)
                or type(text) is not str or not text):
            raise ValueError
    if (len({n.lower() for n in files}) != len(files)
            or not any(n.startswith('test_') for n in files)
            or sum(map(len, files.values())) > 24000):
        raise ValueError

    if macsandbox.available():
        try:
            with tempfile.TemporaryDirectory(dir='/private/tmp') as tmp:
                root = Path(tmp).resolve()
                for name, text in files.items():
                    Path(root, name).write_bytes(text.encode('utf-8'))
                names = sorted(
                    name for name in files
                    if name.startswith('test_') and name.endswith('.py')
                )
                status = 'EMPTY'
                if names:
                    import testbox8
                    status = testbox8.run_suite(root, names, timeout=10)
        except OSError:
            status = 'UNAVAILABLE'
        return {'status': status}

    try:
        with tempfile.TemporaryDirectory(dir='/tmp') as root:
            for name, text in files.items():
                Path(root, name).write_bytes(text.encode('utf-8'))
            null = subprocess.DEVNULL
            code = subprocess.run(
                _HEAD + [root] + _TAIL + [_SCRIPT],
                cwd=root, env={}, shell=False, close_fds=True, timeout=10,
                stdin=null, stdout=null, stderr=null).returncode
            status = {0: 'PASS', 42: 'FAIL', 43: 'EMPTY'}.get(code, 'UNAVAILABLE')
    except subprocess.TimeoutExpired:
        status = 'TIMEOUT'
    except OSError:
        status = 'UNAVAILABLE'
    return {'status': status}


def probe() -> bool:
    try:
        if macsandbox.available():
            probe_test = """import os, resource as r, socket, tempfile, unittest
from env71 import FILES


class Env(unittest.TestCase):
    def test_env(self):
        check = self.assertTrue
        check(set(os.listdir('.')) == FILES)
        check(0 < r.getrlimit(r.RLIMIT_CPU)[1] <= 8)
        check(0 < r.getrlimit(r.RLIMIT_FSIZE)[1] <= 2097152)
        with tempfile.TemporaryDirectory() as tmp:
            check(os.path.isdir(tmp))
        try:
            with socket.socket() as sock:
                sock.settimeout(1)
                sock.connect(('1.1.1.1', 443))
        except OSError:
            check(True)
        else:
            check(False)
        try:
            open('hack.txt', 'w').write('x')
        except PermissionError:
            check(True)
        else:
            check(False)
"""
        else:
            probe_test = """import os, resource as r, socket, unittest
from env71 import FILES


class Env(unittest.TestCase):
    def test_env(self):
        check = self.assertTrue
        check(os.getcwd() == '/work')
        check(set(os.listdir()) == FILES)
        check(not set(os.listdir('/')) & {'home', 'tmp', 'proc'})
        check({n for _, n in socket.if_nameindex()} <= {'lo'})
        check(0 < r.getrlimit(r.RLIMIT_CPU)[1] <= 5)
        check(0 < r.getrlimit(r.RLIMIT_AS)[1] <= 268435456)
        check(os.statvfs('/work').f_flag & os.ST_RDONLY)
"""
        r = run_tests({
            'env71.py': "FILES = {'env71.py', 'test_probe_env.py'}\n",
            'test_probe_env.py': probe_test,
        })
        return (type(r) is dict and all(type(k) is str for k in r)
                and type(r.get('status')) is str and r == {'status': 'PASS'})
    except Exception:
        return False
