"""Local project/subject taxonomy. Role labels do not establish legal identity or ownership."""
LEGACY=("IPO","再融资")
RESTRUCTURING="重大资产重组"
CONVERTIBLE="可转债发行"
INCENTIVE="股权激励"
ACQUISITION="上市公司收购"
SUPERVISION="持续督导"
PROJECT_TYPES=(*LEGACY,RESTRUCTURING,CONVERTIBLE,INCENTIVE,ACQUISITION,SUPERVISION)
SHSZ_BOARDS=("沪市主板","深市主板","科创板","创业板")
PROFILE_BY_PROJECT={RESTRUCTURING:"major_restructuring",CONVERTIBLE:"convertible_issuance",INCENTIVE:"listed_equity_incentive",ACQUISITION:"listed_acquisition",SUPERVISION:"sponsor_supervision"}
ROLE_LABELS={"issuer":"发行人","director":"董事","supervisor":"监事","executive":"高级管理人员",
             "subsidiary":"子公司","listed_company":"上市公司（项目主主体）","target_company":"标的企业",
             "counterparty_company":"交易对方（企业）","bond_issuer":"可转债发行人（沪深上市公司）","incentive_candidate":"激励对象候选（待资格审查）",
             "acquired_company":"被收购上市公司","acquirer_company":"收购人（企业，待身份确认）",
             "supervised_company":"受持续督导上市公司","sponsor_company":"保荐机构（项目关联主体）"}
OLD_ROLES=frozenset(("issuer","director","supervisor","executive","subsidiary"))
NEW_ROLES=frozenset(("listed_company","director","supervisor","executive","subsidiary","target_company","counterparty_company"))
BOND_ROLES=frozenset(("bond_issuer","director","executive","subsidiary"))
INCENTIVE_ROLES=frozenset(("listed_company","incentive_candidate"))
ACQUISITION_ROLES=frozenset(("acquired_company","acquirer_company","subsidiary"))
SUPERVISION_ROLES=frozenset(("supervised_company","sponsor_company","subsidiary"))
CORPORATE=frozenset(("issuer","listed_company","subsidiary","target_company","counterparty_company","bond_issuer","acquired_company","acquirer_company","supervised_company","sponsor_company"))
PERSON=frozenset(("director","supervisor","executive"))
def allowed(project,role):return role in (OLD_ROLES if project in LEGACY else NEW_ROLES if project==RESTRUCTURING else BOND_ROLES if project==CONVERTIBLE else INCENTIVE_ROLES if project==INCENTIVE else ACQUISITION_ROLES if project==ACQUISITION else SUPERVISION_ROLES if project==SUPERVISION else ())
def board_allowed(project,board):
 return project in PROJECT_TYPES and isinstance(board,str) and bool(board.strip()) and (project not in (CONVERTIBLE,INCENTIVE,ACQUISITION,SUPERVISION) or board in SHSZ_BOARDS)
def layout_profile(project):
 if project not in PROJECT_TYPES:raise ValueError("未知项目类型")
 return PROFILE_BY_PROJECT.get(project)
def primary_role(project):
 if project in LEGACY:return "issuer"
 if project in (RESTRUCTURING,INCENTIVE):return "listed_company"
 if project==CONVERTIBLE:return "bond_issuer"
 if project==ACQUISITION:return "acquired_company"
 if project==SUPERVISION:return "supervised_company"
 raise ValueError("未知项目类型")
def root_roles(project):return frozenset(("issuer",)) if project in LEGACY else frozenset(("listed_company","target_company","counterparty_company")) if project==RESTRUCTURING else frozenset(("bond_issuer",)) if project==CONVERTIBLE else frozenset(("listed_company",)) if project==INCENTIVE else frozenset(("acquired_company","acquirer_company")) if project==ACQUISITION else frozenset(("supervised_company","sponsor_company")) if project==SUPERVISION else frozenset()
def required_supporting_role(project):
 return {ACQUISITION:"acquirer_company",SUPERVISION:"sponsor_company"}.get(project)
def supporting_roles_present(project,roles):
 required=required_supporting_role(project)
 return required is None or required in roles
def independent_roots_valid(project,bindings):
 # Extra gate only for the two paired-subject scopes; older multi-role projects unchanged.
 if project not in (ACQUISITION,SUPERVISION):return True
 roots=[(sid,role) for sid,role in bindings if role in root_roles(project)]
 return (sum(role==primary_role(project) for sid,role in roots)==1
         and supporting_roles_present(project,[role for sid,role in roots])
         and len({sid for sid,role in roots})==len(roots))
def permitted_parent(project,role,parent_role):
 if project in LEGACY:return role!="issuer" and parent_role in ("issuer","subsidiary")
 if project==CONVERTIBLE:
  if role in ("director","executive"):return parent_role=="bond_issuer"
  if role=="subsidiary":return parent_role in ("bond_issuer","subsidiary")
 if project==INCENTIVE:return role=="incentive_candidate" and parent_role=="listed_company"
 if project==ACQUISITION:return role=="subsidiary" and parent_role in ("acquired_company","acquirer_company","subsidiary")
 if project==SUPERVISION:return role=="subsidiary" and parent_role in ("supervised_company","subsidiary")
 if project==RESTRUCTURING:
  if role in PERSON:return parent_role=="listed_company"
  if role=="subsidiary":return parent_role in ("listed_company","target_company","counterparty_company","subsidiary")
 return False
