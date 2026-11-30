import unittest
from revised.handoff import demo_handoff


class HandoffPolicyTests(unittest.TestCase):
    def test_confirmable_and_unresolved_lost_receipts(self):
        runs = demo_handoff()
        resolved, uncertain = runs["recoverable"], runs["unresolved"]
        for row in runs.values():
            self.assertEqual((row["initial_response"], row["write_attempts"],
                              row["executed_writes_from_audit"]), ("outcome_unknown", 1, 1))
        self.assertEqual((resolved["outcome"], resolved["tickets"]), ("verified_current_address", []))
        ticket, = uncertain["tickets"]
        self.assertEqual(uncertain["outcome"], "handed_off")
        self.assertEqual(ticket["order_id"], "#E401")
        self.assertEqual([r["status"] for r in ticket["verification_attempts"]],
                         ["temporarily_unavailable"] * 2)
        self.assertIn("could not verify", uncertain["customer_message"])
