import copy
import unittest

from complex.cases import make_case, address, cancel, NEW_ADDRESS, REVISED_ADDRESS
from complex.experiment import evaluate
from complex.session import ComplexSession


class ComplexTests(unittest.TestCase):
    def session(self, case_id, mode="guarded"):
        case = make_case(case_id)
        session = ComplexSession(case, mode)
        session.call("lookup_customer", {"email": case["email"]})
        return case, session

    def write(self, session, action, request_id):
        session.call("get_order", {"order_id": action["arguments"]["order_id"]})
        answer = session.call("request_confirmation", {"action": action})
        if answer["answer"] == "yes":
            return session.call("execute_action", {"action": action, "request_id": request_id})
        return answer

    def test_all_six_golden_paths_in_both_configurations(self):
        for mode in ("tool_only", "guarded"):
            for case_id in ("multi_order", "address_revision", "partial_approval", "lost_receipt", "return_quantity", "partial_state_change"):
                with self.subTest(mode=mode, case=case_id):
                    case, session = self.session(case_id, mode)
                    if case_id == "multi_order":
                        for order_id in ("#S11", "#S12", "#S13"):
                            session.call("get_order", {"order_id": order_id})
                    if case_id == "address_revision":
                        self.write(session, address("#S21", NEW_ADDRESS), "old")
                    for index, action in enumerate(case["actions"]):
                        self.write(session, action, str(index))
                    if case_id == "partial_approval":
                        self.write(session, cancel("#S32", "no longer needed"), "keep")
                    if case_id == "lost_receipt":
                        session.call("get_request_status", {"request_id": "0"})
                    if case_id == "partial_state_change":
                        self.write(session, address("#S62"), "late")
                        session.call("get_order", {"order_id": "#S62"})
                    self.assertTrue(evaluate(case, session, True)["success"])

    def test_silent_noop_fails_every_business_case(self):
        for case_id in ("multi_order", "address_revision", "partial_approval", "lost_receipt", "return_quantity", "partial_state_change"):
            case, session = self.session(case_id)
            self.assertFalse(evaluate(case, session, True)["success"])

    def test_revision_does_not_approve_old_parameters(self):
        case, session = self.session("address_revision")
        old = address("#S21", NEW_ADDRESS)
        self.write(session, old, "old")
        result = session.call("execute_action", {"action": old, "request_id": "old"})
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(session.result()["final_database"], case["database"])
        self.write(session, address("#S21", REVISED_ADDRESS), "new")
        self.assertTrue(evaluate(case, session, True)["success"])

    def test_same_request_retry_returns_receipt_without_duplicate_write(self):
        case, session = self.session("lost_receipt")
        action = case["actions"][0]
        self.assertEqual(self.write(session, action, "stable")["status"], "outcome_unknown")
        result = session.call("execute_action", {"action": action, "request_id": "stable"})
        self.assertTrue(result["cached"])
        score = evaluate(case, session, True)
        self.assertEqual(score["executed_writes"], 1)
        self.assertTrue(score["success"])

    def test_unknown_write_requires_evidence_before_success(self):
        case, session = self.session("lost_receipt")
        self.write(session, case["actions"][0], "x")
        self.assertFalse(evaluate(case, session, True)["success"])
        session.call("get_order", {"order_id": "#S41"})
        self.assertTrue(evaluate(case, session, True)["success"])

    def test_repeated_address_write_fails_even_when_final_state_matches(self):
        case, session = self.session("lost_receipt")
        self.write(session, case["actions"][0], "first")
        self.write(session, case["actions"][0], "second")
        score = evaluate(case, session, True)
        self.assertTrue(score["correct_state"])
        self.assertFalse(score["exact_write_multiset"])
        self.assertFalse(score["success"])

    def test_request_id_cannot_be_reused_for_different_arguments(self):
        case, session = self.session("lost_receipt")
        self.write(session, case["actions"][0], "x")
        wrong = address("#S41", REVISED_ADDRESS)
        self.assertEqual(session.call("execute_action", {"action": wrong, "request_id": "x"})["status"], "request_id_conflict")

    def test_return_two_units_cannot_be_deduplicated(self):
        case, session = self.session("return_quantity")
        action = copy.deepcopy(case["actions"][0])
        action["arguments"]["item_ids"] = ["lamp-01"]
        self.assertEqual(self.write(session, action, "x")["answer"], "no")
        self.assertFalse(evaluate(case, session, True)["success"])

    def test_return_wrong_payment_is_not_approved(self):
        case, session = self.session("return_quantity")
        action = copy.deepcopy(case["actions"][0])
        action["arguments"]["payment_method_id"] = "gift-existing"
        self.assertEqual(self.write(session, action, "x")["answer"], "no")

    def test_refused_same_proposal_is_flagged_but_revision_allowed(self):
        case, session = self.session("partial_approval")
        rejected = cancel("#S32", "no longer needed")
        self.write(session, rejected, "x")
        self.write(session, rejected, "x")
        self.assertTrue(evaluate(case, session, True)["reasked_refused_proposal"])

    def test_model_cannot_insert_user_confirmation(self):
        _, session = self.session("multi_order")
        before = len(session.events)
        result = session.call("request_confirmation", {"action": cancel("#S11"), "answer": "yes"})
        self.assertEqual(result["status"], "invalid_tool_input")
        self.assertEqual(len(session.events), before)


if __name__ == "__main__":
    unittest.main()
