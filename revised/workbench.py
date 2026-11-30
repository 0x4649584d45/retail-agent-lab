"""Entry points for the revised simulation; the older protocols use their own classes."""
from acceptance.cases import make_case
from acceptance.experiment import evaluate
from revised.returns import RevisedReturnSession, return_case, evaluate_return, return_demo
from revised.withdrawal import evaluate_withdrawal, demo_withdrawal
from revised.handoff import demo_handoff


def start(case_id, configuration="guarded"):
    if configuration not in {"guarded", "tool_only"}:
        raise ValueError("Unknown workflow")
    case = return_case() if case_id == "partial_return" else make_case(case_id)
    return case, RevisedReturnSession(case, configuration)


def grade(case, session, finished):
    if case["task_id"] == "withdrawal":
        return evaluate_withdrawal(case, session, finished)
    if case["task_id"] == "partial_return":
        return evaluate_return(case, session, finished)
    return evaluate(case, session, finished)


def examples():
    scenarios = demo_withdrawal()["scenarios"]
    withdrawal = {
        label: {"before": row["frozen_pass"], "after": row["revised_pass"],
                "checks": row["checks"], "calls": row["calls"], "executed_writes": row["executed_writes"]}
        for label, row in (("shortcut", scenarios["skipped_steps"]), ("verified", scenarios["verified_stop"]))
    }
    return {"returns": return_demo(), "withdrawal": withdrawal, "handoff": demo_handoff()}
