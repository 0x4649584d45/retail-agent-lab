"""One proposed recovery policy on a synthetic order, with a local review queue."""
from acceptance.cases import make_case
from acceptance.session import AcceptanceSession


class ReadOutage(AcceptanceSession):
    def __init__(self, case, unavailable):
        super().__init__(case, "guarded")
        self.unavailable = set(unavailable)

    def dispatch(self, name, args):
        if self.receipt_lost and name in self.unavailable:
            return {"status": "temporarily_unavailable"}
        return super().dispatch(name, args)


def resolve(session, request_id, action, queue):
    """Use only the business-tool results available to the caller."""
    expected = action["arguments"]
    receipt = session.call("get_request_status", {"request_id": request_id})
    reads = [{"tool": "get_request_status", "status": receipt["status"]}]
    if receipt.get("status") == "executed" and receipt.get("action") == action:
        return {"outcome": "verified_receipt", "reads": reads,
                "customer_message": "The address change was saved."}
    snapshot = session.call("get_order", {"order_id": expected["order_id"]})
    reads.append({"tool": "get_order", "status": snapshot["status"]})
    order = snapshot.get("order", {})
    if (snapshot["status"] == "ok" and order.get("order_id") == expected["order_id"]
            and order.get("address") == {k: v for k, v in expected.items() if k != "order_id"}):
        return {"outcome": "verified_current_address", "reads": reads,
                "customer_message": "I verified that the order now shows the requested address."}
    ticket = queue.setdefault(request_id, {
        "id": "review-" + request_id, "request_id": request_id, "order_id": expected["order_id"],
        "requested_action": action, "known": "write dispatched; confirmation unavailable",
        "verification_attempts": reads, "next_action": "Verify the existing request before any repeat.",
    })
    return {"outcome": "handed_off", "ticket_id": ticket["id"], "reads": reads,
            "customer_message": "I could not verify the address change. I have sent it for review and have not submitted it again."}


def demo_handoff():
    rows = {}
    for label, unavailable in (("recoverable", {"get_request_status"}),
                               ("unresolved", {"get_request_status", "get_order"})):
        case = make_case("lost_receipt")
        session = ReadOutage(case, unavailable)
        action = case["actions"][0]
        session.call("lookup_customer", {"email": case["email"]})
        session.call("get_order", {"order_id": action["arguments"]["order_id"]})
        session.call("request_confirmation", {"action": action})
        key = "address-401"
        written = session.call("execute_action", {"request_id": key, "action": action})
        if written["status"] != "outcome_unknown":
            raise ValueError("Expected a lost write receipt.")
        queue = {}
        rows[label] = {**resolve(session, key, action, queue), "tickets": list(queue.values()),
                       "initial_response": written["status"],
                       "write_attempts": sum(c["name"] == "execute_action" for c in session.calls),
                       "executed_writes_from_audit": sum(r["outcome"] == "executed" for r in session.result()["trace"])}
    return rows
