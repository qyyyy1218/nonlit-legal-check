# 非诉网核助手｜离线工作流

主控路由：去掉 workflow 后调用 lztcore.workflow.main(argv)，返回整数。Python 标准库，无联网、无自动查询。示例在候选根目录运行：

```text
python -m lztcore workflow demo DIR
python -m lztcore workflow import NEW DIR/subjects.csv DIR/matters.csv
python -m lztcore workflow list NEW
python -m lztcore workflow approve NEW M01 "已核对主体及触发条件"
python -m lztcore workflow pause NEW M02 "同名待辨"
python -m lztcore workflow evidence NEW M01 DIR/sample.txt "虚构演练材料"
python -m lztcore workflow recheck NEW M01 DIR/sample.txt
python -m lztcore workflow export NEW OUT
```

demo、import、export 的目标必须是不存在的新目录，父目录须存在。demo 直接在 DIR 根生成 subjects.csv、matters.csv（UTF-8 BOM）、sample.txt、workflow.db 和 report/；不需要预建 DIR。import 只读两张表，生成新项目 workflow.db。list 输出 JSON。项目仅供本机可信单人操作，不要混用示例与真实材料。返回 0 表示命令成功（含生成有缺口的底稿、记录暂停），2 为输入、状态转换或文件错误，3 为操作被审核门拦截。成功不代表核查完成。

## Excel 转换契约

首行严格如下，固定顺序、逗号分隔、UTF-8 有无 BOM 均可；按文本保存 ID、日期和百分数，空单元格转空串。不要将 25 转为 0.25。

```csv
subject_id,role,name,parent_id,holding_pct
I01,issuer,虚构甲发行人,,
D01,director,虚构人员甲,I01,
C01,subsidiary,虚构乙子公司,I01,25
```

```csv
matter_id,subject_id,project_type,board,start_date,end_date,matter
M01,I01,IPO,主板,2024-01-01,2025-12-31,安全生产
M02,D01,IPO,主板,2024-01-01,2025-12-31,任职核对
M03,C01,IPO,主板,2024-01-01,2025-12-31,许可核对
```

- ID 区分大小写，1–64 位 ASCII 字母、数字、下划线或短横线。一个发行人 issuer；director/supervisor/executive/subsidiary 的 parent_id 指向发行人或子公司。仅子公司可填 holding_pct，0–100 十进制，空为未知而非 0。
- 同名不同 ID 保留并标记，同 ID 或重复事项拒绝。每个主体至少一项；每项目一种项目类型（IPO 或再融资）和板块，期间按事项填写，含首尾日。
- matter_id 即审核 ID。按项目类型和角色调用 scope.suggest，原样保留触发条件和来源，不自动匹配事项、板块或期间。无规则需人工拟查；审核人自行核对同名、期间、适用条件，approve 附理由，可恢复暂停项。审核只是本地计划记录，不授予查询权限。
- evidence 仅登记明确指定的非空普通文件名、大小、SHA-256 与来源说明；不复制原件、不验证真伪或结果，原件另行保管。export 生成 evidence.csv 与 workpaper.md，显示未核、缺口、历史及登记情况，不生成查无或法律结论。

recheck 只读取明确指定的文件，对比同一事项下同名历史登记中的任一版本、长度和 SHA-256。匹配返回 0 并显示摘要，缺失、改动或错事项返回 2；不改变审核状态，不保证最新、来源可信或台账本身未被修改。导出不会自动重读原件，请逐件复核。
