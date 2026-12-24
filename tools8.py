"""Local stdio MCP tools. Only available during one active Main WORK request."""

import json
import os
from pathlib import Path
import sys
import time
import threading

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from channel import check
import editor8
import create87
import patch7
import profile87
import restructure87
from job6 import read_file, sha
from supervise4 import digest, unique_fields
import workspace8
import watch85


class Workspace:
    def __init__(self, folder, target, tag):
        self.folder, self.target, self.tag = folder, target, tag
        self.lock = threading.Lock()
        self.expected = None
        self.count = 0
        self.seen = set()
        self.invalid = False
        self.refresh()
        self.log = folder / ("tools-" + tag + ".jsonl")
        with self.log.open("xb"):
            pass

    def refresh(self):
        data = json.loads(read_file(self.folder / "state.json", 32_000_000), object_pairs_hook=unique_fields)
        s = data["state"]
        req = s["pending"]
        c = s["config"]
        check(
            digest(s) == data["digest"]
            and digest(c) == s["seal"]
            and c.get("treeWrite") is True
            and self.folder.name == "job-" + s["id"]
            and req["tag"] == self.tag == f"{s['id']}-{s['calls']}"
            and s["status"] == "RUNNING"
            and s["phase"] == req["phase"] == "WORK"
            and req["role"] == "main"
            and req["at"] <= time.time() < watch85.cutoff(s)
            and not self.invalid,
            "inactive",
        )
        import supervision81

        check(digest(c) == s["seal"] and "oversight" in c, "未绑定严格监督配置")
        supervision81.execution_ready(s)
        if c.get("adopt"):
            import takeover89

            takeover89.guard(s)
        self.tests_locked = s.get("repair84", {}).get("stage") == "WORK"
        if self.expected is None:
            self.expected = (s.get("workingDraft") or s["draft"] or c["original"]).copy()
            self.seen.update(r["path"] for r in s.get("activeTools", []) if r["tool"] == "read_source")
        self.cfg, self.tree, self.files = workspace8.check_target(
            self.target, self.folder.parent, c["target"], self.expected
        )
        self.creation = {p for p, v in self.cfg["files"].items() if v is None}
        self.move_map = {m["from"]: m["to"] for m in self.cfg.get("moves", [])}
        self.move_targets = set(self.move_map.values())
        self.deletes = set(self.cfg.get("deletes", []))
        check(time.time() < watch85.cutoff(s), "inactive")

    def call(self, tool, path=None, before=None, old=None, new=None, content=None, to=None):
        with self.lock:
            try:
                self.refresh()
                self.count += 1
                check(self.count <= workspace8.tool_limit(self.cfg["files"]), "tool budget")
                row = dict(tag=self.tag, tool=tool, at=time.time())
                if tool == "list_sources":
                    reply = dict(
                        files=sorted(self.files), editable=sorted(self.expected), tests=self.cfg["suite"],
                        moves=dict(self.move_map), deletes=sorted(self.deletes),
                    )
                elif tool == "read_source":
                    text = self.files[path]
                    h = sha(text.encode())
                    self.seen.add(path)
                    row.update(path=path, sha=h)
                    reply = dict(sha=h, content=text)
                elif tool == "create_source":
                    check(
                        path in self.creation
                        and path not in self.move_targets
                        and path in self.expected
                        and self.expected[path] is None
                        and self.cfg["files"][path] is None
                        and path not in self.files,
                        "不允许新建或重复创建",
                    )
                    check(
                        not self.tests_locked and "\ufffd" not in content,
                        "禁止在故障返工中新建或写入损坏文本",
                    )
                    patch7.text_bytes(content, worktree=True)
                    check(
                        sum(len(v or "") for v in self.expected.values()) + len(content) <= 96000, "改动超限"
                    )
                    check(
                        self.seen
                        and all(v in self.files for v in self.seen if self.expected.get(v) is not None),
                        "请先读取现有依据",
                    )
                    if self.cfg.get("allowMove") or self.cfg.get("allowDocs"):
                        after = restructure87.create_once(
                            self.tree, self.creation, path, content,
                            allow_docs=bool(self.cfg.get("allowDocs")),
                            allow_new_dirs=bool(self.cfg.get("allowMove")),
                        )
                    else:
                        after = create87.create_once(self.tree, self.creation, path, content)
                    self.expected[path] = content
                    self.refresh()
                    row.update(path=path, before=None, after=after)
                    reply = dict(path=path, sha=after)
                elif tool == "replace_source":
                    check(
                        path in self.seen
                        and path in self.expected
                        and self.expected[path] is not None
                        and not (self.tests_locked and profile87.is_test(path))
                        and sha(self.expected[path].encode()) == before,
                        "stale",
                    )
                    after = editor8.replace_once(
                        self.tree, self.expected, path, before, old, new,
                        allow_docs=bool(self.cfg.get("allowDocs")),
                    )
                    self.expected[path] = self.expected[path].replace(old, new, 1)
                    self.refresh()
                    row.update(path=path, before=before, after=after)
                    reply = dict(path=path, sha=after)
                elif tool == "move_source":
                    check(
                        path in self.move_map
                        and path in self.seen
                        and path in self.expected
                        and self.expected[path] is not None
                        and to == self.move_map[path]
                        and to in self.expected
                        and self.expected[to] is None
                        and to not in self.files
                        and not self.tests_locked
                        and not profile87.is_test(path),
                        "移动未授权或目标无效",
                    )
                    check(sha(self.expected[path].encode()) == before, "stale")
                    after = restructure87.move_once(
                        self.tree, self.expected, path, before, to,
                        allow_new_dirs=bool(self.cfg.get("allowMove")),
                    )
                    body = self.expected[path]
                    self.expected[path] = None
                    self.expected[to] = body
                    self.seen.add(to)
                    self.refresh()
                    row.update(path=path, before=before, to=to, after=after)
                    reply = dict(path=to, sha=after)
                elif tool == "delete_source":
                    check(
                        path in self.deletes
                        and path in self.seen
                        and path in self.expected
                        and self.expected[path] is not None
                        and not self.tests_locked
                        and not profile87.is_test(path),
                        "删除未授权或路径无效",
                    )
                    check(sha(self.expected[path].encode()) == before, "stale")
                    restructure87.delete_once(self.tree, self.expected, path, before)
                    self.expected[path] = None
                    self.refresh()
                    row.update(path=path, before=before, after=None)
                    reply = dict(path=path, removed=True)
                elif tool == "run_tests":
                    status = workspace8.run_fixed(self.cfg, self.files)
                    self.refresh()
                    row.update(status=status, draftSha=digest(self.expected))
                    reply = dict(status=status, suite=self.cfg["suite"])
                else:
                    raise ValueError
                with os.fdopen(os.open(self.log, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW), "a") as f:
                    print(json.dumps(row), file=f)
                    f.flush()
                    os.fsync(f.fileno())
                return json.dumps(reply, ensure_ascii=False)
            except Exception:
                self.invalid = True
                raise ValueError("工作树、输入或权限校验失败；停止并核查。") from None


def serve(folder, target, tag):
    from mcp.server.fastmcp import FastMCP

    os.umask(0o077)
    repo = Workspace(folder, target, tag)
    server = FastMCP("osas_tree", log_level="ERROR")

    @server.tool()
    def list_sources() -> str:
        """List the project files and the writable allowlist of your Git worktree."""
        return repo.call("list_sources")

    @server.tool()
    def read_source(path: str) -> str:
        """Read one listed file and its sha in the live worktree."""
        return repo.call("read_source", path)

    @server.tool()
    def replace_source(path: str, before: str, old: str, new: str) -> str:
        """Edit a writable file in place. Use its latest sha for before and a unique literal old substring. Returns the new sha."""
        return repo.call("replace_source", path, before, old, new)

    @server.tool()
    def create_source(path: str, content: str) -> str:
        """Create one authorized new module without overwriting an existing file."""
        return repo.call("create_source", path, content=content)

    @server.tool()
    def move_source(path: str, before: str, to: str) -> str:
        """Move or rename one authorized file to an authorized new path."""
        return repo.call("move_source", path, before=before, to=to)

    @server.tool()
    def delete_source(path: str, before: str) -> str:
        """Delete one explicitly authorized file."""
        return repo.call("delete_source", path, before=before)

    @server.tool()
    def run_tests() -> str:
        """Run the fixed project suite on a fresh isolated copy of this worktree."""
        return repo.call("run_tests")

    server.run(transport="stdio")


if __name__ == "__main__":
    serve(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
