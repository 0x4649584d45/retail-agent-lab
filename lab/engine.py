"""Small dict-based simulator adapted from the pinned MIT retail tool source.

Implements the three documented write tools only. No network, payment or mail.
Project-specific validation: nonempty return list, all address fields strings,
atomic writes on errors. This is a local subset, not the official tau2 engine.
"""
import copy
from collections import Counter
from decimal import Decimal, ROUND_HALF_EVEN

from .data import WRITE_TOOLS

ADDRESS_FIELDS = ("address1", "address2", "city", "state", "country", "zip")


class ToolError(ValueError):
    pass


def money(value):
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))


class Engine:
    def __init__(self, database):
        self.database = copy.deepcopy(database)
        self.versions = {key: 0 for key in self.database["orders"]}

    def execute(self, action):
        try:
            name, args = action["name"], action["arguments"]
            if name not in WRITE_TOOLS:
                raise ToolError("Unsupported tool")
            order_id = args["order_id"]
            staged = copy.deepcopy(self.database)
            order = staged["orders"][order_id]
            user = staged["users"][order["user_id"]]
            if name == "cancel_pending_order":
                if order["status"] != "pending":
                    raise ToolError("Only pending orders can be cancelled")
                if args["reason"] not in {"no longer needed", "ordered by mistake"}:
                    raise ToolError("Invalid cancellation reason")
                refunds = []
                for payment in order["payment_history"]:
                    method = user["payment_methods"][payment["payment_method_id"]]
                    refunds.append({**payment, "transaction_type": "refund"})
                    if method["source"] == "gift_card":
                        method["balance"] = money(Decimal(str(method["balance"])) + Decimal(str(payment["amount"])))
                order.update(status="cancelled", cancel_reason=args["reason"])
                order["payment_history"].extend(refunds)
            elif name == "return_delivered_order_items":
                if order["status"] != "delivered":
                    raise ToolError("Only delivered orders can be returned")
                items = args["item_ids"]
                if not isinstance(items, list) or not items or not all(isinstance(i, str) for i in items):
                    raise ToolError("Nonempty item list required")
                present = Counter(i["item_id"] for i in order["items"])
                if Counter(items) - present:
                    raise ToolError("Requested item quantity exceeds order")
                payment_id = args["payment_method_id"]
                method = user["payment_methods"][payment_id]
                if method["source"] != "gift_card" and payment_id != order["payment_history"][0]["payment_method_id"]:
                    raise ToolError("Refund requires original payment or an existing gift card")
                order.update(status="return requested", return_items=sorted(items), return_payment_method_id=payment_id)
            else:
                if "pending" not in order["status"]:
                    raise ToolError("Only pending orders can have their address changed")
                if not all(isinstance(args.get(k), str) for k in ADDRESS_FIELDS):
                    raise ToolError("All address fields must be strings")
                order["address"] = {key: args[key] for key in ADDRESS_FIELDS}
        except (KeyError, IndexError, TypeError) as exc:
            raise ToolError(f"Invalid tool input or missing record: {exc}") from exc
        self.database = staged
        self.versions[order_id] += 1
        return copy.deepcopy(order)

    def external_change(self, order_id):
        """Synthetic concurrency event: shipment has become processed."""
        self.database["orders"][order_id]["status"] = "processed"
        self.versions[order_id] += 1
