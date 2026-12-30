"""Single pending patch proposal. Only the local Owner endpoint may consume it."""

import copy
import json
import math
import os
import re
import time

import catalog812
from channel import check
from job6 import read_file
import project5
import submission814
import taskplan
from supervise4 import digest, unique_fields


def plan_identity(plan):
    """Compare every frozen field except the per-process repository selection token."""
    saved = copy.deepcopy(plan)
    saved["form"]["repository"].pop("token")
    return taskplan.fingerprint(saved)


REVISION_REASONS = {
    "未指定": "unspecified", "目标不清": "goal", "验收条件不完整": "criteria",
    "范围不合适": "scope", "预算不合适": "budget",
}
CLOSED = {"EXPIRED", "CANCELLED", "REJECTED", "REVISION_REQUESTED", "START_UNCONFIRMED"}
LIMIT = 16_000_000
INVALID = "补丁待办记录异常，停止处理，请核查原件"


BUDGETS = {"standard": (80, 60, 15), "short": (25, 30, 10)}
MODEL_ERRORS = {"未找到本机 CLI": "missing_cli", "模型目录查询超时，可刷新或手填": "catalog_timeout",
                "CLI 退出异常，可刷新或手填": "catalog_exit", "模型目录格式无效，可刷新或手填": "catalog_invalid"}


def normalize_task(raw):
    data = raw.copy()
    limit = data.pop("call_limit", 0)
    budget = data.pop("budget", "standard")
    check(type(budget) is str and budget in BUDGETS, "预算档无效")
    cap = BUDGETS[budget][0]
    check(type(limit) is int and 0 <= limit <= cap, "初始请求上限无效")
    task = submission814.normalize(data)
    count = max(1, len(task["criteria"].splitlines()))
    check((limit or cap) >= project5.intake86.minimum(dict(paced=False), count) + 3, "验收项最低请求预算不足")
    if budget != "standard":
        task["budget"] = budget
    if limit:
        task["call_limit"] = limit
    return task


class Proposals:
    def __init__(self, desk):
        self.desk = desk
        self.manager = desk.manager
        self.pending = None
        self.history = {}
        self.catalog = catalog812.Catalog()
        self.file = self.manager.root / "patch-tasks.json"
        self.preference = None
        self.auto_token = None
        self.saved = None
        try:
            self.restore()
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError):
            raise ValueError(INVALID) from None

    def restore(self):
        if not os.path.lexists(self.file):
            return
        record = json.loads(read_file(self.file, LIMIT), object_pairs_hook=unique_fields)
        data = record["data"]
        check(record["digest"] == digest(data) and data["version"] == 1, INVALID)
        self.saved = record["digest"]
        history = data["history"]
        check(type(history) is dict, INVALID)
        for rid, row in history.items():
            check(re.fullmatch(r"[a-zA-Z0-9_-]{8,64}", rid)
                  and type(row) is list and len(row) == 3 and re.fullmatch("[0-9a-f]{64}", row[0])
                  and row[1] in CLOSED and (row[2] is None or
                      (row[1] == "REVISION_REQUESTED" and row[2] in REVISION_REASONS.values())), INVALID)
        self.history = history
        pref = data["preference"]
        if pref is not None:
            check(set(pref) == {"path", "model", "stamp"} and all(type(v) is str for v in pref.values())
                  and pref["path"].startswith("/") and re.fullmatch("[0-9a-f]{64}", pref["stamp"]), INVALID)
        self.preference = pref
        p = data["pending"]
        if p is None:
            return
        check(set(p) == {"task", "issued", "previous", "selection"}
              and normalize_task(p["task"]) == p["task"] and not p["task"]["grant_id"]
              and p["task"]["request_id"] not in history
              and type(p["issued"]) in (int, float) and math.isfinite(p["issued"]), INVALID)
        selection = p["selection"]
        if selection is not None:
            check(set(selection) == {"path", "identity"} and type(selection["path"]) is str
                  and re.fullmatch("[0-9a-f]{64}", selection["identity"]), INVALID)
        self.pending = dict(p, until=time.monotonic() + min(600, p["issued"] + 600 - time.time()))

    def save(self, pending, history):
        # Publish a decision before starting a project, never after a possibly billable call.
        try:
            if self.saved is None:
                check(not os.path.lexists(self.file), INVALID)
            else:
                old = json.loads(read_file(self.file, LIMIT), object_pairs_hook=unique_fields)
                check(type(old) is dict and old.get("digest") == self.saved == digest(old.get("data")), INVALID)
            state = {k: pending[k] for k in ("task", "issued", "previous", "selection")} if pending else None
            data = dict(version=1, pending=state, history=history, preference=self.preference)
            record = dict(data=data, digest=digest(data))
            check(len(json.dumps(record, ensure_ascii=False).encode()) <= LIMIT, INVALID)
            project5.atomic(self.file, record)
            self.saved = record["digest"]
            self.pending, self.history = pending, history
        except Exception:
            self.manager.broken = True
            raise

    def remember(self, plan):
        token, path, info = self.manager.selected_repo
        check(token == plan["form"]["repository"]["token"] and digest(info) == plan["baseline"], INVALID)
        self.preference = dict(path=path, model=plan["form"]["mainModel"], stamp=info["stamp"])

    def forget(self):
        check(self.preference, "当前没有登记仓库")
        self.preference = None
        self.save(self.pending, self.history)
        if not self.pending:
            self.clear_preselection()

    def clear_preselection(self):
        if self.manager.selected_repo and self.manager.selected_repo[0] == self.auto_token:
            self.manager.selected_repo = None
        self.auto_token = None

    def preselect(self):
        # A saved choice can only preflight the exact same Git identity, HEAD and snapshot.
        m = self.manager
        pref = self.preference
        if not pref or m.selected_repo or m.adoption:
            return
        try:
            m.select_repo(pref["path"])
        except ValueError:
            return
        if m.selected_repo and m.selected_repo[2]["stamp"] != pref["stamp"]:
            m.selected_repo = None
        if m.selected_repo:
            self.auto_token = m.selected_repo[0]

    def recheck(self):
        """Only re-open a previously selected repository after the Owner re-enables access."""
        p = self.pending
        if not p or not p["selection"] or p.get("plan"):
            return
        m = self.manager
        path = p["selection"]["path"]
        if m.adoption or (m.selected_repo and m.selected_repo[1] != path):
            self.finish("EXPIRED")
            return
        try:
            m.select_repo(path)
        except ValueError:
            self.finish("EXPIRED")
            return
        if not m.selected_repo:
            self.finish("EXPIRED")
            return
        self.auto_token = m.selected_repo[0]
        self.panel()
        self.expire()

    def finish(self, status, reason=None):
        if self.pending:
            task = self.pending["task"]
            self.save(None, self.history | {task["request_id"]: [digest(task), status, reason]})
            if status != "START_UNCONFIRMED":
                self.clear_preselection()

    def expire(self):
        if not self.pending:
            return
        m = self.manager
        plan = self.pending.get("plan")
        if (not self.pending["issued"] <= time.time() < self.pending["issued"] + 600
                or m.target or time.monotonic() >= self.pending["until"] or m.active != self.pending["previous"]
                or (plan and (time.time() >= plan["expires"] or not m.selected_repo
                              or plan["form"]["repository"]["token"] != m.selected_repo[0]))):
            self.finish("EXPIRED")

    def panel(self):
        p = self.pending
        if not p or not self.desk.enabled:
            return None
        m = self.manager
        if not p.get("plan") and m.selected_repo and p.get("checked") != m.selected_repo[0]:
            token, path, info = m.selected_repo
            p["checked"] = token
            try:
                check(not info.get("snapshot"), "请检查普通 Git 主仓")
                p.pop("diagnostic", None)
                catalog = self.catalog.get("codex")
                models = catalog["models"]
                if not models:
                    code = MODEL_ERRORS.get(catalog.get("source"), "catalog_empty")
                    p["diagnostic"] = code
                    raise ValueError("未取得 Codex 模型目录，请检查 CLI 后重新预检 · " + code)
                pref = self.preference
                if pref and path == pref["path"] and info["stamp"] == pref["stamp"]:
                    model = pref["model"]
                    if model not in models or not model.startswith("gpt-") or "image" in model:
                        p["diagnostic"] = "preferred_model_missing"
                        raise ValueError("登记的模型不可用，请撤销偏好后重新预检")
                else:
                    model = next((v for v in models if v.startswith("gpt-") and "image" not in v), "")
                if not model:
                    p["diagnostic"] = "no_text_model"
                    raise ValueError("未取得 Codex 文本模型，请检查 CLI 后重新检查仓库")
                calls, minutes, per_request = BUDGETS[p["task"].get("budget", "standard")]
                form = self.desk.freeze(dict(
                    supervisor="codex", main="codex", supervisorModel=model, mainModel=model,
                    maxCalls=p["task"].get("call_limit", calls), minutes=minutes, requestMinutes=per_request, interval=15, authority="auto",
                    desktop=False, limits="", treeWrite=True, share=True, consent=True,
                    repository=dict(token=token, limit=4),
                ))
                plan = dict(task=p["task"], form=form, path=path, baseline=digest(info),
                            issued=p["issued"], expires=p["issued"] + 600, delivery="patch",
                            previous=p["previous"], protocol="candidate-v1")
            except ValueError as exc:
                if p["selection"]:
                    self.finish("EXPIRED")
                    return None
                p["error"] = str(exc)
            else:
                selection = dict(path=path, identity=plan_identity(plan))
                if p["selection"] and p["selection"] != selection:
                    m.selected_repo = None
                    self.finish("EXPIRED")
                    return None
                p = dict(p, selection=selection, plan=plan, pin=taskplan.fingerprint(plan))
                p.pop("error", None)
                self.save(p, self.history)
        card = dict(task=p["task"], error=p.get("error"), pin=p.get("pin"), id=p["task"]["request_id"])
        if p.get("plan"):
            info = m.selected_repo[2]
            card.update(plan=p["plan"], **{k: info[k] for k in ("head", "branch", "files", "tests", "editable")})
        return copy.deepcopy(card)

    def decide(self, data):
        p = self.pending
        check(p and data["id"] == p["task"]["request_id"] and data.get("pin") == p.get("pin"),
              "方案已变化或过期，请刷新")
        if data["action"] not in ("startPatch", "rememberPatch"):
            if data["action"] == "rejectPatch":
                self.finish("REJECTED")
            else:
                reason = data.get("revision_reason", "unspecified")
                check(reason in REVISION_REASONS.values(), "退修原因不支持")
                self.finish("REVISION_REQUESTED", reason)
            return
        plan = p.get("plan")
        m = self.manager
        check(plan and taskplan.authorized(plan, p["pin"], time.time())
              and m.selected_repo and digest(m.selected_repo[2]) == plan["baseline"]
              and m.selected_repo[1] == plan["path"], "方案失效，请重新提交")
        task = plan["task"]
        form = dict(plan["form"], name="Patch · " + task["request_id"], goal=task["goal"], criteria=task["criteria"])
        if data["action"] == "rememberPatch":
            self.remember(plan)
        self.finish("START_UNCONFIRMED")
        try:
            m.start(form, plan["previous"], submission=task, patch_plan=plan)
        finally:
            self.clear_preselection()

    @staticmethod
    def decision(s):
        if s["status"] == "RECONCILE":
            return "inspect"
        if s.get("amendment"):
            return "amendment"
        if s["status"] == "PAUSED" and s["config"].get("patchPlan"):
            return "change" if s.get("changeRequest") and not s.get("changeDeclined") else "pause"
        return (s["ticket"] or {}).get("kind")

    def exceptions(self):
        m = self.manager
        s = m.projects.get(m.active)
        if not s or s["status"] not in ("OWNER", "PAUSED", "RECONCILE"):
            return []
        kind = self.decision(s) or "pause"
        return [dict(project_id=s["id"], request_id=s.get("submission814", {}).get("request_id"),
                     decision=kind, revision=s["rev"], in_flight=bool(s["pending"]))]

    @staticmethod
    def boundary(s):
        return (s["config"].get("candidateMode") and not s["pending"] and not s.get("patchGate")
                and not s.get("result") and not s.get("uncertain") and not s.get("commandClaim")
                and not s.get("requestFailure") and len(s["receipts"]) == s["calls"]
                and not s.get("finalSeal")
                and ((s["status"] in ("RUNNING", "PAUSED") and not s["ticket"])
                     or (s["status"] == "OWNER" and (s["ticket"] or {}).get("kind") == "budget")))

    def propose(self, s, args, reason):
        m = self.manager
        field, add, rev = args.get("field"), args.get("add", 0), args.get("base_revision")
        invalid = "请核对版本、增量和剩余额度，文件数仅可在选定范围前增加"
        if field == "withdraw":
            check(type(rev) is int and rev > 0 and type(add) is int and add == 0, invalid)
            last = s.get("lastChange", {})
            if last.get("decision") == "withdrawn" and last["revision"] == rev:
                check(last["reason"] == reason, invalid)
                return
            req = s.get("amendment")
            check(rev == s["rev"] and req and not req.get("scope") and self.boundary(s), invalid)
            s["lastChange"] = dict(decision="withdrawn", revision=rev, reason=reason,
                                   request=req, at=time.time())
            del s["amendment"]
            project5.log(s, "pause", "调用方撤回增量申请，原授权不变，保持停止派发。")
            m.save(s)
            return
        check(type(rev) is int and rev > 0 and type(add) is int and add > 0
              and field in ("calls", "minutes", "files"), invalid)
        intent = dict(field=field, add=add, base_revision=rev, reason=reason)
        for old in (s.get("amendment"), s.get("lastChange", {}).get("request")):
            if old and all(old[k] == v for k, v in intent.items()):
                return
        now = time.time()
        check(m.active == s["id"] and self.boundary(s) and not s.get("amendment"), "当前无法申请变更")
        before = taskplan.limits(s)
        ceiling = taskplan.ceilings()
        check(rev == s["rev"] and s["created"] <= now < s["deadline"]
              and add <= ceiling[field] - before[field]
              and (field != "files" or (s["phase"] == "DISCOVER" and not s.get("scope86")
                                        and not s["config"].get("target")))
              and (field == "calls" or s["calls"] < before["calls"]), invalid)
        taskplan.propose(s, intent, now)
        project5.log(s, "owner", "调用方提交增量申请，原授权不变。等待 Owner 决定。")
        m.save(s)

    def change_card(self):
        m = self.manager
        s = m.projects.get(m.active)
        if not s or not s.get("amendment") or not self.boundary(s):
            return None
        req = s["amendment"]
        check(digest(s) == m.known[s["id"]] and digest(s["config"]) == s["seal"]
              and req["before"] == taskplan.limits(s) and s["deadline"] == taskplan.deadline(s)
              and s["config"]["patchPlan"] == taskplan.fingerprint(s["ownerPlan"]), INVALID)
        after = req["before"].copy()
        after[req["field"]] += req["add"]
        return dict(project=s["id"], goal=s["config"]["goal"], request=copy.deepcopy(req), after=after,
                    path=s["ownerPlan"]["path"], used=s["calls"], deadline=s["created"] + 60 * after["minutes"],
                    pin=taskplan.fingerprint([self.desk.epoch, m.known[s["id"]], req, after]),
                    expired=not req["issued"] <= time.time() < req["expires"])

    def decide_change(self, data):
        m = self.manager
        card = self.change_card()
        check(card and data["id"] == card["project"] and data["pin"] == card["pin"], "方案已变化或过期，请刷新")
        s = m.projects[m.active]
        req = s["amendment"]
        approve = data["action"] == "approveChange"
        if approve:
            check(not card["expired"], "申请已过期")
            folder = m.folder(s)
            c = s["config"]
            try:
                project5.intake86.inventory(s, folder)
                origin = json.loads(read_file(folder / "contract.json", 2_000_000), object_pairs_hook=unique_fields)
                check(origin["seal"] == digest(origin["config"]) == (s.get("scope86") or {}).get("source", s["seal"])
                      and origin["config"]["patchPlan"] == c["patchPlan"], INVALID)
                check(project5.checkup812._receipts(s, folder), INVALID)
                logs = [row for batch in s.get("workLog", []) for row in batch] + s.get("activeTools", [])
                project5.checkup812._tools(s, folder, logs)
                if c.get("target"):
                    check(project5.targets6.bind(m.target_for(s), m.root, c["target"]) == c["original"], INVALID)
                    expected = s.get("workingDraft") or s["draft"] or c["original"]
                    project5.workspace8.check_target(m.target_for(s), m.root, c["target"], expected)
            except (OSError, ValueError, KeyError, TypeError, IndexError, RuntimeError):
                project5.reconcile(s, "增量授权前核查仓库或回执失败，未扩大权限，停止推进。")
                m.save(s)
                raise ValueError("请核查原项目，未继续") from None
        now = time.time()
        row = dict(request=req, at=now, used=s["calls"], phase=s["phase"],
                   decision="approved" if approve else "rejected")
        if approve:
            check(req["issued"] <= now < req["expires"], "申请已过期")
            row["after"] = card["after"]
            row["pin"] = taskplan.fingerprint(row)
            candidate = dict(s, amendments=s.get("amendments", []) + [row], deadline=card["deadline"])
            taskplan.validate_amendments(candidate)
            s.update(amendments=candidate["amendments"], deadline=candidate["deadline"],
                     status="RUNNING", ticket=None, notification="")
            if req.get("scope"):
                s.update(scope86=req["scope"], phase="PREPARE")
            if s.get("changeRequest"):
                s["changeDeclined"] = True
        s["lastChange"] = row
        del s["amendment"]
        label = {"files": "文件上限", "calls": "请求上限", "minutes": "总分钟数"}[req["field"]]
        project5.log(s, "decision", f"Owner {'批准并继续' if approve else '拒绝，保持停止派发'} · {label} +{req['add']}")
        m.save(s)

    def handle(self, tool, args):
        m = self.manager
        rid = args["request_id"]
        task = None
        if tool == "osas_get_task":
            after, wait = args.get("after_revision", 0), args.get("wait_seconds", 0)
            check(type(after) is int and after >= 0 and type(wait) is int and 0 <= wait <= 20,
                  "等待须为 0–20 秒")
        if tool == "osas_prepare_task":
            check(set(args) - {"call_limit", "budget"} == {"request_id", "goal", "criteria"}, "请检查请求编号、目标和验收条件格式")
            try:
                task = normalize_task(dict(args, grant_id=""))
            except ValueError:
                raise ValueError("请检查请求编号、目标和验收条件格式") from None
        for s in m.projects.values():
            previous = s.get("submission814", {})
            if previous.get("request_id") != rid:
                continue
            check(s["config"].get("patchPlan") and (not task or previous == task), "request conflict")
            view = self.desk.describe(s)
            if tool == "osas_get_task":
                check(after <= view["revision"], "请核对任务编号或待办状态")
            if tool == "osas_request_change":
                reason = project5.clean(args["reason"], 500)
                if (args.get("field", ""), args.get("add", 0), args.get("base_revision", 0)) != ("", 0, 0):
                    self.propose(s, args, reason)
                    view = self.desk.describe(s)
                elif s.get("changeRequest") != reason:
                    check(m.active == s["id"] and s["status"] == "RUNNING"
                          and (not s["pending"] or s["pending"].get("role") in ("supervisor", "main"))
                          and not s.get("changeRequest") and not s.get("patchGate") and not s.get("amendment"), "当前无法申请变更")
                    s.update(changeRequest=reason, status="PAUSED")
                    project5.log(s, "pause", "调用方申请变更，权限未改变。继续仅执行原方案。")
                    m.save(s)
                    view = self.desk.describe(s)
            out = {k: view[k] for k in ("project_id", "request_id", "status", "needs_owner", "decision",
                                        "calls", "max_calls", "deadline", "phase", "progress", "test", "usage")}
            out.update(event_cursor=view["event_cursor"], revision=view["revision"],
                       remaining_criteria=[k for k in s["config"]["acs"] if k not in view["progress"]["passed"]])
            out.update(budget=previous.get("budget", "standard"), request_minutes=s["config"]["requestMinutes"],
                       plan_version=len(s.get("amendments", [])) + 1, limits=taskplan.limits(s),
                       can_request_change=bool(self.boundary(s) and not s.get("amendment")
                                               and time.time() < s["deadline"]))
            if s.get("lastChange"):
                last = s["lastChange"]
                out["last_change"] = dict(decision=last["decision"], base_revision=last["request"]["base_revision"])
            if s.get("amendment") and self.boundary(s):
                req = s["amendment"]
                out["change"] = {k: req[k] for k in ("field", "add", "base_revision", "expires")}
                out["change"]["withdrawable"] = not req.get("scope")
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
            original, status, reason = self.history[rid]
            check(not task or original == digest(task), "request conflict")
            if status == "REVISION_REQUESTED":
                return dict(request_id=rid, status=status, revision_reason=reason)
            if status == "START_UNCONFIRMED":
                return dict(request_id=rid, status=status, needs_owner=True, retry_allowed=False)
            return dict(request_id=rid, status=status)
        if task and not self.pending:
            check(not self.desk.grant and not self.desk.draft and not m.target, "已有待办或当前为预设模式")
            check(not m.active or m.projects[m.active]["status"] in project5.TERMINAL, "当前项目尚未结束")
            self.save(dict(task=task, previous=m.active, issued=time.time(), selection=None,
                           until=time.monotonic() + 600), self.history)
            self.preselect()
            self.panel()
        p = self.pending
        check(p and rid == p["task"]["request_id"], "请核对任务编号或待办状态")
        check(not task or task == p["task"], "request conflict")
        check(tool != "osas_request_change", "当前无法申请变更")
        status = "AWAITING_OWNER" if p.get("plan") else "PREFLIGHT_BLOCKED" if p.get("error") else "SELECT_REPOSITORY"
        result = dict(request_id=rid, status=status, needs_owner=True, expires_at=p["issued"] + 600)
        if p.get("diagnostic"):
            result["diagnostic"] = p["diagnostic"]
        if p.get("plan"):
            f = p["plan"]["form"]
            result.update(budget=p["task"].get("budget", "standard"), max_calls=f["maxCalls"],
                          minutes=f["minutes"], request_minutes=f["requestMinutes"])
        return result
