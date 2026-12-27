"""Offline candidate routing; no search, authentication or clearance."""
import argparse
import json
import re
import sys
from datetime import date

ROLES = set(("issuer subsidiary branch company director supervisor executive individual "
             "shareholder controller related_corporation major_client supplier family fund_manager").split())
PERSON = set("director supervisor executive individual family".split())
AMBIG = set("shareholder controller major_client supplier fund_manager".split())
OPERATORS = set("issuer subsidiary branch company".split())
INVESTORS = set("shareholder fund_manager".split())
SEC = set("issuer shareholder director supervisor executive controller fund_manager".split())
MUNICIPAL = {"11", "12", "31", "50"}
PROVINCES = set("11 12 13 14 15 21 22 23 31 32 33 34 35 36 37 41 42 43 44 45 46 50 51 52 53 54 61 62 63 64 65".split())
# Only navigation hints. Never synthesize a host from a place, company or free text.
CITY = "https://www.fuzhou.gov.cn/zwgk/jgszyzn/"
PROV = "https://www.fujian.gov.cn/szf/szfjg/"
NATIONAL = "https://www.gov.cn/"
CSRC = "https://www.csrc.gov.cn/csrc/zwxx/index.shtml"
# Matter -> candidate authorities. A location layer is not necessarily competent.
LAYERS = {
    "market": "市场监管/许可及处罚", "tax": "税务/一般处罚与重大税收违法分查",
    "labor": "人社/劳动保障监察", "social": "社保经办及征缴机关/分险种核实",
    "housing_fund": "住房公积金/主管部门或管理中心", "land": "自然资源/土地与规划",
    "construction": "住建/工程及资质", "environment": "生态环境/处罚与排污许可",
    "safety": "应急管理/安全生产", "project": "发展改革/项目核准",
    "medical": "药监/药品与器械", "equipment": "市场监管/特种设备",
    "chemical": "应急管理/危险化学品", "industry": "行业主管机关/先核业务许可目录",
    "high_tech": "科技/认定及复核", "water": "水行政/涉水许可",
}
FZ = set("market labor land construction environment safety project equipment chemical water high_tech".split())
FIXED = {
    "special_report": [("regional_report", "企业专项合规报告；先核覆盖事项和日期")],
    "register": [("gsxt", "企业登记/变更/年报分列")],
    "credit": [("credit_china", "公共信用/许可及处罚线索")],
    "enforcement": [("exec_debtor", "被执行人"), ("exec_dishonest", "失信名单"),
                    ("exec_limit", "限制消费"), ("exec_terminated", "终本")],
    "litigation": [("judgment", "裁判文书"), ("notice", "法院公告"),
                   ("procedure", "案件进程限有权当事人"), ("local_court", "管辖法院")],
    "securities": [("csrc_penalty", "行政处罚"), ("csrc_measures", "监管措施"),
                   ("csrc_banned", "市场禁入"), ("csrc_credit", "证券期货诚信"),
                   ("exchange", "适用交易场所纪律处分"), ("csrc_local", "辖区派出机构")],
    "fund": [("amac", "基金备案与管理人登记分核")],
    "forex": [("safe", "外汇局及有管辖权分支")],
    "customs": [("customs", "主管海关及关区")],
    "overlap": [("ownership", "出资/任职/同名/共同控制线索，独立核身份"),
                ("provider_a", "授权商业源一，仅旁证"), ("provider_b", "授权商业源二，仅旁证")],
    "trademark": [("trademark", "总表、各项详情和流程分别留证")],
    "patent": [("patent", "清单、权属、状态、费用、质押与转让分核")],
    "copyright": [("copyright", "著作权登记")],
    "layout": [("layout", "集成电路布图设计")],
    "domain": [("domain", "域名权属"), ("icp", "备案")],
    "movables": [("legacy", "2021年前历史路径适用性"), ("unified", "2021起登记范围及迁移复核")],
    "certification": [("certification", "证书有效状态与范围")],
}
# A missing portal is a task, not an implicit permission.
HOLDS = {"gsxt": "failed", "credit_china": "denied", "samr_penalty": "denied",
         "procedure": "authority", "provider_a": "authority", "provider_b": "authority",
         "customs": "manual_check"}
ACTIONS = dict(login="本人从正常官网登录，核对原事项后交还",
               captcha="本人在原站验证；不代答、不重提",
               authority="确认法人/案件/服务授权及有效期；无权则保留缺口",
               limited="暂停同站；按官网条件人工确认恢复，不重试",
               denied="停止访问，记录拒绝和许可条件",
               failed="记录失败阶段；核对是否已提交，禁止自动重放",
               pending_generation="保留已提交记录，等待官方生成，勿重复申请",
               manual_check="复核站点当前权限与既往限制")
KNOWN = {"national": NATIONAL, "csrc": CSRC, "fj": PROV, "fz": CITY,
         "csrc_credit": "https://neris.csrc.gov.cn/shixinchaxun/",
         "sh_special": "https://credit.fgw.sh.gov.cn/",
         "wuxi_special": "https://ggfw.wuxicredit.wuxi.gov.cn/",
         "sh_credit_penalty": "https://xyfw.fgw.sh.gov.cn/credit-front/doublepublic/dict_?type=oc",
         "zj_license": "https://credit.zhanjiang.gov.cn/creditPublic/xzxk.html"}
NEXT = dict(scope_review="确认角色、事项及适用范围，不自动批准",
            identity_review="核对本地主体ID、同名、历史名称及分支关系",
            period_missing="补报告期起止", matter_binding_missing="绑定唯一审核事项",
            role_kind_missing="先辨别机构或个人", role_or_business_trigger="复核角色与实际业务触发事实",
            jurisdiction_missing="补经营地、项目地、管辖机构或上市场所",
            portal_unverified="仅从主管机关官方导航核实入口及历史停站状态",
            competence_review="核机关权限、地域、有效期及实际公开范围",
            access_unverified="先核入口及访问权限；不得把未知当成匿名可用",
            **ACTIONS)
EXTRA = set("litigation enforcement securities overlap".split())


def ensure(condition):
    if not condition:
        raise ValueError("invalid routing request")


def tags(xs, allowed):
    ensure(type(xs) is list and all(type(x) is str and x in allowed for x in xs))
    ensure(len(xs) == len(set(xs)))
    return set(xs)


def suggest(role, matters, *, province=None, city=None, kind=None, triggers=None,
            gates=None, matter_id=None, start_date=None, end_date=None):
    """One local role/period/place. No subject identifiers, credentials or raw names."""
    ensure(type(role) is str and role in ROLES)
    wanted = tags(matters, LAYERS.keys() | FIXED.keys())
    ensure(wanted)
    flags = tags([] if triggers is None else triggers, wanted)
    default = None if role in AMBIG else "person" if role in PERSON else "entity"
    if kind is None:
        kind = default
    ensure(kind in (None, "entity", "person") and (not default or default == kind))
    ensure(province is None or type(province) is str and province in PROVINCES)
    if city is not None:
        ensure(province and type(city) is str and re.fullmatch(r"[0-9]{4}", city)
               and city[:2] == province and not city.endswith("00"))
        ensure(province not in MUNICIPAL or city == province + "01")
    ensure(matter_id is None or type(matter_id) is str and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,31}", matter_id))
    if start_date is not None or end_date is not None:
        for d in (start_date, end_date):
            ensure(type(d) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", d))
        ensure(date.fromisoformat(start_date) <= date.fromisoformat(end_date))
    gates = {} if gates is None else gates
    ensure(type(gates) is dict and all(type(k) is str and type(v) is str and v in ACTIONS for k,v in gates.items()))
    out = []
    seen = set()

    def add(level, site, title, portal=None, hold=None, missing=False):
        key = portal or ("execution" if site.startswith("exec_") else site)
        seen.add(key)
        fixed = hold or HOLDS.get(site)
        if key == "execution":
            fixed = "captcha"
        if key == "fj":
            fixed = "failed"
        if key == "csrc" and site == "csrc_local":
            fixed = "manual_check"
        issues = ["scope_review", "identity_review", "access_unverified"]
        if start_date is None:
            issues.append("period_missing")
        if not matter_id:
            issues.append("matter_binding_missing")
        if not kind:
            issues.append("role_kind_missing")
        if not eligible:
            issues.append("role_or_business_trigger")
        if missing:
            issues.append("jurisdiction_missing")
        if not portal:
            issues.append("portal_unverified")
        if level != "central":
            issues.append("competence_review")
        reasons = list(dict.fromkeys(x for x in (fixed, gates.get(key)) if x))
        issues = reasons + issues
        out.append(dict(matter=m, role=role, kind=kind, matter_id=matter_id, level=level,
                        province=province, city=city, start_date=start_date, end_date=end_date,
                        site=site, gate_key=key, topic=title, entry=KNOWN.get(portal),
                        source="directory_text" if portal=="fz" else "index_open_failed" if portal=="fj"
                        else "navigation_hint" if portal else "unknown",
                        status="HOLD" if reasons else "NEEDS_SCOPE" if not eligible or not kind
                        else "NEEDS_LOCATION" if missing else "NEEDS_ENTRY" if not portal else "REVIEW",
                        pending=issues, actions=[NEXT[r] for r in issues],
                        auto_run=False, result=None))

    for m in sorted(wanted):
        eligible = (role in OPERATORS and m in {"register","credit","market","tax","litigation","enforcement"}
                    or role in SEC and m == "securities"
                    or role in {"major_client","supplier","related_corporation","shareholder"} and m == "overlap"
                    or m in flags)
        if role == "family" or m == "fund":
            eligible = m in flags
        if m == "fund":
            eligible = eligible and role in INVESTORS
        if kind == "person" and m not in EXTRA | {"fund"}:
            eligible = False
        if m == "special_report":
            regional = "sh_special" if province == "31" else "wuxi_special" if city == "3202" else None
            add("municipality" if province in MUNICIPAL else "city", regional or "regional_report",
                FIXED[m][0][1], regional, "authority", missing=not city and province not in MUNICIPAL)
        elif m in LAYERS:
            title = LAYERS[m]
            if m == "market":
                add("central","samr_penalty",title)
            else:
                add("central",m+"_central",title, "national")
            if m == "market" and province == "31":
                add("municipality","sh_credit_penalty","双公示处罚线索，另核机关原文","sh_credit_penalty")
            if m == "market" and province == "11":
                add("municipality","bj_samr","市监处罚",hold="denied")
            if m == "market" and city == "4408":
                add("city","zj_license","行政许可公示线索，另核许可机关","zj_license")
            if province in MUNICIPAL:
                add("municipality",m+"_municipality",title)
            else:
                add("province",m+"_province",title,"fj" if province=="35" else None, missing=not province)
                add("city",m+"_city",title,"fz" if city=="3501" and m in FZ else None, missing=not city)
        else:
            for site,title in FIXED[m]:
                level = {"local_court":"city","csrc_local":"province","safe":"region",
                         "customs":"region","ownership":"local","provider_a":"local",
                         "provider_b":"local","exchange":"venue"}.get(site,"central")
                portal = "csrc" if site in {"csrc_penalty","csrc_measures","csrc_banned","csrc_local"} else None
                if site == "csrc_credit":
                    portal = site
                add(level,site,title,portal,missing=(level=="city" and not city and province not in MUNICIPAL)
                    or (level=="province" and not province) or level in {"region","venue"})
    ensure(set(gates) <= seen)
    return out


def unique(pairs):
    d = dict(pairs)
    ensure(len(d)==len(pairs))
    return d


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["plan","demo","catalog"])
    cmd = p.parse_args(argv).command
    try:
        if cmd=="plan":
            raw = sys.stdin.buffer.read(16385)
            ensure(len(raw)<=16384)
            obj = json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique)
            ensure(type(obj) is dict)
            rows = suggest(**obj)
        elif cmd=="demo":
            rows = suggest("issuer",["project","market","register"],province="35",city="3501",
                           triggers=["project"],matter_id="M01",start_date="2025-01-01",end_date="2025-12-31")
        else:
            rows = dict(roles=sorted(ROLES),matters=sorted(LAYERS.keys() | FIXED.keys()),gates=ACTIONS)
        print(json.dumps(rows,ensure_ascii=True,sort_keys=True))
        return 0
    except (TypeError,ValueError,RecursionError):
        print('{"error":"invalid_request"}')
        return 2


if __name__ == "__main__":
    sys.exit(main())
