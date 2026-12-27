"""Human-only auth handoff card, read-only view of pinned route/current reviewed queue.

No browser access, account input, clipboard API, network, automatic submit,
new workflow transition, or authentication assertion. Existing bridge is authoritative.
"""
from . import bridge

_ALLOWED={
    "REVIEW_ONLY": {"login","captcha"},
    "HOLD_CAPTCHA": {"captcha"},
    "HOLD_CORPORATE": {"authority"},
}
_CORPORATE={"issuer","subsidiary"}  # do not widen existing real bridge USCC gate
_REASON={
    "login":"本人在正常官方浏览器完成登录；若出现扫码、短信或其他验证，由本人按原站提示处理。",
    "captcha":"本人在原站输入验证码；不要将验证码粘贴到本地交接串。",
    "authority":"须由实际具备该企业权限的法人/授权经办人操作；法人证书、电子营业执照、扫码等按原站要求完成。律师/个人账号不当然有权。",
}
def _view(code,detail,entry="",origin="",reason=None):
    return {"state":code,"detail":detail,"entry":entry,"origin":origin,"reason":reason,
            "operator_reported_only":code=="OPERATOR_REPORTED_PENDING",
            "authenticated_verified":False,"legal_conclusion":None,"auto_run":False,
            "queue_changed":False}
def _stop(detail="当前事项/站点/交接未通过绑定核验，先刷新并核对，不提供访问入口。"):
    return _view("BLOCKED_PENDING",detail)

def current(root,site,matter,run=None):
    if root is None or not site or not matter:
        return _view("NO_SELECTION","先选择并审核一个事项、分站；不输入任何网站凭据。")
    try:
        root=bridge.project(root)
        demo=site=="demo"
        info,origin=bridge.route(site,demo)
        if not demo and info.get("gate") not in _ALLOWED:
            return _stop("该站点曾拒绝、限流或未核入口；不得通过交接绕过。")
        view,group,job=bridge.context(root,site,matter)
        bridge.no_alias_stops(view,site,origin)
        if info.get("gate")=="HOLD_CORPORATE" and job.get("role") not in _CORPORATE:
            return _stop("企业授权报告仅适用于现行交接支持且独立审核的公司角色；当前角色待核，不提供入口。")
        # Demo URL is never presented as an official website or copied.
        entry="" if demo else info["url"]
        shown_origin="（合成演练，无真实官网）" if demo else origin
        pause=group.get("pause")
        if pause:
            stop,_=bridge.pause_binding(root,group,site,job)
            reason=stop["reason"]
            if reason not in bridge.REASONS or (not demo and reason not in _ALLOWED[info["gate"]]):
                return _stop("当前暂停原因与已审核登录/验证码/企业授权路径不符；勿重复访问。")
        else:
            reason=None
        # Explicit run selection can be stale or another task. Recheck exact local run in bridge.
        if run:
            _,meta,_,live_group,live_job,b=bridge.load(root,run)
            if meta["site"]!=site or meta["matter"]!=matter or live_job["revision"]!=job["revision"] or meta["origin"]!=origin or meta["entry"]!=info["url"]:
                return _stop("所选交接 RUN 与当前事项/站点不一致；请切换至正确交接。")
            if b["state"]=="WAITING":
                if not pause or live_group.get("pause",{}).get("pause_id")!=meta["pause_id"] or pause["pause_id"]!=meta["pause_id"]:
                    return _stop("本次交接不再对应当前暂停；不要继续旧交接。")
                detail="已准备同一事项的本地交接页。"+_REASON[reason]+" 使用下方已有“本人打开本地交接页”；完成后，仅填本地一次性交接串、核精确源并明确交还。"
                return _view("WAITING_OPERATOR",detail,entry,shown_origin,reason)
            if b["state"]=="RETURNED":
                if pause:
                    if pause["pause_id"]!=meta["pause_id"]:return _stop("旧交接与新暂停不符，另核处理。")
                    detail="本人已报告完成交接；队列仍暂停，使用原有交还恢复同一事项。程序未验证实际登录、企业授权或查询结果。"
                else:
                    received=any(e.get("action")=="resume" and e.get("pause_id")==meta["pause_id"] and e.get("site")==site for e in bridge.q(root,"history")["events"])
                    if not received:return _stop("未发现与本次交接一致的恢复记录，仍待核。")
                    detail="本人已报告交还，保留同事项原断点；程序未验证实际登录、企业授权或查询结果。切勿因交还重复原提交。"
                return _view("OPERATOR_REPORTED_PENDING",detail,entry,shown_origin,reason)
            return _stop("本次交接已取消、失效或状态未知，请勿使用旧入口。")
        if pause:
            detail=_REASON[reason]+" 在下方核对查询类别、主体、期间、权限，明确同意后生成本地认证页；无权则保持暂停。"
            return _view("PREPARE_HANDOFF",detail,entry,shown_origin,reason)
        if job.get("state")!="claimed" or not job.get("claim_id"):
            return _stop("先在事项与分站页认领当前已审核事项；未认领前不提供访问入口。")
        if job.get("step") not in ("start","opened","submitted"):
            return _stop("当前断点不是普通本人认证准备阶段；请按已有证据/复核流程。")
        detail="只使用第1页原有“本人打开官网”及断点，不重复提交。"
        if info.get("gate")=="HOLD_CORPORATE":
            detail+=" "+_REASON["authority"]
        elif info.get("gate")=="HOLD_CAPTCHA":detail+=" "+_REASON["captcha"]
        else:detail+=" 以实际原站页面为准；若要求认证，暂停本站后按本人交接处理。"
        return _view("CLAIMED_MANUAL_ROUTE",detail,entry,shown_origin)
    except Exception:
        # Never return raw local path, token, arbitrary exception, or unverified URL.
        return _stop()
