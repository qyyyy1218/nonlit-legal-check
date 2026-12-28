# 非诉网核助手 · 离线路由技术说明（Round41 模块）
只输出拟查清单，不打开站点、不派单、不读项目数据库、不登记证据。核心要求 Python 3.11+。在源码解压目录 PowerShell：

```powershell
python -B -X utf8 -m lztcore routes catalog
python -B -X utf8 -m lztcore routes demo
'{"role":"issuer","matters":["market","project"],"triggers":["project"],"province":"35","city":"3501","matter_id":"M01","start_date":"2025-01-01","end_date":"2025-12-31","gates":{"fz":"login"}}' | python -B -X utf8 -m lztcore routes plan
python -B -X utf8 -m unittest discover -s tests -p test_round41.py -v
```

plan 从 stdin 接收一份 UTF-8 JSON 对象（≤16 KiB）。stdout JSON 数组。0 表示生成成功，含暂停项，不代表执行/命中；2 为输入错误。Python 入口 routing.suggest(role, matters, **kwargs)，调用方只传下述字段。未知字段、重复键、空事项、无效日期及不匹配的省市前缀拒绝。不要输入客户姓名、证件、凭据、URL 或自由文本。

- role 和非空 matters 数组必填，取值见 catalog；一个角色、一个审核事项及地点组合，多个拟查类别。路由角色为拟查参数，不能等同冻结版本实际项目导入支持范围；见 SOURCES.md。kind 取 person/entity，股东、控制人、主要客户、供应商、基金管理人类型待辨时保留缺口。
- triggers 为 matters 子集，仅标记另有业务或角色触发事实，不等同审核。没有事实时保留 NEEDS_SCOPE 或相应 pending，不静默删除。基金限股东/管理人；亲属须另核范围；自然人不直接套企业监管检查。资产、行业、涉外、许可等按需显式提出。
- province 为大陆省级两位代码，city 为四位前缀，例如福建35、福州3501。直辖市只列一层地方，city 可空。仅检查格式/省级前缀，非完整区划验证。跨地区分次规划，不以注册地替代管辖地。无已核入口时留空。matter_id 为不含敏感信息的内部短代号（字母开头，最多32位，余为ASCII字母数字或短横/下划线），start_date/end_date 成对 YYYY-MM-DD，含首尾。
- 首次不传 gates，按返回 gate_key 聚合本地暂停；后续 gates 是 gate_key 到 catalog 中原因的映射。示例 fz 暂停福州同目录，其他站不受影响。已知原因不被覆盖。已提交不得重提。调用方必须持久化并每次传回既有停站原因，不能将纯函数当作登录恢复器。manual_check 是本模块内部待办，不能直接当 queue pause 枚举。
- status 优先级 HOLD → NEEDS_SCOPE → NEEDS_LOCATION → NEEDS_ENTRY → REVIEW。逐项处理全部 pending/actions；REVIEW 不是已核。entry 可能只是目录或历史入口，source 表示依据；不得据此自动导航、以别名绕开停站或自动加入队列。site 是候选代号，非既有目录全量映射。所有结果 auto_run=false、result=null。人工确认真实域、权限、主体、期间、事项及当前审核版本后再按原工作流操作。
- 取证：记录实际条件、结果类型、时区、URL、页码和总数，逐项核对详情。完整零命中必须有同次明确结果页；空索引、年报零统计、暂停、部分页均不可替代。下载原件不修改，网页打印核 URL/日期、文件稳定、页数及可读性。旁证与原件分开，不自动作法律判断。
