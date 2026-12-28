# 非诉网核助手｜B 本机交接（离线候选）

Python 3.11+ 标准库。主控去掉 handoff 后调用 handoff.main(argv) → int；stdout 单行 JSON。0 仅操作成功，2 参数/存储异常，3 拒绝或仍需处理。不读写 workflow.db；主控先核准事项，每项目独用私有目录。B 下示例：
```text
python3.14 -B handoff.py start demo --site https://office.example --subject I01 --task M01 --reason login --consent --demo
python3.14 -B handoff.py status demo
python3.14 -B handoff.py resume demo --site https://office.example --subject I01 --task M01 --origin https://office.example --confirm
```
1. start 仅新建不存在的目录，生成 state.json、open.html。--subject 为 subject_id，--task 为 matter_id；只用项目内唯一不复用的 ID。--site 为人工核准的精确 HTTPS 源，不带路径、参数或片段。--reason 为 login、captcha、corporate；--ttl 秒默认 900，范围 30–1800。--consent 表示本人同意此项交接。--demo 仅合成 .example。无自动开站、服务或后台请求。
2. 本人在自己的浏览器手动打开 open.html，核对绑定，点击演练按钮或主动打开已核准官网。在原站本人正常认证，回到同一官方源和任务后，在本地页显式交还。只把页面给出的本地交接串输入 resume 标准输入（单行），不输入网站验证码、口令或网址全文。--origin 为本人核对地址栏后的最终源，--confirm 表示确认交还；主控重传原项目绑定。成功只到 RETURNED，demo 永远带 demo=true，不证明实际登录、权限、查询或查无。另核主体全称、期间、类别、分页及证据。遇拒绝/限流停止；cancel DIR 作废，重开须新目录。
3. status DIR 只读，WAITING/EXPIRED/CANCELLED 返回 3，RETURNED 返回 0。cancel DIR 成功 0。页面不是浏览器扩展，跨域检查针对申报源，不能验证实际标签页或会话。不防本机篡改、拷贝状态或时钟回拨。目录含一次性交接材料，不共享、不发布。
