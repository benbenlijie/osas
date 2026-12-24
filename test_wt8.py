"""OSAS Alpha 8 · test_wt8.py · 真实 Git 工作树绑定"""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch, call
import wt8

R = Path('/repo')
N = 'osas8-0123456789ab'
H = 'a' * 40
W = Path('/home/u/.codex/worktrees') / N / R.name


class TestWorktree(TestCase):
    def setUp(self):
        def mock(obj, key, value=None):
            p = patch.object(obj, key, return_value=value)
            self.addCleanup(p.stop)
            return p.start()
        mock(Path, 'home', Path('/home/u'))
        self.link = mock(Path, 'is_symlink', False)
        mock(Path, 'is_file', True)
        self.mkdir = mock(Path, 'mkdir')
        self.git = mock(wt8, 'git')
        self.rows = [(s + '\n').encode() for s in
                     (str(W), '/repo/.git', 'refs/heads/codex/' + N, H, H)]

    def test_create(self):
        self.git.side_effect = [self.rows[-1], b'', *self.rows]
        self.assertEqual(wt8.create(R, N), (W, H))
        self.mkdir.assert_called_once_with(mode=0o700, parents=True)
        self.assertEqual(self.git.call_args_list[1], call(
            R, 'worktree', 'add', '-b', 'codex/' + N, str(W), H))
        self.assertEqual(self.git.call_count, 7)

    def test_name(self):
        for n in ('../' + N, N.upper(), N + '\n', N[:-1]):
            with self.assertRaises(ValueError):
                wt8.create(R, n)
        self.git.assert_not_called()
        self.mkdir.assert_not_called()

    def test_reuse(self):
        self.git.return_value = self.rows[-1]
        self.mkdir.side_effect = FileExistsError
        with self.assertRaises(FileExistsError):
            wt8.create(R, N)
        self.git.assert_called_once_with(R, 'rev-parse', 'HEAD')

    def test_binding(self):
        for i in range(5):
            rows = self.rows.copy()
            rows[i] = b'wrong\n'
            self.git.side_effect = rows
            with self.subTest(i=i), self.assertRaises(ValueError):
                wt8.verify(R, N, H)

    def test_link(self):
        self.link.return_value = True
        with self.assertRaises(ValueError):
            wt8.verify(R, N, H)
        self.git.assert_not_called()
