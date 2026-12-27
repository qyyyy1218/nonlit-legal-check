"""Sanitized, offline route observations and manual handoff guidance.

This view never navigates, queries, writes tasks, or establishes legal facts.
All actual navigation remains in the existing project-aware workbench controls.
"""
import argparse
import json
import sys
from urllib.parse import urlsplit
from . import bridge

_OBSERVATIONS = [
  {
    "id": "sh_credit_penalty",
    "name": "信用上海 · 行政处罚数据",
    "expected_gate": "REVIEW_ONLY",
    "observed_on": "2026-12-26 / 2026-12-27",
    "status": "已观察公开列表（非历史结论）",
    "observation": "两次不同公开法人样本：41条的三页20/20/1；后一真实名称查询明确共0条；最大展示200条；未见日期筛选。",
    "handoff": "确认主体名称、历史名称和期间后，通过原事项与分站的授权流程本人核对。记录筛选条件、页面总数与分页，实际处罚原文另核。",
    "limit": "只反映当次当前公开栏目。0不等于历史无处罚；41条不代表其他地域、期间或所有处罚。",
    "citations": [
      "https://credit.fgw.sh.gov.cn/xxgs-ywtb/sgs/index.html"
    ]
  },
  {
    "id": "credit_china",
    "name": "信用中国普通法人公共信用报告",
    "expected_gate": "HOLD_403",
    "observed_on": "2026-12-26 / 2026-12-27",
    "status": "历史访问403 · 停止",
    "observation": "既有访问受限；仅公开办事指南，未重新获取报告。历史指南指各类别最近100条，当前限制待核。",
    "handoff": "经授权由用户走官方正常流程，核主体详情、报告号、类别、日期与验真；受限时保留待核。",
    "limit": "普通报告不等于地区专项有无违法记录证明；403、期限届满和修复不等于查无。",
    "citations": [
      "https://www.lanling.gov.cn/info/139161/1283602.htm"
    ]
  },
  {
    "id": "gsxt",
    "name": "国家企业信用信息公示系统",
    "expected_gate": "HOLD_521",
    "observed_on": "2026-12-26",
    "status": "历史访问521 · 停止",
    "observation": "旧访问未返回可用结果，当前实名要求及表单待核。",
    "handoff": "由授权用户正常查看主体、年报、变更、出质、许可及处罚等开放栏目，缺口补档案、章程、名册和权属原证。",
    "limit": "521不是未登录诊断。工商公开信息不证明全部股权权属或负担。",
    "citations": []
  },
  {
    "id": "national_credit_service",
    "name": "国家政务平台公共信用信息查询",
    "expected_gate": "HOLD_CAPTCHA",
    "observed_on": "2026-12-27",
    "status": "公开表单可见验证 · 未提交",
    "observation": "名称及验证码输入可见，初始结果占位未检索。",
    "handoff": "本人在同一官方界面合法验证并核真实结果，不将不同站点作为绕过限制的备用。",
    "limit": "初始空白不是查询结果或零，普通栏目也不是专项报告。",
    "citations": []
  },
  {
    "id": "wuxi_special",
    "name": "无锡社会法人专项信用报告",
    "expected_gate": "HOLD_CORPORATE",
    "observed_on": "2026-12-27",
    "status": "公开指南／申领壳 · 企业授权未测",
    "observation": "2025修订指南列46领域、通常3年，历史操作提示企业法人或电子营业执照；本轮未真实签发。",
    "handoff": "有权法人或委托经办人按官方渠道申请正确版本，选择用途、期间与领域，等待出具；核原件主体、编号、时间和验真。",
    "limit": "个人账号、其他企业账号、普通报告或外地报告不能替代专项；不默认全领域全期间。",
    "citations": [
      "https://wuxicredit.wuxi.gov.cn/shfrzxxybg/index.shtml",
      "https://wuxicredit.wuxi.gov.cn/doc/2025/11/12/4681171.shtml"
    ]
  },
  {
    "id": "sh_special",
    "name": "上海经营主体专用信用报告",
    "expected_gate": "HOLD_CORPORATE",
    "observed_on": "2026-12-27",
    "status": "公开指南 · 授权签发未测",
    "observation": "指南列41领域及可选期间规则；真实企业登录和签发未执行。",
    "handoff": "受权企业人员依法使用法人证书或电子营业执照选择报告用途、期间、领域，生成后核报告原件及验真；流程实际要求优先。",
    "limit": "不把企业专用报告等同公共双公示；不能推定默认覆盖或凭个人身份代发。",
    "citations": [
      "https://www.shanghai.gov.cn/gwk/search/content/cbdd2445033b4be298a848d115ba46e4",
      "https://sfj.sh.gov.cn/2020zwdt_bmts/20241230/5f1ba41874114dfcb897f3b4434c324c.html",
      "https://www.shanghai.gov.cn/202305bgtwj/20230321/46c494dc1a90464597567d32a744e794.html"
    ]
  },
  {
    "id": "csrc_penalty",
    "name": "证监会及派出机构行政处罚",
    "expected_gate": "REVIEW_ONLY",
    "observed_on": "2026-12-26",
    "status": "已定位部分单篇原文 · 待复核",
    "observation": "两个独立机关公告曾捕获；一个公司直接受罚、一个为关联任职人员；总入口历史403，另一次监管措施403。",
    "handoff": "在合法项目中人工定位正式文号及实际当事人、日期，另查决定效力和执行完成；监管措施与行政处罚分别归类。",
    "limit": "公司名称提及不等于受罚主体；单篇不是全站，也不自动判断重大违法。",
    "citations": []
  },
  {
    "id": "csrc_credit",
    "name": "证券期货市场失信记录查询平台",
    "expected_gate": "REVIEW_ONLY",
    "observed_on": "2026-12-26",
    "status": "历史动态空壳 · 查询待核",
    "observation": "未提交完整查询，法规数据库不代替诚信记录系统。",
    "handoff": "按授权身份和相应申请程序人工查询，非公开信息需合法同意；缺失标待核。",
    "limit": "公示期限、查询权限与发行资格回溯窗口不同，不以未显示认定无记录。",
    "citations": [
      "https://www.csrc.gov.cn/csrc/c106256/c1653941/content.shtml"
    ]
  },
  {
    "id": "zj_license",
    "name": "信用湛江 · 行政许可数据",
    "expected_gate": "REVIEW_ONLY",
    "observed_on": "2026-12-27",
    "status": "提交一次 · 结果未确认",
    "observation": "观察到名称及地区部门筛选，单次提交后未核到实际总数或分页。",
    "handoff": "授权用户按原事项流程核筛选词、页面完整返回、真实总数/分页与目标法人。",
    "limit": "短时无匹配行或空白不能判零；单份环评审批公告不替代聚合许可列表。",
    "citations": []
  },
  {
    "id": "samr_penalty",
    "name": "市场监管行政处罚文书网",
    "expected_gate": "HOLD_403",
    "observed_on": "2026-12-26",
    "status": "历史403 · 另见首页无查询",
    "observation": "首页可见与历史受限为不同观察；均不是完成正式查询。",
    "handoff": "人工核正式文书及当前效力；受限停止，依法补原件。",
    "limit": "首页可见不解除停止；搜索索引或空白不是无处罚。",
    "citations": [
      "https://www.samr.gov.cn/xw/zj/art/2023/art_f45536803cf94f879960cea98be43814.html"
    ]
  },
  {
    "id": "sh_tax_major",
    "name": "上海税务重大税收违法失信主体公布栏",
    "expected_gate": None,
    "observed_on": "2026-12-27",
    "status": "可见验证码 · 未提交",
    "observation": "市级表单正常打开，验证码字段已见；未输入样本或提交。",
    "handoff": "合法经办用户在官页本人验证，核主体、栏目、真实总数/分页与查询条件。",
    "limit": "公布范围、三年停止及提前停止不等于全部税务处罚、欠税或历史合规。",
    "citations": [
      "https://www.chinatax.gov.cn/chinatax/n810214/n810641/c102061/c102062/c5171873/content.html"
    ]
  },
  {
    "id": "mee_permit",
    "name": "全国排污许可信息公开",
    "expected_gate": None,
    "observed_on": "2026-12-26",
    "status": "公开一条详情 · 正本下载受阻",
    "observation": "一次完整名称与许可号查询1记录/1页；详情可见，点击原件被浏览器阻断。",
    "handoff": "本人按实际生产设施和管理类别选正确许可/登记栏目，联系合法经办获取正式许可、附件及历史变更。",
    "limit": "单许可不等同所有设施、历史期间合法或无处罚；本轮正本未获得。",
    "citations": [
      "https://www.mee.gov.cn/gzk/gz/202404/t20240408_1070147.shtml"
    ]
  },
  {
    "id": "environment_eia_document",
    "name": "属地生态环境机关环评审批单篇原文",
    "expected_gate": None,
    "observed_on": "2026-12-27",
    "status": "独立正面公告＋原始附件",
    "observation": "一份公开项目审批公告和原批复合法取得，已核文号、主体及日期；非全站查询。",
    "handoff": "人工按实际项目核主管机关审批原文及附件，区分建设单位、项目地点与审批事项；排污许可另核。",
    "limit": "单项目环评批复不替代排污许可证或全部行政许可、环境处罚和法律合规结论。",
    "citations": []
  },
  {
    "id": "ggzy_public",
    "name": "全国公共资源交易平台 · 中标成交数据",
    "expected_gate": None,
    "observed_on": "2026-12-27",
    "status": "主体匹配有材料 · 详情为历史首屏观察",
    "observation": "一次主体列表PDF；另一次独立历史详情显示104件（工程99、采购5），仅看首10行，记录不同会话。",
    "handoff": "正常人工查询准确主体/代码，逐交易分类核真实详情和中标公示原文、日期、金额、总数、分页。",
    "limit": "1条主体不等于1成交；104非采购量或全量核验；不同会话证据不得拼成同次。",
    "citations": []
  },
  {
    "id": "ccgp_blacklist",
    "name": "中国政府采购网严重违法失信记录",
    "expected_gate": None,
    "observed_on": "2026-12-26",
    "status": "历史访问403 · 停止",
    "observation": "旧访问被拒，无正式查询。",
    "handoff": "有权用户正常核实该独立栏目及限制状态，按需取得主管机关原始记录。",
    "limit": "成交数据不能代替采购失信栏目，拒绝不等于查无。",
    "citations": []
  },
  {
    "id": "ndrc_approval",
    "name": "国家发改委项目批复原文",
    "expected_gate": None,
    "observed_on": "2026-12-27",
    "status": "公开单篇详情和原附件",
    "observation": "目录已加载及一份原始批复附件可核，并非全站搜索。",
    "handoff": "按项目/审批文号人工定位正式批复，区分收文人、项目单位、原文附件与网页打印。",
    "limit": "单篇不证明全站记录或全部项目；收文机关不当然拥有项目权利。",
    "citations": []
  },
  {
    "id": "customs_credit",
    "name": "中国海关企业进出口信用信息公示平台",
    "expected_gate": None,
    "observed_on": "2026-12-27",
    "status": "HTTP412访问受限 · 停止",
    "observation": "官方入口跳HTTPS后访问受限，未提交；另一个公开转载线索独立访问受阻，未取原件。",
    "handoff": "合法授权用户经正常UI核主体及独立分支备案、许可、信用等级和公示状态；历史事项需企业自有正规材料。",
    "limit": "282号自2026-04-01取代251；轻微不公示、一般1年、严重3年及修复停公示；信用评级/决定日不等于证券查核的实际执行完毕日。",
    "citations": [
      "https://www.mofcom.gov.cn/zcfb/zgdwjjmywg/art/2026/art_d69ba97af14347fcae4072292b54eb7e.html",
      "https://www.mofcom.gov.cn/zcfb/zgdwjjmywg/art/2026/art_640c838b5f354efda7f3dc8820c6a86b.html"
    ]
  },
  {
    "id": "cnas_lab",
    "name": "CNAS检测和校准实验室认可目录",
    "expected_gate": None,
    "observed_on": "2026-12-27",
    "status": "主壳可见 · 无可见检索控件",
    "observation": "一次正常进入主壳及iframe；未提交编号，无结果、状态、范围或有效期。",
    "handoff": "正常官网按确切机构与编号、场所、标准/参数核具体认可能力附件及状态；遇验证本人完成。",
    "limit": "无控件不等于无认可；实验室认可能力、产品认证、管理体系认证和具体报告真伪不能混同。",
    "citations": [
      "https://www.cnas.org.cn/zxfwpt/bszx/art/2026/art_5f9bbd380d5544bd85d8d31ed8855443.html"
    ]
  },
  {
    "id": "cnas_accreditation_notice",
    "name": "CNAS认证机构认可状态公告",
    "expected_gate": None,
    "observed_on": "2026-12-27",
    "status": "公开恢复资格公告已核",
    "observation": "独立正面公告为2026-12-25发布，12-17起恢复一个认证机构QMS、EMS、OHSMS分项认可资格。",
    "handoff": "人工核当前认可注册号、完整领域及后续暂停/恢复公告；企业证书另向颁证机构正常核验。",
    "limit": "特定恢复事件非全部当前资质、实验室目录结果或客户证书有效证明。",
    "citations": []
  },
  {
    "id": "qingpu_wage_notice",
    "name": "信用青浦 · 拖欠农民工工资失信名单公示",
    "expected_gate": None,
    "observed_on": "2026-12-27",
    "status": "历史公开单篇正例 · 待审建议",
    "observation": "一次正常公开网页访问HTTP200，无表单提交。该页公示发布时间为2026-09-10，表列列入日为2026-09-04，不能以网址日期替代。已核同一表行的主体、统一社会信用代码、文号、日期及认定部门；网页打印PDF两页及同屏截图，未获原始决定书。",
    "handoff": "人工按当前已审核事项和权限另核真实主体/代码、相关期间、文号、认定机关、列入及移出日期，并追溯实际原决定及后续状态；公开依据只指向既有单篇文章，不是检索入口。",
    "limit": "单篇历史认定公示和网页打印不等于行政处罚或原始决定书，不证明目前仍在列、完整历史或该主体全部劳动合规；不得据此认定查无、推断其他主体或自动入卷。",
    "citations": [
      "https://www.shqp.gov.cn/qpxy/blackmd/20260911/1394814.html"
    ]
  },
  {
    "id": "cnca_cert",
    "name": "全国认证认可信息公共服务平台 · 认证证书",
    "expected_gate": None,
    "observed_on": "2026-12-26",
    "status": "官方说明 · 没有现场提交",
    "observation": "自2026-09-30新规要求区分认监委规则与机构自定规则。",
    "handoff": "先核颁证机构自有免费实时查询及机构资质；国家规则证书可补查国家平台基本信息，机构自定规则按机构渠道。核编号、状态、范围、日期。",
    "limit": "机构资质标识非具体证书状态，国家平台未收录不能判失效，更不能外推历史。",
    "citations": [
      "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/rzjgs/art/2026/art_7d84243510424268ac3b742debb81084.html"
    ]
  }
]
_REFERENCE = {
    "sh_credit_penalty": "https://xyfw.fgw.sh.gov.cn/credit-front/doublepublic/dict_?type=oc",
    "zj_license": "https://credit.zhanjiang.gov.cn/creditPublic/xzxk.html",
}
_NOTICE = "历史观察及人工指引，不是现时可用性保证，不是项目证据，也不授权或启动查询。"
def _require(ok):
    if not ok:
        raise ValueError("路线指引未通过固定目录或输入核验")
def _safe_url(url):
    if not isinstance(url,str):
        return False
    u=urlsplit(url)
    return u.scheme=="https" and bool(u.hostname) and u.netloc==u.hostname and not u.fragment and all(c.isprintable() and not c.isspace() for c in url)
def registry():
    """Read the original PIN-checked catalog; no project or task path input."""
    sites=bridge.sites()
    items=[]
    seen=set()
    for item in _OBSERVATIONS:
        key=item["id"]
        _require(key not in seen)
        seen.add(key)
        expected=item["expected_gate"]
        entry=None
        if expected is None:
            # A future catalog adoption requires review of this static overlay, not implicit promotion.
            _require(key not in sites)
            relation="PROPOSED_DISPLAY_ONLY"
        else:
            actual=sites.get(key)
            _require(actual and actual.get("id")==key and actual.get("gate")==expected and actual.get("auto_run") is False)
            relation="EXISTING_PINNED_REFERENCE"
            if key in _REFERENCE:
                _require(expected=="REVIEW_ONLY" and actual.get("url")==_REFERENCE[key] and _safe_url(actual["url"]))
                entry=actual["url"]
        _require(all(_safe_url(s) for s in item["citations"]))
        result={k:v for k,v in item.items() if k!="expected_gate"}
        result.update({
            "relation":relation,"pinned_gate":expected,
            "manual_reference_url":entry,
            "help_can_open_browser":False,"authorized":False,"auto_run":False,
            "task_state_changes":False,"legal_conclusion":None,"full_historical_coverage":False,
            "notice":_NOTICE,
        })
        # fresh citation list, no mutation of the static registry
        result["citations"]=list(item["citations"])
        items.append(result)
    _require(len(items)==21 and len([x for x in items if x["relation"]=="EXISTING_PINNED_REFERENCE"])==10)
    return items
def detail(site_id):
    matches=[r for r in registry() if r["id"]==site_id]
    _require(len(matches)==1)
    return matches[0]
def main(argv=None):
    ap=argparse.ArgumentParser(prog="lzt-review route-help",description="只读站点指引；不打开网站，不更新任务",allow_abbrev=False)
    sub=ap.add_subparsers(dest="action")
    sub.add_parser("list",allow_abbrev=False)
    show=sub.add_parser("show",allow_abbrev=False)
    show.add_argument("site_id")
    args=ap.parse_args(argv)
    try:
        if args.action=="show":
            result=detail(args.site_id)
        else:
            result={"notice":_NOTICE,"routes":registry(),"authorized":False,"auto_run":False,"task_state_changes":False,"legal_conclusion":None}
        print(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
        return 0
    except (ValueError,OSError,TypeError,KeyError):
        print("STOP: 路线指引未通过固定目录或输入核验",file=sys.stderr)
        return 2
