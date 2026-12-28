"""Medicine that the clinic itself gives to a patient, from the doctor's prescription to the empty shelf.

A medicine that is only prescribed never comes here: the patient buys it elsewhere and our stock does not change.
One that the clinic gives joins the bill and is reserved at once. It leaves the stock for good when the bill is paid.

    reserved --bill paid--> sold
        \\----cancelled at the desk, or not collected in time----> released: back on the shelf and off the bill

`takenAt` says separately whether the patient has it in hand. Reserved and taken is "unpaid medicine": it stays on a
list for the front desk and is never released, because it is not on the shelf any more.
"""

from datetime import timedelta

from fastapi import APIRouter, HTTPException

import db
import finance
import schemas as s
from auth import User, allow
from events import announce
from stock import Shelf

RELEASE_AFTER = timedelta(hours=24)  # Not collected and not paid for this long: other patients may have it.

router = APIRouter(prefix="/medicines")


def give(patient: dict, medicines: list[dict], actor: str) -> tuple[dict, list[dict], list[Shelf]]:
    """Reserves the medicine and puts it on the patient's bill. Returns the record and the actions that save it all."""
    if len({m["stockItemId"] for m in medicines}) != len(medicines):
        raise HTTPException(400, "List each medicine once.")
    key, shelves, lines, on_bill = db.new_id(), [], [], []
    for medicine in medicines:
        shelf, count = Shelf(medicine["stockItemId"]), int(medicine["quantity"])
        if not shelf.item.get("pricePaise"):
            raise HTTPException(400, f"{shelf.item['name']} is used in treatments and not given to patients.")
        medicine["name"] = shelf.item["name"]
        lines.append({"itemId": shelf.item["id"], "name": shelf.item["name"], "quantity": count,
                      "parts": shelf.reserve(count)})
        on_bill.append({"description": f"{shelf.item['name']} × {count}", "medicineId": key,
                        "amountPaise": int(shelf.item["pricePaise"]) * count})
        shelves.append(shelf)
    bill = finance.open_bill_of_today(patient["id"])
    if bill:
        save_bill = [finance.change_lines(bill, [*bill["lines"], *on_bill])]
    else:
        bill, save_bill = finance.new_invoice(patient, on_bill, actor)
    record = {"PK": f"MEDICINE#{key}", "SK": "META", "GSI1PK": "MEDICINES", "GSI1SK": key, "id": key,
              "patientId": patient["id"], "patientName": patient["name"], "invoiceId": bill["id"], "status": "reserved",
              "createdAt": db.iso(db.now()), "lines": lines, "totalPaise": sum(line["amountPaise"] for line in on_bill)}
    actions = [db.put(record), *save_bill, *[action for shelf in shelves for action in shelf.save()],
               db.audit(actor, "medicine.reserve", key)]
    if len(actions) > 95:
        raise HTTPException(409, "Too many batches at once. Use smaller quantities.")
    return record, actions, shelves


def _end(record: dict, status: str, actor: str, change) -> list[dict]:
    shelves = []
    for line in record["lines"]:
        shelf = Shelf(line["itemId"])
        change(shelf, line["parts"])
        shelves += shelf.save()
    # Only while nobody else ended it, and nobody handed it over meanwhile.
    seen = {"status": "reserved", "takenAt": record.get("takenAt")}
    return [db.put(record | {"status": status}, when=seen), *shelves, db.audit(actor, f"medicine.{status}", record["id"])]


def sell(record: dict, actor: str) -> list[dict]:
    """The bill is paid, so it leaves the stock for good."""
    return _end(record, "sold", actor, Shelf.sell)


def release(record: dict, bill: dict | None, actor: str) -> list[dict]:
    """Back on the shelf and off the bill, but never off a bill that was paid meanwhile."""
    actions = _end(record, "released", actor, Shelf.release)
    if bill:
        rest = [line for line in bill["lines"] if line.get("medicineId") != record["id"]]
        actions += [finance.change_lines(bill, rest)] if rest else finance.remove(bill)
    return actions


def open_records(limit: int = 1000) -> list[dict]:
    return [r for r in db.query("MEDICINES", index=True, newest=True, limit=limit)
            if r["status"] == "reserved" or (r["status"] == "sold" and not r.get("takenAt"))]


def bill_of(record: dict) -> dict | None:
    return db.get(f"INVOICE#{record['invoiceId']}", fresh=True)


def forget(patient_id: str, actor: str) -> None:
    """For someone who deletes their account. What is on the shelf stays; what they took is gone."""
    for row in db.query("MEDICINES", index=True, limit=5000):
        if row["patientId"] == patient_id:
            record = db.get(row["PK"], fresh=True)
            if record and record["status"] == "reserved":
                db.write(*(sell(record, actor) if record.get("takenAt") else release(record, None, actor)))
            db.write(db.delete(row["PK"], "META"))


@router.get("", response_model=list[s.MedicineOrder])
def list_medicines(user: User = allow("staff", "admin")):
    """What still has to be handed over or paid. The prescription itself stays with the doctor and the patient."""
    return open_records()


def find(medicine_id: str) -> dict:
    record = db.get(f"MEDICINE#{medicine_id}", fresh=True)
    if not record:
        raise HTTPException(404, "No such medicine.")
    if record.get("takenAt"):
        raise HTTPException(409, "This was already handed over.")
    if record["status"] == "released":
        raise HTTPException(409, "This is back on the shelf already.")
    return record


@router.post("/{medicineId}/handover", response_model=s.MedicineOrder)
def hand_over(medicineId: s.Id, user: User = allow("staff", "admin")):
    record, now = find(medicineId), db.iso(db.now())
    db.write(db.update(record["PK"], when={"status": record["status"], "takenAt": None}, takenAt=now),
             db.audit(user.id, "medicine.handover", medicineId))
    return record | {"takenAt": now}


@router.post("/{medicineId}/cancellation", response_model=s.MedicineOrder)
def cancel(medicineId: s.Id, user: User = allow("staff", "admin")):
    """The patient does not want it. Once paid it is theirs."""
    record = find(medicineId)
    bill = bill_of(record)
    if record["status"] != "reserved" or (bill and bill["status"] == "paid"):
        raise HTTPException(409, "This is paid already.")
    db.write(*release(record, bill, user.id))
    announce("medicine.released", medicineId=medicineId)
    return record | {"status": "released"}
