"""Pay now: a simulated payment. No payment company is involved and no money moves.

It works like a real one where it matters. The server decides the amount and whether a bill is paid, a payment is
approved with a code, and it counts exactly once. The one thing missing on purpose is any real card, UPI or bank
detail: the browser is never asked for one, and the API refuses it.
"""

import secrets
from datetime import timedelta

from fastapi import APIRouter, HTTPException

import db
import schemas as s
from auth import User, allow
from events import announce

MINUTES, TRIES = 10, 3

router = APIRouter(prefix="/invoices/{invoiceId}/online-payments")


def own_bill(invoice_id: str, user: User) -> dict:
    bill = db.get(f"INVOICE#{invoice_id}", fresh=True)
    if not bill or bill["patientId"] != user.patient_id:
        raise HTTPException(404, "No such invoice.")
    if bill["status"] == "paid":
        raise HTTPException(409, "This bill is already paid.")
    return bill


@router.post("", response_model=s.OnlinePayment, status_code=201)
def start(invoiceId: s.Id, user: User = allow("patient")):
    """The amount comes from our own database. The browser sends none, and could not change it."""
    bill, key = own_bill(invoiceId, user), db.new_id()
    if bill["totalPaise"] < 1:
        raise HTTPException(400, "There is nothing to pay on this bill.")
    item = {"PK": f"PAYMENT#{key}", "SK": "META", "id": key, "invoiceId": invoiceId, "patientId": user.patient_id,
            "amountPaise": bill["totalPaise"], "status": "waiting", "triesLeft": TRIES, "ttl": db.ttl(1),
            "demoCode": f"{secrets.randbelow(1_000_000):06}",
            "expiresAt": db.iso(db.now() + timedelta(minutes=MINUTES))}
    db.write(db.put(item))
    return item


@router.post("/{paymentId}/decision", response_model=s.OnlinePayment)
def decide(invoiceId: s.Id, paymentId: s.Id, body: s.PaymentDecision, user: User = allow("patient")):
    """What the bank's page would do: approve with the code, or decline."""
    item = db.get(f"PAYMENT#{paymentId}", fresh=True)
    if not item or (item["invoiceId"], item["patientId"]) != (invoiceId, user.patient_id):
        raise HTTPException(404, "No such payment.")
    if item["status"] == "paid":
        return item  # The same answer again, for a browser that lost the first one.
    if item["status"] == "failed" or item["expiresAt"] < db.iso(db.now()):
        raise HTTPException(409, "This payment is over. Start a new one.")
    bill = own_bill(invoiceId, user)
    unchanged = {"status": "waiting", "triesLeft": item["triesLeft"]}
    if not body.approve:
        failed = {"status": "failed"}
        db.write(db.update(item["PK"], when=unchanged, **failed), db.audit(user.id, "invoice.payment.declined", invoiceId))
        return item | failed
    if not secrets.compare_digest(body.code or "", item["demoCode"]):
        left = int(item["triesLeft"]) - 1
        wrong = {"triesLeft": left, "status": "waiting" if left else "failed"}
        db.write(db.update(item["PK"], when=unchanged, **wrong))
        if left:
            raise HTTPException(400, f"That code is wrong. You can try {left} more {'time' if left == 1 else 'times'}.")
        return item | wrong
    paid = {"status": "paid", "method": f"online_{body.method}_demo", "paidAt": db.iso(db.now()),
            "reference": f"DEMO-{paymentId[-10:]}"}
    # All together or not at all. If the front desk marks the bill as paid at this moment, only the first one counts.
    db.write(db.update(item["PK"], when=unchanged, **paid),
             db.update(bill["PK"], when={"status": bill["status"], "totalPaise": item["amountPaise"]}, **paid),
             db.audit(user.id, "invoice.paid.online", invoiceId))
    announce("invoice.paid", invoiceId=invoiceId)
    return item | paid
