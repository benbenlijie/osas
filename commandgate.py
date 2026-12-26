"""Owner-approved commands on a private, read-only snapshot.

The controller owns the frozen policy, budget and approval records. It must
issue tickets only after Owner approval and atomically claim each ticket before
execution. Digests bind the data to those records, not to a caller's identity.
"""

import hashlib
import json
import math
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import time


TOOL = 'run_command'
APPROVAL_SECONDS = 600
_SNAPSHOT_LIMIT = 4 * 1024 * 1024


def _digest(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(data).hexdigest()


def _sealed(row, key):
    return {**row, key: _digest(row)}


def _mapping(value):
    if type(value) is not dict:
        raise ValueError('expected a dictionary')
    row = value.copy()
    if any(type(k) is not str for k in row):
        raise ValueError('expected string keys')
    return row


def _fields(value, required, optional=()):
    row = _mapping(value)
    if not required <= row.keys() or row.keys() - required - set(optional):
        raise ValueError('missing or unexpected fields')
    return row


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError('integer outside permitted range')
    return value


def _timestamp(value):
    if type(value) not in (int, float) or value < 0:
        raise ValueError('invalid timestamp')
    try:
        if not math.isfinite(value):
            raise ValueError('non-finite timestamp')
    except OverflowError as exc:
        raise ValueError('timestamp out of range') from exc
    return value


def _identifier(value):
    if type(value) is not str or not re.fullmatch('[0-9a-f]{24}', value):
        raise ValueError('invalid job or ticket')
    return value


def freeze_policy(*, enabled=False, max_seconds=30, max_output=8192, max_calls=5, network=False):
    if type(enabled) is not bool or type(network) is not bool:
        raise ValueError('policy flags must be boolean')
    return _sealed({
        'enabled': enabled,
        'max_seconds': _integer(max_seconds, 1, 120),
        'max_output': _integer(max_output, 256, 65536),
        'max_calls': _integer(max_calls, 1, 50),
        'network': network,
    }, 'policySha')


def verify_policy(policy):
    row = _fields(policy, {'enabled', 'max_seconds', 'max_output', 'max_calls', 'network', 'policySha'})
    sha = row.pop('policySha')
    checked = freeze_policy(**row)
    if type(sha) is not str or sha != checked['policySha']:
        raise ValueError('policy digest mismatch')
    return checked


def _enabled(policy):
    checked = verify_policy(policy)
    if not checked['enabled']:
        raise ValueError('command tool disabled')
    return checked


def _relative(path, length, depth):
    if (type(path) is not str or not 1 <= len(path) <= length
            or not path.isprintable() or '\\' in path):
        raise ValueError('invalid relative path')
    parts = path.split('/')
    if len(parts) > depth or any(p in ('', '.', '..') or len(p.encode('utf-8')) > 255 for p in parts):
        raise ValueError('invalid path component')
    return parts


def _request(policy, argv, cwd, seconds):
    if type(argv) is not list or not 1 <= len(argv) <= 64:
        raise ValueError('invalid argument count')
    argv = argv.copy()
    total = 0
    for arg in argv:
        if type(arg) is not str or len(arg) > 1024 or '\x00' in arg:
            raise ValueError('invalid argument')
        total += len(arg.encode('utf-8'))
    if total > 4096 or not argv[0].strip() or not argv[0].isprintable():
        raise ValueError('invalid executable or argument size')
    if type(cwd) is not str or cwd:
        _relative(cwd, 160, 8)
    return _sealed({'argv': argv, 'cwd': cwd,
                    'seconds': _integer(seconds, 1, policy['max_seconds'])}, 'requestSha')


def validate_call(policy, context, call):
    policy = _enabled(policy)
    context = _fields(context, {'role', 'phase', 'used'})
    if (type(context['role']) is not str or context['role'] != 'main'
            or type(context['phase']) is not str or context['phase'] != 'WORK'):
        raise ValueError('commands require Main in WORK')
    _integer(context['used'], 0, policy['max_calls'] - 1)
    call = _fields(call, {'tool', 'argv'}, {'cwd', 'seconds'})
    if type(call['tool']) is not str or call['tool'] != TOOL:
        raise ValueError('unexpected tool')
    return _request(policy, call['argv'], call.get('cwd', ''), call.get('seconds', policy['max_seconds']))


def _verify_request(policy, request):
    row = _fields(request, {'argv', 'cwd', 'seconds', 'requestSha'})
    sha = row.pop('requestSha')
    checked = _request(policy, **row)
    if type(sha) is not str or sha != checked['requestSha']:
        raise ValueError('request digest mismatch')
    return checked


def snapshot_digest(files):
    files = _mapping(files)
    total = 0
    for name, text in files.items():
        parts = _relative(name, 240, 10)
        if any('/'.join(parts[:i]) in files for i in range(1, len(parts))):
            raise ValueError('snapshot file conflicts with directory')
        if type(text) is not str or '\x00' in text or len(text) > _SNAPSHOT_LIMIT - total:
            raise ValueError('invalid snapshot text or size')
        total += len(text.encode('utf-8'))
        if total > _SNAPSHOT_LIMIT:
            raise ValueError('snapshot too large')
    return _digest(files)


def _binding(policy, job, snapshot_sha, request):
    if type(snapshot_sha) is not str or not re.fullmatch('[0-9a-fA-F]{64}', snapshot_sha):
        raise ValueError('invalid snapshot digest')
    request = _verify_request(policy, request)
    return {'job': _identifier(job), 'policySha': policy['policySha'],
            'snapshotSha': snapshot_sha, 'request': request, 'requestSha': request['requestSha']}


def _lifetime(issued, expires):
    _timestamp(issued)
    _timestamp(expires)
    if expires <= issued or not issued + 1 <= expires <= issued + APPROVAL_SECONDS:
        raise ValueError('invalid approval lifetime')


def issue_approval(policy, job, snapshot_sha, request, *, now, ttl_seconds=APPROVAL_SECONDS):
    binding = _binding(_enabled(policy), job, snapshot_sha, request)
    expires = _timestamp(now) + _integer(ttl_seconds, 1, APPROVAL_SECONDS)
    _lifetime(now, expires)
    return _sealed({**binding, 'ticket': secrets.token_hex(12),
                    'issuedAt': now, 'expiresAt': expires}, 'approvalSha')


def verify_approval(approval, policy, job, snapshot_sha, request, *, now, consumed=False):
    if consumed is not False:
        raise ValueError('ticket already used or consumption state invalid')
    policy = _enabled(policy)
    binding = _binding(policy, job, snapshot_sha, request)
    row = _fields(approval, set(binding) | {'ticket', 'issuedAt', 'expiresAt', 'approvalSha'})
    _identifier(row['ticket'])
    _lifetime(row['issuedAt'], row['expiresAt'])
    if not row['issuedAt'] <= _timestamp(now) < row['expiresAt']:
        raise ValueError('approval outside validity window')
    row['request'] = _verify_request(policy, row['request'])
    for key, expected in binding.items():
        if type(row[key]) is not type(expected) or row[key] != expected:
            raise ValueError('approval binding mismatch')
    sha = row.pop('approvalSha')
    if type(sha) is not str or sha != _digest(row):
        raise ValueError('approval digest mismatch')
    return {**row, 'approvalSha': sha}


def sandbox_command(policy, root, request):
    policy = _enabled(policy)
    req = _verify_request(policy, request)
    if (type(root) is not str or not root.startswith('/') or '\x00' in root
            or any(part in ('', '.', '..') for part in root[1:].split('/'))):
        raise ValueError('invalid snapshot root')
    cwd = '/work/' + req['cwd'] if req['cwd'] else '/work'
    seconds = req['seconds']
    command = [
        '/usr/bin/bwrap', '--unshare-user', '--unshare-pid', '--unshare-uts',
        '--unshare-ipc', '--unshare-cgroup', '--die-with-parent', '--new-session',
        '--cap-drop', 'ALL', '--clearenv',
    ]
    if not policy['network']:
        command.append('--unshare-net')
    return command + [
        '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin',
        '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
        '--ro-bind', root, '/work', '--chdir', cwd,
        '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp', '--remount-ro', '/',
        '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'LANG', 'C.UTF-8',
        '--setenv', 'HOME', '/tmp', '--setenv', 'TMPDIR', '/tmp', '--',
        '/usr/bin/prlimit', '--nproc=32:32', '--as=536870912:536870912',
        f'--cpu={seconds}:{seconds}', '--fsize=2097152:2097152', '--core=0:0',
        '--', *req['argv'],
    ]


def _output(data, stream, limit):
    if data is None:
        stream.seek(0)
        data = stream.read(limit + 1)
    if isinstance(data, str):
        data = data.encode('utf-8', errors='replace')
    # Replacement characters for malformed UTF-8 can expand the byte count.
    encoded = data[:limit].decode('utf-8', errors='replace').encode('utf-8')
    return encoded[:limit].decode('utf-8', errors='ignore'), len(data) > limit or len(encoded) > limit


def _execute(policy, root, request):
    command = sandbox_command(policy, root, request)
    # Keep the streams outside /work and avoid buffering unbounded pipes in the controller.
    with tempfile.TemporaryFile(dir='/tmp') as out, tempfile.TemporaryFile(dir='/tmp') as err:
        try:
            result = subprocess.run(
                command, shell=False, env={}, cwd=root, stdin=subprocess.DEVNULL,
                stdout=out, stderr=err, close_fds=True, timeout=request['seconds'] + 2,
            )
            code = result.returncode
            status = 'finished' if code == 0 else 'failed'
            stdout, stderr = result.stdout, result.stderr
        except subprocess.TimeoutExpired as exc:
            status, code = 'timeout', None
            stdout, stderr = exc.output, exc.stderr
        stdout, cut_out = _output(stdout, out, policy['max_output'])
        stderr, cut_err = _output(stderr, err, policy['max_output'])
    return status, code, stdout, stderr, cut_out or cut_err


def run_approved(policy, job, files, request, approval, *, now, consumed=False):
    policy = _enabled(policy)
    files = _mapping(files)
    snapshot_sha = snapshot_digest(files)
    checked = verify_approval(approval, policy, job, snapshot_sha, request, now=now, consumed=consumed)
    req = checked['request']
    try:
        with tempfile.TemporaryDirectory(prefix='osas-command-', dir='/tmp') as root:
            for name, text in files.items():
                path = Path(root, name)
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with path.open('xb') as target:
                    target.write(text.encode('utf-8'))
                path.chmod(0o400)
            if not Path(root, req['cwd']).is_dir():
                raise ValueError('working directory missing from snapshot')
            status, code, stdout, stderr, truncated = _execute(policy, root, req)
    except OSError:
        status, code, stdout, stderr, truncated = 'unavailable', None, '', 'Sandbox unavailable', False
    return _sealed({
        'job': job, 'ticket': checked['ticket'], 'policySha': policy['policySha'],
        'snapshotSha': snapshot_sha, 'requestSha': req['requestSha'],
        'argv': req['argv'], 'cwd': req['cwd'], 'status': status, 'exitCode': code,
        'timedOut': status == 'timeout', 'stdout': stdout, 'stderr': stderr,
        'truncated': truncated, 'finishedAt': time.time(),
    }, 'receiptSha')
