"""Single pending patch proposal. Only the local Owner endpoint may consume it."""

import copy
import time

import catalog812
from channel import check
import project5
import submission814
import taskplan
from supervise4 import digest


class Proposals:
    def __init__(self, desk):
        self.desk = desk
        self.manager = desk.manager
        self.pending = None
        self.history = {}
        self.catalog = catalog812.Catalog()

    def finish(self, status):
        if self.pending:
            task = self.pending["task"]
            self.history[task["request_id"]] = (digest(task), status)
            self.pending = None

    def expire(self):
        if not self.pending:
            return
        m = self.manager
        plan = self.pending.get("plan")
        if (time.monotonic() >= self.pending["until"] or m.active != self.pending["previous"]
                or (plan and (time.time() >= plan["expires"] or not m.selected_repo
                              or plan["form"]["repository"]["token"] != m.selected_repo[0]))):
            self.finish("EXPIRED")

    def panel(self):
        p = self.pending
        if not p:
            return None
        m = self.manager
        if not p.get("plan") and m.selected_repo and p.get("checked") != m.selected_repo[0]:
            token, path, info = m.selected_repo
            p["checked"] = token
            try:
                check(not info.get("snapshot"), "请检查普通 Git 主仓")
                models = self.catalog.get("codex")["models"]
                model = next((v for v in models if v.startswith("gpt-") and "image" not in v), "")
                check(model, "未取得 Codex 文本模型，请检查 CLI 后重新检查仓库")
                form = self.desk.freeze(dict(
                    supervisor="codex", main="codex", supervisorModel=model, mainModel=model,
                    maxCalls=80, minutes=60, requestMinutes=15, interval=15, authority="auto",
                    desktop=False, limits="", treeWrite=True, share=True, consent=True,
                    repository=dict(token=token, limit=4),
                ))
                p["plan"] = dict(task=p["task"], form=form, path=path, baseline=digest(info),
                                 issued=p["issued"], expires=p["issued"] + 600, delivery="patch",
                                 previous=p["previous"], protocol="candidate-v1")
                p["pin"] = taskplan.fingerprint(p["plan"])
                p.pop("error", None)
            except ValueError as exc:
                p["error"] = str(exc)
        card = dict(task=p["task"], error=p.get("error"), pin=p.get("pin"), id=p["task"]["request_id"])
        if p.get("plan"):
            info = m.selected_repo[2]
            card.update(plan=p["plan"], **{k: info[k] for k in ("head", "branch", "files", "tests", "editable")})
        return copy.deepcopy(card)

    def decide(self, data):
        p = self.pending
        check(p and data["id"] == p["task"]["request_id"] and data.get("pin") == p.get("pin"),
              "方案已变化或过期，请刷新")
        if data["action"] != "startPatch":
            self.finish("REJECTED" if data["action"] == "rejectPatch" else "REVISION_REQUESTED")
            return
        plan = p.get("plan")
        m = self.manager
        check(plan and taskplan.authorized(plan, p["pin"], time.time())
              and m.selected_repo and digest(m.selected_repo[2]) == plan["baseline"]
              and m.selected_repo[1] == plan["path"], "方案失效，请重新提交")
        task = plan["task"]
        form = dict(plan["form"], name="Patch · " + task["request_id"], goal=task["goal"], criteria=task["criteria"])
        self.finish("START_UNCONFIRMED")
        m.start(form, plan["previous"], submission=task, patch_plan=plan)

    def handle(self, tool, args):
        m = self.manager
        rid = args["request_id"]
        task = None
        if tool == "osas_prepare_task":
            check(set(args) == {"request_id", "goal", "criteria"}, "请检查请求编号、目标和验收条件格式")
            try:
                task = submission814.normalize(dict(args, grant_id=""))
            except ValueError:
                raise ValueError("请检查请求编号、目标和验收条件格式") from None
        for s in m.projects.values():
            previous = s.get("submission814", {})
            if previous.get("request_id") != rid:
                continue
            check(s["config"].get("patchPlan") and (not task or previous == task), "request conflict")
            view = self.desk.describe(s)
            if tool == "osas_request_change":
                reason = project5.clean(args["reason"], 500)
                if s.get("changeRequest") != reason:
                    check(m.active == s["id"] and s["status"] == "RUNNING"
                          and (not s["pending"] or s["pending"].get("role") in ("supervisor", "main"))
                          and not s.get("changeRequest") and not s.get("patchGate"), "当前无法申请变更")
                    s.update(changeRequest=reason, status="PAUSED")
                    project5.log(s, "pause", "调用方申请变更，权限未改变。继续仅执行原方案。")
                    m.save(s)
                    view = self.desk.describe(s)
            out = {k: view[k] for k in ("project_id", "request_id", "status", "needs_owner", "decision",
                                        "calls", "max_calls", "deadline", "phase", "progress", "test")}
            if s["status"] == "PAUSED":
                out.update(needs_owner=True, decision="change" if s.get("changeRequest") and not s.get("changeDeclined") else "pause")
            if s["status"] == "RECONCILE":
                out.update(decision="inspect", retry_allowed=False)
                failure = s.get("cliFailure")
                if failure and failure["tag"] == (s["pending"] or {}).get("tag"):
                    out["failure"] = {k: failure[k] for k in ("stage", "code", "hint") if k in failure}
            if s["status"] == "PATCH_READY":
                receipt = s["result"]["receipt"]
                out.update(artifact="job-" + s["id"] + "/review.patch", sha256=receipt["resultSha"],
                           head=receipt["head"], changed_files=receipt["changedFiles"], applied=False,
                           owner_accepted=False, verification=project5.patch_verification(s))
            return out
        if rid in self.history:
            original, status = self.history[rid]
            check(not task or original == digest(task), "request conflict")
            return dict(request_id=rid, status=status)
        if task and not self.pending:
            check(not self.desk.grant and not self.desk.draft and not m.target, "已有待办或当前为预设模式")
            check(not m.active or m.projects[m.active]["status"] in project5.TERMINAL, "当前项目尚未结束")
            self.pending = dict(task=task, previous=m.active, issued=time.time(), until=time.monotonic() + 600)
            self.panel()
        p = self.pending
        check(p and rid == p["task"]["request_id"], "请核对任务编号或待办状态")
        check(not task or task == p["task"], "request conflict")
        check(tool != "osas_request_change", "当前无法申请变更")
        status = "AWAITING_OWNER" if p.get("plan") else "PREFLIGHT_BLOCKED" if p.get("error") else "SELECT_REPOSITORY"
        return dict(request_id=rid, status=status, needs_owner=True)
