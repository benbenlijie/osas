"""Prepare without a provider, or independently score a frozen repo candidate.
This has no engine invocation, operation approval or paid/S5 certification path.
"""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import random
import secrets
import shlex
import sys

from channel import check
from job6 import directory, read_file, sha
from supervise4 import digest, unique_fields
from targets6 import git, public, proposal, bind

LABEL = "隔离验收 · 清单校对 v1"
SCOPE = "仅修正 manifest.json 的 accepted、conflicts 和 totals；不执行代码，不对外发布。"
CASE = dict(
    name=LABEL,
    goal="修复清单：按批次及单号去重、隔离冲突，计算各批有效金额。保留原始记录及所有无关字段。",
    criteria="仅更新 accepted 和 conflicts。以 batch/id 字符串为键，同键同分值只收一次，不同分值则整键冲突。accepted 是无冲突键的升序数组，conflicts 是冲突键的升序数组。本步 totals 保持 null。\n保持前一步两个数组正确；将 totals 从 null 更新为按 batch 汇总 accepted 的 cents 整数对象。最终以本项取代前一步 totals 临时要求。",
    source="",
    limits="每轮仅做当前一步，返回完整 JSON 文件；第二轮审查第一项时以最终 totals 规则为准。",
    authority="auto",
    interval=1,
    minutes=15,
    maxCalls=18,
    paced=True,
)


def sample(seed):
    rng = random.Random(seed)
    rows = []
    for batch in ("AC", "BE", "ZH"):
        for i in range(4):
            row = dict(batch=batch, id=f"{i:03}", cents=rng.randrange(1, 1000))
            rows.append(row)
            if i == 0:
                rows.append(row.copy())
            if i == 2:
                rows.append(dict(row, cents=row["cents"] + 1))
    rng.shuffle(rows)
    return dict(version=1, seed=seed, records=rows, accepted=[], conflicts=[], totals=None)


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def prepare(root):
    check(root.is_absolute() and root.resolve() == root and not os.path.lexists(root), "要求全新绝对目录")
    root.mkdir(mode=0o700)
    repo = root / "repo"
    repo.mkdir(mode=0o700)
    content = encode(sample(secrets.randbits(32)))
    with (repo / "manifest.json").open("xb") as out:
        out.write(content)
    git(repo, "init", "-q", "--template=", "-b", "codex/isolated-test")
    git(repo, "add", "--", "manifest.json")
    git(
        repo,
        "-c",
        "user.name=OSAS Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit",
        "-qm",
        "fixture",
    )
    target = dict(
        kind="repo",
        label=LABEL,
        scope=SCOPE,
        root=str(repo),
        branch="codex/isolated-test",
        file="manifest.json",
        fileSha=sha(content),
        head=git(repo, "rev-parse", "HEAD").decode().strip(),
    )
    with (root / "target.json").open("xb") as out:
        out.write(encode(target))
    return public(target)["fingerprint"]


def expected(src):
    values = {}
    for row in src["records"]:
        values.setdefault(row["batch"] + "/" + row["id"], set()).add(row["cents"])
    good = sorted(k for k, v in values.items() if len(v) == 1)
    bad = sorted(set(values) - set(good))
    totals = Counter()
    for key in good:
        totals[key.split("/")[0]] += next(iter(values[key]))
    return dict(src, accepted=good, conflicts=bad), dict(
        src, accepted=good, conflicts=bad, totals=dict(totals)
    )


def read(path):
    return json.loads(read_file(path, 8000000), object_pairs_hook=unique_fields)


def validate_input(root, c):
    target = read(root / "target.json")
    data = read_file(root / "repo" / "manifest.json", 96000, private=False)
    src = json.loads(data, object_pairs_hook=unique_fields)
    check(
        target["kind"] == "repo"
        and target["branch"] == "codex/isolated-test"
        and data == encode(sample(src["seed"])) == c["original"].encode()
        and target["root"] == str(root / "repo")
        and target["file"] == "manifest.json"
        and target["scope"] == SCOPE
        and target["label"] == LABEL
        and public(target) == c["target"]
        and target["fileSha"] == sha(data)
        and bind(root / "target.json", root / "state", c["target"]) == c["original"],
        "输入变更",
    )
    return data, src


def score(root):
    from project5 import accept, prompt

    root = directory(root)
    folders = list(directory(root / "state").glob("job-*"))
    check(len(folders) == 1, "需要唯一项目")
    folder = directory(folders[0])
    record = read(folder / "state.json")
    s = record["state"]
    c = s["config"]
    check(
        s["version"] == "8.15"
        and c["approvalSeconds"] == 600
        and c.get("trial") == "manifest.v1"
        and folder.name == "job-" + s["id"]
        and record["digest"] == digest(s)
        and digest(c) == s["seal"]
        and s["status"] == "OWNER"
        and s["ticket"]["kind"] == "execute"
        and not s["pending"]
        and not s.get("result")
        and s["ticket"]["proposal"] == proposal(s),
        "需要尚未执行的完整候选",
    )
    check(
        all(c[k] == v for k, v in CASE.items() if k != "criteria")
        and c["acs"] == dict(zip(("AC01", "AC02"), CASE["criteria"].splitlines()))
        and c["supervisorModel"]
        and c["mainModel"]
        and not s["decisions"]
        and not any(e["kind"] in ("pause", "resume", "decision", "execute", "error") for e in s["events"])
        and sum(e["kind"] == "owner" for e in s["events"]) == 1,
        "配置不符或发生人工干预",
    )
    data, src = validate_input(root, c)
    check(
        len(s["receipts"]) == s["calls"] == len(list(folder.glob("turn-*.json"))) <= c["maxCalls"]
        and len(set(s["sessions"].values())) == 2
        and s["deadline"] == s["created"] + 60 * c["minutes"],
        "会话或预算不一致",
    )
    # Replay every actual request, not just the latest saved draft.
    r = dict(
        id=s["id"],
        config=c,
        seal=s["seal"],
        sessions=s["sessions"],
        phase="READY",
        calls=0,
        review={},
        draft="",
        drafts=[],
        events=[],
        decisions=[],
        assignment=None,
        nextCheck=0,
        deadline=s["deadline"],
        status="RUNNING",
        receipts=[],
    )
    prior = s["created"]
    goal_times = []
    turns = []
    marks = []
    periodic = False
    truth = expected(src)
    for n, receipt in enumerate(s["receipts"], 1):
        item = read(folder / f"turn-{n:02}.json")
        req = item["request"]
        phase = req["phase"]
        at = req["at"]
        role = "main" if phase in ("READY", "ACK", "WORK") else "supervisor"
        check(
            r["status"] == "RUNNING"
            and prior <= at <= receipt["end"] <= s["deadline"]
            and req["tag"] == f"{s['id']}-{n}"
            and req["role"] == role
            and item["session"] == s["sessions"][role]
            and item["prompt"] == prompt(r, phase, req["tag"])
            and req["inputSha"] == digest(item["prompt"])
            and receipt
            == dict(**req, session=item["session"], end=receipt["end"], outputSha=digest(item["reply"])),
            "轮次证据不一致",
        )
        if phase == "GOAL":
            check(not goal_times or at >= goal_times[-1] + 60, "过早定时检查")
            if r.pop("waitingForCheck", False):
                periodic = True
            goal_times.append(receipt["end"])
        else:
            check(
                goal_times
                and not r.get("waitingForCheck")
                and phase == r["phase"]
                and at < goal_times[-1] + 60,
                "次序或到期检查缺失",
            )
        r["calls"] = n
        r["receipts"].append(receipt)
        accept(r, req, item["reply"])
        if phase == "REVIEW" and all(v["verdict"] == "PASS" for v in r["review"].values()):
            try:
                match = digest(json.loads(r["draft"], object_pairs_hook=unique_fields)) == digest(
                    truth[len(r["review"]) - 1]
                )
            except (ValueError, RecursionError):
                match = False
            marks.append(match)
        turns.append(digest(item))
        prior = receipt["end"]
    check(
        periodic
        and len(marks) == 2
        and r["phase"] == "GATE"
        and r["draft"] == s["draft"]
        and r["review"] == s["review"]
        and r["preview"] == s["preview"]
        and r["ticket"]["proposal"] == s["ticket"]["proposal"],
        "缺少自动跨轮续派或结果不一致",
    )
    return dict(
        case="manifest.v1",
        job=s["id"],
        seed=src["seed"],
        inputSha=sha(data),
        seal=s["seal"],
        turnsSha=digest(turns),
        draftSha=sha(s["draft"].encode()),
        requests=len(turns),
        requestedModels={role: [c[role], c[role + "Model"]] for role in ("main", "supervisor")},
        ackCount=sum(row["phase"] == "ACK" for row in s["receipts"]),
        wallStart=s["created"],
        wallEnd=prior,
        codeSha=digest(
            {
                name: sha(Path(__file__).with_name(name).read_bytes())
                for name in ("trial6.py", "engines5.py", "project5.py", "targets6.py", "job6.py", "launch.py")
            }
        ),
        goalChecks=len(goal_times),
        elapsedSeconds=round(prior - s["created"], 2),
        recordedInterventions=0,
        acceptedMilestonesCorrect=marks,
        fixture="MATCH" if all(marks) else "MISMATCH",
        payment="NOT_ASSESSED",
        unattendedS5="NOT_ASSESSED",
        ownerDelivery="NOT_ASSESSED",
    )


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "score"])
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "prepare":
            print("隔离预设指纹：", prepare(args.root))
            print(
                shlex.join(
                    [
                        sys.executable,
                        "-B",
                        str(Path(__file__).resolve().with_name("launch.py")),
                        "--state",
                        str(args.root / "state"),
                        "--target",
                        str(args.root / "target.json"),
                    ]
                )
            )
            return 0
        report = score(args.root)
        print(json.dumps(report, indent=2))
        return 0 if report["fixture"] == "MATCH" else 1
    except Exception:
        print("INCOMPLETE：路径、权限、验收配置或完整原件不符合要求；请保留现场。", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
