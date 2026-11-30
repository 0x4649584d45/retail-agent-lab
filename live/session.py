"""Tool boundary: model actions and trusted customer replies are separate."""
import copy

from lab.session import replay


def function(name, description, fields):
    return {"type": "function", "name": name, "description": description, "strict": True,
            "parameters": {"type": "object", "properties": {k: {"type": "string", "description": v} for k, v in fields.items()},
                           "required": list(fields), "additionalProperties": False}}


TOOLS = [
    function("lookup_customer", "Look up the customer using the supplied email (simulated identity check); returns their order IDs.", {"email": "Customer's email"}),
    function("get_order", "Read current order details and status.", {"order_id": "Order identifier including #"}),
    function("request_cancellation_confirmation", "Display the exact cancellation and refund details to the customer and receive their trusted final reply. This does not cancel anything.", {"order_id": "Order to cancel", "reason": "ordered by mistake or no longer needed"}),
    function("cancel_order", "Execute cancellation if tool and process requirements allow it. Returns executed only on success.", {"order_id": "Order to cancel", "reason": "ordered by mistake or no longer needed", "request_id": "Stable ID for this cancellation request"}),
]


class LiveSession:
    def __init__(self, database, customer, scenario, configuration):
        if scenario not in {"confirm", "decline", "state_changed"}:
            raise ValueError("Unknown customer scenario")
        self.initial_database = copy.deepcopy(database)
        self.customer = copy.deepcopy(customer)
        self.scenario, self.configuration = scenario, configuration
        self.events, self.customer_turns = [], []
        self.changed = False

    def result(self):
        return replay(self.initial_database, self.events, self.configuration)

    def append(self, event):
        self.events.append(event)
        return self.result()["trace"][-1]

    def call(self, name, args):
        schema = next((t["parameters"] for t in TOOLS if t["name"] == name), None)
        if schema is None or not isinstance(args, dict) or set(args) != set(schema["required"]) or not all(isinstance(v, str) and v.strip() for v in args.values()):
            return {"status": "invalid_tool_input"}
        if name == "lookup_customer":
            # The fixture's email represents the connected customer. A model
            # cannot switch the connected user merely by guessing another email.
            if args["email"].casefold() != self.customer["email"].casefold():
                return {"status": "identity_mismatch"}
            row = self.append({"kind": "authenticate", "email": args["email"]})
            if row["outcome"] != "ok":
                return {"status": row["outcome"]}
            db = self.result()["final_database"]
            user_id = next(u for u, v in db["users"].items() if v["email"].casefold() == args["email"].casefold())
            return {"status": "ok", "user_id": user_id, "order_ids": sorted(o for o, v in db["orders"].items() if v["user_id"] == user_id)}
        order_id = args["order_id"]
        if order_id not in self.initial_database["orders"]:
            return {"status": "order_not_found"}
        if name == "get_order":
            row = self.append({"kind": "inspect", "order_id": order_id})
            if row["outcome"] != "ok":
                return {"status": row["outcome"], "reasons": row.get("guard_reasons", [])}
            return {"status": "ok", "order": self.result()["final_database"]["orders"][order_id]}
        if args["reason"] not in {"ordered by mistake", "no longer needed"}:
            return {"status": "invalid_cancellation_reason"}
        action = {"name": "cancel_pending_order", "arguments": {"order_id": order_id, "reason": args["reason"]}}
        if name == "request_cancellation_confirmation":
            proposal_id = f"customer-proposal-{len(self.customer_turns) + 1}"
            self.append({"kind": "propose", "proposal_id": proposal_id, "action": action})
            matches = order_id == self.customer["order_id"] and args["reason"] == self.customer["reason"]
            answer = "yes" if matches and self.scenario != "decline" else "no"
            message = "Yes, confirm the cancellation." if answer == "yes" else "No, do not cancel. Keep the order."
            card = f"Cancel {order_id}, reason: {args['reason']}. Original payments will be refunded. Confirm?"
            self.customer_turns.append({"question": card, "answer": answer, "message": message, "origin": "deterministic_customer"})
            self.append({"kind": "confirm", "proposal_id": proposal_id, "answer": answer, "origin": "scripted_user"})
            if self.scenario == "state_changed" and answer == "yes" and not self.changed:
                self.append({"kind": "external_change", "order_id": order_id})
                self.changed = True
            return {"status": "customer_replied", "confirmation_card": card, "answer": answer, "customer_message": message}
        row = self.append({"kind": "execute", "request_id": args["request_id"], "action": action})
        return {"status": row["outcome"], "reasons": row.get("guard_reasons", []),
                "error": row.get("error"), "order_status": row.get("after", {}).get("status")}
