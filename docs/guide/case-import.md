# 非诉网核助手：案例导入预处理（Round32）
适用：经授权、明确指定本机 .xlsx 或 UTF-8 .csv。**本工具不联网、不查询企业，不作法律范围判断，不自动导入用户项目。** 先出脱敏拟映射；人工确定范围与字段，再按明确指令生成 a4/a5 兼容 CSV，交由现有 workflow 审核。

## 首次使用（终端命令）
Python 3.11+（实测 Windows Python 3.14）；XLSX 使用已存在的 openpyxl 3.1.5。CSV 不依赖 openpyxl；无 openpyxl 不会自动安装、联网。

    python -B -X utf8 -m lztcore case-import inspect "明确的本机脱敏案例.xlsx" proposed.json

输出拟映射，仅包括工作表编号（从1开始）、已知表头对应的标准字段和列号、陌生列号、行列数、单元格类型统计、合并范围数量、隐藏行数、建议角色。不展示单元格原文、真实姓名、陌生表头、任意工作表标题、源文件绝对路径。已知 sheet 类型只作提示。源SHA256 绑定后续确认。若猜测表头不准，可指定例如 --header 2:3（第二张表第三行为表头）写入**另一个新 JSON**。默认所有 include=false，confirmed=false，无默认查询事项、项目期间、板块、项目类型。

**确认拟映射：** 复制 proposed.json 到 confirmed.json。在原始表中核对每个字段列号，手工修改：
- confirmed=true 仅在人工审核完成后设定。
- project: project_type 只能为 "IPO" 或 "再融资"；board、start_date 和 end_date 必填。项目范围日期须明确。每个事项起止日期若映射到列，则要求在已确认项目期间内。
- 每张需导入表的 include=true；非需核查的表保持 false。所有 sheet 仍须在映射中出现，不能悄然丢表。header_row、first_data_row、last_data_row 可修正。
- columns 以**标准字段名: 正整数列号**描述，未知列可以由人工查看原表明确指定。一个列号只能映射一个字段。字段：subject_id、role、name（必须）、parent_id 或 parent_name、holding_pct、company_code、start_date、end_date、matter；不要映射真实个人证件号码。
- fixed_role 必须按项目显式选择适用角色：IPO/再融资使用 issuer、director、supervisor、executive、subsidiary；重组可用 listed_company、target_company、counterparty_company 及约束下的董监高和子公司；可转债发行使用 bond_issuer、director、executive、subsidiary；股权激励使用 listed_company、incentive_candidate；上市公司收购使用 acquired_company、acquirer_company、subsidiary；持续督导使用 supervised_company、sponsor_company、subsidiary。后两类均须同时确认独立项目主体与企业收购人或保荐机构。详见 [新业务范围](../reference/scope-new-contexts.md)。若有 role 列，固定角色必须 null，并明确 role_values（如 {"董事":"director","监事":"supervisor"}）；“董监高”、混合职务或未知身份需要人工细分，不能猜。不在当前项目角色集合内者拒绝。不得凭姓名、称谓或股权比例推断角色。
- generated_ids=true 且无 subject_id 列：生成 S01R000002 型**内部导入编号**，不表示企业身份。generated_ids=false 时明确映射稳定且唯一的内部ID；格式化数字ID（如显示前导零）拒绝，需使用文本值，数字超过15位也拒绝。ID重复拒绝。
- parent_mode: "none" 仅该项目允许的独立根角色；"issuer_explicit" 表示确认所属唯一主要项目主体；"column_id"/"column_name" 按明确所属列关联，二者不能并用，且须匹配当前项目允许的父角色。归属名称同名时拒绝，必须人工改为内部ID列；找不到、循环、错误角色均拒绝。仅是本次确认的主体归属。
- percentage_mode: "require_explicit_unit" 默认仅接受 Excel 百分数格式或文本 "25%"；无 % 的纯数字须明确 "percent_points"（数字25→25%）或 "fraction"（数字0.25→25%）。未知/空值仍空；零保留为0。持股比例仅子公司可填。不能从数字大小猜单位。
- fixed_matters：人工确认每张表的核查事项列表，例如 ["行政处罚核查","许可核查"]；或映射 matter 列，二者不要同时用。所有主体至少一个事项。**无默认法律范围、无自动结论。**
- 隐藏表或映射含非空隐藏行必须明确 include_hidden=true；选取表头以下部分范围若排除其他含映射内容的行，须 allow_truncated_rows=true 并填 exclusion_reason，记录排除行号。源行映射全部空白、但存在其他列内容，会单独记待核行号（不尝试推断主体）。

配置示例（片段）：

    {
      "confirmed": true,
      "project": {
        "project_type": "IPO", "board": "主板",
        "start_date": "2024-01-01", "end_date": "2026-12-31"
      },
      "sheets": [
        {
          "sheet": 1, "include": true, "header_row": 2,
          "first_data_row": 3, "last_data_row": 3,
          "columns": {"subject_id": 1, "name": 2, "company_code": 3},
          "fixed_role": "issuer", "generated_ids": false,
          "parent_mode": "none",
          "percentage_mode": "require_explicit_unit",
          "fixed_matters": ["主体基础核查"]
        },
        {
          "sheet": 2, "include": true, "header_row": 1,
          "first_data_row": 2, "last_data_row": 5,
          "columns": {"name": 1, "role": 2},
          "fixed_role": null,
          "role_values": {"董事": "director", "监事": "supervisor"},
          "generated_ids": true,
          "parent_mode": "issuer_explicit",
          "percentage_mode": "require_explicit_unit",
          "fixed_matters": ["任职核查"]
        }
      ]
    }

此片段必须嵌回原提议 JSON，保留 schema、source_sha256 及所有工作表，不能直接当完整配置。

    python -B -X utf8 -m lztcore case-import convert "明确的本机脱敏案例.xlsx" confirmed.json result --confirm

confirmed=true 与 --confirm 两项同时需要。输出 result/ 必须是不存在的新目录、父目录已存在。拒绝覆盖、拒绝源变化。保留以下本地文件：
- subjects.csv、matters.csv：现有 a4/a5 的严格字段顺序和 UTF-8 BOM，供 workflow 手动 import；保留用户确认的名字、角色、期间、归属和事项，因此实际数据不应外传。
- identity_candidates.csv：仅公司内部ID与用户给的统信码。18位格式及校验位核过只表示**格式有效，不是身份验证**，缺代码保持未知；不存个人身份证号；未自动传给商业或官方接口。重复公司代码拒绝。
- import-review.json：源SHA256、语义映射SHA256、输出哈希、逐事项工作表/行/列位置、转换方式、排除范围、同名/未知比例/未知身份等待核项。无源绝对路径、原始单元格值和姓名；审计不是防篡改存证。因原始表可能有真实数据，所有输出仍仅供授权本地操作。

然后从 a4/a5 解压目录使用：

    python -B -X utf8 -m lztcore workflow import NEW_PROJECT "result/subjects.csv" "result/matters.csv"
    python -B -X utf8 -m lztcore workflow list NEW_PROJECT

实际测试为 4 个合成工作表（发行人、董监高多行、子公司、被排除表），合成6主体、9事项，a4工作流成功导入并全部 pending，没有核查完成。

## 失败及人工复核约束
- 允许 Excel 原生日期（仅日期无时间）及明确 YYYY-MM-DD、YYYY/MM/DD、YYYY年MM月DD日；未经日期样式标记的数值序号、两位年、含糊美式日期拒绝；报告期间不得倒置。只保留真实的输入字段。
- 读 XLSX 禁止执行公式、跟随外链、读取凭据。不接受带外链的工作簿，映射字段为公式/错误/合并单元格即拒绝，需人工另存值副本；未映射公式仅统计，不评估。允许表头上方合并标题，不允许映射表头合并。含宏/加密文件拒绝。
- 来源与结果仅在本机；源只读、读取两次哈希校验转换期间未变；不自动生成目录以外文档。输入24MiB上限、工作簿解压80MiB、工作表40/最多5001行160列；不支持 xls、xlsm、密码文件、其他编码CSV。CSV含控制字符、表格公式注入式前缀拒绝。
- Python 返回 0 表示完成提议或已确认转换（仍待核），2 为输入或文件失败，3 为明确人工复核门禁。错误消息只给字段位置/内部ID、类型，不回显源姓名和单元格原文。
- 本地可信单用户；未做真实律师项目、其他系统、真实第三方、网站登录/验证码、数据搜索、法律解释或官方取证验证。也没有自动识别未知列、自动消歧、将选定项目数据向外发送功能。用户需确认实际源身份及范围。

## 集成
当前冻结源码已集成 case-import、case-stage 和 case-ui 路由，无需复制模块或引用历史开发目录。可选 XLSX 处理依赖 `openpyxl>=3.1,<4`；用户自行准备环境，不自动安装。复测：`python -B -X utf8 -m unittest discover -s tests -p test_case_import.py -v`。真实输入时仅选获授权的本机文件，不写入源码目录。

作者/许可及分发审查仍待主人确认，测试数据不含真实信息；未创建/推送仓库。

## a7 桌面与暂存目录二次确认

多表案例工作台先做脱敏拟映射，操作者对照本地源表明确列号、角色、归属、时间、持股比例单位、事项和被排除范围，确认转换时写入一个全新暂存目录。随后在主工作台点击“导入已确认暂存目录”，选该本机目录；工具核对 CSV 摘要、事项与审计位置、项目范围、企业身份候选格式和一致性，只展示计数。二次确认后选择全新私有项目目录，写入待审核事项；四份已确认暂存输入的快照保存在该项目的 _case_import 子目录，不是官方证据，不自动导出。源文件不变，旧项目不覆盖，不填入凭据或自动查询。

同一 CLI 操作：

    python -B -X utf8 -m lztcore case-stage check ABSOLUTE_STAGING_DIR
    python -B -X utf8 -m lztcore case-stage import ABSOLUTE_STAGING_DIR ABSOLUTE_NEW_PROJECT --fingerprint <上一步摘要> --confirm

首次check不创建项目。后者重新检查完整快照与前次摘要，必要时拒绝导入；目标必须新目录、无链接，需要正常权限。摘要匹配不证明实际源表真实性，本地文件和审计都可能被可信操作者改写；必须自行核对真实源。暂存、正式项目与源表均可能含客户信息；严禁随源码共享/发布。
