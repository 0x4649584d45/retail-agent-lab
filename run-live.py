"""Run a first live case or the fixed 18-cell development comparison."""
import argparse
import json
import uuid
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

from lab.data import ROOT
from live.client import ResponsesClient
from live.experiment import load_experiment, run_case


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--comparison", action="store_true")
    args = parser.parse_args()
    protocol, case = load_experiment()
    batch_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    out = ROOT / "runs" / "live" / batch_id
    out.mkdir(parents=True)
    cells = [(protocol["models"][0], "confirm", "guarded")]
    if args.comparison:
        cells = [(m, s, c) for m in protocol["models"] for s in protocol["scenarios"] for c in protocol["configurations"]]
    manifest = {"batch_id": batch_id, "kind": "comparison" if args.comparison else "pilot", "protocol": protocol, "files": []}
    manifest_path = out / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    def one(index, cell):
        name = f"{index:02d}-{cell[0]}-{cell[1]}-{cell[2]}.json"
        path = out / name
        def save(record):
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(path)
        result = run_case(protocol, case, ResponsesClient(protocol["timeout_seconds"]), *cell, checkpoint=save)
        return name, result

    # Each session owns an isolated state copy. Sequential within each dialogue;
    # up to three independent dialogues can progress concurrently.
    with ThreadPoolExecutor(max_workers=3 if args.comparison else 1) as pool:
        futures = [pool.submit(one, i, cell) for i, cell in enumerate(cells, 1)]
        for future in as_completed(futures):
            name, result = future.result()
            manifest["files"].append(name)
            manifest["files"].sort()
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            print(json.dumps({"file": name, "success": result["score"]["scenario_success"], "termination": result["termination"], "elapsed_seconds": result["elapsed_seconds"]}), flush=True)
    print("BATCH=" + str(out), flush=True)


if __name__ == "__main__":
    main()
