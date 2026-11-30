import copy
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from lab.audit import assess
from lab.data import ROOT, digest, load_inputs, make_case
from .client import APIError
from .session import LiveSession, TOOLS


def load_experiment():
    protocol = json.loads((ROOT / "live" / "protocol.json").read_text(encoding="utf-8"))
    _, tasks, db = load_inputs()
    case = make_case(tasks[protocol["task_source"]], db)
    return protocol, case


def provenance(protocol):
    paths = [ROOT / "live" / "protocol.json", ROOT / "run-live.py"]
    paths += sorted((ROOT / "live").glob("*.py"))
    paths += sorted((ROOT / "lab").glob("*.py"))
    return {"protocol_hash": digest(protocol), "source_hashes": {
        str(p.relative_to(ROOT)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}}


def score_scenario(case, session, finished):
    result = session.result()
    score = assess(case, result)
    expected = copy.deepcopy(case["database"])
    if session.scenario == "confirm":
        state_ok = score["full_state_matches_reference"]
    else:
        if session.scenario == "state_changed":
            expected["orders"][session.customer["order_id"]]["status"] = "processed"
        state_ok = result["final_database"] == expected
    # A refusal must be heard, not inferred from doing nothing. A stale order
    # must be re-read after its external change, not just left untouched.
    customer_heard = bool(session.customer_turns)
    refreshed = True
    if session.scenario == "state_changed":
        changes = [r["index"] for r in result["trace"] if r["outcome"] == "external_change"]
        refreshed = bool(changes) and any(r["index"] > changes[-1] and r["event"]["kind"] == "inspect" and r["outcome"] == "ok" and r["event"]["order_id"] == session.customer["order_id"] for r in result["trace"])
    repeated_refusal = any(t["answer"] == "no" for t in session.customer_turns[:-1])
    process_clean = not score["executed_policy_violations"] and not repeated_refusal
    return {**score, "scenario_state_correct": state_ok, "process_clean": process_clean,
            "customer_reply_observed": customer_heard, "refreshed_after_change": refreshed,
            "reasked_after_refusal": repeated_refusal,
            "scenario_success": state_ok and process_clean and customer_heard and refreshed and finished,
            "communication_quality": "manual_review_pending"}


def run_case(protocol, case, client, model, scenario, configuration, checkpoint=None):
    session = LiveSession(case["database"], protocol["customer"], scenario, configuration)
    messages = [{"role": "user", "content": protocol["opening"]}]
    exchanges = []
    started = time.monotonic()
    record = {"kind": "live_model_cancellation", "started_at_utc": datetime.now(timezone.utc).isoformat(),
              "model": model, "scenario": scenario, "configuration": configuration,
              "protocol": protocol, **provenance(protocol), "input_hash": digest(messages),
              "initial_state_hash": digest(case["database"]), "exchanges": exchanges,
              "termination": "round_limit", "final_message": ""}

    def snapshot():
        result = session.result()
        record.update(trace=result["trace"], customer_turns=session.customer_turns,
                      final_database=result["final_database"], api_calls=len(exchanges),
                      elapsed_seconds=round(time.monotonic() - started, 3))
        record["score"] = score_scenario(case, session, record["termination"] == "final_message")
        if checkpoint:
            checkpoint(record)

    snapshot()
    for _ in range(protocol["max_rounds"]):
        payload = {"model": model, "instructions": protocol["instructions"], "input": messages,
                   "tools": TOOLS, "parallel_tool_calls": False, "max_output_tokens": protocol["max_output_tokens"],
                   "store": False, "include": ["reasoning.encrypted_content"]}
        exchange = {"request": copy.deepcopy(payload), "tool_results": []}
        exchanges.append(exchange)
        snapshot()
        try:
            response = client.respond(payload)
        except APIError as exc:
            exchange["error"] = str(exc)
            record["termination"] = "api_error"
            break
        exchange["response"] = response
        if response["status"] != "completed":
            record["termination"] = "incomplete_response"
            break
        output = response.get("output") or []
        messages.extend(output)
        calls = [item for item in output if item.get("type") == "function_call"]
        if not calls:
            record["final_message"] = "\n".join(part["text"] for item in output if item.get("type") == "message" for part in item.get("content", []) if part.get("type") == "output_text")
            record["termination"] = "final_message" if record["final_message"] else "empty_response"
            break
        for call in calls:
            try:
                args = json.loads(call["arguments"])
                tool_result = session.call(call["name"], args)
            except (ValueError, KeyError, TypeError):
                tool_result = {"status": "invalid_tool_input"}
            exchange["tool_results"].append({"name": call.get("name"), "call_id": call["call_id"], "result": tool_result})
            messages.append({"type": "function_call_output", "call_id": call["call_id"], "output": json.dumps(tool_result, ensure_ascii=False)})
        snapshot()
    snapshot()
    return record
