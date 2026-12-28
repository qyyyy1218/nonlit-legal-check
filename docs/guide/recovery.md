# 准备预留异常与恢复

a5-dot-product 的 reservations.db 仅负责本机交接准备事务，不是网站认证状态。预检 B 的全部输入和审核、暂停绑定后才创建。事务保留一次性 RESERVED 行，实际文件写入成功则标 READY；中断保留部分文件。原来 a4 的 pause-RUN.json 老锁可在状态查询兼容使用；重新准备时需要明确恢复，即将旧有效锁纳入本地预留记录，原文件不删除。

## 正常恢复

    python -B -X utf8 -m lztcore bridge recover PROJECT SITE MATTER --confirm

仅当前合法待处理的暂停可恢复：
- RECOVERED_WAITING：找到完整本机交接，保留原 RUN 和文件，重新打开已存在本地页。
- RECOVERED_RETURNED：已有完整本人交还，若此前队列 resume 未完成，执行原 RUN 的 resume 再交还；不生成新站点请求。
- RETIRED_INCOMPLETE：不完整或绑定/摘要异常，原目录与文件保留，活动预留退休，需本人重新明确同意，再 bridge prepare。
- RETIRED_CLOSED：交接已明确过期/取消，保留旧记录并可重新准备。
- NO_RESERVATION：没有活动预留，可依法准备新交接。

没有 --confirm 不进行恢复；旧回合已被替换不能再返回。新本地交接页内容和站点目录以包内固定摘要复核防意外改动，但不是防本机篡改系统。两进程准备同一 pause 只允许一个活动预留；真实并发、进程中断均有测试。恢复不解封403/521，不代替本人授权，不自动重新提交查询。正式请求已经 submitted 不能靠恢复重发。

异常文件和历史交易应在项目中保留。不要删除预留数据库、复制活动项目或在同步盘/网络盘操作。若队列或审批范围修改，先依法复核旧请求；不自动复活已失效交接。
