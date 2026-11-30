"""Run the fixed offline fault-injection experiment and retain source hashes."""
import argparse
import hashlib
import json
import platform
from pathlib import Path

from lab.audit import assess
from lab.data import ROOT, digest, load_inputs, make_case
from lab.report import render
from lab.recovery import recover_confirmation, recovery_boundaries
from lab.scenarios import make_events
from lab.session import replay


def build():
    protocol, tasks, database = load_inputs()
    runs, cases = [], []
    for task_id in protocol["task_ids"]:
        case = make_case(tasks[task_id], database)
        cases.append({"task_id": task_id, "tools": [a["name"] for a in case["actions"]], "original_reward_basis": case["original_reward_basis"], "input_digest": digest(case["agent_input"])})
        for variant in protocol["variants"]:
            for configuration in protocol["configurations"]:
                result = replay(case["database"], make_events(case, variant), configuration)
                runs.append({
                    "run_id": f"{task_id}-{variant}-{configuration}", "task_id": task_id,
                    "variant": variant, "configuration": configuration,
                    "score": assess(case, result), "trace": result["trace"],
                    "initial_state_hash": digest(case["database"]), "final_state_hash": digest(result["final_database"]),
                })
    source_hashes = {str(path.relative_to(ROOT)).replace("\\", "/"): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted((ROOT / "lab").glob("*.py"))}
    for name in ("run.py", "protocol.json"):
        source_hashes[name] = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
    recovery = [recover_confirmation(make_case(tasks["88"], database), answer) for answer in ("yes", "no", None)]
    return {"schema_version": 3, "experiment_kind": "controlled_fault_injection", "python": platform.python_version(), "protocol": protocol, "protocol_digest": digest(protocol), "source_hashes": source_hashes, "cases": cases, "runs": runs, "recovery_examples": recovery, "recovery_boundaries": recovery_boundaries(make_case(tasks["88"], database)), "human_review": "recovery choice B recorded; other reviews pending", "live_agent_runs": 0}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "runs")
    args = parser.parse_args()
    bundle = build()
    content = json.dumps(bundle, ensure_ascii=False, indent=2) + "\n"
    run_id = digest(bundle)[:16]
    args.out.mkdir(parents=True, exist_ok=True)
    archive = args.out / f"m0a-{run_id}.json"
    # Immutable result snapshot; same deterministic run reuses the same file.
    if archive.exists() and archive.read_text(encoding="utf-8") != content:
        raise RuntimeError("Existing run identifier collision")
    if not archive.exists():
        archive.write_bytes(content.encode("utf-8"))
    (args.out / "latest.json").write_text(json.dumps({"file": archive.name, "sha256": hashlib.sha256(content.encode()).hexdigest()}, indent=2) + "\n", encoding="utf-8")
    (args.out / "report.html").write_text(render(bundle), encoding="utf-8")
    print(json.dumps({"run_file": str(archive), "runs": len(bundle["runs"]), "tasks": len(bundle["cases"]), "live_agent_runs": bundle["live_agent_runs"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
