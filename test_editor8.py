"""OSAS Alpha 8 · 受限编辑测试。"""
import os
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from editor8 import replace_once


class TestEditor(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve() / 'tree'
        self.root.mkdir()
        self.p = self.root / 'a.py'
        self.data = b'aaa\r\nx\n'
        self.p.write_bytes(self.data)
        self.p.chmod(0o640)
        self.digest = sha256(self.data).hexdigest()

    def test_success(self):
        result = replace_once(self.root, {'a.py'}, 'a.py', self.digest, 'x', '中')
        expected = 'aaa\r\n中\n'.encode()
        self.assertEqual(self.p.read_bytes(), expected)
        self.assertEqual(self.p.stat().st_mode & 0o7777, 0o640)
        self.assertEqual(result, sha256(expected).hexdigest())

    def reject(self, name='a.py', old='x', digest=None, allowed=None):
        p = self.root / name
        s = p.lstat()
        with self.assertRaises(ValueError):
            replace_once(self.root, {name} if allowed is None else allowed,
                         name, digest or self.digest, old, 'y')
        self.assertTrue(os.path.samestat(s, p.lstat()))
        self.assertEqual(p.read_bytes(), self.data)
        self.assertEqual(self.p.read_bytes(), self.data)

    def test_rejections(self):
        outside = self.root.parent / 'b.py'
        outside.write_bytes(self.data)
        outside.chmod(0o600)
        self.reject('../b.py')
        self.reject(allowed=set())
        self.reject(digest='0' * 64)
        self.reject(old='a')
        self.reject(old='aa')
        self.reject(old='missing')
        for mode in (0o700, 0o620, 0o602):
            self.p.chmod(mode)
            self.reject()

    def test_links(self):
        (self.root / 's.py').symlink_to(self.p)
        self.reject('s.py')
        os.link(self.p, self.root / 'h.py')
        self.reject('h.py')
