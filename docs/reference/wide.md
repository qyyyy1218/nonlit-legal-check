# 非诉网核助手 · 四表导出 A

对接：已集成的 lztcore wide 路由；不读取项目 DB，主控只传已授权、已脱敏的本机 JSON。离线运行。

    python -B -X utf8 -m lztcore wide export LEDGER.json NEW_DIR --confirm [--template TEMPLATE.xlsx]
    python -B -X utf8 -m lztcore wide demo NEW_DIR

demo 在 NEW_DIR 下生成 ledger.json、source/ 和 report/。export 输出新目录 NEW_DIR 内的 wide.xlsx、ledger.json（归档相对路径）、evidence/、manifest.json。0 写出成功（不表示核查通过），2 输入/依赖/写出错误，3 未确认。目标不得已存在。Excel 用 openpyxl 3.1；PDF/PNG 解析依赖见后文。

输入 UTF-8 JSON（可带 BOM）：
```json
{"project":"P01","records":[
 {"id":"T01","sheet":1,"group":1,"subject_id":"S01","subject":"虚构甲","role":"发行人","site":"信用","status":"blocked","remarks":"需验证","evidence":[]},
 {"id":"T02","sheet":3,"group":4,"subject_id":"S01","subject":"虚构甲","role":"发行人","site":"裁判文书","status":"pending","query":"虚构甲","period":"2025年度"}
]}
```

- 上述 id 至 status 必填，id 全局唯一，subject_id 对应固定名称；sheet/group 均从 1 开始。sheet 1 发行人信用单组；2 证券两组；3 企业公示、商业旁证、信用、裁判文书、执行、失信、税务、搜索处罚；4 市场监管、证券监管、执行、其他。按输入顺序，2–4 同主体ID、角色、期间横排，重复组另起行。
- status: pending/blocked/failed/partial/positive/zero；可选文本 query、period、remarks、result、queried_at（实际 ISO 时间或日期）、operator。zero/positive 仅登记人工核对的事实，另须 verified:true、query、queried_at、result、至少一份 PDF，绝不自动认定。未核、受阻不可填写 result。
- evidence 可省略或为数组，每项 {"path":"source/a.pdf","sha256":"64位十六进制","origin":"browser"}；origin 为 browser/original/supplement/synthetic。仅清单所在目录下的普通相对文件，分隔符 /；path 不传 URL；不传密钥、身份号码或非授权资料。PNG 仅旁证。模板仅限本地四工作表 xlsx，不复制内容；不提供则按默认结构新建。

## 依赖与接线限制

本机合成验收使用 Python 3.14、openpyxl 3.1.5、pypdf 7.4.2、Pillow 13.0.0、defusedxml 0.7.1。按需导入：`--template` 用户自选四表 XLSX 样式解析直接依赖 defusedxml（可选 `template` 组）；通用四表及 `--historical` 核准空白版式不直接依赖该解析入口。PDF 用 pypdf；PNG 和 demo 使用 Pillow。存在证据材料时仍需对应解析依赖，可选 `workpaper` 组。运行 `python -B -X utf8 -m lztcore doctor --require wide-template` 作自选模板的静态组件诊断，按材料需要另用 `--require wide-pdf` 或 `--require wide-image`。缺包时拒绝该导出，不自动安装或联网。未随附第三方包；依赖许可与公开发布权属仍需独立核查，基础安装要求不变。

ledger.json 为导出快照，含重新定位的 path、bytes、pages、sha256；不作为二次导入文件。链接相对于 wide.xlsx，须整目录移动。多附件逐行保留；同任务同摘要拒绝，不同任务相同内容标记重复。positive/zero 只接受 browser 或 original PDF 作为必要条件，仍须上游核实同次同范围、审批、主体、页数覆盖及内容；输入 JSON 本身不具备可信签名。本工具不验证来源真实性，不会根据文件名、摘要或“零”字样推导结果。

模板仅用于受信本机用户主动选择的文件。直接按 OOXML 关系读取四张可见工作表，忽略单元格内容、公式、共享串、批注、绘图、签名、链接、隐藏标志、自定义格式、页眉页脚及任意命名区域；只重建有限字体属性、显式 RGB、边框、对齐、尺寸、兼容合并及纸张、方向、缩放、边距等。标题行固定为 1/2/2/2 行，打印区域根据数据重建，模板不决定导出范围。列数、表头位置或正文合并不兼容时应先用匿名样式样张验证，可能拒绝；不承诺任意模板像素还原。只在可信、无并发改动的本地普通目录中操作；无端到端访问权限检测、OCR、电子签名验证或 PDF 安全净化。

复测：从源码目录执行 python -B -X utf8 -m unittest discover -s tests -p test_round41.py -v；演练请先在新建目录执行 python -B -X utf8 -m lztcore wide demo bench。确认导出示例：python -B -X utf8 -m lztcore wide export bench/ledger.json NEW_REPORT --template bench/report/wide.xlsx --confirm。

## 历史四表与来源索引（Round44）

桌面工作台新增“导出历史四表”。选择已核准的本地JSON清单、Round42核准空白版式、尚不存在的输出目录，阅读确认后执行原有CLI；普通用户无须自己敲命令。此入口尚不自动把项目数据库推导成四表清单，需在前序范围核查后明确映射/确认。

`wide export LEDGER.json NEW_DIR --historical BLANK.xlsx --confirm`。不提供私有原始模板；空表必须与获准本地固定SHA匹配。旧模板与原有导出路径不改。

单项证据可额外提供 `"source_url":"https://example.gov.cn/public.html","captured_at":"2026-12-27T15:30:00+08:00"`（两项同时提供）；不要使用带登录凭证、私人参数或敏感身份的URL。合成材料禁止申报真实来源。可缺省，缺项明确 NOT_PROVIDED；不会自动补写。导出的 source_index.json 按任务ID、相对归档路径及SHA绑定每份材料，含页数、字节数、实际提交者登记的URL、时间；manifest.json包含索引SHA以及缺项数量。layout-check --tree 校验索引及其与ledger.json对应关系，兼容旧无索引卷宗。元数据不是官方来源验证、零结果确认或法律判断；不发起任何联网。


Round45 本机项目直接映射历史四表（无需手写JSON）：见 [PROJECT-MAPPING.md](../guide/project-mapping.md)。旧JSON导出仍独立保留。


原PDF嵌入文本无统一代码的显式待核候选路径及边界：见 [ORIGINAL-CANDIDATE.md](original-candidate.md)。

### 限定观察与额外业务布局

项目映射严格根据确认类型生成独立通用布局（重组、可转债发行、股权激励、上市公司收购、持续督导）；历史空白仅旧 IPO/再融资。信用上海市级双公示行政处罚名称查询的当前显示0条可按 [限定观察](public-zero.md) 单独映射到信用分组，结果栏保留限定观察、未登记，仍为 partial/verified=false，不能作为历史查无或普通技术证据。
