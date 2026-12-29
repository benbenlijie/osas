"""OSAS Alpha 7.1 · testbox8.py · 工作树原生 unittest 测试入口"""

import json
import re
import stat
import subprocess
from pathlib import Path

from isolate71 import _HEAD
import macsandbox


_SCRIPT = """import unittest,sys
work=__import__('os').environ.get('OSAS_WORK','/work')
sys.path.insert(0,work)
if __import__('os').path.isdir(work+'/src'): sys.path.insert(1,work+'/src')
suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:])
if suite.countTestCases():
    if any(not sub.countTestCases() for sub in suite): sys.exit(43)
    for name in sys.argv[1:]:
        if getattr(sys.modules.get(name), '__file__', None) != work + '/' + name.replace('.', '/') + '.py':
            sys.exit(42)
if not suite.countTestCases():
    sys.exit(43)
result = unittest.TextTestRunner().run(suite)
sys.exit(0 if result.wasSuccessful() and not result.skipped and not result.expectedFailures else 42)
"""


def run_suite(snapshot, names, *, trace_files=None, timeout=15):
    if not isinstance(snapshot, Path) or not snapshot.is_absolute():
        raise ValueError('invalid snapshot')
    if not isinstance(names, list) or not 1 <= len(names) <= 8:
        raise ValueError('invalid names')
    if any(not isinstance(name, str) or not re.fullmatch(r'(?:[A-Za-z_][A-Za-z0-9_]*/){0,9}test_[A-Za-z0-9_]+\.py', name)
           for name in names) or len(set(names)) != len(names):
        raise ValueError('invalid test filenames')
    try:
        if snapshot.resolve(strict=True) != snapshot or not snapshot.is_dir():
            raise ValueError('invalid snapshot directory')
        try:
            (snapshot / '.git').lstat()
        except FileNotFoundError:
            pass
        else:
            raise ValueError('unexpected .git')
        for name in names:
            if (snapshot/name).resolve() != snapshot/name or not stat.S_ISREG((snapshot / name).lstat().st_mode):
                raise ValueError('not a regular test file')
    except (OSError, RuntimeError) as exc:
        raise ValueError('invalid snapshot path') from exc

    dotted = [name[:-3].replace('/', '.') for name in names]
    if macsandbox.available():
        return _run_macos(snapshot, dotted, trace_files, timeout)

    command = [
        *_HEAD, str(snapshot), '/work', '--chdir', '/work',
        '--ro-bind', '/usr/share/zoneinfo', '/usr/share/zoneinfo',
        '--tmpfs', '/tmp', '--remount-ro', '/', '--',
        '/usr/bin/prlimit', '--nproc=1:1', '--as=268435456:268435456',
        '--cpu=8:8', '--fsize=2097152:2097152', '--core=0:0', '--',
        '/usr/bin/python3.10', '-ISB', '-c', _SCRIPT,
        *dotted,
    ]
    if trace_files is not None:
        return _diagnose(command, snapshot, trace_files, timeout)
    try:
        result = subprocess.run(
            command, timeout=timeout, env={}, cwd=snapshot,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True, shell=False,
        )
    except subprocess.TimeoutExpired:
        return 'TIMEOUT'
    except OSError:
        return 'UNAVAILABLE'
    return {0: 'PASS', 42: 'FAIL', 43: 'EMPTY'}.get(result.returncode, 'UNAVAILABLE')


def _run_macos(snapshot, dotted, trace_files, timeout):
    try:
        if trace_files is None:
            code, _ = macsandbox.run_python(snapshot, _SCRIPT, dotted, timeout=timeout)
            return {0: 'PASS', 42: 'FAIL', 43: 'EMPTY'}.get(code, 'UNAVAILABLE')
        import fault84
        from supervise4 import unique_fields
        from transport import safe

        module = safe(Path(__file__).resolve().with_name('fault84.py'))
        script = module.read_text(encoding='utf-8') + '\n_MODULE = _NESTED\n' + _TRACE
        code, payload = macsandbox.run_python(
            snapshot, script, dotted, timeout=timeout, capture=True
        )
        if code != 42:
            return {0: 'PASS', 43: 'EMPTY', 44: 'INCOMPLETE'}.get(code, 'UNAVAILABLE'), []
        if len(payload) > 4096:
            return 'INVALID', []
        rows = json.loads(payload, object_pairs_hook=unique_fields)
        fault84.validate(rows, trace_files, nested=True)
        return 'FAIL', rows
    except subprocess.TimeoutExpired:
        return 'TIMEOUT', []
    except OSError:
        return 'UNAVAILABLE', []
    except (TypeError, ValueError, RecursionError):
        return 'INVALID', []


# Same runner limits, a separate invocation, and a non-authoritative failure-only channel.
# Redirect ordinary test output to the null stream before importing any checkout code.
_TRACE = """
import os, sys, json, unittest
channel = os.dup(1)
os.dup2(2, 1)
work = os.environ.get('OSAS_WORK', '/work')
sys.path.insert(0, work)
if os.path.isdir(work + '/src'): sys.path.insert(1, work + '/src')
suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:])
if suite.countTestCases():
    if any(not sub.countTestCases() for sub in suite): sys.exit(43)
    for name in sys.argv[1:]:
        if getattr(sys.modules.get(name), '__file__', None) != work + '/' + name.replace('.', '/') + '.py':
            sys.exit(42)
if not suite.countTestCases():
    sys.exit(43)
result = TraceResult()
suite.run(result)
if result.skipped or result.expectedFailures or result.unexpectedSuccesses:
    sys.exit(44)
if result.wasSuccessful():
    sys.exit(0)
os.write(channel, json.dumps(result.rows).encode())
sys.exit(42)
"""


def _diagnose(command, snapshot, files, timeout):
    import json
    import tempfile
    import fault84
    from supervise4 import unique_fields
    from transport import safe

    # Only inject the installed controller source, never a helper from the repository.
    module = safe(Path(__file__).resolve().with_name('fault84.py'))
    command[command.index('-c') + 1] = module.read_text(encoding='utf-8') + '\n_MODULE = _NESTED\n' + _TRACE
    try:
        with tempfile.TemporaryFile() as output:
            code = subprocess.run(
                command, timeout=timeout, env={}, cwd=snapshot, stdin=subprocess.DEVNULL,
                stdout=output, stderr=subprocess.DEVNULL, close_fds=True, shell=False,
            ).returncode
            if code != 42:
                return {0:'PASS', 43:'EMPTY', 44:'INCOMPLETE'}.get(code,'UNAVAILABLE'), []
            output.seek(0)
            payload = output.read(4097)
        if len(payload) > 4096:
            return 'INVALID', []
        rows = json.loads(payload, object_pairs_hook=unique_fields)
        fault84.validate(rows, files, nested=True)
        return 'FAIL', rows
    except subprocess.TimeoutExpired:
        return 'TIMEOUT', []
    except OSError:
        return 'UNAVAILABLE', []
    except (TypeError, ValueError, RecursionError):
        return 'INVALID', []
