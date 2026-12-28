# 非诉网核助手 · 股权快照

纯标准库、内存计算。仅处理调用方显式传入的数据，不查询外部来源。

```python
from lztcore.graph import Entity, Holding, trace, demo

nodes = [Entity("p", "虚构甲"), Entity("q", "虚构乙")]
edges = [Holding("p", "q", 2500, start="2025-01-01")]
snapshot = trace(nodes, edges, "q", as_of="2025-06-30", direction="up")
assert snapshot["paths"][0]["ratio"] == "0.25"
```

- Entity(id, name)：非空白字符串各至多 256 字符；ID 精确匹配且唯一，允许同名。names 包含全部输入主体。
- Holding(owner, company, bps=None, start=None, end=None)：股东指向被投主体。日期用 YYYY-MM-DD，首尾均含，None 表示该侧不限。已知持股为整数 1–10000 基点，退出请结束有效期；未知用 None，不按零计算。每个有效有向主体对只允许一条。
- 在遍历前按被投主体分别累计快照内有效、已知的直接持股，恰好 10000 bps 允许，超过即抛 ValueError，即使该主体不可达。未知不参与加总，已知合计通过不代表股权完整。无效日期、未知端点和非法比例即使不在快照内也拒绝。
- up（默认）查股东，down 查被投企业。按邻居 ID 升序深度优先，paths 每行保留一个路径前缀的 ids 和沿途 bps。ratio 是精确十进制比例字符串；遇未知或闭环为 null。cycle 为真时末节点重复，停止该支。不同路径单列，不推断控制关系或汇总权益。
- 最多 10000 主体、50000 条输入关系；max_depth 默认 8、范围 1–32，max_steps 默认 1000、范围 1–10000，闭环也占一行。输入超限拒绝；遍历受限返回 truncated=true，limits 列出 depth 或 steps。空结果仅指输入快照未产生路径。

在候选根目录运行：
```sh
python -B -m unittest discover -s tests
python -B -c "import json; from lztcore.graph import demo; print(json.dumps(demo()))"
```
