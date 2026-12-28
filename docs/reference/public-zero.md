# 上海市级行政处罚公开栏目的限定零显示观察
仅限一个已实测页面：`https://xyfw.fgw.sh.gov.cn/credit-front/doublepublic/dict_?type=oc`。原站查询框实际仅填写全称，无时间范围输入，显示“0条，最多200条”。本功能只留存这样的显示观察，不推定历史行政处罚查无，不推定全站、其他行政机关或任何法律结论。

## 本地显式导入
首先在本地项目审核一个企业事项，事项名必须为“行政处罚”或“行政处罚核查”。本地有同名多主体则拒绝；主体代码应由操作者独立核对官方身份来源。程序不访问源站，不操作账号或验证码。操作者先合法提交实际名称查询并保留浏览器打印PDF及本地截图；人工复核实际查询字段、零条提示、捕获和提交时点及来源。将真实观察记成 REVIEWED-STATUS.json（R52 采集工作流结构，不是通用浏览器接口；当前还无填写GUI）。

```
python -B -X utf8 -m lztcore public-zero PROJECT M01 REVIEWED-STATUS.json PRINTED.pdf SCREEN.png USCC IDENTITY_SOURCE_URL --confirm
python -B -X utf8 -m lztcore project-map preview PROJECT OUT_PREVIEW.json
python -B -X utf8 -m lztcore project-map export PROJECT OUT_PREVIEW.json NEW_REPORT --map R00001:3:3 --map R00002:3:3 --confirm
```
映射号仅示例；必须预览自己项目，逐行人工明确选定。新增独立记录只支持四表第3表第3组（信用），**不合并正常事项的现有待查行**。当前仅 CLI 导入；原有项目映射界面可显示新行，但未专门测试其UI操作。没有真实政府账户或在线访问。

程序核PDF物理2页（当前测试形态）、首页实际嵌入文本存在全称查询、明确零条提示、上限200、确切URL、实际采集到分钟；拒绝冲突条数、无文本、明确验证码/认证/错误。PNG只验证容器，真实图像必须由经办人检查。PDF是打印旁证不是官网原始字节；人工观察SHA不等于可信电子签名。身份来源URL仅校验格式，不证明权属。统一信用代码是独立身份依据，**不是本次查询条件**。其他查询形态不自动适配。

本地唯一观察目录保存 `_public_list_observations/obs-ID`，项目身份、批准版本、事项、内容摘要和确认回执固定；同次重复文件拒绝。候选不登记到 workflow.db、不改任务状态、不推进分站或证明认证。项目预览对候选实际文件进行初始语义检查；确认导出前后核全部文件SHA、当前审批和项目身份、回执，篡改或不一致拒绝整次映射。可信单机操作者可改写本机文件和回执，非恶意防篡改系统。20项上限。

四表映射单列 “本次公开栏目的名称查询0条（无期间筛选，非历史结论）”；status=partial, verified=false, result为空，普通事项仍待核。source_index.json schema2 带去敏精确公开URL、实际时间、原SHA、SCOPED_PUBLIC_ZERO 类型、观察及选择回执摘要、声明打印PDF/截图、仅名称及无时间条件。wide拒绝将这类记录映射为正例/零结论、其他分组或错主体，仍不认证来源；用户不要将直接JSON导出当作来源证明。实际项目观察目录、原件与报告不得纳入源码。当前Office Word/十表不接入该观察；四表普通布局已实际测试，历史钉住布局改动尚未实际模板测试。