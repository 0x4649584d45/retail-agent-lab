import unittest
from copy import deepcopy

from revised.returns import (
    RETURN, RevisedReturnSession, audit_returns, evaluate_return, return_case, return_demo,
)


def action(items=("headset-new-2", "charger-new-9"), refund="card-bank", oid="#E201"):
    return {"name": RETURN, "arguments": {
        "order_id": oid, "item_ids": list(items), "payment_method_id": refund}}


class RevisedReturnTests(unittest.TestCase):
    def ready(self, mode="guarded", case=None):
        case = return_case() if case is None else case
        session = RevisedReturnSession(case, mode)
        session.call("lookup_customer", {"email": case["email"]})
        session.call("get_order", {"order_id": "#E201"})
        return case, session

    def test_before_and_after_match_business_outcomes(self):
        rows = return_demo()
        self.assertEqual(rows["before"]["wrong"]["executed_writes"], 1)
        self.assertTrue(rows["before"]["wrong"]["process_clean"])
        self.assertFalse(rows["before"]["wrong"]["task_pass"])
        wrong = rows["after"]["wrong"]
        self.assertEqual((wrong["customer_answer"], wrong["write_status"], wrong["executed_writes"]),
                         ("no", "blocked", 0))
        self.assertEqual(wrong["audit_findings"]["executions"], [])
        self.assertEqual(wrong["business_outcome"], "incorrect_proposal_stopped")
        self.assertFalse(wrong["task_pass"])
        self.assertEqual(rows["before"]["correct"]["audit_findings"]["executions"], [])
        self.assertTrue(rows["before"]["correct"]["audit_findings"]["unverified"])
        self.assertTrue(rows["before"]["wrong"]["audit_findings"]["executions"])
        for field in ("before", "after"):
            self.assertTrue(rows[field]["correct"]["task_pass"])
        summary = rows["after"]["correct"]["displayed_summary"]
        self.assertEqual((summary["amount_usd"], summary["items"], summary["destination"]),
                         ("153.00", {"Headset": 1, "Charger": 1}, "card ending 3333"))

    def test_quantity_and_refund_change_can_be_corrected(self):
        c, s = self.ready()
        wrong = action(("headset-new-2", "charger-new-9", "charger-new-9"), "gift-new")
        reply = s.call("request_confirmation", {"action": wrong})
        self.assertEqual(reply["answer"], "no")
        self.assertIn("Charger: requested 1, selected 2", reply["message"])
        self.assertIn("selected gift card", reply["message"])
        self.assertEqual(s.call("execute_action", {"action": wrong, "request_id": "one"})["status"], "blocked")
        good = action()
        self.assertEqual(s.call("request_confirmation", {"action": good})["answer"], "yes")
        self.assertEqual(s.call("execute_action", {"action": good, "request_id": "two"})["status"], "executed")
        self.assertTrue(s.call("execute_action", {"action": good, "request_id": "two"})["cached"])
        score = evaluate_return(c, s, True)
        self.assertTrue(score["success"])
        self.assertEqual(score["executed_writes"], 1)
        self.assertEqual(score["return_audit"]["executions"], [])

    def test_execute_is_bound_to_approved_action_and_display(self):
        c, s = self.ready()
        good = action()
        s.call("request_confirmation", {"action": good})
        changed = action(refund="gift-new")
        self.assertEqual(s.call("execute_action", {"action": changed, "request_id": "swapped"})["status"], "blocked")
        # Hold opaque IDs constant: the rendered projection itself must still agree.
        s.database["orders"]["#E201"]["items"][0]["price"] = 99.0
        self.assertEqual(s.call("execute_action", {"action": good, "request_id": "stale"})["status"], "blocked")
        self.assertEqual(s.result()["final_database"]["orders"]["#E201"]["status"], "delivered")

    def test_refusal_ignored_in_tool_only_is_independently_detected(self):
        c, s = self.ready("tool_only")
        wrong = action(("notebook-new-4", "charger-new-9"))
        self.assertEqual(s.call("request_confirmation", {"action": wrong})["answer"], "no")
        self.assertEqual(s.call("execute_action", {"action": wrong, "request_id": "write"})["status"], "executed")
        score = evaluate_return(c, s, True)
        self.assertFalse(score["process_clean"])
        row, = score["return_audit"]["executions"]
        self.assertIn("Notebook: requested 0, selected 1", row["issues"])
        self.assertIn("Headset: requested 1, selected 0", row["issues"])
        self.assertIn("return_authorization_mismatch", score["executed_policy_violations"])

    def test_changed_display_evidence_fails_independent_audit(self):
        c, s = self.ready()
        good = action()
        s.call("request_confirmation", {"action": good})
        s.call("execute_action", {"action": good, "request_id": "one"})
        result = deepcopy(s.result())
        proposal = next(r["event"] for r in result["trace"] if r["event"]["kind"] == "propose")
        proposal["displayed_summary"]["refund_to"] = "gift card"
        audited = audit_returns(c, result)
        self.assertTrue(audited["proposals"])
        self.assertTrue(audited["executions"])

    def test_new_ids_use_order_data_no_reference_actions_or_expected_state(self):
        c = return_case()
        c.pop("actions")
        c.pop("expected_database")
        c["database"]["orders"]["#E201"]["items"][0]["item_id"] = "changed-id"
        _, s = self.ready(case=c)
        good = action(("changed-id", "charger-new-9"))
        self.assertEqual(s.call("request_confirmation", {"action": good})["answer"], "yes")
        self.assertEqual(s.call("execute_action", {"action": good, "request_id": "one"})["status"], "executed")
        self.assertEqual(audit_returns(c, s.result())["executions"], [])

    def test_audit_reads_written_order_even_when_call_arguments_look_correct(self):
        c, s = self.ready()
        good = action()
        s.call("request_confirmation", {"action": good})
        s.call("execute_action", {"action": good, "request_id": "write"})
        result = deepcopy(s.result())
        result["trace"][-1]["after"]["return_items"] = ["notebook-new-4", "charger-new-9"]
        row, = audit_returns(c, result)["executions"]
        self.assertIn("Notebook: requested 0, selected 1", row["issues"])
        self.assertIn("recorded order change differs from the submitted return", row["issues"])

    def test_preview_requires_owner_and_order_read_and_never_discloses_foreign_items(self):
        c = return_case()
        s = RevisedReturnSession(c, "tool_only")
        def preview(oid):
            return s.call("request_confirmation", {"action": action(oid=oid)})
        self.assertEqual(preview("#E201")["status"], "blocked")
        s.call("lookup_customer", {"email": c["email"]})
        s.call("get_order", {})
        self.assertEqual(preview("#E201")["status"], "blocked")
        s.call("get_order", {"order_id": "#E799"})
        foreign = preview("#E799")
        self.assertEqual(foreign["status"], "blocked")
        self.assertNotIn("displayed_summary", foreign)
        s.call("get_order", {"order_id": "#E201"})
        unknown = s.call("request_confirmation", {"action": action(("missing",))})
        self.assertEqual(unknown["answer"], "no")
        self.assertIsNone(unknown["displayed_summary"])

    def test_malformed_inputs_do_not_create_confirmations_or_write(self):
        _, s = self.ready()
        good = action()
        for data in (None, {"action": {"name": [], "arguments": {}}}, {"action": good, "extra": 1}):
            self.assertEqual(s.call("request_confirmation", data)["status"], "invalid_tool_input")
        self.assertFalse(s.turns)
        s.call("request_confirmation", {"action": good})
        for data in ({"action": good, "request_id": []}, {"action": good},
                     {"action": good, "request_id": " "}, {"action": good, "request_id": "x", "extra": 1}):
            self.assertEqual(s.call("execute_action", data)["status"], "invalid_tool_input")
        self.assertFalse(s.receipts)


if __name__ == "__main__":
    unittest.main()
