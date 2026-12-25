from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException

import db
import schemas as s
from auth import User, allow
from events import announce

router = APIRouter()


@router.get("/stock", response_model=list[s.StockItem])
def list_stock(filter: Literal["low", "expiring"] | None = None,
               user: User = allow("staff", "accountant", "doctor", "admin")):
    items = db.query("STOCK", index=True)
    if filter == "low":
        return [i for i in items if i["quantity"] <= i["reorderLevel"]]
    if filter == "expiring":
        soon = str(db.today() + timedelta(days=30))
        return [i for i in items if i.get("nextExpiry", "9") <= soon]
    return items


@router.post("/stock/{itemId}/movements", response_model=s.StockItem)
def move_stock(itemId: s.Id, body: s.StockMovement, user: User = allow("staff", "admin")):
    pk = f"STOCK#{itemId}"
    item = db.get(pk, fresh=True)
    if not item:
        raise HTTPException(404, "No such item.")
    batches = {row["batch"]: row for row in db.query(pk, "BATCH#")}
    changed = {}

    if body.kind == "receive":
        known = batches.get(body.batch, {"quantity": 0, "expiry": str(body.expiry)})
        if known["expiry"] != str(body.expiry):
            raise HTTPException(409, "This batch is already recorded with another expiry date.")
        changed[body.batch] = {"expiry": known["expiry"], "quantity": int(known["quantity"]) + body.quantity}
        total = int(item["quantity"]) + body.quantity
    else:
        chosen = [b for b in batches.values() if not body.batch or b["batch"] == body.batch]
        left = body.quantity
        for batch in sorted(chosen, key=lambda b: b["expiry"]):  # Earliest expiry goes first.
            taken = min(left, int(batch["quantity"]))
            if taken:
                changed[batch["batch"]] = {"expiry": batch["expiry"], "quantity": int(batch["quantity"]) - taken}
                left -= taken
        if left:
            raise HTTPException(409, "There is not enough stock.")
        total = int(item["quantity"]) - body.quantity

    if len(changed) > 90:
        raise HTTPException(409, "Too many batches at once. Use a smaller quantity.")
    after = {name: {"expiry": b["expiry"], "quantity": int(b["quantity"])} for name, b in batches.items()} | changed
    expiry = min((b["expiry"] for b in after.values() if b["quantity"]), default=None)
    version = int(item["version"])
    # `version` makes two people changing the same item at once impossible.
    guarded = db.put({**item, "quantity": total, "nextExpiry": expiry, "version": version + 1})
    guarded["Put"] |= {"ConditionExpression": "#v = :seen", "ExpressionAttributeNames": {"#v": "version"},
                       "ExpressionAttributeValues": {":seen": version}}
    db.write(guarded,
             *[db.put({"PK": pk, "SK": f"BATCH#{name}", "batch": name, **b}) if b["quantity"]
               else db.delete(pk, f"BATCH#{name}") for name, b in changed.items()],
             db.audit(user.id, f"stock.{body.kind}.{body.quantity}", itemId))
    if total <= item["reorderLevel"] < item["quantity"]:
        announce("stock.low", itemId=itemId)
    return {**item, "quantity": total, "nextExpiry": expiry}


@router.get("/purchase-orders", response_model=list[s.PurchaseOrder])
def list_purchase_orders(user: User = allow("staff", "accountant", "admin")):
    return db.query("POS", index=True, newest=True)


def new_order(supplier: str, lines: list[dict], actor: str) -> tuple[dict, list[dict]]:
    """A draft order, and the actions that save it."""
    key = db.new_id()
    item = {"PK": f"PO#{key}", "SK": "META", "GSI1PK": "POS", "GSI1SK": key, "id": key, "status": "draft",
            "supplier": supplier, "lines": lines}
    return item, [db.put(item), db.audit(actor, "order.draft", key)]


@router.post("/purchase-orders", response_model=s.PurchaseOrder, status_code=201)
def create_purchase_order(body: s.PurchaseOrderCreate, user: User = allow("staff", "admin")):
    if len(db.get_many([f"STOCK#{line.itemId}" for line in body.lines])) != len(body.lines):
        raise HTTPException(404, "One of the items does not exist.")
    item, actions = new_order(body.supplier, [line.model_dump() for line in body.lines], user.id)
    db.write(*actions)
    return item


@router.post("/purchase-orders/{orderId}/approval", response_model=s.PurchaseOrder)
def approve_purchase_order(orderId: s.Id, user: User = allow("admin")):
    item = db.get(f"PO#{orderId}", fresh=True)
    if not item:
        raise HTTPException(404, "No such order.")
    if item["status"] != "draft":
        raise HTTPException(409, "Only a draft can be approved.")
    db.write(db.update(item["PK"], when={"status": "draft"}, status="approved"),
             db.audit(user.id, "order.approve", orderId))
    return item | {"status": "approved"}
