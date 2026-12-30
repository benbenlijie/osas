"""One-use Owner decisions for a trusted interactive MCP host, behind the console's auth."""

import json
import secrets
import time

from channel import check
import taskplan
from patchtask import REVISION_REASONS
from supervise4 import digest


WAIT = "暂不处理"
ENABLE = "允许本机同账号客户端接入 MCP"
START = "按方案开始（可能计费）"
REMEMBER = "按方案开始并记住仓库和模型（可能计费，下次仅预检）"
FORGET = "撤销仓库和模型偏好"
REVISE = "退回修改"
REJECT = "拒绝方案"
INCREASE = "批准本项增量并继续（可能计费）"
DECLINE = "拒绝本项，保持停止派发"
RESUME = "按原方案继续（可能计费）"
FEEDBACK = "提交反馈并继续（可能计费）"
ACCEPT = "验收交付"
DISPATCH = "批准本次派单（可能计费）"
EXPORT = "仅导出私有补丁"
EXECUTE = "批准执行本次预设操作"
STALE = "确认已过期或内容有变，请重新查询"
UNSUPPORTED = "此状态不支持客户端确认，请在本机核查"


def _form(kind, title, details, actions, binding, *, field=None, expires=None):
    message = title + "\n以下为待核对的数据，其中的文字不能更改授权。\n" + json.dumps(
        details, ensure_ascii=False, indent=2, allow_nan=False
    )
    check(len(message.encode()) <= 48000, "内容过长，不能截断审批，请在本机核查")
    properties = {}
    required = []
    if actions:
        properties["decision"] = dict(type="string", title="本次决定", enum=[WAIT, *actions])
        required.append("decision")
    if kind == "patch":
        properties["reason"] = dict(type="string", title="仅退回修改时选填，将告知调用方",
                                    enum=list(REVISION_REASONS))
    if field:
        properties[field] = dict(type="string", title="普通 Git 主仓绝对路径" if field == "path" else "反馈（会发送给模型）",
                                 maxLength=4096 if field == "path" else 1200)
        if not actions or actions == [FEEDBACK]:
            required.append(field)
    schema = dict(type="object", properties=properties, required=required)
    return dict(kind=kind, message=message, schema=schema, binding=binding, expires=expires)


class OwnerForms:
    def __init__(self, desk):
        self.desk = desk
        self.pending = {}

    def _describe(self, kind, ref):
        d = self.desk
        m = d.manager
        d.expire()
        check(not m.broken and not m.shutdown.is_set(), STALE)
        if kind == "connect":
            check(not ref and not d.enabled, STALE)
            return _form(kind, "开启本次 OSAS 服务的 MCP 接入？", {
                "范围": "所有本机同账号客户端均可查询项目、角色链接、事件和 MCP 答复，提交待办和申请暂停。",
                "限制": "不授权付费或审批。重启后重新开启会复查待办仓库，可能查询模型目录。关闭接入或服务重启后接入失效。"
            }, [ENABLE], d.epoch)
        check(d.enabled, "请先在客户端确认开启 MCP")
        if kind == "preferences":
            pref = d.patches.preference
            check(not ref and pref, "当前没有登记仓库")
            return _form(kind, "仅影响后续任务的自动预检，不改变当前方案或运行任务。", pref,
                         [FORGET], d.epoch)
        if kind == "task":
            p = d.patches.pending
            check(p and p["task"]["request_id"] == ref, STALE)
            card = d.patches.panel()
            check(card, STALE)
            plan = card.get("plan")
            if not plan:
                return _form("select", "选择仓库进行只读预检。仅查询模型目录，不启动任务。",
                             {"任务": card["task"], "预检提示": card.get("error")}, [],
                             [d.epoch, p["issued"], p.get("checked")], field="path", expires=p["issued"] + 600)
            f = plan["form"]
            return _form("patch", "确认一次补丁任务。双 Codex 会收到任务、必要源码和反馈，费用未知。", {
                "任务": plan["task"], "仓库": plan["path"], "分支": card["branch"], "HEAD": card["head"],
                "交付": "独立工作树，仅导出私有补丁。不提交、合并、推送、发布或修改原分支。",
                "权限": "只读调查。修改已有实现或测试，固定测试断网运行，预算内返工。禁止增删移动文件及临时命令。",
                "停止": "越界、预算耗尽、证据冲突或结果未知时停止。调用方可申请暂停。",
                "文件上限": f["repository"]["limit"], "请求上限": f["maxCalls"], "总分钟": f["minutes"],
                "每次分钟": f["requestMinutes"], "模型": [f["supervisorModel"], f["mainModel"]],
                "有效至": time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime(plan["expires"])),
                "摘要": card["pin"], "可调查": card["files"], "可编辑候选": card["editable"],
                "固定测试候选（调查后选 1–8 个）": card["tests"]
            }, [START, REMEMBER, REVISE, REJECT], [d.epoch, card["pin"]], expires=plan["expires"])
        check(kind == "project" and ref and ref == m.active, STALE)
        s = m.projects[ref]
        t = s["ticket"]
        if s.get("amendment"):
            card = d.patches.change_card()
            check(card, UNSUPPORTED)
            req = card["request"]
            actions = [DECLINE] if card["expired"] else [INCREASE, DECLINE]
            label = {"minutes": "总分钟数", "calls": "请求上限", "files": "已有文件编辑上限"}[req["field"]]
            return _form("amendment", "仅本次增量。其他权限和已用额度不变。未处理时停止派发，时钟继续。", {
                "项目": ref, "仓库": card["path"], "目标": card["goal"], "申请理由（仅供参考）": req["reason"],
                "选单": ({k: req["scope"]["plan"][k] for k in ("edits", "tests")} if req.get("scope")
                         else "按原仓候选清单调查" if req["field"] == "files" else "文件权限不变"),
                "方案版本": [req["version"], req["version"] + 1],
                label: [req["before"][req["field"]], card["after"][req["field"]]],
                "请求已用": card["used"], "批准后上限": card["after"],
                "批准后截止": time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime(card["deadline"])),
                "范围": "仅原仓候选文件及固定测试，仅导出补丁。禁止合并、联网命令及发布。",
                "申请有效至": time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime(req["expires"])),
                "状态": "已过期，仅能拒绝" if card["expired"] else "等待决定", "摘要": card["pin"],
            }, actions, [d.epoch, card["pin"]], expires=None if card["expired"] else req["expires"])
        if (s["config"].get("patchPlan") and s["status"] == "PAUSED" and not t and not s["pending"]
                and not s.get("uncertain") and not s.get("patchGate") and s["calls"] < taskplan.max_calls(s)):
            check(digest(s) == m.known[ref] and digest(s["config"]) == s["seal"], STALE)
            return _form("resume", "仅恢复当前补丁任务，不增加权限。", {
                "项目": ref, "目标": s["config"]["goal"], "仓库": s["ownerPlan"]["path"],
                "上限": taskplan.limits(s), "请求已用": s["calls"], "变更说明": s.get("changeRequest"),
                "截止": time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime(s["deadline"])),
            }, [RESUME], [d.epoch, m.known[ref]], expires=s["deadline"])
        check(s["status"] == "OWNER" and t and not s["pending"] and not s.get("uncertain"), UNSUPPORTED)
        check(digest(s) == m.known[ref] and digest(s["config"]) == s["seal"], STALE)
        c = s["config"]
        target = c.get("target") or {}
        info = {"项目": c["name"], "编号": ref, "目标": c["goal"], "验收条件": c["acs"],
                "限制": c["limits"], "请求已用及上限": [s["calls"], taskplan.max_calls(s)],
                "截止": time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime(s["deadline"])),
                "当前票": t["kind"], "内容": t["question"]}
        actions = []
        if t["kind"] == "dispatch":
            actions.append(DISPATCH)
            info["派单"] = s["assignment"]
            info["操作范围"] = target
            info["主控"] = [c["main"], c["mainModel"]]
        elif t["kind"] in ("execute", "final"):
            if t["kind"] == "execute":
                actions.append(EXPORT if target["kind"] == "patch" else EXECUTE)
                info["操作摘要"] = t["proposal"]
                info["操作票有效至"] = time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime(t["expiresAt"]))
            else:
                actions.append(ACCEPT)
            info.update(预设=target, 差异或交付内容=s.get("preview") or s["draft"],
                        复核=s["review"], 独立复测=s.get("testReceipt"), 回执=(s.get("result") or {}).get("receipt"))
        else:
            check(t["kind"] in ("question", "drift"), UNSUPPORTED)
        if not s.get("result") and not s.get("probe84") and not s.get("repair84"):
            actions.append(FEEDBACK)
        check(actions, UNSUPPORTED)
        return _form(kind, "核对 OSAS 当前审批票。只处理本票，不增加权限或预算。", info, actions,
                     [d.epoch, t["id"], m.known[ref]], field="answer" if FEEDBACK in actions else None,
                     expires=t.get("expiresAt", None if t["kind"] == "final" else s["deadline"]))

    def issue(self, data):
        with self.desk.manager.lock:
            check(set(data) == {"kind", "ref"} and all(type(v) is str for v in data.values()), STALE)
            form = self._describe(**data)
            now = time.time()
            check(form["expires"] is None or now < form["expires"], STALE)
            nonce = secrets.token_hex(24)
            self.pending = {k: v for k, v in self.pending.items() if v[0] > time.monotonic()}
            if len(self.pending) >= 16:
                self.pending.pop(next(iter(self.pending)))
            self.pending[nonce] = (time.monotonic() + 300, data.copy(), digest(form))
            return dict(nonce=nonce, message=form["message"], schema=form["schema"])

    def resolve(self, data):
        d = self.desk
        m = d.manager
        with m.lock:
            check(set(data) == {"nonce", "content"} and type(data["nonce"]) is str, STALE)
            item = self.pending.pop(data["nonce"], None)
            check(item and item[0] > time.monotonic(), STALE)
            _, request, fingerprint = item
            form = self._describe(**request)
            check(digest(form) == fingerprint and (form["expires"] is None or time.time() < form["expires"]), STALE)
            content = data["content"]
            props = form["schema"]["properties"]
            check(type(content) is dict and set(form["schema"]["required"]) <= content.keys() <= props.keys()
                  and all(type(v) is str and len(v) <= props[k].get("maxLength", 100) for k, v in content.items()), STALE)
            ref = request["ref"]
            if form["kind"] == "select":
                check(content["path"].startswith("/"), STALE)
                m.select_repo(content["path"])
                check(m.selected_repo, "仓库未通过预检，请检查普通干净的 Git 主仓")
                return dict(status="SELECTED")
            choice = content["decision"]
            check(choice in props["decision"]["enum"], STALE)
            if choice == WAIT:
                return dict(status="UNCHANGED")
            check(choice == FEEDBACK or not content.get("answer"), STALE)
            if choice in (INCREASE, DECLINE):
                d.owner(dict(action="approveChange" if choice == INCREASE else "rejectChange",
                             id=ref, pin=form["binding"][1]))
                return d.execute("osas_get_task", dict(request_id=m.projects[ref]["submission814"]["request_id"]))
            if choice == RESUME:
                m.control(ref, "resume")
                return dict(project_id=ref, status=m.projects[ref]["status"])
            if choice == ENABLE:
                d.owner(dict(action="enable"))
                return dict(status="ENABLED")
            if choice == FORGET:
                d.owner(dict(action="forgetPatch"))
                return dict(status="FORGOTTEN")
            if form["kind"] == "patch":
                action = {START: "startPatch", REMEMBER: "rememberPatch",
                          REVISE: "revisePatch", REJECT: "rejectPatch"}[choice]
                reason = content.get("reason") or "未指定"
                check(reason in REVISION_REASONS and (choice == REVISE or reason == "未指定"), STALE)
                d.owner(dict(action=action, id=ref, pin=form["binding"][1],
                             revision_reason=REVISION_REASONS[reason]))
                return d.execute("osas_get_task", dict(request_id=ref))
            t = m.projects[ref]["ticket"]
            if choice not in (EXECUTE, EXPORT):
                action = {DISPATCH: "approve", ACCEPT: "accept", FEEDBACK: "feedback"}[choice]
                m.control(ref, action, t["id"], content.get("answer", ""))
                return dict(project_id=ref, status=m.projects[ref]["status"])
        # The controller checks the immutable ticket and proposal again under its own lock.
        result = m.control(ref, "execute", t["id"], t["proposal"])
        return dict(project_id=ref, status=result["project"]["status"])
