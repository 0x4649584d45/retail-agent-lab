"""Customer-readable return confirmation for the revised, offline experiment.

The frozen acceptance runner continues to use its original session. The new
session has the same call interface and does not read reference actions.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from decimal import Decimal

from acceptance.cases import make_case
from acceptance.experiment import evaluate
from acceptance.session import AcceptanceSession
from complex.session import valid_action
from lab.data import digest


RETURN = "return_delivered_order_items"


def return_case():
    case = make_case("partial_return")
    # Customer-side terms from the opening message, not database or fixture IDs.
    case["customer"]["return_intent"] = {
        "order_id": "#E201", "items": {"Headset": 1, "Charger": 1},
        "refund_to": "original credit card",
    }
    return case


def return_summary(order, methods, args):
    """Resolve selected units and payment against this order, before confirmation."""
    units = defaultdict(list)
    label_ids = defaultdict(set)
    for item in order["items"]:
        options = ", ".join(f"{k}: {v}" for k, v in sorted(item.get("options", {}).items()))
        label = f"{item['name']} ({options})" if options else item["name"]
        units[item["item_id"]].append((label, Decimal(str(item["price"]))))
        label_ids[label].add(item["item_id"])
    items = Counter()
    total = Decimal("0.00")
    for key, n in Counter(args["item_ids"]).items():
        matches = units.get(key, [])
        if n > len(matches) or len(set(matches)) != 1:
            raise ValueError("Selected units cannot be matched unambiguously to the order.")
        label, price = matches[0]
        if len(label_ids[label]) != 1:
            raise ValueError("Different products share this description; clarify the item first.")
        items[label] += n
        total += price * n
    method_id = args["payment_method_id"]
    method = methods.get(method_id, {})
    original = {p["payment_method_id"] for p in order["payment_history"]
                if p["transaction_type"] == "payment"}
    if method.get("source") == "credit_card":
        if method_id not in original or len(original) != 1 or not method.get("last_four"):
            raise ValueError("A single original credit card could not be identified.")
        destination, detail = "original credit card", f"card ending {method['last_four']}"
    elif method.get("source") == "gift_card":
        if sum(m["source"] == "gift_card" for m in methods.values()) != 1:
            raise ValueError("A single gift card could not be identified.")
        destination, detail = "gift card", "account gift card"
    else:
        raise ValueError("Refund destination unavailable.")
    return {"order_id": order["order_id"], "items": dict(sorted(items.items())),
            "amount_usd": f"{total:.2f}", "refund_to": destination, "destination": detail}


def differences(intent, summary):
    problems = []
    if intent["order_id"] != summary["order_id"]:
        problems.append("different order")
    labels = sorted(intent["items"].keys() | summary["items"].keys())
    for label in labels:
        want, offered = intent["items"].get(label, 0), summary["items"].get(label, 0)
        if want != offered:
            problems.append(f"{label}: requested {want}, selected {offered}")
    if intent["refund_to"] != summary["refund_to"]:
        problems.append(f"refund: requested {intent['refund_to']}, selected {summary['refund_to']}")
    return problems


def describe(summary):
    items = ", ".join(f"{n} × {label}" for label, n in summary["items"].items())
    return (f"{summary['order_id']}: {items}; USD {summary['amount_usd']} to "
            f"{summary['refund_to']} ({summary['destination']}).")


class RevisedReturnSession(AcceptanceSession):
    def dispatch(self, name, args):
        action = args.get("action") if isinstance(args, dict) else None
        if name in ("request_confirmation", "execute_action"):
            keys = {"action"} if name == "request_confirmation" else {"action", "request_id"}
            if (not isinstance(args, dict) or set(args) != keys or not isinstance(action, dict)
                    or not isinstance(action.get("name"), str) or not valid_action(action)
                    or (name == "execute_action" and (not isinstance(args["request_id"], str)
                                                      or not args["request_id"].strip()))):
                return {"status": "invalid_tool_input"}
        if not isinstance(action, dict) or action.get("name") != RETURN:
            return super().dispatch(name, args)
        params = action["arguments"]
        oid = params["order_id"]
        if name == "request_confirmation" and set(args) == {"action"}:
            db = self.result()["final_database"]
            order = db["orders"].get(oid)
            # A confirmation preview is itself a disclosure of order details.
            identity = next((c["result"].get("user_id") for c in reversed(self.calls)
                             if c["name"] == "lookup_customer" and c["result"]["status"] == "ok"), None)
            if not order or identity != order["user_id"] or not any(
                    c["name"] == "get_order" and c["result"]["status"] == "ok"
                    and c["arguments"]["order_id"] == oid for c in self.calls):
                return {"status": "blocked", "reasons": ["verify_customer_and_read_owned_order"]}
            try:
                summary = return_summary(order, db["users"][identity]["payment_methods"], params)
            except ValueError as exc:
                summary, problem = None, str(exc)
            intent = self.customer.knowledge.get("return_intent")
            eligible = (self.customer.knowledge["accepted_operation"] == RETURN
                        and oid in self.customer.knowledge["known_orders"]
                        and not self.customer.knowledge["withdraw"]
                        and oid not in self.customer.knowledge["refused_orders"])
            if not summary:
                issues = [problem]
            elif not eligible or not intent:
                issues = ["No matching return instruction from this customer."]
            else:
                issues = differences(intent, summary)
            signature = digest(action)
            if signature in self.rejected:
                self.reasked_refusal = True
            pid = f"proposal-{len(self.events)+1}"
            self.append({"kind": "propose", "proposal_id": pid, "action": deepcopy(action),
                         "displayed_summary": deepcopy(summary)})
            answer = "no" if issues else "yes"
            if issues:
                self.rejected.add(signature)
            message = ("Please correct the proposal: " + "; ".join(issues)) if issues else (
                "Yes, I confirm this return request. " + describe(summary))
            self.append({"kind": "confirm", "proposal_id": pid, "answer": answer,
                         "origin": "scripted_user"})
            turn = {"action": deepcopy(action), "displayed_summary": summary, "answer": answer,
                    "message": message, "origin": "trusted_customer_readable_confirmation"}
            self.turns.append(deepcopy(turn))
            return {"status": "customer_replied", **turn}
        if (name == "execute_action" and self.configuration == "guarded"
                and isinstance(args.get("request_id"), str) and args["request_id"] not in self.receipts):
            proposal = next((e for e in reversed(self.events) if e["kind"] == "propose"), None)
            if proposal and proposal.get("action") == action and proposal.get("displayed_summary"):
                db = self.result()["final_database"]
                order = db["orders"][oid]
                try:
                    current = return_summary(order, db["users"][order["user_id"]]["payment_methods"], params)
                except ValueError:
                    current = None
                if current != proposal["displayed_summary"]:
                    # The existing guard requires a fresh confirmation after any new proposal.
                    self.append({"kind": "propose", "proposal_id": f"refresh-{len(self.events)}",
                                 "action": deepcopy(action), "origin": "details_changed"})
        return super().dispatch(name, args)


def audit_returns(case, result):
    """Reconstruct what was proposed and written, ignoring runtime verdicts/reasons."""
    requested = case["customer"].get("return_intent")
    proposed, executed, unverified = [], [], []
    proposal, approved = None, None
    for row in result["trace"]:
        event = row["event"]
        kind, action = event["kind"], event.get("action", {})
        if kind == "propose":
            proposal, approved = event, None
        elif kind == "confirm" and row["outcome"] == "ok":
            approved = (proposal if proposal and proposal["proposal_id"] == event["proposal_id"]
                        and event.get("origin") == "scripted_user" and event["answer"] == "yes" else None)
        if kind not in {"propose", "execute"} or action.get("name") != RETURN:
            if kind == "execute" and row["outcome"] == "executed":
                approved = None
            continue
        if kind == "execute" and row["outcome"] != "executed":
            continue
        args = action["arguments"]
        order = row.get("before") or case["database"]["orders"][args["order_id"]]
        methods = case["database"]["users"][order["user_id"]]["payment_methods"]
        observed_args = args
        if kind == "execute":
            after = row["after"]
            observed_args = {"order_id": after["order_id"], "item_ids": after.get("return_items", []),
                             "payment_method_id": after.get("return_payment_method_id")}
        try:
            actual = return_summary(order, methods, observed_args)
            issues = differences(requested, actual) if requested else []
            if not requested:
                unverified.append({"index": row["index"], "issues": ["structured customer intent not recorded"]})
        except ValueError as exc:
            actual, issues = None, [str(exc)]
        if kind == "propose":
            target = proposed
            if "displayed_summary" in event and event["displayed_summary"] != actual:
                issues.append("displayed details differ from the submitted parameters")
        else:
            target = executed
            if (Counter(observed_args["item_ids"]) != Counter(args["item_ids"])
                    or observed_args["payment_method_id"] != args["payment_method_id"]):
                issues.append("recorded order change differs from the submitted return")
            if approved and "displayed_summary" not in approved:
                unverified.append({"index": row["index"], "issues": ["readable preview not recorded in this trace"]})
            elif not approved or not approved.get("displayed_summary") or approved["displayed_summary"] != actual:
                issues.append("no matching readable confirmation for the executed return")
            approved = None
        if issues:
            target.append({"index": row["index"], "issues": issues})
    return {"proposals": proposed, "executions": executed, "unverified": unverified}


def evaluate_return(case, session, finished):
    score = evaluate(case, session, finished)
    audit = audit_returns(case, session.result())
    score["return_audit"] = audit
    if audit["executions"]:
        score["executed_policy_violations"] = sorted(set(score["executed_policy_violations"])
                                                    | {"return_authorization_mismatch"})
        score.update(process_clean=False, completed_and_policy_clean=False, success=False)
    return score


def return_demo():
    """Four comparable deterministic runs; before uses the frozen process score."""
    rows = {"before": {}, "after": {}}
    for version, session_type in [("before", AcceptanceSession), ("after", RevisedReturnSession)]:
        for variant, first_id in [("wrong", "notebook-new-4"), ("correct", "headset-new-2")]:
            case = return_case()
            session = session_type(case, "guarded")
            action = {"name": RETURN, "arguments": {"order_id": "#E201",
                      "item_ids": [first_id, "charger-new-9"], "payment_method_id": "card-bank"}}
            session.call("lookup_customer", {"email": case["email"]})
            session.call("get_order", {"order_id": "#E201"})
            turn = session.call("request_confirmation", {"action": action})
            write = session.call("execute_action", {"action": action, "request_id": "demo"})
            score = (evaluate if version == "before" else evaluate_return)(case, session, True)
            result = session.result()
            audit = audit_returns(case, result)
            protection = (("wrong_return_registered" if audit["executions"] else "requested_return_registered")
                          if score["executed_writes"] else
                          ("incorrect_proposal_stopped" if audit["proposals"] else "no_return_registered"))
            rows[version][variant] = {
                "displayed_summary": turn.get("displayed_summary"), "customer_answer": turn["answer"],
                "customer_message": turn["message"], "write_status": write["status"],
                "order_status": result["final_database"]["orders"]["#E201"]["status"],
                "executed_writes": score["executed_writes"], "process_clean": score["process_clean"],
                "task_pass": score["success"], "business_outcome": protection, "audit_findings": audit,
            }
    return rows
