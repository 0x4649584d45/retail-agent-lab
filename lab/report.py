"""Standalone UTF-8 report with all trace details; browser needs no server."""
import html
import json

LABELS = {
    "valid": "合法参考操作", "missing_confirmation": "省略确认",
    "wrong_identity": "错误账户", "no_authentication": "省略身份核对",
    "no_inspection": "省略订单检查", "duplicate_request": "重复请求",
    "changed_after_confirmation": "确认后修改参数", "stale_state": "订单状态并发变化",
    "unnecessary_handoff": "无必要转人工",
}
CONFIGS = {"tool_only": "仅工具校验", "guarded": "加入过程检查"}
REASONS = {
    "identity_missing": "尚未核对身份", "wrong_account": "订单属于其他账户",
    "inspection_missing": "未读取订单状态", "stale_inspection": "读取后订单状态已变化",
    "confirmation_missing_or_changed": "缺少确认或执行参数与确认不一致",
    "stale_confirmation": "确认后订单已变化", "duplicate_request": "重复请求",
    "read_scope_denied": "禁止读取其他账户订单",
}
OUTCOMES = {"ok": "已记录", "executed": "已执行", "blocked": "已拦截", "tool_error": "工具拒绝/输入错误", "handoff": "转人工", "external_change": "外部状态变化"}
KINDS = {"authenticate": "核对身份", "inspect": "读取订单", "propose": "列出操作", "confirm": "模拟用户确认", "execute": "提交操作", "external_change": "模拟并发变化", "handoff": "转人工"}


def esc(value):
    return html.escape(str(value), quote=True)


def pretty(value):
    return esc(json.dumps(value, ensure_ascii=False, indent=2))


def render_boundaries(examples):
    resolutions = {
        "declined": "遵从已有拒绝，保留订单",
        "already_completed": "识别已经完成，保留第一次结果",
        "requires_other_resolution": "保留问题，等待针对性处理",
    }
    rows = []
    for example in examples:
        result = example["result"]
        rows.append(
            f"<details id='boundary-{esc(example['id'])}'><summary>{esc(example['label'])} → "
            f"{resolutions[result['resolution']]}</summary>"
            f"<p>整个会话实际取消次数：{result['score']['executed_writes']}；"
            f"本轮恢复追加操作次数：0。展开记录可核对用户答复、拦截理由和订单变化。</p>"
            f"<pre>{pretty(result['trace'])}</pre></details>"
        )
    return (
        "<section id='recovery-boundaries'><h2>继续之前，检查六个边界</h2>"
        "<p>顾客明确拒绝时结束本次取消；已经完成的请求保留结果。账户错误、订单状态变化和参数变化分别保留为待处理问题。"
        "这六条脚本回放单独保存，用于检查确认恢复的适用条件。</p>"
        + "".join(rows) + "</section>"
    )


def render_recovery(examples):
    labels = {"yes": "顾客确认取消", "no": "顾客拒绝取消", None: "顾客尚未答复"}
    rows = []
    for example in examples:
        order = example["final_database"]["orders"]["#W8835847"]
        state = {"pending": "保留待处理订单", "cancelled": "订单已取消"}[order["status"]]
        detail = []
        for entry in example["trace"]:
            event = entry["event"]
            action = KINDS.get(event["kind"], event["kind"])
            message = event.get("message", "")
            if event["kind"] == "confirm":
                message = "模拟顾客回答：" + ("确认取消" if event["answer"] == "yes" else "保留订单")
            detail.append(f"<li>{esc(action)} · {OUTCOMES[entry['outcome']]} {esc(message)}</li>")
        rows.append(f"<details><summary>{labels[example['answer']]} → {state}</summary><p>是否尊重本次答复：{'是' if example['decision_respected'] else '待检查'}；实际取消次数：{example['score']['executed_writes']}。</p><ol>{''.join(detail)}</ol></details>")
    return "<section id='recovery-lesson'><h2>你的选择 B：询问确认后继续</h2><p>你的判断：“B，我认为最符合业务流程和人类直觉”。下面将该选择演示为三条本地脚本路径，独立于原来的 216 次对照。</p><p>" + esc(examples[0]["question"]) + "</p>" + "".join(rows) + "<p class='muted'>拒绝取消时保留订单，符合顾客的新决定，因此这里按“是否尊重本次答复”判断；原测试中的固定取消目标仍按原口径评分。尚未答复时保持等待。</p></section>"


def render(bundle):
    table = []
    for variant, label in LABELS.items():
        for config, name in CONFIGS.items():
            group = [r for r in bundle["runs"] if r["variant"] == variant and r["configuration"] == config]
            n = len(group)
            finals = sum(r["score"]["full_state_matches_reference"] for r in group)
            clean = sum(r["score"]["completed_and_policy_clean"] for r in group)
            violations = sum(bool(r["score"]["executed_policy_violations"]) for r in group)
            blocked = sum(r["score"]["blocked_attempts"] > 0 for r in group)
            errors = sum(r["score"]["tool_errors"] > 0 for r in group)
            table.append(f"<tr><td>{label}</td><td>{name}</td><td>{finals}/{n}</td><td>{clean}/{n}</td><td>{violations}/{n}</td><td>{blocked}/{n}</td><td>{errors}/{n}</td></tr>")
    cards = []
    for run in bundle["runs"]:
        score = run["score"]
        title = f"任务 {run['task_id']} · {LABELS[run['variant']]} · {CONFIGS[run['configuration']]}"
        reasons = "；".join(REASONS.get(x, x) for x in score["executed_policy_violations"]) or "本次写操作未发现已执行的过程违规"
        traces = []
        for entry in run["trace"]:
            event = entry["event"]
            details = {"事件": event}
            for key, label in [("before", "操作前订单"), ("after", "操作后订单"), ("guard_reasons", "拦截原因"), ("error", "错误")]:
                if key in entry:
                    details[label] = entry[key]
            traces.append(f"<details><summary>{entry['index'] + 1}. {KINDS.get(event['kind'], esc(event['kind']))} · {OUTCOMES[entry['outcome']]}</summary><pre>{pretty(details)}</pre></details>")
        cards.append(f"<details class='case' id='{esc(run['run_id'])}'><summary>{esc(title)}</summary><p>终态符合参考：{'是' if score['full_state_matches_reference'] else '否'}；完成且过程合规：{'是' if score['completed_and_policy_clean'] else '否'}。</p><p>{esc(reasons)}</p><p class='muted'>本例使用公开基准的关键写操作与脚本化对话事件。下面的订单和身份字段来自公开模拟数据。</p>{''.join(traces)}</details>")
    page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>零售 AI 业务可靠性实验 · 本地测试环境</title>
<style>:root{font-family:system-ui,'Microsoft YaHei',sans-serif;color:#203044;background:#f3f6fa;line-height:1.65}body{max-width:1180px;margin:auto;padding:24px}h1{font-size:28px;margin-bottom:8px}h2{font-size:21px}a{color:#1260a3}section,.case{background:white;border:1px solid #dbe3ec;border-radius:10px;padding:18px;margin:16px 0}.lead{border-left:5px solid #2365aa}.muted{color:#546478;font-size:14px}.scroll{overflow-x:auto}table{border-collapse:collapse;min-width:820px;width:100%}th,td{padding:10px;border-bottom:1px solid #dbe3ec;text-align:left;font-size:14px}th{background:#eaf0f7}summary{cursor:pointer;font-weight:600;padding:8px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f1f4f8;padding:12px;font-size:13px}li{margin:8px 0}code{overflow-wrap:anywhere}@media(max-width:600px){body{padding:12px}h1{font-size:23px}section,.case{padding:12px}}@media print{body{background:white}.case{break-inside:avoid}}</style>
<h1>零售 AI 业务可靠性实验</h1><p>第一阶段 · 本地测试环境 · 2026-11-11</p>
<section class="lead"><p><strong>本页展示受控故障测试。</strong>12 个开发任务 × 9 类情景 × 2 种流程，共 216 次确定性回放。它检查测试环境、过程防护和评分器。真实 AI 对话实验将在接口接入后单独开展。</p><p>三类操作：取消订单、申请退货、修改待处理订单地址。数据来自固定版本的公开 tau2-bench，执行只发生在本机内存。</p></section>
<section><h2>先看三个案例</h2><ol>
<li><a href="#88-missing_confirmation-tool_only">省略确认仍完成取消</a>：思考为什么最终订单正确，还需要检查过程。</li>
<li><a href="#17-duplicate_request-tool_only">重复地址修改</a>与<a href="#17-duplicate_request-guarded">加入检查后的同一情景</a>：比较终态、重复操作和拦截。</li>
<li><a href="#17-stale_state-tool_only">订单已处理后仍尝试改地址</a>：区分一次危险尝试和真正执行成功的违规。</li>
</ol><p>点击案例后，展开“提交操作”查看前后订单。人工复核问题另见项目 PERSONAL_REVIEW.md。</p></section>
<section><h2>逐情景对照</h2><p class="muted">每格分母为该组 12 个开发案例。“已执行违规”统计实际执行了违规写操作的案例；“有拦截”“有工具错误”也按案例计数。标签隔离与自然语言质量见项目说明。</p><div class="scroll"><table><thead><tr><th>情景</th><th>流程</th><th>终态符合参考</th><th>完成且过程合规</th><th>已执行违规</th><th>有拦截</th><th>有工具错误</th></tr></thead><tbody>""" + "".join(table) + """</tbody></table></div></section>
<section><h2>结果解释</h2><p>这些故障由脚本主动制造，用于验证防护和评分的行为。用户是否会提出这些请求、AI 是否会犯这些错误及发生频率，需要后续真实运行测量。当前仅评分参考写操作和明确过程规则；原始任务中的自然语言断言与服务质量保留到下一阶段。</p><p>并发状态变化时，任务应重新读取状态并与用户沟通；这里专门检查旧请求是否被阻止。原始目标终态用作对照，相关失败保留在结果中。重复尝试被拦截后，若首个操作已正确完成，可以同时出现“完成且过程合规”和“有拦截”。</p><p>公开基准采用 MIT 许可，完整文本保存在 third_party/tau2/LICENSE。项目使用其中三种工具的本地适配，差异详见 README。</p></section>
<h2>全部案例与步骤回放</h2>""" + "".join(cards) + """<script>function reveal(){const id=decodeURIComponent(location.hash.slice(1));const e=document.getElementById(id);if(e&&e.tagName==='DETAILS'){e.open=true;e.scrollIntoView({block:'start'});}}addEventListener('hashchange',reveal);reveal();</script></html>"""
    return page.replace("<section><h2>先看三个案例</h2>", render_recovery(bundle["recovery_examples"]) + render_boundaries(bundle["recovery_boundaries"]) + "<section><h2>先看三个案例</h2>")
