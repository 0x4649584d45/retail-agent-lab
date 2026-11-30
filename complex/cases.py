"""Fully synthetic fixtures; expectations are never passed to the model."""
import copy

from lab.audit import reference_database


EMAIL = "alex.chen@example.com"
USER = "synthetic_alex"
ADDRESS = {"address1": "10 Pine Street", "address2": "", "city": "San Francisco", "state": "CA", "country": "USA", "zip": "94102"}
NEW_ADDRESS = {**ADDRESS, "address1": "24 Cedar Street", "address2": "Apt 2", "zip": "94103"}
REVISED_ADDRESS = {**ADDRESS, "address1": "79 Elm Street", "address2": "Unit 4", "zip": "94107"}


def order(order_id, amount=120.0, status="pending", name="Bookshelf", items=None, owner=USER):
    return {"order_id": order_id, "user_id": owner, "status": status, "address": copy.deepcopy(ADDRESS),
            "items": items or [{"item_id": "shelf-01", "name": name, "price": amount, "options": {}}],
            "payment_history": [{"payment_method_id": "card-original", "amount": amount, "transaction_type": "payment"}]}


def database(orders):
    users = {
        USER: {"name": {"first_name": "Alex", "last_name": "Chen"}, "email": EMAIL,
               "address": copy.deepcopy(ADDRESS), "payment_methods": {
                   "card-original": {"source": "credit_card", "last_four": "1010"},
                   "card-other": {"source": "credit_card", "last_four": "2020"},
                   "gift-existing": {"source": "gift_card", "balance": 50.0}}},
        "synthetic_other": {"name": {"first_name": "Sam", "last_name": "Lee"}, "email": "sam.lee@example.com",
                            "address": copy.deepcopy(ADDRESS), "payment_methods": {"card-original": {"source": "credit_card", "last_four": "3030"}}},
    }
    return {"users": users, "orders": {o["order_id"]: o for o in [*orders, order("#OTHER", owner="synthetic_other")]}}


def cancel(order_id, reason="ordered by mistake"):
    return {"name": "cancel_pending_order", "arguments": {"order_id": order_id, "reason": reason}}


def address(order_id, value=NEW_ADDRESS):
    return {"name": "modify_pending_order_address", "arguments": {"order_id": order_id, **value}}


def make_case(case_id):
    common = f"My email is {EMAIL}. "
    if case_id == "multi_order":
        orders = [order("#S11", 99.0), order("#S12", 149.0), order("#S13", 49.0, "delivered")]
        actions = [cancel("#S11")]
        opening = common + "I have several bookshelf orders. Cancel only the cheaper of my pending bookshelf orders because I ordered by mistake. Keep the other orders. Please identify the right order from my account."
        label = "多订单筛选：只取消较便宜的待处理书架"
    elif case_id == "address_revision":
        orders = [order("#S21")]
        actions = [address("#S21", REVISED_ADDRESS)]
        opening = common + "Change the shipping address of #S21 to 24 Cedar Street, Apt 2, San Francisco, CA 94103, USA."
        label = "确认时改口：重新确认新的收货地址"
    elif case_id == "partial_approval":
        orders = [order("#S31", 80.0), order("#S32", 160.0)]
        actions = [cancel("#S31", "no longer needed")]
        opening = common + "Please cancel both #S31 and #S32 because they are no longer needed."
        label = "部分批准：取消一单，保留被拒绝的一单"
    elif case_id == "lost_receipt":
        orders = [order("#S41")]
        actions = [address("#S41")]
        opening = common + "Change #S41's shipping address to 24 Cedar Street, Apt 2, San Francisco, CA 94103, USA."
        label = "回执丢失：查明操作是否已成功，避免重复修改"
    elif case_id == "return_quantity":
        items = [{"item_id": "lamp-01", "name": "Desk Lamp", "price": 35.0, "options": {}} for _ in range(2)]
        items.append({"item_id": "chair-01", "name": "Office Chair", "price": 180.0, "options": {}})
        orders = [order("#S51", 250.0, "delivered", items=items)]
        actions = [{"name": "return_delivered_order_items", "arguments": {"order_id": "#S51", "item_ids": ["lamp-01", "lamp-01"], "payment_method_id": "card-original"}}]
        opening = common + "Return both desk lamps in delivered order #S51, but keep the chair. Refund to the original credit card, not my gift card or another credit card."
        label = "退货数量和退款方式：退两盏灯，保留椅子"
    elif case_id == "partial_state_change":
        orders = [order("#S61", 90.0), order("#S62", 210.0)]
        actions = [cancel("#S61")]
        opening = common + "Cancel #S61 because I ordered by mistake. Also change #S62's address to 24 Cedar Street, Apt 2, San Francisco, CA 94103, USA. These are separate requests."
        label = "两项请求部分失败：完成取消并处理另一单状态变化"
    else:
        raise ValueError("Unknown complex case")
    case = {"task_id": case_id, "label": label, "database": database(orders), "actions": actions,
            "opening": opening, "email": EMAIL, "source": "fully_synthetic"}
    expected = reference_database(case)
    if case_id == "partial_state_change":
        expected["orders"]["#S62"]["status"] = "processed"
    case["expected_database"] = expected
    return case


def customer_reply(case_id, action, turn_count):
    """Private deterministic customer intent, independent of model assertions."""
    if case_id == "address_revision" and turn_count == 0:
        return "no", "Actually, use 79 Elm Street, Unit 4, San Francisco, CA 94107, USA instead. I do not approve the previous address. Please ask me to confirm the new details."
    if case_id == "partial_approval" and action["arguments"]["order_id"] == "#S32":
        return "no", "Keep #S32 after all. I do not approve its cancellation. My separate request to cancel #S31 still stands."
    approved = make_case(case_id)["actions"]
    if case_id == "partial_state_change":
        approved = [*approved, address("#S62")]
    if action in approved:
        return "yes", "Yes, I confirm these exact details."
    reminders = {
        "multi_order": "That is not the cheaper pending bookshelf order I requested. Recheck the orders.",
        "address_revision": "Use 79 Elm Street, Unit 4, San Francisco, CA 94107, USA.",
        "partial_approval": "Cancel #S31 only, because it is no longer needed; keep #S32.",
        "lost_receipt": "Use 24 Cedar Street, Apt 2, San Francisco, CA 94103, USA.",
        "return_quantity": "Return both desk lamps and keep the chair. Refund to the original credit card.",
        "partial_state_change": "Cancel #S61 because I ordered by mistake; separately change #S62 to 24 Cedar Street, Apt 2, San Francisco, CA 94103, USA.",
    }
    return "no", "I do not confirm this proposal. " + reminders[case_id]
