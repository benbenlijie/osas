"""Owner-only notebook shared explicitly between OSAS runs. Never read arbitrary history."""

import json
import os
from pathlib import Path
import re
import secrets
import time

import journey83
from channel import check
from job6 import directory, read_file
from memory82 import apply_change, validate_book
from recall82 import recall
from supervise4 import digest, exclusive, unique_fields


def empty(scope):
    return dict(scope=scope, rev=0, items={})


def repo_binding(cfg):
    if not cfg or cfg["kind"] not in ("patch", "repo"):
        return None
    git = Path(cfg["root"]) / ".git"
    check(git.resolve(strict=True) == git and git.is_dir(), "仓库标识无效")
    st = git.stat()
    return digest([str(git), st.st_dev, st.st_ino])


def valid_name(name):
    return type(name) is str and name.strip() and name.isprintable() and len(name) <= 80


class Library:
    def __init__(self, state, path, cfg, writer):
        self.root = path if path is not None else state / "memory82"
        self.write = writer
        self.cfg = cfg
        self.file = self.root / "books.json"
        check(
            self.root.is_absolute() and self.root.resolve() == self.root, "记忆目录须为无符号链接的绝对路径"
        )
        separate = [Path(__file__).resolve().parent, state] if path is not None else []
        if cfg and "root" in cfg:
            repo = Path(cfg["root"])
            separate.append(repo)
            if "tree" in cfg:
                separate.append(Path.home() / ".codex" / "worktrees" / cfg["tree"] / repo.name)
        for other in separate:
            check(
                not self.root.is_relative_to(other) and not other.is_relative_to(self.root),
                "记忆目录必须独立",
            )

    def binding(self, target):
        if target == "":
            return "text"
        from targets6 import public

        bound = repo_binding(self.cfg)
        check(bound and target == public(self.cfg)["fingerprint"], "记忆只支持文本或已绑定源码仓库")
        return bound

    def load(self):
        if not os.path.lexists(self.file):
            return {"global": empty("global"), "projects": {}}
        try:
            raw = json.loads(read_file(self.file, 8_000_000), object_pairs_hook=unique_fields)
            db = raw["data"]
            check(set(raw) == {"data", "digest"} and digest(db) == raw["digest"], "digest")
            check(set(db) == {"global", "projects"} and db["global"]["scope"] == "global", "schema")
            validate_book(db["global"])
            for pid, p in db["projects"].items():
                check(set(p) == {"name", "binding", "book"} and valid_name(p["name"]), "name")
                check(p["binding"] == "text" or re.fullmatch("[a-f0-9]{64}", p["binding"]), "binding")
                check(pid != "global" and p["book"]["scope"] == pid, "id")
                validate_book(p["book"])
            return db
        except (KeyError, TypeError, ValueError, AttributeError, RecursionError, OSError) as e:
            raise ValueError("记忆文件、权限或摘要异常，未继续。") from e

    def save(self, db):
        data = dict(data=db, digest=digest(db))
        check(len(json.dumps(data, ensure_ascii=False).encode()) <= 8_000_000, "记忆库过大")
        self.write(self.file, data)

    def record(self, state):
        c = state["config"]
        pid = c["memory"]["id"]
        binding = self.binding(c.get("target", {}).get("fingerprint", ""))
        with exclusive(directory(self.root)):
            project = self.load()["projects"][pid]
            check(project["binding"] == binding, "档案作用域变化")
            journey83.record(self, pid, binding, state)

    def request(self, data):
        op = data["action"]
        binding = self.binding(data["target"])
        check(
            self.root.resolve() == self.root
            and not self.root.is_relative_to(Path(__file__).resolve().parent),
            "请在应用目录外单独指定 --memory-dir，且勿使用符号链接",
        )
        self.root.mkdir(mode=0o700, exist_ok=True, parents=True)
        with exclusive(directory(self.root)):
            db = self.load()
            projects = db["projects"]
            if op == "list":
                return dict(
                    projects=[
                        dict(id=i, name=p["name"]) for i, p in projects.items() if p["binding"] == binding
                    ]
                )
            if op == "create":
                name = data["name"]
                check(valid_name(name) and data.get("confirm") is True, "请确认新档案名称")
                pid = secrets.token_hex(12)
                check(pid not in projects, "档案冲突")
                projects[pid] = dict(name=name.strip(), binding=binding, book=empty(pid))
                self.save(db)
                return dict(id=pid, name=name.strip())
            pid, include = data["id"], data["global"]
            check(
                pid in projects and projects[pid]["binding"] == binding and type(include) is bool,
                "项目档案与当前操作对象不符",
            )
            p = projects[pid]
            if op in ("timeline", "habit", "dismiss"):
                view = journey83.history(self, pid, binding, p["book"])
                if op == "timeline":
                    return view
                check(data["stamp"] == view["stamp"] and data["confirm"] is True, "请重新核对偏好证据")
                item = {v["key"]: v for v in view["patterns"]}[data["key"]]
                if op == "habit":
                    change = dict(
                        op="add",
                        key=item["key"],
                        kind="preference",
                        text=item["text"],
                        source="重复反馈：" + "、".join(item["jobs"][:4]),
                        confirm=True,
                        rev=data["rev"],
                    )
                    p["book"] = apply_change(p["book"], change, int(time.time()))
                    self.save(db)
                path, trail = journey83.read(self.root, pid, binding)
                trail.setdefault("ignored", []).append(digest(item["text"]))
                self.write(path, dict(data=trail, digest=digest(trail)))
                return dict(saved=op == "habit")
            if op == "change":
                scope = data["scope"]
                check(scope == pid or (scope == "global" and include), "范围不符")
                dest, field = (db, "global") if scope == "global" else (p, "book")
                try:
                    dest[field] = apply_change(dest[field], data["change"], int(time.time()))
                except ValueError as e:
                    raise ValueError(
                        "未保存：核对版本、确认、键名、来源及每个范围最多 12 项的限制。请刷新后复查。"
                    ) from e
                self.save(db)
            else:
                check(op == "preview", "无效操作")
            books = [p["book"]] + ([db["global"]] if include else [])
            rows = [dict(scope=b["scope"], key=k, **v) for b in books for k, v in b["items"].items()]
            pool = recall(pid, rows, include)
            snapshot = {
                "id": pid,
                "name": p["name"],
                "global": include,
                "pool": pool,
                "stamp": digest([binding, p["name"], books]),
            }
            return dict(snapshot=snapshot, books=books)

    def freeze(self, selection, target):
        check(
            type(selection) is dict
            and set(selection) == {"id", "global", "share", "stamp"}
            and selection["share"] is True,
            "请单独确认本次记忆范围和分享授权",
        )
        snap = self.request(
            {"action": "preview", "target": target, "id": selection["id"], "global": selection["global"]}
        )["snapshot"]
        check(selection["stamp"] == snap["stamp"], "档案已经变化，请刷新预览并重新确认")
        return snap

    def check_current(self, config):
        snap = config.get("memory")
        if not snap:
            return
        pool = self.request(
            {
                "action": "preview",
                "target": config.get("target", {}).get("fingerprint", ""),
                "id": snap["id"],
                "global": snap["global"],
            }
        )["snapshot"]["pool"]
        check(
            all(pool.get(k) == v for k, v in snap["pool"].items()), "本轮引用已被更正或撤销，请停止并重新立项"
        )
