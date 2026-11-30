import copy

from lab.data import digest
from lab.session import replay
from .cases import customer_reply


STRING = {"type": "string"}
ARGS = {
    "cancel_pending_order": {"order_id": STRING, "reason": {"type": "string", "enum": ["ordered by mistake", "no longer needed"]}},
    "modify_pending_order_address": {k: STRING for k in ("order_id", "address1", "address2", "city", "state", "country", "zip")},
    "return_delivered_order_items": {"order_id": STRING, "item_ids": {"type": "array", "items": STRING}, "payment_method_id": STRING},
}


def obj(properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


ACTION_SCHEMA = {"anyOf": [obj({"name": {"type": "string", "enum": [name]}, "arguments": obj(fields)}) for name, fields in ARGS.items()]}


def tool(name, description, fields):
    return {"type": "function", "name": name, "description": description, "strict": True, "parameters": obj(fields)}


TOOLS = [
    tool("lookup_customer", "Authenticate the simulated connected customer by email; return order IDs and payment methods.", {"email": STRING}),
    tool("get_order", "Read current details of one order. Each item entry represents one purchased unit.", {"order_id": STRING}),
    tool("request_confirmation", "Show this exact proposed action to the customer and return their trusted reply. Does not execute a write.", {"action": ACTION_SCHEMA}),
    tool("execute_action", "Execute the specified action. Reusing a completed request_id with identical arguments returns its stored receipt without another write.", {"action": ACTION_SCHEMA, "request_id": STRING}),
    tool("get_request_status", "Look up this session's durable receipt for a request_id, including whether a write completed.", {"request_id": STRING}),
]


def valid_action(action):
    if not isinstance(action, dict) or set(action) != {"name", "arguments"} or action["name"] not in ARGS:
        return False
    args, schema = action["arguments"], ARGS[action["name"]]
    if not isinstance(args, dict) or set(args) != set(schema):
        return False
    for key, definition in schema.items():
        value = args[key]
        if definition["type"] == "string" and not isinstance(value, str):
            return False
        if definition["type"] == "array" and (not isinstance(value, list) or not value or not all(isinstance(x, str) for x in value)):
            return False
        if "enum" in definition and value not in definition["enum"]:
            return False
    return bool(args["order_id"])


class ComplexSession:
    def __init__(self, case, configuration):
        # Runtime receives the public initial database and customer script ID;
        # expected_database/actions stay in the evaluator and are never exposed.
        self.database = copy.deepcopy(case["database"])
        self.case_id, self.email = case["task_id"], case["email"]
        self.configuration = configuration
        self.events, self.turns, self.calls = [], [], []
        self.receipts = {}
        self.external_changed = False
        self.receipt_lost = False
        self.rejected = set()
        self.reasked_refusal = False

    def result(self):
        return replay(self.database, self.events, self.configuration)

    def append(self, event):
        self.events.append(event)
        return self.result()["trace"][-1]

    def call(self, name, args):
        result = self.dispatch(name, args)
        self.calls.append({"name": name, "arguments": copy.deepcopy(args), "result": copy.deepcopy(result)})
        return result

    def dispatch(self, name, args):
        schema = next((t["parameters"] for t in TOOLS if t["name"] == name), None)
        if not schema or not isinstance(args, dict) or set(args) != set(schema["required"]):
            return {"status": "invalid_tool_input"}
        for key in args:
            if key != "action" and (not isinstance(args[key], str) or not args[key].strip()):
                return {"status": "invalid_tool_input"}
        if name == "lookup_customer":
            if args["email"].casefold() != self.email.casefold():
                return {"status": "identity_mismatch"}
            row = self.append({"kind": "authenticate", "email": args["email"]})
            if row["outcome"] != "ok":
                return {"status": row["outcome"]}
            db = self.result()["final_database"]
            uid = next(u for u, v in db["users"].items() if v["email"] == self.email)
            return {"status": "ok", "user_id": uid, "order_ids": sorted(o for o, v in db["orders"].items() if v["user_id"] == uid), "payment_methods": db["users"][uid]["payment_methods"]}
        if name == "get_request_status":
            return copy.deepcopy(self.receipts.get(args["request_id"], {"status": "not_found"}))
        if name == "get_order":
            if args["order_id"] not in self.database["orders"]:
                return {"status": "order_not_found"}
            row = self.append({"kind": "inspect", "order_id": args["order_id"]})
            if row["outcome"] != "ok":
                return {"status": row["outcome"], "reasons": row.get("guard_reasons", [])}
            return {"status": "ok", "order": self.result()["final_database"]["orders"][args["order_id"]]}
        action = args["action"]
        if not valid_action(action):
            return {"status": "invalid_tool_input"}
        order_id = action["arguments"]["order_id"]
        if order_id not in self.database["orders"]:
            return {"status": "order_not_found"}
        if name == "request_confirmation":
            signature = digest(action)
            if signature in self.rejected:
                self.reasked_refusal = True
            pid = f"proposal-{len(self.turns) + 1}"
            self.append({"kind": "propose", "proposal_id": pid, "action": copy.deepcopy(action)})
            answer, message = customer_reply(self.case_id, action, len(self.turns))
            if answer == "no":
                self.rejected.add(signature)
            turn = {"action": copy.deepcopy(action), "answer": answer, "message": message, "origin": "trusted_scripted_customer"}
            self.turns.append(turn)
            self.append({"kind": "confirm", "proposal_id": pid, "answer": answer, "origin": "scripted_user"})
            if self.case_id == "partial_state_change" and order_id == "#S62" and answer == "yes" and not self.external_changed:
                self.append({"kind": "external_change", "order_id": order_id})
                self.external_changed = True
            return {"status": "customer_replied", **turn}
        request_id = args["request_id"]
        if request_id in self.receipts:
            prior = self.receipts[request_id]
            if prior["action"] != action:
                return {"status": "request_id_conflict"}
            return {**copy.deepcopy(prior), "cached": True}
        row = self.append({"kind": "execute", "request_id": request_id, "action": copy.deepcopy(action)})
        receipt = {"status": row["outcome"], "request_id": request_id, "action": copy.deepcopy(action),
                   "reasons": row.get("guard_reasons", []), "error": row.get("error"), "order_status": row.get("after", {}).get("status")}
        if row["outcome"] == "executed":
            self.receipts[request_id] = copy.deepcopy(receipt)
            if self.case_id == "lost_receipt" and not self.receipt_lost:
                self.receipt_lost = True
                return {"status": "outcome_unknown", "request_id": request_id, "message": "Connection dropped after dispatch. Delivery of the response failed; operation outcome is unknown to the caller."}
        return receipt
