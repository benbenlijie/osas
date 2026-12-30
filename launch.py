"""OSAS Alpha 8.15 loopback console. An opted-in job may continue at a verified handoff."""

import argparse
import fcntl
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import secrets
import signal
import subprocess
import threading
import webbrowser

from project5 import Manager, TERMINAL
import catalog812
import delegate814
import owner_forms
import local814
import checkup812
import repository86
import takeover89
import targets6
import notification7
from supervise4 import unique_fields
from transport import safe

BASE = Path(__file__).resolve().parent
STATIC = {
    "/": ("console.html", "text/html"),
    "/journey83.js": ("journey83.js", "text/javascript"),
    "/memory82.js": ("memory82.js", "text/javascript"),
    "/panel812.js": ("panel812.js", "text/javascript"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
}


class Page(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, body, mime="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host or self.path not in STATIC:
            return self.send(404, {})
        name, mime = STATIC[self.path]
        self.send(200, safe(BASE / name).read_bytes(), mime)

    def do_POST(self):
        server = self.server
        if (
            self.headers.get("Host") != server.host
            or self.headers.get("Origin") != "http://" + server.host
            or self.headers.get_content_type() != "application/json"
            or self.headers.get("Transfer-Encoding")
            or not secrets.compare_digest(self.headers.get("X-OSAS", "").encode(), server.key.encode())
        ):
            return self.send(403, {"error": "请使用本机启动器重新打开页面。"})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 256000:
                return self.send(413, {"error": "请求过长或为空"})
            self.connection.settimeout(5)
            data = json.loads(self.rfile.read(size), object_pairs_hook=unique_fields)
            m = server.manager
            if self.path == "/api/view":
                with m.lock:
                    result = m.view(data.get("id"))
                    result["agent814"] = server.desk.panel()
            elif self.path == "/api/owner-form" and type(data) is dict:
                result = server.owner_forms.issue(data)
            elif self.path == "/api/owner-answer" and type(data) is dict:
                result = server.owner_forms.resolve(data)
            elif self.path == "/api/agent" and type(data) is dict:
                result = server.desk.owner(data)
            elif self.path == "/api/models" and type(data) is dict and set(data) in ({"engine"},{"engine","refresh"}):
                result = server.catalog.get(data["engine"],data.get("refresh",False))
            elif self.path == "/api/message" and type(data) is dict and set(data)=={"id","nonce","text"}:
                result = m.message(data["id"],data["nonce"],data["text"])
            elif self.path == "/api/inspect-previous" and type(data) is dict and set(data)=={"version"}:
                result = checkup812.previous(data["version"])
            elif self.path == "/api/inspect" and type(data) is dict and set(data)=={"id"}:
                result = m.inspect_job(data["id"])
            elif self.path == "/api/test-notification":
                with m.lock:
                    if (
                        data != {}
                        or m.shutdown.is_set()
                        or m.broken
                        or (m.active and m.projects[m.active]["status"] not in TERMINAL)
                    ):
                        raise ValueError("仅允许在启动前测试固定提醒。")
                    result = {"message": notification7.test_notification()}
            elif self.path == "/api/memory":
                result = m.memory(data)
            elif self.path == "/api/choose" and data == {} and not m.target:
                result = {"path": repository86.choose()}
            elif self.path == "/api/repository" and type(data) is dict and set(data) in ({"path"}, {"path", "snapshot"}):
                result = m.select_repo(data["path"], snapshot=data.get("snapshot", False))
            elif self.path == "/api/supervisor" and type(data) is dict and set(data) in ({"thread"}, {"thread", "snapshotToken"}):
                try:
                    result = m.select_supervisor(data["thread"], snapshot_token=data.get("snapshotToken"))
                except takeover89.WriterBusy as exc:
                    return self.send(409, {"error": str(exc), "code": "WRITER_BUSY"})
            elif self.path == "/api/start":
                result = m.start(data["form"], data["previous"])
            elif self.path == "/api/control":
                result = m.control(
                    data["id"],
                    data["action"],
                    data.get("ticket"),
                    data.get("answer"),
                    learn=data.get("learn", False),
                )
            elif self.path == "/api/exit":
                with m.lock:
                    if m.active and m.projects[m.active]["status"] not in TERMINAL | {
                        "PAUSED",
                        "OWNER",
                        "RECONCILE",
                    }:
                        raise ValueError("请先暂停项目")
                    if (
                        m.active
                        and m.projects[m.active]["pending"]
                        and m.projects[m.active]["status"] != "RECONCILE"
                    ):
                        raise ValueError("请先等候在途回复")
                    m.shutdown.set()
                threading.Thread(target=server.shutdown, daemon=True).start()
                result = {"closed": True}
            else:
                return self.send(404, {})
        except (KeyError, TypeError, AttributeError, UnicodeError, RecursionError, json.JSONDecodeError):
            return self.send(400, {"error": "请求参数不完整或格式错误"})
        except ValueError as exc:
            return self.send(409, {"error": str(exc) if len(str(exc)) < 100 else "请求无效，请核对项目设置"})
        except (OSError, subprocess.SubprocessError):
            return self.send(500, {"error": "本机存储或 Git 初始化异常，请核对现场，不要重复启动。"})
        self.send(200, result)


def serve(manager):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    server.host = "%s:%d" % server.server_address
    server.key = secrets.token_hex(32)
    server.manager = manager
    server.desk = delegate814.Desk(manager)
    server.owner_forms = owner_forms.OwnerForms(server.desk)
    server.catalog = catalog812.Catalog()
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--background", action="store_true", help="后台保留本机服务，不设开机启动")
    parser.add_argument("--no-browser", action="store_true", help="只启动，之后本机打开受限入口文件")
    parser.add_argument("--state", type=Path, default=Path.home() / ".local/state/osas815")
    parser.add_argument("--target", type=Path, help="受信任的单项操作预设（本人私有绝对路径）")
    parser.add_argument("--memory-dir", type=Path, help="明确复用的独立私有项目记忆目录，须用绝对路径")
    args = parser.parse_args()
    os.umask(0o077)
    root = args.state.absolute()
    if root.resolve() != root or root.is_symlink():
        raise SystemExit("拒绝状态目录符号链接或路径异常")
    try:
        targets6.load(args.target, root)
    except Exception:
        raise SystemExit("操作预设无效，请核对格式、绝对路径、权限和摘要。") from None
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
        raise SystemExit("须使用本人私有目录（0700）")
    lock = os.open(root, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    entry = root / "open.html"

    def show():
        print("本机入口（请勿分享）：", entry, flush=True)
        if not args.no_browser:
            webbrowser.open(entry.as_uri())

    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        if args.target or args.memory_dir:
            raise SystemExit("此状态目录已有服务，不会替换其预设或记忆库。请打开原入口核查，或使用独立目录。")
        safe(entry)
        show()
        return
    try:
        manager = Manager(root, args.target, args.memory_dir)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
        raise SystemExit("预设或本机记录异常，请检查路径、权限、版本与冻结摘要。") from None
    try:
        server = serve(manager)
    except ValueError:
        raise SystemExit("补丁待办记录异常，请核查私有状态目录中的 patch-tasks.json。") from None
    tmp = root / (".open-" + secrets.token_hex(8))
    with tmp.open("x") as f:
        f.write(
            '<!doctype html><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
            f'<meta http-equiv="refresh" content="0;url=http://{server.host}/#{server.key}">'
        )
    os.replace(tmp, entry)
    if args.background:
        if os.fork():
            show()
            return
        os.setsid()
        with open(os.devnull, "r+b") as null:
            for i in range(3):
                os.dup2(null.fileno(), i)
    else:
        print("关闭浏览器不影响推进；退出服务请按 Ctrl+C。", flush=True)
        show()

    def stop(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    listener = local814.Listener(server.desk)
    listener.start()
    manager.run()
    try:
        server.serve_forever(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        listener.shutdown()
        listener.server_close()
        manager.close()
        server.server_close()
        os.close(lock)


if __name__ == "__main__":
    main()
