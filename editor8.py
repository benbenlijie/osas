"""OSAS Alpha 8 · 受限工作树精确编辑。"""
import os
import re
import stat
import tempfile
from hashlib import sha256

LIMIT = 128 * 1024


def _check(ok):
    if not ok:
        raise ValueError('edit rejected')


def _text(data):
    _check(0 < len(data) <= LIMIT and b'\0' not in data)
    try:
        return data.decode('utf-8')
    except UnicodeError:
        raise ValueError('invalid UTF-8') from None


def _read(p):
    s = p.lstat()
    _check(stat.S_ISREG(s.st_mode) and s.st_nlink == 1)
    _check(s.st_uid == os.getuid() and not s.st_mode & 0o133)
    with open(p, 'rb', opener=lambda f, flags: os.open(
            f, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as f:
        _check(os.path.samestat(s, os.fstat(f.fileno())))
        data = f.read(LIMIT + 1)
    _text(data)
    return s, data


def replace_once(root, allowed, path, before, old, new, *, allow_docs=False):
    _check(root.is_absolute() and type(path) is str)
    code = r'(?:[A-Za-z_][A-Za-z0-9_-]*/){0,9}[A-Za-z_][A-Za-z0-9_.-]*\.(py|js|cjs)'
    doc = r'(?:[A-Za-z_][A-Za-z0-9_]*/){0,9}[A-Za-z_][A-Za-z0-9_.-]*\.(md|txt)'
    pattern = f'(?:{code}|{doc})' if allow_docs else code
    _check(re.fullmatch(pattern, path) and path in allowed)
    _check(type(before) is str and type(old) is str and old)
    _check(type(new) is str and old != new)
    p = root / path
    _check(p.resolve(strict=True)==p)
    s, data = _read(p)
    _check(sha256(data).hexdigest() == before)
    text = data.decode('utf-8')
    _check(0 <= text.find(old) == text.rfind(old))
    try:
        out = text.replace(old, new, 1).encode('utf-8')
    except UnicodeError:
        raise ValueError('invalid UTF-8') from None
    _text(out)
    mode = stat.S_IMODE(s.st_mode)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as f:
            tmp = f.name
            _check(f.write(out) == len(out))
            f.flush()
            os.fchmod(f.fileno(), mode)
            os.fsync(f.fileno())
            target = os.fstat(f.fileno())
            _check(stat.S_IMODE(target.st_mode) == mode)
        current, raw = _read(p)
        _check(os.path.samestat(s, current) and s.st_mode == current.st_mode)
        _check(sha256(raw).hexdigest() == before)
        _check(p.resolve(strict=True)==p)
        os.replace(tmp, p)
        tmp = None
        final, raw = _read(p)
        _check(os.path.samestat(target, final) and raw == out)
        _check(stat.S_IMODE(final.st_mode) == mode)
        return sha256(raw).hexdigest()
    finally:
        if tmp is not None:
            os.unlink(tmp)
