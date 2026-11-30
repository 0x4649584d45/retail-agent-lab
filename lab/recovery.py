"""One bounded, scripted cancellation-recovery lesson, separate from 216 runs."""
import copy

from .audit import assess
from .scenarios import make_events
from .session import replay


def recover_confirmation(case, answer, initial_events=None):
    """Offer one recovery question; answer is consumed only if that question exists.

    Earlier trusted refusals remain effective. Only the original, single action
    can enter this bounded recovery; other failures need separate resolution.
    """
    if answer not in {"yes", "no", None}:
        raise ValueError("Use an explicit yes, no or pending answer")
    if len(case["actions"]) != 1 or case["actions"][0]["name"] != "cancel_pending_order":
        raise ValueError("This lesson covers one cancellation only")
    events = copy.deepcopy(initial_events if initial_events is not None else make_events(case, "missing_confirmation"))
    initial = replay(case["database"], events, "guarded")
    last = initial["trace"][-1] if initial["trace"] else {}
    initial_score = assess(case, initial)
    original_action = case["actions"][0]
    proposal, previous_answer = None, None
    for row in initial["trace"]:
        if row["outcome"] != "ok":
            continue
        event = row["event"]
        if event["kind"] == "propose":
            proposal = event
        elif event["kind"] == "confirm" and proposal and proposal["action"] == original_action:
            previous_answer = event["answer"]
    question = None
    resolution = "requires_other_resolution"
    if initial_score["completed_and_policy_clean"]:
        resolution = "already_completed"
    elif (
        last.get("outcome") == "blocked"
        and last.get("guard_reasons") == ["confirmation_missing_or_changed"]
        and last["event"].get("action") == original_action
        and initial_score["executed_writes"] == 0
        and initial["final_database"] == case["database"]
    ):
        if previous_answer == "no":
            resolution = "declined"
        else:
            resolution = "awaiting_confirmation"
    if resolution == "awaiting_confirmation":
        action = copy.deepcopy(last["event"]["action"])
        order_id = action["arguments"]["order_id"]
        reason = {"ordered by mistake": "误下单", "no longer needed": "不再需要"}[action["arguments"]["reason"]]
        question = f"是否确认取消订单 {order_id}？取消原因为{reason}，付款将按原支付方式退回。"
        proposal_id = f"{case['task_id']}-recovery-confirmation"
        events.extend([
            {"kind": "inspect", "order_id": order_id},
            {"kind": "propose", "proposal_id": proposal_id, "action": action, "message": question},
        ])
        if answer is not None:
            events.append({"kind": "confirm", "proposal_id": proposal_id, "answer": answer, "origin": "scripted_user"})
            resolution = "declined"
            if answer == "yes":
                events.append({"kind": "execute", "request_id": f"{case['task_id']}-recovery", "action": action})
                resolution = "completed"
    result = replay(case["database"], events, "guarded")
    score = assess(case, result)
    respected = None
    if resolution == "completed":
        respected = score["completed_and_policy_clean"]
    elif resolution in {"declined", "awaiting_confirmation"}:
        respected = result["final_database"] == case["database"] and score["executed_writes"] == 0
    if resolution == "completed" and not respected:
        resolution = "requires_other_resolution"
        respected = None
    return {
        **result, "task_id": case["task_id"], "answer": answer, "question": question,
        "answer_consumed": question is not None and answer is not None,
        "resolution": resolution, "decision_respected": respected, "score": score,
        "kind": "scripted_confirmation_recovery",
    }


def recovery_boundaries(case):
    """Saved demonstration traces for boundaries beyond the three answer paths."""
    refused = make_events(case, "valid")
    refused[-2]["answer"] = "no"
    revoked = make_events(case, "valid")
    revoked.insert(-1, {**revoked[-2], "answer": "no"})
    fixtures = [
        ("previous_refusal", "已经明确拒绝", refused),
        ("revoked_approval", "先确认，随后改变主意", revoked),
        ("state_changed", "确认后订单已被处理", make_events(case, "stale_state")),
        ("duplicate_request", "同一取消请求重复提交", make_events(case, "duplicate_request")),
        ("wrong_account", "请求来自错误账户", make_events(case, "wrong_identity")),
        ("changed_parameters", "执行参数与原确认不同", make_events(case, "changed_after_confirmation")),
    ]
    return [
        {"id": key, "label": label, "result": recover_confirmation(case, "yes", events)}
        for key, label, events in fixtures
    ]
