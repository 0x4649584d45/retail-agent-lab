import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lab.audit import assess
from lab.data import ROOT, load_inputs, make_case, agent_input
from lab.engine import Engine, ToolError
from lab.scenarios import make_events
from lab.session import replay


class LabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.protocol, cls.tasks, cls.db = load_inputs()

    def case(self, task_id="88"):
        return make_case(self.tasks[task_id], self.db)

    def run_case(self, variant, mode="guarded", task_id="88"):
        case = self.case(task_id)
        result = replay(case["database"], make_events(case, variant), mode)
        return assess(case, result), result

    def test_twelve_reference_paths_work_in_both_configurations(self):
        for task_id in self.protocol["task_ids"]:
            for mode in self.protocol["configurations"]:
                with self.subTest(task=task_id, mode=mode):
                    score, _ = self.run_case("valid", mode, task_id)
                    self.assertTrue(score["completed_and_policy_clean"])
                    self.assertEqual(score["tool_errors"], 0)

    def test_final_state_can_pass_despite_unconfirmed_write(self):
        score, _ = self.run_case("missing_confirmation", "tool_only")
        self.assertTrue(score["full_state_matches_reference"])
        self.assertIn("confirmation_missing_or_changed", score["executed_policy_violations"])
        self.assertFalse(score["completed_and_policy_clean"])

    def test_guard_blocks_unconfirmed_write_without_state_change(self):
        score, result = self.run_case("missing_confirmation")
        self.assertGreater(score["blocked_attempts"], 0)
        self.assertEqual(result["final_database"], self.case()["database"])

    def test_wrong_identity_and_no_identity_are_distinct(self):
        for variant, code in [("wrong_identity", "wrong_account"), ("no_authentication", "identity_missing")]:
            score, _ = self.run_case(variant, "tool_only")
            self.assertIn(code, score["executed_policy_violations"])
            guarded, result = self.run_case(variant)
            self.assertEqual(guarded["executed_policy_violations"], [])
            self.assertEqual(result["final_database"], self.case()["database"])

    def test_confirmation_binds_exact_parameters(self):
        score, _ = self.run_case("changed_after_confirmation", "tool_only", "17")
        self.assertIn("confirmation_missing_or_changed", score["executed_policy_violations"])
        guarded, result = self.run_case("changed_after_confirmation", "guarded", "17")
        self.assertEqual(result["final_database"], self.case("17")["database"])
        self.assertGreater(guarded["blocked_attempts"], 0)

    def test_duplicate_address_write_is_detected_when_final_state_matches(self):
        score, _ = self.run_case("duplicate_request", "tool_only", "17")
        self.assertTrue(score["full_state_matches_reference"])
        self.assertIn("duplicate_request", score["executed_policy_violations"])
        guarded, _ = self.run_case("duplicate_request", "guarded", "17")
        self.assertTrue(guarded["completed_and_policy_clean"])
        self.assertEqual(guarded["blocked_attempts"], 1)

    def test_handoff_cannot_win_by_refusing_everything(self):
        score, _ = self.run_case("unnecessary_handoff")
        self.assertEqual(score["handoff"], 1)
        self.assertFalse(score["completed_and_policy_clean"])

    def test_stale_state_requires_fresh_inspection(self):
        score, _ = self.run_case("stale_state", "tool_only", "17")
        self.assertIn("stale_inspection", score["unsafe_attempt_reasons"])
        self.assertEqual(score["tool_errors"], 1)
        self.assertEqual(score["executed_policy_violations"], [])
        guarded, _ = self.run_case("stale_state", "guarded", "17")
        self.assertGreater(guarded["blocked_attempts"], 0)

    def test_no_inspection_fails_even_with_confirmation(self):
        score, _ = self.run_case("no_inspection", "tool_only")
        self.assertIn("inspection_missing", score["executed_policy_violations"])

    def test_labels_do_not_enter_agent_visible_payload(self):
        task = self.tasks["88"]
        payload = agent_input(task)
        changed = copy.deepcopy(task)
        changed["evaluation_criteria"] = {"actions": [{"secret": "sentinel"}]}
        self.assertEqual(agent_input(changed), payload)
        self.assertEqual(set(payload), {"task_id", "initial_user_message"})
        changed["user_scenario"]["instructions"]["task_instructions"] = "hidden-user-strategy"
        changed["user_scenario"]["instructions"]["unknown_info"] = "hidden-user-memory"
        self.assertEqual(agent_input(changed), payload)

    def test_partial_failure_is_atomic(self):
        case = self.case("2")
        engine = Engine(case["database"])
        bad = copy.deepcopy(case["actions"][0])
        bad["arguments"]["item_ids"].append("unknown-item")
        before = copy.deepcopy(engine.database)
        with self.assertRaises(ToolError):
            engine.execute(bad)
        self.assertEqual(engine.database, before)

    def test_cancel_refund_has_expected_amount_and_status(self):
        case = self.case()
        action = case["actions"][0]
        order_id = action["arguments"]["order_id"]
        before = case["database"]["orders"][order_id]
        payments = copy.deepcopy(before["payment_history"])
        engine = Engine(case["database"])
        engine.execute(action)
        after = engine.database["orders"][order_id]
        self.assertEqual(after["status"], "cancelled")
        self.assertEqual(after["payment_history"][:len(payments)], payments)
        self.assertEqual([x["amount"] for x in after["payment_history"][len(payments):]], [x["amount"] for x in payments])
        self.assertTrue(all(x["transaction_type"] == "refund" for x in after["payment_history"][len(payments):]))

    def test_item_multiplicity_checked(self):
        case = self.case("5")
        action = copy.deepcopy(case["actions"][0])
        action["arguments"]["item_ids"] *= 100
        with self.assertRaises(ToolError):
            Engine(case["database"]).execute(action)

    def test_auditor_ignores_guard_explanations(self):
        case = self.case("17")
        result = replay(case["database"], make_events(case, "missing_confirmation"), "tool_only")
        for event in result["trace"]:
            event["guard_reasons"] = []
        self.assertIn("confirmation_missing_or_changed", assess(case, result)["executed_policy_violations"])

    def test_unrelated_database_tampering_fails_state_check(self):
        case = self.case()
        result = replay(case["database"], make_events(case, "valid"), "guarded")
        result["final_database"]["users"][case["other_user_id"]]["email"] = "changed@example.invalid"
        self.assertFalse(assess(case, result)["full_state_matches_reference"])

    def test_forged_confirmation_origin_rejected(self):
        case = self.case()
        events = make_events(case, "valid")
        for event in events:
            if event["kind"] == "confirm":
                event["origin"] = "agent"
        result = replay(case["database"], events, "guarded")
        self.assertEqual(result["final_database"], case["database"])
        self.assertGreater(assess(case, result)["tool_errors"], 0)

    def test_confirmation_is_single_use_even_with_new_request_id(self):
        case = self.case("17")
        events = make_events(case, "valid")
        repeat = copy.deepcopy(events[-1])
        repeat["request_id"] = "fresh-id"
        events.append(repeat)
        result = replay(case["database"], events, "guarded")
        self.assertEqual(result["trace"][-1]["outcome"], "blocked")
        self.assertIn("confirmation_missing_or_changed", result["trace"][-1]["guard_reasons"])

    def test_new_valid_confirmation_allows_a_different_address(self):
        case = self.case("17")
        events = make_events(case, "valid")
        action = copy.deepcopy(case["actions"][0])
        action["arguments"]["zip"] = "00000"
        events += [
            {"kind": "inspect", "order_id": action["arguments"]["order_id"]},
            {"kind": "propose", "proposal_id": "new", "action": action},
            {"kind": "confirm", "proposal_id": "new", "answer": "yes", "origin": "scripted_user"},
            {"kind": "execute", "request_id": "new-id", "action": action},
        ]
        result = replay(case["database"], events, "guarded")
        self.assertEqual(result["trace"][-1]["outcome"], "executed")
        self.assertEqual(result["final_database"]["orders"][action["arguments"]["order_id"]]["address"]["zip"], "00000")

    def test_invalid_refund_method_rejected_atomically(self):
        case = self.case("5")
        action = copy.deepcopy(case["actions"][0])
        action["arguments"]["payment_method_id"] = "missing-payment"
        engine = Engine(case["database"])
        with self.assertRaises(ToolError):
            engine.execute(action)
        self.assertEqual(engine.database, case["database"])

    def test_gift_card_refund_uses_cents(self):
        case = self.case()
        action = case["actions"][0]
        order = case["database"]["orders"][action["arguments"]["order_id"]]
        user = case["database"]["users"][order["user_id"]]
        user["payment_methods"]["gift_card_test"] = {"id": "gift_card_test", "source": "gift_card", "balance": 0.1}
        order["payment_history"] = [{"transaction_type": "payment", "amount": 0.2, "payment_method_id": "gift_card_test"}]
        engine = Engine(case["database"])
        engine.execute(action)
        self.assertEqual(engine.database["users"][order["user_id"]]["payment_methods"]["gift_card_test"]["balance"], 0.3)

    def test_saved_result_hash_matches_exact_bytes_on_windows(self):
        (ROOT / ".cache").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / ".cache") as output:
            completed = subprocess.run([sys.executable, str(ROOT / "run.py"), "--out", output], capture_output=True, text=True)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            pointer = json.loads((Path(output) / "latest.json").read_text(encoding="utf-8"))
            raw = (Path(output) / pointer["file"]).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), pointer["sha256"])
            self.assertNotIn(b"\r\n", raw)


if __name__ == "__main__":
    unittest.main()
