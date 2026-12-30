"""Owner grants live in one controller process. Never expose the browser API to a model."""

import copy
import re
import secrets
import time

from channel import check
import taskplan
import engines5
import events815
import reserve815
import inbox812
import project5
import patchtask
import sessions814
import supervision81
import submission814
from supervise4 import digest


class Desk:
    def __init__(self, manager):
        self.manager = manager
        self.patches = patchtask.Proposals(self)
        self.enabled = False
        self.epoch = secrets.token_hex(16)
        self.grant = self.draft = self.manage = self.paused = None

    def expire(self):
        self.patches.expire()
        m = self.manager
        current = m.projects.get(m.active)
        if self.grant and (
            time.monotonic() >= self.grant["until"]
            or time.time() > self.grant["summary"]["latestStart"]
            or (current and (current["status"] == "RECONCILE" or current.get("uncertain"))
                and self.grant["summary"]["remaining"] < self.grant["summary"]["uses"])
            or m.active != self.grant["previous"]
            or self.grant["selection"] != (m.selected_repo or [None])[0]
        ):
            self.grant = None
        if self.manage != m.active or (
            self.manage and m.projects[self.manage]["status"] in project5.TERMINAL
        ):
            self.manage = self.paused = None

    def panel(self):
        with self.manager.lock:
            self.expire()
            return dict(
                enabled=self.enabled,
                draft=copy.deepcopy(self.draft),
                patch=self.patches.panel(),
                change=self.patches.change_card(), exceptions=self.patches.exceptions(),
                manage=self.manage,
                grant=self.grant["summary"].copy() if self.grant else None,
            )

    def owner(self, data):
        """Called only by authenticated browser requests, never by the local tool listener."""
        m = self.manager
        with m.lock:
            self.expire()
            check(not m.broken and not m.shutdown.is_set(), "服务不可用")
            action = data["action"]
            if action in ("approveChange", "rejectChange"):
                self.patches.decide_change(data)
            elif action in ("enable", "disable"):
                self.enabled = action == "enable"
                if self.enabled:
                    self.patches.recheck()
                else:
                    self.patches.finish("CANCELLED")
                    self.epoch = secrets.token_hex(16)
                    self.grant = self.draft = self.manage = self.paused = None
            else:
                check(self.enabled, "请先开启 MCP")
                if action == "forgetPatch":
                    self.patches.forget()
                elif action in ("startPatch", "rememberPatch", "rejectPatch", "revisePatch"):
                    self.patches.decide(data)
                elif action == "revoke":
                    self.grant = self.manage = self.paused = None
                elif action == "manage":
                    check(data["id"] and data["id"] == m.active and not m.target, "请选择当前非预设项目")
                    s = m.projects[m.active]
                    check(s["status"] in ("RUNNING", "PAUSED"), "当前项目不可委托")
                    self.manage = m.active
                elif action == "reject":
                    check(self.draft and data["draft"] == self.draft, "待办有变，请刷新")
                    self.draft = None
                elif action in ("grant", "approve"):
                    check(
                        not m.target and not self.patches.pending
                        and m.active == data["previous"]
                        and not self.grant
                        and (not m.active or m.projects[m.active]["status"] in project5.TERMINAL),
                        "已有项目或委托，请先核对",
                    )
                    check(
                        data.get("draft") == self.draft and bool(self.draft) == (action == "approve"),
                        "待办有变，请重新核对",
                    )
                    form = self.freeze(data["form"])
                    policy = data.get("reuse")
                    uses, duration, reserve_time = 1, 600, 0
                    if policy is not None:
                        check(
                            action == "grant" and type(policy) is dict and set(policy) == {"uses", "hours"}
                            and type(policy["uses"]) is int and 2 <= policy["uses"] <= 10
                            and type(policy["hours"]) is int and 1 <= policy["hours"] <= 168
                            and not form.get("confirmSnapshot"),
                            "复用仅限文本或干净 Git 主仓，2–10 次，1–168 小时",
                        )
                        uses, duration = policy["uses"], policy["hours"] * 3600
                        reserve_time = form["minutes"] * 60
                        check(duration > reserve_time, "复用时限必须大于单个项目时长")
                    if self.draft:
                        self.launch(self.draft, form)
                        self.draft = None
                    else:
                        end = time.time() + duration
                        self.grant = dict(
                            previous=m.active,
                            form=form,
                            selection=(m.selected_repo or [None])[0],
                            until=time.monotonic() + duration,
                            summary=dict(
                                grant_id=secrets.token_hex(16),
                                uses=uses,
                                remaining=uses,
                                totalCalls=uses * form["maxCalls"],
                                expiresAt=end,
                                latestStart=end - reserve_time,
                                head=m.selected_repo[2]["head"] if "repository" in form else None,
                                fileLimit=form.get("repository", {}).get("limit"),
                                allowCreate=bool(form.get("allowCreate")),
                                allowDocs=bool(form.get("allowDocs")),
                                allowMove=bool(form.get("allowMove")),
                                allowDelete=bool(form.get("allowDelete")),
                                allowCommands=form.get("allowCommands", False),
                                commandSeconds=form.get("commandSeconds", 30),
                                commandCalls=form.get("commandCalls", 5),
                                commandOutput=form.get("commandOutput", 8192),
                                commandNetwork=form.get("commandNetwork", False),
                                mode="worktree" if "repository" in form else "text",
                                **{
                                    k: form[k]
                                    for k in (
                                        "supervisor",
                                        "supervisorModel",
                                        "main",
                                        "mainModel",
                                        "maxCalls",
                                        "minutes",
                                        "requestMinutes",
                                        "interval",
                                        "authority",
                                    )
                                },
                            ),
                        )
                else:
                    raise ValueError("不支持此委托操作")
            return self.panel()

    def freeze(self, raw):
        m = self.manager
        allowed = {
            "supervisor",
            "main",
            "supervisorModel",
            "mainModel",
            "maxCalls",
            "minutes",
            "interval",
            "requestMinutes",
            "authority",
            "desktop",
            "limits",
            "treeWrite",
            "share",
            "repository",
            "continuous",
            "allowCreate",
            "allowDocs",
            "allowMove",
            "allowDelete",
            "allowCommands",
            "commandSeconds",
            "commandCalls",
            "commandOutput",
            "commandNetwork",
            "autoRecover",
            "autoRework",
            "confirmSnapshot",
            "consent",
        }
        check(
            type(raw) is dict and raw.keys() <= allowed and raw.get("consent") is True,
            "请核对委托权限与费用；不支持接管、预设、合并或记忆",
        )
        form = dict(copy.deepcopy(raw), strict=True, source="", name="MCP", goal="MCP", criteria="MCP")
        c = project5.validate(form, engines5.installed())
        check(c["mainModel"] and c["supervisorModel"], "请明确填写两个模型")
        form["requestMinutes"] = c["requestMinutes"]
        if "repository" in form:
            choice = form["repository"]
            check(
                m.selected_repo
                and choice["token"] == m.selected_repo[0]
                and set(choice) == {"token", "limit"},
                "请重新检查目录",
            )
            info = m.selected_repo[2]
            check(bool(info.get("snapshot")) == (form.get("confirmSnapshot") is True), "请核对快照授权")
            project5.intake86.configure(form, c, info)
        else:
            check(
                not any(
                    form.get(k)
                    for k in (
                        "treeWrite",
                        "share",
                        "continuous",
                        "allowCreate",
                        "allowDocs",
                        "allowMove",
                        "allowDelete",
                        "allowCommands",
                        "commandNetwork",
                        "autoRecover",
                        "autoRework",
                        "confirmSnapshot",
                    )
                ),
                "文本委托不得包含工作树权限",
            )
            m.configure_existing(c, form)
        return form

    def launch(self, task, form, deadline=None):
        m = self.manager
        form = dict(
            form,
            name="MCP · " + task["request_id"],
            goal=task["goal"],
            criteria=task["criteria"] or ("" if "repository" in form else "完成根目标，逐项核实交付结果"),
        )
        m.start(form, m.active, submission=task, grant_deadline=deadline)
        self.manage = m.active
        self.paused = None
        return self.describe(m.projects[m.active])

    def submit(self, args):
        try:
            task = submission814.normalize(args)
        except ValueError:
            raise ValueError("请检查请求编号、目标和验收条件格式") from None
        m = self.manager
        for s in m.projects.values():
            if submission814.replay(s.get("submission814"), task):
                return self.describe(s)
        check(not self.patches.pending and task["request_id"] not in self.patches.history, "已有待办或当前为预设模式")
        if submission814.replay(self.draft, task):
            return dict(status="AWAITING_OWNER", request_id=task["request_id"])
        check(not self.draft and not m.target, "已有待办或当前为预设模式")
        if not task["grant_id"]:
            check(not self.grant, "请使用当前委托编号或先撤销委托")
            self.draft = task
            return dict(status="AWAITING_OWNER", request_id=task["request_id"])
        check(self.grant and self.grant["summary"]["grant_id"] == task["grant_id"], "委托无效或已过期")
        check(not m.active or m.projects[m.active]["status"] in project5.TERMINAL, "当前项目尚未结束")
        grant, self.grant = self.grant, None  # Fail closed on uncertain launch, never refund.
        form, summary = grant["form"], grant["summary"]
        if summary["uses"] == 1:
            return self.launch(task, form)
        deadline = min(summary["expiresAt"], time.time() + grant["until"] - time.monotonic())
        reserved = reserve815.reserve(summary["remaining"], int(time.time()), int(deadline),
                                      form["minutes"], form["maxCalls"])
        selected = m.selected_repo if "repository" in form else None
        result = self.launch(task, form, deadline)
        if reserved["remaining"] and result["status"] == "RUNNING":
            # Manager consumes the browser selection. Keep this exact frozen baseline only;
            # Manager.start will re-check the entire repo, identity and clean HEAD on each use.
            m.selected_repo = selected
            grant.update(previous=m.active, selection=selected[0] if selected else None)
            summary["remaining"] = reserved["remaining"]
            self.grant = grant
        return result

    @staticmethod
    def pause_count(s):
        # A receipt can change the revision while a pause drains. A later Owner pause is distinct.
        return sum(e["kind"] == "pause" for e in s["events"])

    def describe(self, s):
        m = self.manager
        c = s["config"]
        check(digest(s) == m.known[s["id"]] and digest(c) == s["seal"], "项目记录不一致")
        latest = s.get("check") or {}
        review = supervision81.current_review(s) if c.get("oversight") else s["review"]
        clock = s.get("requestFailure") or {}
        if s["pending"] and s["pending"].get("role") and s["status"] in ("RUNNING", "PAUSED"):
            clock = m.request_clock(s, time.time())
        return dict(
            project_id=s["id"],
            name=c["name"],
            status=s["status"],
            revision=s["rev"],
            current_step=(s.get("pending") or {}).get("phase", s["phase"]),
            progress=dict(
                total=len(c["acs"]),
                goal_checks=len(s.get("checkpoints", [])),
                passed=[k for k in c["acs"] if review.get(k, {}).get("verdict") == "PASS"],
            ),
            request_id=s.get("submission814", {}).get("request_id"),
            phase=s["phase"],
            decision=self.patches.decision(s),
            needs_owner=bool(self.patches.decision(s)) or s["status"] in ("OWNER", "RECONCILE"),
            can_manage=self.manage == s["id"] and s["status"] in ("RUNNING", "PAUSED"),
            can_resume=(
                self.paused == (s["id"], self.pause_count(s))
                and not s["pending"]
                and s["status"] == "PAUSED"
                and not s["ticket"] and not s.get("amendment")
                and s["calls"] < taskplan.max_calls(s)
                and time.time() < s["deadline"]
            ),
            message_block=inbox812.blocked(s, time.time()),
            sessions=sessions814.describe(s),
            calls=s["calls"],
            max_calls=taskplan.max_calls(s),
            usage=project5.usage_summary(s),
            receipts=len(s["receipts"]),
            deadline=s["deadline"],
            goal_check=latest.get("verdict"),
            next_check=s["nextCheck"],
            test=(s.get("testReceipt") or {}).get("status"),
            request_clock={
                k: clock[k]
                for k in ("cutoff", "elapsed", "remaining", "lastOutput", "long", "reason")
                if k in clock
            },
            event_cursor=len(s["events"]),
            event_uri="osas://projects/" + s["id"] + "/events",
            recent_events=[dict(at=e["at"], kind=e["kind"]) for e in s["events"][-8:]],
        )

    @staticmethod
    def events(s, args):
        events = s["events"]
        limit = args["limit"]
        after = max(0, len(events) - limit) if args["tail"] else args["after"]
        try:
            page = events815.window(events, after, limit)
        except ValueError:
            raise ValueError("事件游标或分页无效，请核对项目与事件总数") from None
        alerts = []
        tips = {
            "error": "打开本机核查向导，核对原请求、回执和工作树；不要重发。",
            "owner": "请本人在可信客户端或本机看板核对决定与时限，不能由 Agent 批准。",
            "long": "检查单次请求剩余时间与最近输出，不要重复派发。",
            "blocked": "核对阻塞项，关注 Supervisor 的处理方案。",
            "rework": "目标偏离或验收未通过，检查返工后的独立证据。",
            "recovery": "检查故障诊断、修复记录与隔离复测。",
            "DRIFT": "目标已偏离，核对根目标和纠偏计划。",
            "UNKNOWN": "目标缺少判断依据，请核对证据。",
        }
        for item in page["items"]:
            code = item["kind"]
            if code == "check":
                verdict = events[item["seq"] - 1].get("verdict")
                if verdict in ("DRIFT", "UNKNOWN"):
                    code = verdict
                    item["level"] = "warning"
            if code in tips:
                alerts.append(dict(seq=item["seq"], level=item["level"], code=code, action=tips[code]))
        decision = patchtask.Proposals.decision(s)
        return dict(page, project_id=s["id"], status=s["status"], revision=s["rev"], alerts=alerts,
                    decision=decision, needs_owner=bool(decision) or s["status"] in ("OWNER", "RECONCILE"))

    def execute(self, tool, args):
        m = self.manager
        with m.lock:
            self.expire()
            check(not m.broken and not m.shutdown.is_set(), "控制器不可用")
            if tool == "osas_connection":
                return dict(
                    version=project5.STATE_VERSION,
                    enabled=self.enabled,
                    grant=self.grant["summary"].copy() if self.grant else None,
                    waiting=(self.patches.pending["task"]["request_id"] if self.enabled and self.patches.pending
                             else self.draft["request_id"] if self.draft else None),
                    active=m.active if self.enabled else None,
                    exceptions=self.patches.exceptions() if self.enabled else [],
                )
            check(self.enabled, "请在本机 OSAS 网页启用 MCP")
            if tool == "osas_list_projects":
                projects = sorted(m.projects.values(), key=lambda s: s["created"], reverse=True)
                offset = args["offset"]
                check(type(offset) is int and offset >= 0, "分页无效")
                return dict(
                    active=m.active,
                    total=len(projects),
                    projects=[
                        dict(
                            project_id=s["id"],
                            name=s["config"]["name"],
                            status=s["status"],
                            phase=s["phase"],
                            request_id=s.get("submission814", {}).get("request_id"),
                        )
                        for s in projects[offset : offset + 25]
                    ],
                )
            if tool in ("osas_prepare_task", "osas_get_task", "osas_request_change"):
                return self.patches.handle(tool, args)
            if tool == "osas_submit_task":
                return self.submit(args)
            job = args["project_id"]
            check(job in m.projects, "请先查询准确项目编号")
            s = m.projects[job]
            if tool == "osas_get_events":
                check(0 <= args["wait_seconds"] <= 20, "等待须为 0–20 秒")
                check(not args["tail"] or not (args["after"] or args["wait_seconds"]), "末页不接受游标或等待")
                return self.events(s, args)
            view = self.describe(s)
            if tool == "osas_get_project":
                return view
            if tool == "osas_get_sessions":
                return dict(project_id=job, sessions=view["sessions"])
            if tool in ("osas_message_supervisor", "osas_get_reply"):
                rid = args["request_id"]
                check(re.fullmatch("[A-Za-z0-9_-]{8,64}", rid), "请使用稳定的请求标识")
                key = digest(["mcp814", job, rid])[:32]
                if tool == "osas_message_supervisor":
                    check(self.manage == job == m.active, "此项目没有消息委托")
                    m.message(job, key, args["text"])
                row = next((r for r in s.get("inbox", []) if r["id"] == key), None)
                check(row, "未找到该消息")
                status = "ANSWERED" if "answer" in row else "SENT" if "tag" in row else "QUEUED"
                if status != "ANSWERED" and s["status"] in ("RECONCILE", "STOPPED", "DONE", "PATCH_READY"):
                    status = "UNCONFIRMED" if "tag" in row else "NOT_SENT"
                return dict(
                    request_id=rid, status=status, answer=row.get("answer"), project_status=s["status"]
                )
            check(self.manage == job == m.active and args["revision"] == s["rev"], "未授权或项目已更新")
            if tool == "osas_pause":
                check(
                    not s["pending"] or s["pending"].get("role") in ("main", "supervisor"),
                    "本地操作期间不可暂停",
                )
                m.control(job, "pause")
                self.paused = (job, self.pause_count(s))
            elif tool == "osas_resume":
                check(
                    view["can_resume"],
                    "只有 MCP 暂停的安全边界可继续；请由用户在网页处理",
                )
                m.control(job, "resume")
                self.paused = None
            else:
                raise ValueError("不支持的操作")
            return self.describe(s)
