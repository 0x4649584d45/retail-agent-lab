import copy
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = ROOT / "third_party" / "tau2"
WRITE_TOOLS = {
    "cancel_pending_order", "return_delivered_order_items", "modify_pending_order_address"
}


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def load_inputs():
    protocol = json.loads((ROOT / "protocol.json").read_text(encoding="utf-8"))
    for name, expected in protocol["hashes"].items():
        actual = hashlib.sha256((UPSTREAM / name).read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"Source hash mismatch: {name}")
    tasks = json.loads((UPSTREAM / "tasks.json").read_text(encoding="utf-8"))
    database = json.loads((UPSTREAM / "db.json").read_text(encoding="utf-8"))
    return protocol, {str(t["id"]): t for t in tasks}, database


def agent_input(task):
    """Scripted opening message only; private simulator instructions stay separate."""
    instructions = task["user_scenario"]["instructions"]
    if not isinstance(instructions, dict):
        raise ValueError("This development slice requires structured user instructions")
    return {
        "task_id": str(task["id"]),
        "initial_user_message": instructions["reason_for_call"] + "\n" + instructions["known_info"],
    }


def make_case(task, database):
    if task["initial_state"] is not None:
        raise ValueError("This local development slice requires null initial_state")
    actions = []
    for action in task["evaluation_criteria"]["actions"]:
        name = action["name"]
        if name.startswith(("cancel_", "return_", "modify_", "exchange_")):
            if name not in WRITE_TOOLS:
                raise ValueError(f"Unsupported reference write: {name}")
            actions.append({"name": name, "arguments": copy.deepcopy(action["arguments"])})
    if not actions:
        raise ValueError("Reference has no supported writes")
    user_ids = {database["orders"][a["arguments"]["order_id"]]["user_id"] for a in actions}
    if len(user_ids) != 1:
        raise ValueError("Single-customer session required")
    user_id = next(iter(user_ids))
    other_id = next(u for u in sorted(database["users"]) if u != user_id)
    # Entire selected-customer records, plus a decoy customer for isolation checks.
    selected_users = {user_id, other_id}
    small_db = {
        "users": {u: copy.deepcopy(database["users"][u]) for u in sorted(selected_users)},
        "orders": {o: copy.deepcopy(v) for o, v in database["orders"].items() if v["user_id"] in selected_users},
    }
    return {
        "task_id": str(task["id"]), "user_id": user_id, "other_user_id": other_id,
        "actions": actions, "database": small_db, "agent_input": agent_input(task),
        "original_reward_basis": task["evaluation_criteria"]["reward_basis"],
    }
