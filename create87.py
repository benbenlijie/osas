"""OSAS 8.7: 安全新建文件"""

import hashlib
import os
import re
from contextlib import ExitStack
from pathlib import Path

import layout86


def create_once(root, allowed, path, content):
    try:
        if not isinstance(root, Path) or not root.is_absolute() or root.resolve(strict=True) != root:
            raise ValueError('invalid root')
        if type(path) is not str or not isinstance(allowed, (set, frozenset)) or path not in allowed:
            raise ValueError('unauthorized path')
        layout86.validate([path])
        *parents, name = path.split('/')
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*[.](py|js)', name):
            raise ValueError('invalid filename')
        if type(content) is not str or not content.strip() or '\0' in content or '\r' in content:
            raise ValueError('invalid content')
        data = content.encode('utf-8')
        if len(data) > 131072:
            raise ValueError('content too large')

        with ExitStack() as stack:
            def acquire(part, flags, parent):
                fd = os.open(part, flags | os.O_NOFOLLOW, 0o600, dir_fd=parent)
                stack.callback(os.close, fd)
                return fd

            parent = None
            for part in (*root.parts, *parents):
                parent = acquire(part, os.O_RDONLY | os.O_DIRECTORY, parent)
            out = acquire(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, parent)
            pending = memoryview(data)
            while pending:
                count = os.write(out, pending)
                if count <= 0:
                    raise ValueError('short write')
                pending = pending[count:]
            os.fsync(out)
            src = acquire(name, os.O_RDONLY | os.O_NONBLOCK, parent)
            info = os.fstat(src)
            if not os.path.samestat(os.fstat(out), info) or info.st_nlink != 1:
                raise ValueError('file changed')
            with os.fdopen(src, 'rb', closefd=False) as stream:
                if stream.read(len(data) + 1) != data:
                    raise ValueError('content mismatch')
        return hashlib.sha256(data).hexdigest()
    except (OSError, RuntimeError, TypeError, OverflowError) as exc:
        raise ValueError('creation failed') from exc
