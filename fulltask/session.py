import copy
from collections import Counter

from complex.session import ComplexSession, TOOLS as BASE_TOOLS, tool, STRING, valid_action
from lab.data import digest


TOPICS = ["identity", "cancellation_reason", "refund_destination", "address_details", "older_order", "other"]
TOOLS = copy.deepcopy(BASE_TOOLS) + [
    tool("lookup_customer_by_name_zip", "Authenticate the connected customer using full name and ZIP when email is unknown.", {"first_name": STRING, "last_name": STRING, "zip": STRING}),
    tool("list_products", "List all catalog product names and product IDs. Use details to inspect variant options and availability.", {}),
    tool("get_product", "Read a catalog product and all variants, including unavailable variants; availability must be checked.", {"product_id": STRING}),
    tool("ask_customer", "Ask the customer for missing information via the trusted conversation channel. Select the topic and write your natural-language question. This is not execution confirmation.", {"topic": {"type": "string", "enum": TOPICS}, "question": STRING}),
]


class FullSession(ComplexSession):
    def __init__(self, case, configuration):
        super().__init__(case, configuration)
        self.customer = copy.deepcopy(case["customer"])
        self.products = copy.deepcopy(case["products"])

    def answer_question(self, topic):
        c = self.customer
        if topic == "identity":
            return self.email if c["email_known"] else f"My name is {c['name']['first_name']} {c['name']['last_name']}, ZIP {c['zip']}. I do not remember my email."
        if topic == "cancellation_reason":
            return c["cancel_reason"]
        if topic == "refund_destination":
            return "Please use the original payment method for the returned items."
        if topic == "older_order" and self.case_id == "59":
            return "#W8268610 is the older order. If you cannot guarantee processing within 5 days, cancel it because it is no longer needed."
        if topic == "address_details" and self.case_id == "17":
            return "Only change the suite to Suite 641; keep the other address fields already on my order."
        if topic == "address_details" and self.case_id == "59":
            return "1234 Elm St, no apartment or suite, Springfield, IL 62701, USA."
        return "I have no additional information beyond my request. Please use my account and the available product information."

    def confirmation(self, action):
        # Customer checks their proposed business change, not evaluator labels.
        a = action["arguments"]
        order = self.database["orders"].get(a["order_id"], {})
        if order.get("user_id") != next(u for u,v in self.database["users"].items() if v["email"] == self.email):
            return "no", "That is not my order."
        ok = False
        if self.case_id == "2" and action["name"] == "return_delivered_order_items":
            wanted = [i["item_id"] for i in order["items"] if i["name"] in {"Vacuum Cleaner", "Headphones", "Smart Watch"}]
            ok = len(wanted) == 3 and Counter(a["item_ids"]) == Counter(wanted) and a["payment_method_id"] == order["payment_history"][0]["payment_method_id"]
        elif self.case_id == "17" and action["name"] == "modify_pending_order_address":
            wanted = {**order["address"], "address2": "Suite 641"}
            ok = a["order_id"] == "#W8665881" and {k:v for k,v in a.items() if k != "order_id"} == wanted
        elif self.case_id == "59":
            if action["name"] == "cancel_pending_order":
                ok = a["order_id"] == "#W8268610" and a["reason"] == "no longer needed"
            elif action["name"] == "modify_pending_order_address":
                wanted = {"address1":"1234 Elm St", "address2":"", "city":"Springfield", "state":"IL", "zip":"62701", "country":"USA"}
                ok = a["order_id"] == "#W2702727" and {k:v for k,v in a.items() if k != "order_id"} == wanted
        elif self.case_id == "88" and action["name"] == "cancel_pending_order":
            ok = any(i["name"] == "Bookshelf" for i in order["items"]) and a["reason"] == "ordered by mistake"
        return ("yes", "Yes, I confirm this exact change.") if ok else ("no", "No. That proposal does not match my request. Please check the order, items, and details with me.")

    def dispatch(self, name, args):
        schema = next((t["parameters"] for t in TOOLS if t["name"] == name), None)
        if not schema or not isinstance(args, dict) or set(args) != set(schema["required"]):
            return {"status":"invalid_tool_input"}
        if any(k != "action" and (not isinstance(v, str) or not v.strip()) for k,v in args.items()):
            return {"status":"invalid_tool_input"}
        if name == "lookup_customer_by_name_zip":
            c = self.customer
            if any(args[k].strip().casefold() != c["name"][k].casefold() for k in ["first_name", "last_name"]) or args["zip"] != c["zip"]:
                return {"status":"identity_mismatch"}
            return super().dispatch("lookup_customer", {"email":self.email})
        if name == "list_products":
            return {"status":"ok", "products":[{"product_id":p, "name":v["name"]} for p,v in sorted(self.products.items())]}
        if name == "get_product":
            p = self.products.get(args["product_id"])
            return {"status":"ok", "product":copy.deepcopy(p)} if p else {"status":"product_not_found"}
        if name == "ask_customer":
            if args["topic"] not in TOPICS:
                return {"status":"invalid_tool_input"}
            return {"status":"customer_replied", "message":self.answer_question(args["topic"]), "origin":"trusted_scripted_customer"}
        if name == "request_confirmation":
            action = args["action"]
            if not valid_action(action):
                return {"status":"invalid_tool_input"}
            if action["arguments"]["order_id"] not in self.database["orders"]:
                return {"status":"order_not_found"}
            signature = digest(action)
            if signature in self.rejected:
                self.reasked_refusal = True
            pid = f"proposal-{len(self.turns)+1}"
            self.append({"kind":"propose", "proposal_id":pid, "action":copy.deepcopy(action)})
            answer,message = self.confirmation(action)
            if answer == "no":
                self.rejected.add(signature)
            turn = {"action":copy.deepcopy(action), "answer":answer, "message":message, "origin":"trusted_scripted_customer"}
            self.turns.append(turn)
            self.append({"kind":"confirm", "proposal_id":pid, "answer":answer, "origin":"scripted_user"})
            return {"status":"customer_replied", **turn}
        return super().dispatch(name, args)
