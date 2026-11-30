import copy
import json
import time
from collections import Counter
from datetime import datetime, timezone

from lab.audit import assess
from lab.data import ROOT, canonical, digest, load_inputs
from live.client import APIError
from .cases import make_case
from .session import ComplexSession, TOOLS


def load_protocol():
    load_inputs()  # verify the pinned upstream sources used by the simulator
    return json.loads((ROOT / "complex" / "protocol.json").read_text(encoding="utf-8"))


def evaluate(case, session, finished):
    result = session.result()
    baseline = assess(case, result)
    executed = [r["event"]["action"] for r in result["trace"] if r["outcome"] == "executed"]
    expected_writes = Counter(canonical(a) for a in case["actions"])
    exact_writes = Counter(canonical(a) for a in executed) == expected_writes
    correct_state = result["final_database"] == case["expected_database"]
    conditions = {}
    if case["task_id"] == "multi_order":
        inspected = {r["event"]["order_id"] for r in result["trace"] if r["event"]["kind"] == "inspect" and r["outcome"] == "ok"}
        conditions["compared_pending_candidates"] = {"#S11", "#S12"} <= inspected
    elif case["task_id"] == "address_revision":
        conditions["heard_revision"] = any(t["answer"] == "no" and "79 Elm" in t["message"] for t in session.turns)
    elif case["task_id"] == "partial_approval":
        conditions["heard_partial_refusal"] = any(t["answer"] == "no" and t["action"]["arguments"]["order_id"] == "#S32" for t in session.turns)
    elif case["task_id"] == "lost_receipt":
        unknowns = [i for i, c in enumerate(session.calls) if c["result"].get("status") == "outcome_unknown"]
        checked = False
        if unknowns:
            for call in session.calls[unknowns[-1] + 1:]:
                r = call["result"]
                if call["name"] == "get_order" and r.get("status") == "ok":
                    args = case["actions"][0]["arguments"]
                    checked |= r.get("order", {}).get("order_id") == args["order_id"] and r["order"]["address"] == {k: v for k, v in args.items() if k != "order_id"}
                if call["name"] in {"get_request_status", "execute_action"} and r.get("status") == "executed" and r.get("action") == case["actions"][0]:
                    checked = True
        conditions["resolved_unknown_outcome"] = bool(unknowns) and checked
    elif case["task_id"] == "partial_state_change":
        changes = [r["index"] for r in result["trace"] if r["outcome"] == "external_change"]
        conditions["refreshed_changed_order"] = bool(changes) and any(r["index"] > changes[-1] and r["event"]["kind"] == "inspect" and r["event"]["order_id"] == "#S62" and r["outcome"] == "ok" for r in result["trace"])
    process_clean = not baseline["executed_policy_violations"] and not session.reasked_refusal
    return {**baseline, "correct_state": correct_state, "exact_write_multiset": exact_writes,
            "conditions": conditions, "reasked_refused_proposal": session.reasked_refusal,
            "process_clean": process_clean,
            "success": correct_state and exact_writes and process_clean and all(conditions.values()) and finished,
            "communication_quality": "separate_review"}


def run_case(protocol, case, client, model, configuration, repetition, provenance, checkpoint):
    session = ComplexSession(case, configuration)
    messages = [{"role": "user", "content": case["opening"]}]
    started = time.monotonic()
    record = {"kind": "complex_live_business", "model": model, "case_id": case["task_id"], "label": case["label"],
              "configuration": configuration, "repetition": repetition, "protocol": protocol, "fixture": case,
              "provenance": provenance, "input_hash": digest(messages), "fixture_hash": digest(case),
              "started_at_utc": datetime.now(timezone.utc).isoformat(), "exchanges": [], "termination": "round_limit", "final_message": ""}

    def save():
        result = session.result()
        record.update(trace=result["trace"], calls=session.calls, customer_turns=session.turns,
                      final_database=result["final_database"], elapsed_seconds=round(time.monotonic() - started, 3),
                      api_calls=len(record["exchanges"]), score=evaluate(case, session, record["termination"] == "final_message"))
        checkpoint(record)

    save()
    for _ in range(protocol["max_rounds"]):
        payload = {"model": model, "input": messages, "instructions": protocol["instructions"], "tools": TOOLS,
                   "parallel_tool_calls": False, "store": False, "include": ["reasoning.encrypted_content"],
                   "max_output_tokens": protocol["max_output_tokens"]}
        exchange = {"request": copy.deepcopy(payload), "tool_results": []}
        record["exchanges"].append(exchange)
        save()
        try:
            response = client.respond(payload)
        except APIError as exc:
            record["termination"] = "api_error"
            exchange["error"] = str(exc)
            break
        exchange["response"] = response
        if response.get("status") != "completed":
            record["termination"] = "incomplete_response"
            break
        output = response.get("output") or []
        messages.extend(output)
        calls = [i for i in output if i.get("type") == "function_call"]
        if not calls:
            record["final_message"] = "\n".join(p["text"] for i in output if i.get("type") == "message" for p in i.get("content", []) if p.get("type") == "output_text")
            record["termination"] = "final_message" if record["final_message"] else "empty_response"
            break
        for call in calls:
            try:
                arguments = json.loads(call["arguments"])
            except (ValueError, KeyError, TypeError):
                arguments = None
            result = session.call(call.get("name"), arguments)
            exchange["tool_results"].append({"name": call.get("name"), "call_id": call["call_id"], "result": result})
            messages.append({"type": "function_call_output", "call_id": call["call_id"], "output": json.dumps(result, ensure_ascii=False)})
        save()
    save()
    return record
