import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import create87


class InterfaceTests(unittest.TestCase):
    def test_entry(self):
        self.assertTrue(callable(create87.create_once))


class CreateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / 'src').mkdir()

    def create(self, path, text='x'):
        return create87.create_once(self.root, {path}, path, text)

    def test_success_and_duplicate(self):
        for path, text in [('src/_A2.py', '值\n'), ('main.js', 'é' * 65536)]:
            data = text.encode()
            target = self.root / path
            self.assertEqual(self.create(path, text), hashlib.sha256(data).hexdigest())
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(ValueError):
                self.create(path, 'new')
            self.assertEqual(target.read_bytes(), data)

    def test_paths(self):
        with self.assertRaises(ValueError):
            create87.create_once(self.root, {'A.py'}, 'a.py', 'x')
        for path in ('src/../a.py', str(self.root / 'a.py'), 'missing/a.py',
                     'a-b.py', '1.js', 'a.b.js', 'a.txt', 'secret.py'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.create(path)
        self.assertEqual(list(self.root.iterdir()), [self.root / 'src'])

    def test_links(self):
        (self.root / 'alias').symlink_to('src')
        (self.root / 'link.py').symlink_to('src/a.py')
        for path in ('alias/a.py', 'link.py'):
            with self.assertRaises(ValueError):
                self.create(path)
        self.assertFalse((self.root / 'src/a.py').exists())
        self.assertTrue((self.root / 'link.py').is_symlink())

    def test_content(self):
        for text in ('', ' \n', 'x\0', 'x\r', '\ud800', b'x', 'é' * 65536 + 'x'):
            with self.assertRaises(ValueError):
                self.create('a.py', text)
            self.assertFalse((self.root / 'a.py').exists())

    def test_io_failure_keeps_file(self):
        with patch('create87.os.fsync', side_effect=OSError), self.assertRaises(ValueError):
            self.create('a.py')
        self.assertEqual((self.root / 'a.py').read_bytes(), b'x')
