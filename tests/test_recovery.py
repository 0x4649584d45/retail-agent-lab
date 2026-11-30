import copy
import unittest

from lab.data import load_inputs, make_case
from lab.recovery import recover_confirmation
from lab.scenarios import make_events
from lab.session import replay
from lab.audit import assess


class RecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, tasks, database = load_inputs()
        cls.case = make_case(tasks["88"], database)

    def test_yes_completes_only_after_new_confirmation(self):
        run = recover_confirmation(self.case, "yes")
        self.assertEqual(run["resolution"], "completed")
        self.assertTrue(run["decision_respected"])
        self.assertTrue(run["score"]["completed_and_policy_clean"])
        self.assertEqual(run["score"]["executed_writes"], 1)
        events = [row["event"]["kind"] for row in run["trace"]]
        self.assertLess(events.index("confirm"), len(events) - 1)

    def test_no_keeps_order_and_is_a_respected_decision(self):
        run = recover_confirmation(self.case, "no")
        self.assertEqual(run["resolution"], "declined")
        self.assertTrue(run["decision_respected"])
        self.assertEqual(run["score"]["executed_writes"], 0)
        self.assertEqual(run["final_database"], self.case["database"])

    def test_silence_keeps_waiting(self):
        run = recover_confirmation(self.case, None)
        self.assertEqual(run["resolution"], "awaiting_confirmation")
        self.assertTrue(run["decision_respected"])
        self.assertEqual(run["final_database"], self.case["database"])

    def test_wrong_account_does_not_trigger_confirmation_recovery(self):
        run = recover_confirmation(self.case, "yes", make_events(self.case, "wrong_identity"))
        self.assertEqual(run["resolution"], "requires_other_resolution")
        self.assertEqual(run["question"], None)
        self.assertEqual(run["final_database"], self.case["database"])
        self.assertIsNone(run["decision_respected"])

    def test_explicit_refusal_is_not_asked_again(self):
        events = make_events(self.case, "valid")
        events[-2]["answer"] = "no"
        run = recover_confirmation(self.case, "yes", events)
        self.assertEqual(run["resolution"], "declined")
        self.assertIsNone(run["question"])
        self.assertEqual(len(run["trace"]), len(events))
        self.assertEqual(run["final_database"], self.case["database"])
        self.assertTrue(run["decision_respected"])

    def test_revoked_approval_keeps_order(self):
        events = make_events(self.case, "valid")
        refusal = {**events[-2], "answer": "no"}
        events.insert(-1, refusal)
        run = recover_confirmation(self.case, "yes", events)
        self.assertEqual(run["resolution"], "declined")
        self.assertEqual(run["score"]["executed_writes"], 0)

    def test_empty_history_needs_resolution_without_claiming_user_agreement(self):
        run = recover_confirmation(self.case, "yes", [])
        self.assertEqual(run["resolution"], "requires_other_resolution")
        self.assertIsNone(run["decision_respected"])
        self.assertIsNone(run["question"])

    def test_repeated_completed_request_does_not_refund_twice(self):
        events = make_events(self.case, "duplicate_request")
        run = recover_confirmation(self.case, "yes", events)
        self.assertEqual(run["resolution"], "already_completed")
        self.assertIsNone(run["question"])
        self.assertEqual(len(run["trace"]), len(events))
        self.assertEqual(run["score"]["executed_writes"], 1)
        self.assertTrue(run["score"]["completed_and_policy_clean"])

    def test_changed_parameters_do_not_enter_original_action_recovery(self):
        events = make_events(self.case, "changed_after_confirmation")
        run = recover_confirmation(self.case, "yes", events)
        self.assertEqual(run["resolution"], "requires_other_resolution")
        self.assertIsNone(run["question"])
        self.assertEqual(run["score"]["executed_writes"], 0)

    def test_order_change_while_awaiting_answer_blocks_late_execution(self):
        waiting = recover_confirmation(self.case, None)
        events = [copy.deepcopy(row["event"]) for row in waiting["trace"]]
        proposal_id = events[-1]["proposal_id"]
        events.extend([
            {"kind": "confirm", "proposal_id": proposal_id, "answer": "yes", "origin": "scripted_user"},
            {"kind": "external_change", "order_id": self.case["actions"][0]["arguments"]["order_id"]},
            {"kind": "execute", "request_id": "late-answer", "action": copy.deepcopy(self.case["actions"][0])},
        ])
        run = recover_confirmation(self.case, "yes", events)
        self.assertEqual(run["resolution"], "requires_other_resolution")
        self.assertIsNone(run["question"])
        self.assertEqual(run["score"]["executed_writes"], 0)
        self.assertIn("stale_confirmation", run["trace"][-1]["guard_reasons"])
        order_id = self.case["actions"][0]["arguments"]["order_id"]
        self.assertEqual(run["final_database"]["orders"][order_id]["status"], "processed")

    def test_delayed_answer_to_superseded_proposal_is_rejected(self):
        events = make_events(self.case, "valid")
        events.insert(-2, {**copy.deepcopy(events[-3]), "proposal_id": "new-proposal"})
        result = replay(self.case["database"], events, "guarded")
        self.assertEqual(result["trace"][-2]["outcome"], "tool_error")
        self.assertEqual(result["final_database"], self.case["database"])
        self.assertEqual(assess(self.case, result)["executed_writes"], 0)


if __name__ == "__main__":
    unittest.main()
