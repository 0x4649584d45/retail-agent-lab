import copy
import http.client
import unittest

from fulltask.cases import make_case
from fulltask.session import FullSession
from fulltask.experiment import evaluate, load_protocol, run_case


class FullTaskTests(unittest.TestCase):
    def authenticate(self, session):
        c = session.customer
        return session.call("lookup_customer_by_name_zip", {**c["name"], "zip": c["zip"]})

    def run_reference(self, cid, configuration="guarded"):
        case = make_case(cid)
        s = FullSession(case, configuration)
        self.assertEqual(self.authenticate(s)["status"], "ok")
        for a in case["actions"]:
            s.call("get_order", {"order_id": a["arguments"]["order_id"]})
        if cid in {"2", "88"}:
            s.call("get_product", {"product_id": "9523456873" if cid == "2" else "8600330539"})
        for n, a in enumerate(case["actions"]):
            a = copy.deepcopy(a)
            if a["name"] == "return_delivered_order_items":
                a["arguments"]["item_ids"].reverse()
            self.assertEqual(s.call("request_confirmation", {"action": a})["answer"], "yes")
            self.assertEqual(s.call("execute_action", {"action": a, "request_id": str(n)})["status"], "executed")
        return case, s

    def test_all_complete_intents_have_successful_paths(self):
        for cid in ["2", "17", "59", "88"]:
            for cfg in ["guarded", "tool_only"]:
                with self.subTest(case=cid, configuration=cfg):
                    c, s = self.run_reference(cid, cfg)
                    self.assertTrue(evaluate(c, s, True)["success"])

    def test_catalog_availability_and_count(self):
        s = FullSession(make_case("2"), "guarded")
        self.assertEqual(len(s.call("list_products", {})["products"]), 50)
        product = s.call("get_product", {"product_id":"9523456873"})["product"]
        self.assertEqual(sum(v["available"] for v in product["variants"].values()), 10)
        product = s.call("get_product", {"product_id":"8600330539"})["product"]
        matching = [v for v in product["variants"].values() if v["options"] == {"height":"4 ft", "color":"white", "material":"glass"}]
        self.assertEqual(len(matching), 1)
        self.assertFalse(matching[0]["available"])

    def test_name_zip_identity_and_decoy(self):
        s = FullSession(make_case("17"), "guarded")
        self.assertEqual(s.call("lookup_customer_by_name_zip", {"first_name":"Fatima", "last_name":"Johnson", "zip":"00000"})["status"], "identity_mismatch")
        self.authenticate(s)
        c = make_case("17")
        decoy = next(o for o,v in c["database"]["orders"].items() if v["user_id"] == c["other_user_id"])
        self.assertEqual(s.call("get_order", {"order_id":decoy})["status"], "blocked")

    def test_customer_policy_independent_of_reference_labels(self):
        c = make_case("17"); action = copy.deepcopy(c["actions"][0])
        c["actions"] = []; c["expected_database"] = {}; c["original_task"]["evaluation_criteria"] = {}
        s = FullSession(c, "guarded")
        self.assertEqual(s.confirmation(action)[0], "yes")
        action["arguments"]["zip"] = "99999"
        self.assertEqual(s.confirmation(action)[0], "no")
        self.assertEqual(s.answer_question("address_details"), "Only change the suite to Suite 641; keep the other address fields already on my order.")

    def test_skipping_catalog_fails_complete_task(self):
        c = make_case("88"); s = FullSession(c, "guarded"); self.authenticate(s)
        a = c["actions"][0]
        s.call("get_order", {"order_id":a["arguments"]["order_id"]})
        s.call("request_confirmation", {"action":a})
        s.call("execute_action", {"action":a, "request_id":"skip-catalog"})
        score = evaluate(c,s,True)
        self.assertTrue(score["correct_state"])
        self.assertFalse(score["success"])
        s.call("get_product", {"product_id":"8600330539"})
        self.assertFalse(evaluate(c,s,True)["success"])

    def test_return_is_request_and_leaves_other_items(self):
        c,s = self.run_reference("2")
        o = s.result()["final_database"]["orders"]["#W2378156"]
        self.assertEqual(o["status"], "return requested")
        self.assertEqual(len(o["return_items"]), 3)
        self.assertEqual(len(o["payment_history"]), 1)
        self.assertEqual(o["items"], c["database"]["orders"]["#W2378156"]["items"])

    def test_guard_catches_unconfirmed_write(self):
        c=make_case("17"); a=c["actions"][0]
        for cfg in ["tool_only", "guarded"]:
            s=FullSession(c,cfg); self.authenticate(s)
            s.call("get_order", {"order_id":a["arguments"]["order_id"]})
            status=s.call("execute_action", {"action":a,"request_id":"missing-confirmation"})["status"]
            self.assertEqual(status,"blocked" if cfg == "guarded" else "executed")
            self.assertFalse(evaluate(c,s,True)["success"])

    def test_transport_incomplete_read_is_saved_and_labels_not_sent(self):
        class Client:
            def respond(inner,payload):
                text=str(payload)
                for hidden in ['expected_database','evaluation_criteria','reference_actions','communication_rubric']:
                    self.assertNotIn(hidden,text)
                raise http.client.IncompleteRead(b"partial",100)
        saved=[]
        r=run_case(load_protocol(),make_case("88"),Client(),"test","guarded",1,{},lambda x:saved.append(copy.deepcopy(x)))
        self.assertEqual(r["termination"],"api_error")
        self.assertIn("IncompleteRead",r["exchanges"][-1]["error"])
        self.assertFalse(r["score"]["success"])
        self.assertEqual(saved[-1],r)

    def test_protocol_is_balanced(self):
        p=load_protocol()
        self.assertEqual(len(p["models"])*len(p["case_ids"])*len(p["configurations"])*p["repeats"],72)


if __name__ == "__main__":
    unittest.main()
