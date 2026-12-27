# 非诉网核助手 · C 分站调度（离线）

Python 3.10+，标准库。主控路由去掉 queue 后调用 queueplan.main(argv)，或直接 python queueplan.py。以下在 C 下运行，P 为已有本地 a3 项目目录，站点为手工指定的稳定小写 ASCII 代号，不是 URL。不会启动浏览器、访问网站、读取凭证或自动派单。

```text
python queueplan.py list P
python queueplan.py add P M01 alpha
python queueplan.py add P M01 beta
python queueplan.py batch P gamma M01 M02 M05
python queueplan.py claim P alpha M01
python queueplan.py checkpoint P alpha CLAIM opened
python queueplan.py pause P alpha CLAIM login
python queueplan.py claim P beta
python queueplan.py list P
python queueplan.py resume P alpha PAUSE --confirmed
python queueplan.py claim P alpha M01
python queueplan.py release P alpha CLAIM
python queueplan.py refresh P alpha M01 --confirmed
python queueplan.py history P
```

- CLAIM 为本次 claim 返回的 claim_id；PAUSE 为 pause 返回的 pause_id。均为本地事件标识，不是凭证。每站最多一项认领，其他站独立。省略 M01 按添加顺序取首个可认领项；进程退出认领仍保留，list 查看后按原标识 checkpoint / pause / release，绝不自动重跑。release 只退回队列。checkpoint 取 opened / submitted / captured / handed_off，最后一项结束排队，仅表示人工交接待复核，不登记或认证证据。已提交需先找回原结果，不能自动重提。
- pause 可取 login / captcha / authority / limited / denied / failed。整站暂停，resume 需人工确认该站条件已满足，仅解除站点暂停，不重放、不确认登录。审核状态由 workflow 管理，变更后旧认领失效；重新审核通过后逐项 refresh 重新绑定，断点回到起点，历史保留。refresh 不解除站点暂停。仅审核通过可 add；同事项可分站，重复添加不重置。
- stdout JSON，list 含 sites、unassigned 及下一步；0 操作成功不代表查到或查无，2 输入/文件/格式错误，3 审核、认领、暂停或转换限制。仅在项目目录写 queueplan.db 及 SQLite 临时事务文件，workflow.db 只读；单人可信本地项目，勿移用队列、并行替换文件或改写数据库。站点别名须统一，人工确认不是权限证明。只传代号与枚举，不传口令、验证码、Cookie、用户身份或查询内容。

batch P SITE M01 M02 ... 按显式 ID 顺序向一个站添加，拒绝重复或未知 ID（2，整体不写任务）。已审核项正常加入，已存在项不变；未审核、暂停或过期项逐条列在 blocked，**即使部分已成功仍返回 3，结果读 stdout JSON**。不会按默认规则批量开启站点。list 中 argv 指向 main 的参数数组（不是 shell 字符串），仅为人工操作建议，不自动运行；需本人确认的命令故意不附 --confirmed。未分站项不能推定无需核查。

本机验证用 python3.14 -I -B -X utf8 test_queueplan.py -v，引用相邻只读 core/lztcore 的 a3 demo 与 workflow.main。直接使用 CLI 可把上方 python 替换为 python3.14 -I -B -X utf8。队列仅支持本地 SQLite 回滚日志项目；不要用网络盘、同步盘或同站不同别名。首次使用前核对工作区和站点代号；旧认领仅在当前审核版本有效。refresh 前必须核对旧提交及材料，不能重新提交不确定是否已受理的请求。

## a4-dot 增补暂停
pending_generation：报告已提交但未生成，保留 submitted 断点；待官方生成通知/原请求查证后本人确认 resume，不重复申领。
