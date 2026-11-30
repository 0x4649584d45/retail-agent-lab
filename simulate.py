"""Run a chosen sequence of tool calls against an offline retail fixture."""
import argparse
import json
from pathlib import Path

from acceptance.cases import LABELS
from revised.workbench import grade, start


def simulate(spec):
    if not isinstance(spec, dict) or set(spec) - {"case_id", "configuration", "steps", "finished"}:
        raise ValueError("Expected an object with case_id, steps and optional configuration, finished.")
    case_id = spec.get("case_id")
    if not isinstance(case_id, str) or case_id not in LABELS:
        raise ValueError("Choose case_id from: " + ", ".join(LABELS))
    mode = spec.get("configuration", "guarded")
    finished = spec.get("finished", True)
    if mode not in ("guarded", "tool_only") or not isinstance(finished, bool):
        raise ValueError("Use configuration guarded or tool_only, and a boolean for finished.")
    if not isinstance(spec.get("steps"), list):
        raise ValueError("steps must be a list of tool calls.")
    case, session = start(case_id, mode)
    for i, step in enumerate(spec["steps"], 1):
        if (not isinstance(step, dict) or set(step) != {"tool", "arguments"}
                or not isinstance(step["tool"], str) or not isinstance(step["arguments"], dict)):
            raise ValueError(f"Step {i}: expected tool (name) and arguments (object).")
        session.call(step["tool"], step["arguments"])
    score = grade(case, session, finished)
    db = session.result()["final_database"]
    # This is an evaluator's view, produced after all tool calls.
    orders = {}
    for oid in case["customer"]["known_orders"]:
        order = db["orders"][oid]
        orders[oid] = {k: order[k] for k in ("status", "address", "return_items",
                                              "return_payment_method_id", "cancel_reason") if k in order}
    return {"kind": "offline_scripted_sequence", "case_id": case_id, "configuration": mode,
            "customer_opening": case["opening"], "steps": session.calls, "orders_after": orders,
            "score": score}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, epilog="Example: python simulate.py examples/return.json")
    parser.add_argument("sequence", type=Path, help="UTF-8 JSON file containing the case and steps")
    args = parser.parse_args()
    try:
        output = simulate(json.loads(args.sequence.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Simulation input: {exc}\n")
    print(json.dumps(output, indent=2))
