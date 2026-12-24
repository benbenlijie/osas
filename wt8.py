"""OSAS Alpha 8 · wt8.py · 真实 Git 工作树绑定"""
import re
from pathlib import Path
from targets6 import git


def _check(ok):
    if not ok:
        raise ValueError('invalid worktree identity')


def _path(repo, name):
    _check(re.fullmatch(r'osas8-[0-9a-f]{12}', name))
    _check(repo.name)
    w = Path.home() / '.codex' / 'worktrees' / name / repo.name
    for p in (repo, w):
        _check(p.is_absolute() and '..' not in p.parts)
        _check(not any(q.is_symlink() for q in (*p.parents, p, p / '.git')))
    return w


def _read(root, *args):
    return git(root, *args).decode().removesuffix('\n')


def _head(head):
    _check(re.fullmatch(r'[0-9a-f]{40}', head))


def create(repo, name):
    w = _path(repo, name)
    head = _read(repo, 'rev-parse', 'HEAD')
    _head(head)
    w.parent.mkdir(mode=0o700, parents=True)
    git(repo, 'worktree', 'add', '-b', 'codex/' + name, str(w), head)
    return verify(repo, name, head), head


def verify(repo, name, head):
    _head(head)
    w = _path(repo, name)
    _check((w / '.git').is_file())
    _check(_read(w, 'rev-parse', '--show-toplevel') == str(w))
    _check(_read(w, 'rev-parse', '--path-format=absolute',
                 '--git-common-dir') == str(repo / '.git'))
    _check(_read(w, 'symbolic-ref', 'HEAD') == 'refs/heads/codex/' + name)
    for root in (w, repo):
        _check(_read(root, 'rev-parse', 'HEAD') == head)
    return w
