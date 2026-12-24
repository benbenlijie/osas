"""Optional, separately approved fast-forward of a verified, exported local candidate."""

from pathlib import Path
import time

from channel import check
import repository86
from supervise4 import digest
import targets6
import workspace8


def approval(s):
    t = s["ticket"]
    target = s["config"]["target"]
    return digest(
        [
            "local-ff-only",
            s["id"],
            t["id"],
            t["expiresAt"],
            target["branch"],
            target["head"],
            s["result"]["receipt"]["resultSha"],
            targets6.proposal(s),
        ]
    )


def apply(path, state, s, req):
    git = targets6.git
    c = s["config"]
    target = c["target"]
    head = target["head"]
    check(
        c.get("allowMerge") is True and not c["repository"].get("snapshot")
        and target.get("layout") == "auto86"
        and req == s["pending"]
        and req["proposal"] == s["result"]["proposal"] == targets6.proposal(s)
        and s["result"]["receipt"]["exported"] is True,
        "无合并授权",
    )
    targets6.confirm(path, state, s)
    cfg, tree, files = workspace8.check_target(path, state, target, s["draft"])
    repo = Path(cfg["root"])
    check(repository86.snapshot(repo, state)[0]["stamp"] == c["repository"]["stamp"], "原仓已变化")
    check(workspace8.test_candidate(path, state, target, s["draft"]) == "PASS", "复测失败")
    targets6.confirm(path, state, s)
    check(time.time() < req["expiresAt"], "合并票过期")
    names = sorted(x["path"] for x in s["changes"])
    check(names and set(names) <= set(target["files"]), "变更越界")
    added=[k for k in names if target['files'][k] is None]
    if added:
        git(tree,'add','--',*added)
        check(sorted(git(tree,'diff','--cached','--name-only',head,'--').decode().splitlines())==added
              and time.time()<req['expiresAt'],'新增暂存异常')
    git(
        tree,
        "-c",
        "user.name=OSAS local",
        "-c",
        "user.email=osas@localhost",
        "commit",
        "--no-gpg-sign",
        "--only",
        "-m",
        "feat(osas): approved local project " + s["id"],
        "--",
        *names,
    )
    commit = git(tree, "rev-parse", "HEAD").decode().strip()
    check(
        git(tree, "rev-list", "--parents", "-1", commit).decode().split() == [commit, head]
        and git(tree, "symbolic-ref", "HEAD").decode().strip() == "refs/heads/codex/" + target["tree"]
        and repository86.read_sources(tree, commit) == files,
        "候选提交与批准内容不符",
    )
    check(
        repository86.snapshot(repo, state)[0]["stamp"] == c["repository"]["stamp"]
        and time.time() < req["expiresAt"],
        "合并前基线或时限变化",
    )
    git(repo, "merge", "--ff-only", "--no-autostash", "--no-edit", commit)
    check(
        targets6.repo_identity(repo, state) == (target["branch"], commit)
        and repository86.read_sources(repo, commit) == files,
        "合并回读失败",
    )
    return dict(
        head=commit,
        base=head,
        branch=target["branch"],
        paths=names,
        patchSha=s["result"]["receipt"]["resultSha"],
    )
