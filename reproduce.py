"""Offline reproduction from the distributed repository root. No API access."""
import argparse
from collections import Counter
import json
from pathlib import Path

from acceptance import cases as a_cases, experiment as a_exp, session as a_session
from complex import cases as c_cases, experiment as c_exp, session as c_session
from fulltask import cases as f_cases, experiment as f_exp, session as f_session
from lab.data import digest
from live.experiment import load_experiment, score_scenario
from live.session import LiveSession
from revised.workbench import examples

BASE = Path(__file__).resolve().parent / "docs" / "evidence"


def read(name):
    return json.loads((BASE / name).read_text(encoding="utf-8"))


def check(actual, expected, message):
    if actual != expected:
        raise ValueError("Mismatch: " + message)


def replay():
    protocols = {
        "complex": (c_cases.make_case, c_session.ComplexSession, c_exp.evaluate),
        "fulltask": (f_cases.make_case, f_session.FullSession, f_exp.evaluate),
        "acceptance": (a_cases.make_case, a_session.AcceptanceSession, a_exp.evaluate),
    }
    first_protocol, first_case = load_experiment()
    summary = read("batches.json")
    for batch in summary["batches"]:
        family = batch["family"]
        records = read(f"replays-{family}.json")
        ended = Counter()
        ids = set()
        for r in records:
            key = r["source_file"]
            if key in ids:
                raise ValueError("Duplicate record: " + key)
            ids.add(key)
            finished = r["termination"] == "final_message"
            if family == "live":
                s = LiveSession(first_case["database"], first_protocol["customer"], r["case"], r["configuration"])
                s.events = r["events"]
                s.customer_turns = r["customer_turns"]
                score = score_scenario(first_case, s, finished)
            else:
                make, session_type, evaluate = protocols[family]
                case = make(r["case"])
                s = session_type(case, r["configuration"])
                for call in r["calls"]:
                    s.call(call["name"], call["arguments"])
                check(digest(s.calls), r["calls_digest"], key + " tool results")
                score = evaluate(case, s, finished)
            result = s.result()
            for val, name in ((result["final_database"], "state"), (result["trace"], "trace"), (score, "score")):
                check(digest(val), r[name + "_digest"], key + " " + name)
            ended[r["termination"]] += 1
        check(dict(ended), batch["terminations"], family + " terminations")
        check(len(ids), batch["sessions"], family + " records")
        print(f"{family}: {len(ids)} verified, {ended['final_message']} final messages")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--examples", action="store_true", help="print the revised controlled examples only")
    args = parser.parse_args()
    current = examples()
    check(current, read("controlled.json"), "controlled examples")
    if args.examples:
        print(json.dumps(current, ensure_ascii=True, indent=2))
    else:
        replay()
        print("Verified historical scores, states and traces; revised examples match the case study.")


if __name__ == "__main__":
    main()
