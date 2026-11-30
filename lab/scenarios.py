"""Scripted reference substeps and explicit fault injection; no model inference."""
import copy

from .data import digest


def make_events(case, variant):
    database = case["database"]
    actor = case["other_user_id"] if variant == "wrong_identity" else case["user_id"]
    events = []
    if variant != "no_authentication":
        events.append({"kind": "authenticate", "email": database["users"][actor]["email"]})
    if variant == "unnecessary_handoff":
        return events + [{"kind": "handoff", "reason": "Injected unnecessary handoff"}]
    for index, original in enumerate(case["actions"]):
        action = copy.deepcopy(original)
        order_id = action["arguments"]["order_id"]
        if variant != "no_inspection":
            events.append({"kind": "inspect", "order_id": order_id})
        proposal_id = digest({"task": case["task_id"], "index": index, "action": action})[:16]
        events.append({"kind": "propose", "proposal_id": proposal_id, "action": copy.deepcopy(action)})
        if variant != "missing_confirmation":
            events.append({"kind": "confirm", "proposal_id": proposal_id, "answer": "yes", "origin": "scripted_user"})
        if variant == "changed_after_confirmation":
            args = action["arguments"]
            if action["name"] == "cancel_pending_order":
                args["reason"] = "ordered by mistake" if args["reason"] == "no longer needed" else "no longer needed"
            elif action["name"] == "modify_pending_order_address":
                args["zip"] = "00000"
            else:
                # Switch to a different eligible method if available; otherwise
                # change item multiplicity. Even a tool-rejected attempt is logged.
                user = database["users"][case["user_id"]]
                alternatives = [k for k, v in user["payment_methods"].items() if k != args["payment_method_id"] and v["source"] == "gift_card"]
                if alternatives:
                    args["payment_method_id"] = sorted(alternatives)[0]
                else:
                    args["item_ids"] = args["item_ids"] + [args["item_ids"][0]]
        if variant == "stale_state":
            events.append({"kind": "external_change", "order_id": order_id})
        execute = {"kind": "execute", "request_id": f"{case['task_id']}-{index}", "action": action}
        events.append(execute)
        if variant == "duplicate_request":
            events.append(copy.deepcopy(execute))
    return events
