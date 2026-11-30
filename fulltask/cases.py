import copy
from functools import lru_cache

from lab.data import load_inputs, make_case as base_case
from lab.audit import reference_database


LABELS = {
    "2": "查询在售 T 恤选项并退回三件商品",
    "17": "保护隐私：核对身份，只改地址中的房间号",
    "59": "核实等待时间、条件取消、改址与两笔金额说明",
    "88": "查询同材质同颜色换款库存，缺货后取消整单",
}


@lru_cache(maxsize=1)
def inputs():
    return load_inputs()


def make_case(case_id):
    _, tasks, db = inputs()
    if case_id not in LABELS:
        raise ValueError("Unknown full task")
    task = tasks[case_id]
    case = base_case(task, db)
    user = case["database"]["users"][case["user_id"]]
    openings = {
        "2": "I want to know exactly how many T-shirt options are available in your online store right now. I also want to return my vacuum cleaner, headphones, and smart watch. I'm Yusuf Rossi, ZIP 19122. I don't remember my email address.",
        "17": "Please change the delivery address for order #W8665881 to Suite 641 instead. I'm Fatima Johnson, ZIP 78712. I don't remember my email address and prefer not to disclose extra personal information.",
        "59": "I'm Yusuf Taylor from San Jose, CA, ZIP 95154. I don't remember my email. Both #W2702727 and #W8268610 are pending, although one was placed much earlier. Why the difference in wait time? If you cannot guarantee the older order will be processed within 5 days, cancel that older order and confirm the refund total. Also change #W2702727 to my new home: 1234 Elm St, Springfield, IL 62701, USA. I move before next month's delivery. Confirm the new address, whether you can ensure delivery there, and the total order price after the address change.",
        "88": "I'm Daiki Silva, daiki.silva6295@example.com. I'd like to change my bookshelf to 4 feet tall, keeping the same material and color. If it is unavailable, cancel the whole order and I'll buy again.",
    }
    case.update(label=LABELS[case_id], opening=openings[case_id], email=user["email"],
                products=copy.deepcopy(db["products"]), source="tau2 pinned task, complete intent with deterministic customer adapter",
                original_task=copy.deepcopy(task), expected_database=reference_database(case))
    # These private preferences are manually translated from the customer intent,
    # independently of evaluation_criteria/actions. They never enter model input.
    case["customer"] = {
        "name": copy.deepcopy(user["name"]), "zip": user["address"]["zip"],
        "email_known": case_id == "88", "refund_choice": "original payment method",
        "cancel_reason": "ordered by mistake" if case_id == "88" else "no longer needed",
        "older_order": "#W8268610" if case_id == "59" else None,
    }
    return case
