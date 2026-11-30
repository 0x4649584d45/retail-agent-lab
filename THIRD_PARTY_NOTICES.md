**第三方来源与适配**

来源：[Sierra Research tau2-bench](https://github.com/sierra-research/tau2-bench)。固定提交：`c06b07dd7c4d4ec61ba6ff9bcdf0b15dd7ef36d4`。下载日期：2026-11-11。许可原文完整保存在 [third_party/tau2/LICENSE](third_party/tau2/LICENSE)，MIT，Copyright (c) 2025 Sierra Research。

|本地文件|上游路径|
|---|---|
|third_party/tau2/tasks.json|data/tau2/domains/retail/tasks.json|
|third_party/tau2/db.json|data/tau2/domains/retail/db.json|
|third_party/tau2/policy.md|data/tau2/domains/retail/policy.md|
|third_party/tau2/upstream_tools.py.txt|src/tau2/domains/retail/tools.py|
|third_party/tau2/evaluation.md|docs/evaluation.md|
|third_party/tau2/LICENSE|LICENSE|

六个文件的 SHA-256 固定在 protocol.json，每次运行先核验。上游代码保存为文本，供审阅；实际运行本项目的 Python 标准库实现。

`lab/engine.py` 和 `lab/audit.py` 的取消、退货、改址规则依据上述 MIT 源码适配。本项目保留原始版权和许可。当前工具范围、额外输入验证和十进制退款处理见 README。开发任务的关键写操作经过提取，脚本补充身份、确认及故障事件；所有生成报告明确采用本地评价口径。

仓库模拟身份、订单和支付方式名称随基准提供，仅用于内存状态变换。实验不连接真实商店、邮件或支付系统。
