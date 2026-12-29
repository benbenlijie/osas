"""Per-turn Codex options and a narrow tool event protocol."""

import json
import os
from pathlib import Path
import re
import sys

from channel import check


def settings():
    try:
        import tomllib
    except ImportError:
        import tomli as tomllib
    cfg = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "config.toml"
    servers = tomllib.loads(cfg.read_text()).get("mcp_servers", {}) if cfg.is_file() else {}
    check(
        "osas_tree" not in servers and all(re.fullmatch(r"[a-zA-Z0-9_-]+", n) for n in servers),
        "MCP 配置冲突",
    )
    flags = [v for name in servers for v in ("-c", "mcp_servers." + name + ".enabled=false")]
    for feature in ["multi_agent_v2", "memories", "code_mode", "skill_mcp_dependency_install"]:
        flags.extend(["--disable", feature])
    return flags


FIELDS = {
    "list_sources": set(),
    "read_source": {"path"},
    "replace_source": {"path", "before", "old", "new"},
    "create_source": {"path","content"},
    "move_source": {"path", "before", "to"},
    "delete_source": {"path", "before"},
    "run_tests": set(),
    "run_command": {"argv", "cwd", "seconds"},
}


def decode(reply, tag):
    from supervise4 import unique_fields

    obj = json.loads(reply, object_pairs_hook=unique_fields)
    check(type(obj) is dict and obj.pop("tag", None) == tag, "工作树工具回执过期")
    if (set(obj) in ({"worked"}, {"worked", "disclosure"}) and obj["worked"] is True
            or set(obj) == {"ask"}):
        return None
    check(
        set(obj) == {"tools"} and type(obj["tools"]) is list and 1 <= len(obj["tools"]) <= 8,
        "工具请求格式无效",
    )
    for call in obj["tools"]:
        check(type(call) is dict and type(call.get("tool")) is str, "未授权工具或字段")
        op = call["tool"]
        if op == "run_command":
            argv = call.get("argv")
            cwd = call.get("cwd", "")
            check(
                len(obj["tools"]) == 1
                and set(call) <= {"tool"} | FIELDS[op]
                and type(argv) is list
                and 1 <= len(argv) <= 64
                and all(type(arg) is str and "\0" not in arg for arg in argv)
                and type(cwd) is str and "\0" not in cwd
                and ("seconds" not in call or type(call["seconds"]) is int),
                "命令请求格式无效或未单独成批",
            )
            continue
        check(
            op in FIELDS
            and set(call) == {"tool"} | FIELDS[op]
            and all(type(v) is str for v in call.values()),
            "未授权工具或字段",
        )
    return obj["tools"]


async def run_tools(tree, folder, target, tag, batch):
    """Only the controller dispatches model-selected tool calls; no arbitrary command string."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from datetime import timedelta
    from job6 import read_file
    from supervise4 import unique_fields

    server = StdioServerParameters(
        command=sys.executable,
        env={"CODEX_HOME": os.environ["CODEX_HOME"]} if "CODEX_HOME" in os.environ else None,
        cwd=tree,
        args=[
            "-I",
            "-B",
            str(Path(__file__).with_name("tools8.py").resolve()),
            str(folder),
            str(target),
            tag,
        ],
    )
    replies = []
    async with stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()
        for call in batch:
            op = call["tool"]
            result = await client.call_tool(
                op, {k: call[k] for k in FIELDS[op] if k in call}, read_timeout_seconds=timedelta(seconds=35)
            )
            check(not result.isError and len(result.content) == 1, "MCP 调用失败")
            resp = json.loads(result.content[0].text, object_pairs_hook=unique_fields)
            replies.append(dict(tool=op, path=call.get("path"), result=resp))
    rows = [
        json.loads(row, object_pairs_hook=unique_fields)
        for row in read_file(folder / ("tools-" + tag + ".jsonl"), 262144).splitlines()
    ]
    check(
        [row["tool"] for row in rows] == [op["tool"] for op in batch]
        and all(row["tag"] == tag for row in rows),
        "工具日志不匹配",
    )
    return rows, replies
