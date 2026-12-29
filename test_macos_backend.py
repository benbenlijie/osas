"""macOS transport and sandbox backend checks."""

import json
from pathlib import Path
import tempfile
import unittest

import local814
import macsandbox


@unittest.skipUnless(macsandbox.available(), "macOS sandbox-exec not available")
class MacBackend(unittest.TestCase):
    def test_private_socket_roundtrip(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp:
            root = Path(tmp).resolve()

            class Manager:
                pass

            class Desk:
                epoch = "test"

                def __init__(self):
                    self.manager = Manager()
                    self.manager.root = root

                def execute(self, name, args):
                    return {"tool": name, "args": args}

            with local814.Listener(Desk()) as listener:
                listener.start()
                try:
                    out = local814.call(root, "osas_connection", {})
                finally:
                    listener.shutdown()
        self.assertEqual(out, {"ok": True, "result": {"tool": "osas_connection", "args": {}}})

    def test_sandbox_blocks_writes_and_network(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp, \
                tempfile.TemporaryDirectory(dir="/private/tmp") as other:
            root = Path(tmp).resolve()
            secret = Path(other).resolve() / "secret.txt"
            secret.write_text("private")
            script = """import json, os, socket, tempfile
out = {}
try:
    open("hack.txt", "w").write("x")
except PermissionError:
    out["write"] = "denied"
else:
    out["write"] = "allowed"
try:
    with socket.socket() as sock:
        sock.settimeout(1)
        sock.connect(("1.1.1.1", 443))
except OSError:
    out["net"] = "denied"
else:
    out["net"] = "allowed"
with tempfile.TemporaryDirectory() as folder:
    out["tmp"] = os.path.isdir(folder)
try:
    open(os.environ["OSAS_SECRET"]).read()
except PermissionError:
    out["outside_read"] = "denied"
else:
    out["outside_read"] = "allowed"
print(json.dumps(out))
"""
            code, raw = macsandbox.run_python(
                root,
                script,
                [],
                timeout=10,
                read_extra=[str(root)],
                env_extra={"OSAS_SECRET": str(secret)},
                capture=True,
            )
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(raw),
            {"write": "denied", "net": "denied", "tmp": True, "outside_read": "denied"},
        )


if __name__ == "__main__":
    unittest.main()
