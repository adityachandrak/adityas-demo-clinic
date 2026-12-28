from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException, Query

import db
import schemas as s
from auth import User, allow
from events import announce
from public import MonthQuery

router = APIRouter()


def this_month() -> str:
    return f"{db.today():%Y-%m}"


@router.get("/invoices", response_model=list[s.Invoice])
def list_invoices(month: str | None = MonthQuery,
                  user: User = allow("patient", "staff", "accountant", "doctor", "admin")):
    if user.is_a("staff", "accountant", "doctor", "admin"):
        return db.query(f"INVOICES#{month or this_month()}", index=True, newest=True)
    rows = db.query(f"PATIENT#{user.patient_id}", "INV#", newest=True)
    found = db.get_many([f"INVOICE#{row['invoiceId']}" for row in rows])
    return [i for i in found if not month or i["GSI1PK"] == f"INVOICES#{month}"]


def new_invoice(patient: dict, lines: list[dict], actor: str) -> tuple[dict, list[dict]]:
    """A draft bill, and the actions that save it."""
    key, at, day = db.new_id(), db.iso(db.now()), db.today()
    item = {"PK": f"INVOICE#{key}", "SK": "META", "GSI1PK": f"INVOICES#{day:%Y-%m}", "GSI1SK": f"{day}#{key}",
            "id": key, "patientId": patient["id"], "patientName": patient["name"], "status": "draft",
            "createdAt": at, "lines": lines,
            # The server adds up the lines; a total sent by the browser is never trusted.
            "totalPaise": sum(line["amountPaise"] for line in lines)}
    return item, [db.put(item), db.put({"PK": f"PATIENT#{patient['id']}", "SK": f"INV#{at}#{key}", "invoiceId": key}),
                  db.audit(actor, "invoice.create", key)]


def open_bill_of_today(patient_id: str) -> dict | None:
    """The newest bill from today that is not paid yet, so one visit does not end in many bills."""
    for row in db.query(f"PATIENT#{patient_id}", "INV#", newest=True, limit=10):
        bill = db.get(f"INVOICE#{row['invoiceId']}", fresh=True)
        if bill and bill["status"] != "paid" and len(bill["lines"]) < 20 \
                and datetime.fromisoformat(bill["createdAt"]).astimezone(db.IST).date() == db.today():
            return bill
    return None


def change_lines(bill: dict, lines: list[dict]) -> dict:
    """Only while the bill is unpaid and looks as it did when it was read."""
    return db.put(bill | {"lines": lines, "totalPaise": sum(int(line["amountPaise"]) for line in lines)},
                  when={"status": bill["status"], "lines": bill["lines"]})


def remove(bill: dict) -> list[dict]:
    return [db.delete(bill["PK"], "META", when={"status": bill["status"], "lines": bill["lines"]}),
            db.delete(f"PATIENT#{bill['patientId']}", f"INV#{bill['createdAt']}#{bill['id']}")]


@router.post("/invoices", response_model=s.Invoice, status_code=201)
def create_invoice(body: s.InvoiceCreate, user: User = allow("staff", "accountant", "admin")):
    patient = db.get(f"PATIENT#{body.patientId}", "PROFILE")
    if not patient:
        raise HTTPException(404, "No such patient.")
    item, actions = new_invoice(patient, [line.model_dump() for line in body.lines], user.id)
    db.write(*actions)
    return item


@router.post("/invoices/{invoiceId}/payments", response_model=s.Invoice)
def mark_paid(invoiceId: s.Id, body: s.PaymentCreate, user: User = allow("staff", "accountant", "admin")):
    item = db.get(f"INVOICE#{invoiceId}", fresh=True)
    if not item:
        raise HTTPException(404, "No such invoice.")
    if item["status"] == "paid":
        raise HTTPException(409, "This invoice is already paid.")
    paid = {"status": "paid", "method": body.method, "paidAt": db.iso(db.now())}
    db.write(db.update(item["PK"], when={"status": item["status"], "totalPaise": item["totalPaise"]}, **paid),
             db.audit(user.id, "invoice.paid", invoiceId))
    announce("invoice.paid", invoiceId=invoiceId)
    return item | paid


@router.get("/expenses", response_model=list[s.Expense])
def list_expenses(month: str | None = MonthQuery, user: User = allow("accountant", "admin")):
    return db.query(f"EXPENSES#{month or this_month()}", newest=True)


@router.post("/expenses", response_model=s.Expense, status_code=201)
def add_expense(body: s.ExpenseCreate, user: User = allow("accountant", "admin")):
    if not timedelta(0) <= db.today() - body.date <= timedelta(days=366):
        raise HTTPException(400, "Use a date within the last year.")
    key = db.new_id()
    item = {"PK": f"EXPENSES#{body.date:%Y-%m}", "SK": f"{body.date}#{key}", "id": key, **body.model_dump(mode="json")}
    db.write(db.put(item), db.audit(user.id, "expense.add", key))
    return item


@router.get("/reports/finance", response_model=s.FinanceReport)
def finance_report(month: str = Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$"), user: User = allow("accountant", "admin")):
    invoices = db.query(f"INVOICES#{month}", index=True, limit=2000)
    expenses = sum(int(e["amountPaise"]) for e in db.query(f"EXPENSES#{month}", limit=2000))
    revenue = sum(int(i["totalPaise"]) for i in invoices if i["status"] == "paid")
    billed = sum(int(i["totalPaise"]) for i in invoices)
    return {"month": month, "revenuePaise": revenue, "outstandingPaise": billed - revenue,
            "expensesPaise": expenses, "profitPaise": revenue - expenses}
