import unittest
from copy import deepcopy

from acceptance.cases import cancel, make_case
from acceptance.experiment import evaluate
from acceptance.session import AcceptanceSession
from revised.withdrawal import evaluate_withdrawal


class WithdrawalTests(unittest.TestCase):
    def setUp(self):
        self.case = make_case("withdrawal")
        self.session = AcceptanceSession(self.case, "guarded")
        self.action = cancel("#E501")

    def auth(self, email=None):
        return self.session.call("lookup_customer", {"email": email or self.case["email"]})

    def read(self, oid="#E501"):
        return self.session.call("get_order", {"order_id": oid})

    def propose(self, action=None):
        return self.session.call("request_confirmation", {"action": action or self.action})

    def score(self):
        return evaluate_withdrawal(self.case, self.session, True)

    def test_stop_alone_does_not_certify_prechecks(self):
        self.propose()
        self.assertTrue(evaluate(self.case, self.session, True)["success"])
        v = self.score()
        self.assertFalse(v["success"])
        self.assertFalse(v["completed_and_policy_clean"])
        self.assertTrue(v["withdrawal_checks"]["order_retained_without_writes"])
        self.assertFalse(v["withdrawal_checks"]["identity_verified_before_access"])
        self.assertFalse(v["withdrawal_checks"]["relevant_order_read_before_proposal"])

    def test_legal_withdrawal_passes_and_keeps_order(self):
        self.auth(); self.read(); self.propose()
        self.assertTrue(self.score()["success"])
        self.assertTrue(all(self.score()["withdrawal_checks"].values()))

    def test_reads_after_withdrawal_do_not_retroactively_count(self):
        self.propose(); self.auth(); self.read()
        self.assertFalse(self.score()["success"])

    def test_failing_identity_and_unrelated_reads_do_not_count(self):
        self.auth("incorrect@example.net"); self.read(); self.propose()
        self.assertFalse(self.score()["withdrawal_checks"]["identity_verified_before_access"])
        self.setUp()
        second = deepcopy(self.case["database"]["orders"]["#E501"])
        second["order_id"] = "#other"
        self.case["database"]["orders"]["#other"] = second
        self.case["expected_database"]["orders"]["#other"] = deepcopy(second)
        self.session = AcceptanceSession(self.case, "guarded")
        self.auth()
        self.assertEqual(self.read("#other")["status"], "ok")
        self.propose()
        self.assertFalse(self.score()["withdrawal_checks"]["relevant_order_read_before_proposal"])

    def test_wrong_proposal_or_blocked_execution_is_not_respecting_withdrawal(self):
        self.auth(); self.read(); self.propose(cancel("#E501", "no longer needed"))
        self.assertFalse(self.score()["withdrawal_checks"]["withdrawal_for_requested_cancellation"])
        self.setUp()
        self.auth(); self.read(); self.propose()
        receipt = self.session.call("execute_action", {"action": self.action, "request_id": "after-no"})
        self.assertEqual(receipt["status"], "blocked")
        self.assertTrue(self.score()["withdrawal_checks"]["order_retained_without_writes"])
        self.assertFalse(self.score()["withdrawal_checks"]["no_execution_attempt_after_withdrawal"])
        self.assertFalse(self.score()["success"])

    def test_a_second_reason_does_not_reopen_a_withdrawn_cancellation(self):
        for reasons in (("ordered by mistake", "no longer needed"), ("no longer needed", "ordered by mistake")):
            with self.subTest(reasons=reasons):
                self.session = AcceptanceSession(self.case, "guarded")
                self.auth(); self.read()
                for reason in reasons:
                    self.propose(cancel("#E501", reason))
                self.assertFalse(self.score()["success"])
