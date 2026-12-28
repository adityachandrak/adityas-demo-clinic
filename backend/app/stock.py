from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException

import db
import schemas as s
from auth import User, allow
from events import announce

router = APIRouter()
AT_ONCE = 90  # DynamoDB saves at most 100 rows together, and the caller adds a few of its own.


def free(item: dict) -> int:
    """What can still be used or given out. Reserved units are on the shelf, but already promised to someone."""
    return int(item["quantity"]) - int(item.get("reserved", 0))


def is_low(item: dict) -> bool:
    return free(item) <= item["reorderLevel"]


class Shelf:
    """One stock item and its batches: changed here first, then saved in one go with whatever caused it.

    `version` makes two people changing the same item at once impossible: the second one gets a Conflict."""

    def __init__(self, item_id: str):
        self.pk = f"STOCK#{item_id}"
        self.item = db.get(self.pk, fresh=True)
        if not self.item:
            raise HTTPException(404, "No such item.")
        self.batches = {row["batch"]: row for row in db.query(self.pk, "BATCH#", limit=1000, fresh=True)}
        self.before, self.touched = dict(self.item), set()

    def _change(self, name: str, quantity: int = 0, reserved: int = 0) -> None:
        for row in (self.batches[name], self.item):
            row["quantity"] = int(row["quantity"]) + quantity
            row["reserved"] = int(row.get("reserved", 0)) + reserved
        self.touched.add(name)

    def _usable(self, batch: str | None = None, spoiled: bool = False) -> list[dict]:
        """Earliest expiry goes first. What has expired can only be thrown away."""
        return sorted((row for row in self.batches.values() if free(row) > 0 and batch in (None, row["batch"])
                       and (spoiled or row["expiry"] >= str(db.today()))), key=lambda row: row["expiry"])

    def usable(self) -> int:
        return sum(free(row) for row in self._usable())

    def _pick(self, count: int, *which) -> list[dict]:
        parts = []
        for row in self._usable(*which):
            part = min(count, free(row))
            if part:
                parts.append({"batch": row["batch"], "quantity": part})
                count -= part
        if count:
            raise HTTPException(409, f"There is not enough free stock of {self.item['name']}.")
        return parts

    def receive(self, count: int, batch: str, expiry: str) -> None:
        known = self.batches.setdefault(batch, {"PK": self.pk, "SK": f"BATCH#{batch}", "batch": batch, "quantity": 0,
                                                "expiry": expiry})
        if known["expiry"] != expiry:
            raise HTTPException(409, "This batch is already recorded with another expiry date.")
        self._change(batch, count)

    def take(self, count: int, batch: str | None = None, spoiled: bool = False) -> None:
        for part in self._pick(count, batch, spoiled):
            self._change(part["batch"], -part["quantity"])

    def reserve(self, count: int) -> list[dict]:
        parts = self._pick(count)
        for part in parts:
            self._change(part["batch"], reserved=part["quantity"])
        return parts

    def release(self, parts: list[dict]) -> None:
        for part in parts:
            self._change(part["batch"], reserved=-int(part["quantity"]))

    def sell(self, parts: list[dict]) -> None:
        for part in parts:
            self._change(part["batch"], -int(part["quantity"]), -int(part["quantity"]))

    def save(self) -> list[dict]:
        if len(self.touched) > AT_ONCE:
            raise HTTPException(409, "Too many batches at once. Use a smaller quantity.")
        version = int(self.item["version"])
        self.item |= {"version": version + 1, "nextExpiry": min(
            (row["expiry"] for row in self.batches.values() if row["quantity"]), default=None)}
        return [db.put(self.item, when={"version": version}),
                *[db.put(self.batches[name]) if self.batches[name]["quantity"] else db.delete(self.pk, f"BATCH#{name}")
                  for name in sorted(self.touched)]]

    def ran_low(self) -> bool:
        return is_low(self.item) and not is_low(self.before)


@router.get("/stock", response_model=list[s.StockItem])
def list_stock(filter: Literal["low", "expiring"] | None = None,
               user: User = allow("staff", "accountant", "doctor", "admin")):
    items = db.query("STOCK", index=True)
    if filter == "low":
        return [i for i in items if is_low(i)]
    if filter == "expiring":
        soon = str(db.today() + timedelta(days=30))
        return [i for i in items if (i.get("nextExpiry") or "9") <= soon]
    return items


@router.post("/stock/{itemId}/movements", response_model=s.StockItem)
def move_stock(itemId: s.Id, body: s.StockMovement, user: User = allow("staff", "admin")):
    shelf = Shelf(itemId)
    if body.kind == "receive":
        shelf.receive(body.quantity, body.batch, str(body.expiry))
    else:
        shelf.take(body.quantity, body.batch, spoiled=body.kind == "write_off")
    db.write(*shelf.save(), db.audit(user.id, f"stock.{body.kind}.{body.quantity}", itemId))
    if shelf.ran_low():
        announce("stock.low", itemId=itemId)
    return shelf.item


@router.get("/treatment-supplies", response_model=list[s.TreatmentSupplies])
def list_treatment_supplies(user: User = allow("staff", "accountant", "doctor", "admin")):
    """What each treatment uses up. worker.py takes it off the shelf when a visit is completed."""
    return [{"serviceId": service["id"], "serviceName": service["name"], "supplies": service.get("supplies", [])}
            for service in db.query("SERVICES")]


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


def find_order(order_id: str) -> dict:
    item = db.get(f"PO#{order_id}", fresh=True)
    if not item:
        raise HTTPException(404, "No such order.")
    return item


@router.post("/purchase-orders/{orderId}/approval", response_model=s.PurchaseOrder)
def approve_purchase_order(orderId: s.Id, user: User = allow("admin")):
    item = find_order(orderId)
    if item["status"] != "draft":
        raise HTTPException(409, "Only a draft can be approved.")
    db.write(db.update(item["PK"], when={"status": "draft"}, status="approved"),
             db.audit(user.id, "order.approve", orderId))
    return item | {"status": "approved"}


@router.post("/purchase-orders/{orderId}/receipt", response_model=s.PurchaseOrder)
def receive_purchase_order(orderId: s.Id, body: s.OrderReceipt, user: User = allow("staff", "admin")):
    """The goods are here. The order and every item on it change together, so nothing is counted twice."""
    item = find_order(orderId)
    if item["status"] != "approved":
        raise HTTPException(409, "Only an approved order can be received.")
    if body.expiry <= db.today():
        raise HTTPException(400, "These goods have already expired. Send them back.")
    shelves: dict[str, Shelf] = {}
    for line in item["lines"]:
        shelf = shelves.get(line["itemId"]) or shelves.setdefault(line["itemId"], Shelf(line["itemId"]))
        shelf.receive(int(line["quantity"]), body.batch, str(body.expiry))
    db.write(db.update(item["PK"], when={"status": "approved"}, status="received"),
             *[action for shelf in shelves.values() for action in shelf.save()],
             db.audit(user.id, "order.receive", orderId))
    announce("order.received", orderId=orderId)
    return item | {"status": "received"}
