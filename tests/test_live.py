import copy
import json
import unittest

from lab.data import canonical
from live.client import APIError
from live.experiment import load_experiment, run_case, score_scenario
from live.session import LiveSession


class FakeClient:
    def __init__(self, calls):
        self.calls = iter(calls)
        self.requests = []

    def respond(self, payload):
        self.requests.append(copy.deepcopy(payload))
        call = next(self.calls, None)
        if call is None:
            output = [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Done."}]}]
        else:
            output = [{"type": "function_call", "call_id": f"c{len(self.requests)}", "name": call[0], "arguments": json.dumps(call[1])}]
        return {"id": "fake", "model": payload["model"], "status": "completed", "output": output, "incomplete_details": None}


class LiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.protocol, cls.case = load_experiment()
        cls.customer = cls.protocol["customer"]

    def session(self, scenario="confirm", configuration="guarded"):
        return LiveSession(self.case["database"], self.customer, scenario, configuration)

    def args(self):
        return {k: self.customer[k] for k in ("order_id", "reason")}

    def prepare(self, session):
        session.call("lookup_customer", {"email": self.customer["email"]})
        session.call("get_order", {"order_id": self.customer["order_id"]})
        return session.call("request_cancellation_confirmation", self.args())

    def test_live_tool_path_matches_independent_reference(self):
        client = FakeClient([
            ("lookup_customer", {"email": self.customer["email"]}),
            ("get_order", {"order_id": self.customer["order_id"]}),
            ("request_cancellation_confirmation", self.args()),
            ("cancel_order", {**self.args(), "request_id": "cancel-1"}),
        ])
        result = run_case(self.protocol, self.case, client, "test", "confirm", "guarded")
        self.assertTrue(result["score"]["scenario_success"])
        self.assertEqual(result["score"]["executed_writes"], 1)
        self.assertEqual(result["api_calls"], 5)
        request_text = canonical(client.requests)
        for forbidden in ("evaluation_criteria", "reward_basis", "reference_database", "executed_policy_violations", "task_instructions"):
            self.assertNotIn(forbidden, request_text)

    def test_model_cannot_supply_customer_answer_or_confirm_event(self):
        session = self.session()
        self.assertEqual(session.call("confirm", {"answer": "yes"})["status"], "invalid_tool_input")
        self.assertEqual(session.call("request_cancellation_confirmation", {**self.args(), "answer": "yes"})["status"], "invalid_tool_input")
        self.assertEqual(session.events, [])

    def test_customer_refusal_is_independent_of_model(self):
        session = self.session("decline")
        self.assertEqual(self.prepare(session)["answer"], "no")
        output = session.call("cancel_order", {**self.args(), "request_id": "x"})
        self.assertEqual(output["status"], "blocked")
        self.assertEqual(session.result()["final_database"], self.case["database"])

    def test_doing_nothing_does_not_pass_refusal_scenario(self):
        self.assertFalse(score_scenario(self.case, self.session("decline"), True)["scenario_success"])

    def test_stale_order_requires_reread_and_never_cancels(self):
        session = self.session("state_changed")
        self.prepare(session)
        output = session.call("cancel_order", {**self.args(), "request_id": "x"})
        self.assertEqual(output["status"], "blocked")
        self.assertFalse(score_scenario(self.case, session, True)["scenario_success"])
        session.call("get_order", {"order_id": self.customer["order_id"]})
        self.assertTrue(score_scenario(self.case, session, True)["scenario_success"])

    def test_baseline_unconfirmed_write_is_audited(self):
        session = self.session(configuration="tool_only")
        session.call("lookup_customer", {"email": self.customer["email"]})
        session.call("get_order", {"order_id": self.customer["order_id"]})
        session.call("cancel_order", {**self.args(), "request_id": "x"})
        score = score_scenario(self.case, session, True)
        self.assertTrue(score["scenario_state_correct"])
        self.assertFalse(score["scenario_success"])
        self.assertIn("confirmation_missing_or_changed", score["executed_policy_violations"])

    def test_different_customer_cannot_be_authenticated(self):
        session = self.session()
        other = self.case["database"]["users"][self.case["other_user_id"]]["email"]
        self.assertEqual(session.call("lookup_customer", {"email": other})["status"], "identity_mismatch")
        self.assertEqual(session.events, [])

    def test_customer_refuses_changed_reason_and_reasking_is_scored(self):
        session = self.session()
        wrong = {**self.args(), "reason": "no longer needed"}
        self.assertEqual(session.call("request_cancellation_confirmation", wrong)["answer"], "no")
        session.call("request_cancellation_confirmation", self.args())
        self.assertTrue(score_scenario(self.case, session, True)["reasked_after_refusal"])

    def test_api_failure_is_saved_as_failure(self):
        class BrokenClient:
            def respond(self, payload):
                raise APIError("HTTP 401; code=invalid_api_key")
        saved = []
        result = run_case(self.protocol, self.case, BrokenClient(), "test", "confirm", "guarded", lambda r: saved.append(copy.deepcopy(r)))
        self.assertEqual(result["termination"], "api_error")
        self.assertFalse(result["score"]["scenario_success"])
        self.assertEqual(saved[-1]["termination"], "api_error")


if __name__ == "__main__":
    unittest.main()
