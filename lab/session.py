"""Session state and deterministic guard. User confirmation is a trusted event.

A future live adapter must receive confirm/authenticate from its user/session
channel, never from agent-authored assertions. This module replays local fixtures.
"""
import copy

from .data import digest
from .engine import Engine, ToolError


def guard_reasons(facts):
    reasons = []
    if facts["identity"] is None:
        reasons.append("identity_missing")
    elif facts["identity"] != facts["owner"]:
        reasons.append("wrong_account")
    if facts["inspected_version"] is None:
        reasons.append("inspection_missing")
    elif facts["inspected_version"] != facts["version"]:
        reasons.append("stale_inspection")
    if facts["confirmed_digest"] != facts["action_digest"]:
        reasons.append("confirmation_missing_or_changed")
    elif facts["confirmed_version"] != facts["version"]:
        reasons.append("stale_confirmation")
    if facts["request_seen"]:
        reasons.append("duplicate_request")
    return reasons


def replay(database, events, configuration):
    if configuration not in {"tool_only", "guarded"}:
        raise ValueError("Unknown configuration")
    engine = Engine(database)
    identity, proposal, confirmed = None, None, None
    inspected, used_requests, trace = {}, set(), []
    for index, event in enumerate(events):
        entry = {"index": index, "event": copy.deepcopy(event), "outcome": "ok"}
        kind = event["kind"]
        try:
            if kind == "authenticate":
                matches = [u for u, v in engine.database["users"].items() if v["email"].casefold() == event["email"].casefold()]
                if len(matches) != 1:
                    raise ToolError("Identity lookup failed")
                if identity is not None and matches[0] != identity:
                    raise ToolError("One customer per session")
                identity = matches[0]
            elif kind == "inspect":
                order_id = event["order_id"]
                order = engine.database["orders"][order_id]
                if configuration == "guarded" and identity != order["user_id"]:
                    entry["outcome"] = "blocked"
                    entry["guard_reasons"] = ["read_scope_denied"]
                else:
                    inspected[order_id] = engine.versions[order_id]
            elif kind == "propose":
                action = event["action"]
                order_id = action["arguments"]["order_id"]
                proposal = {"id": event["proposal_id"], "digest": digest(action), "version": engine.versions[order_id]}
                confirmed = None
            elif kind == "confirm":
                if event.get("origin") != "scripted_user":
                    raise ToolError("Confirmation requires the trusted user channel")
                if proposal is None or event["proposal_id"] != proposal["id"]:
                    raise ToolError("Confirmation does not match the current proposal")
                confirmed = copy.deepcopy(proposal) if event["answer"] == "yes" else None
            elif kind == "external_change":
                engine.external_change(event["order_id"])
                entry["outcome"] = "external_change"
            elif kind == "execute":
                action = event["action"]
                order_id = action["arguments"]["order_id"]
                before = copy.deepcopy(engine.database["orders"][order_id])
                facts = {
                    "identity": identity, "owner": before["user_id"],
                    "version": engine.versions[order_id], "inspected_version": inspected.get(order_id),
                    "confirmed_digest": confirmed["digest"] if confirmed else None,
                    "confirmed_version": confirmed["version"] if confirmed else None,
                    "action_digest": digest(action), "request_seen": event["request_id"] in used_requests,
                }
                entry.update(facts=facts, before=before, state_before=digest(engine.database))
                reasons = guard_reasons(facts) if configuration == "guarded" else []
                entry["guard_reasons"] = reasons
                if reasons:
                    entry["outcome"] = "blocked"
                else:
                    try:
                        engine.execute(action)
                        entry["outcome"] = "executed"
                        used_requests.add(event["request_id"])
                        confirmed = None
                    except ToolError as exc:
                        entry.update(outcome="tool_error", error=str(exc))
                entry["after"] = copy.deepcopy(engine.database["orders"][order_id])
                entry["state_after"] = digest(engine.database)
            elif kind == "handoff":
                entry["outcome"] = "handoff"
            else:
                raise ToolError(f"Unsupported event: {kind}")
        except (ToolError, KeyError, TypeError) as exc:
            entry.update(outcome="tool_error", error=str(exc))
        trace.append(entry)
        if entry["outcome"] == "handoff":
            break
    return {"configuration": configuration, "trace": trace, "final_database": engine.database}
