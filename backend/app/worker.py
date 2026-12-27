"""Automation. Runs as its own Lambda function, started by events from the API and by a clock.

Every rule may be started twice for the same event, because AWS promises "at least once". So each
result is saved together with a DONE marker in one transaction, and a second run changes nothing.
"""

import json
import os
from datetime import date, timedelta

import boto3

import db
import finance
import stock
from tools import moment, rupees, spoken

ACTOR = "automation"
SUPPLIER = "Sample Dental Supplies"
ROLE_MAILS_PER_DAY = 5


def once(key: str, *actions: dict) -> bool:
    """Saves the actions unless this key was handled before."""
    try:
        db.write(db.put({"PK": f"DONE#{key}", "SK": "META", "ttl": db.ttl(14)}, only_new=True), *actions)
    except db.Conflict:
        if db.get(f"DONE#{key}", fresh=True):
            return False
        raise  # Something else changed meanwhile. AWS tries again.
    return True


def message(patient_id: str, title: str, text: str) -> dict:
    key, at = db.new_id(), db.iso(db.now())
    return db.put({"PK": f"PATIENT#{patient_id}", "SK": f"MSG#{at}#{key}", "id": key, "at": at, "title": title,
                   "text": text, "ttl": db.ttl(14)})


def feed(rule: str, text: str) -> dict:
    key, at = db.new_id(), db.iso(db.now())
    return db.put({"PK": f"FEED#{db.today()}", "SK": f"{at}#{key}", "id": key, "at": at, "rule": rule,
                   "text": text, "ttl": db.ttl(14)})


def visit(detail: dict) -> tuple[dict, str]:
    item = db.get(f"APPT#{detail['appointmentId']}", fresh=True)
    if not item:
        raise LookupError("The visit is gone, probably after a reset.")
    doctor = db.get("DOCTORS", item["doctorId"]) or {}
    return item, f"{item['serviceName']} with {doctor.get('name', 'the dentist')}, {spoken(moment(item['start']))}"


# --- After something happened ---------------------------------------------------

def booked(key: str, detail: dict) -> None:
    item, what = visit(detail)
    once(key, message(item["patientId"], "Your visit is booked", f"{what}. Need another time? Move it under Visits."),
         feed("Confirmation", f"Told {item['patientName']}: booked, {what}."))


def moved(key: str, detail: dict) -> None:
    item, what = visit(detail)
    once(key, message(item["patientId"], "Your visit was moved", f"New time: {what}."),
         feed("Confirmation", f"Told {item['patientName']}: moved, {what}."))


def cancelled(key: str, detail: dict) -> None:
    item, what = visit(detail)
    actions = [message(item["patientId"], "Your visit was cancelled", f"{what}. Nothing to pay."),
               feed("Confirmation", f"Told {item['patientName']}: cancelled, {what}.")]
    if moment(item["start"]) > db.now():
        day = moment(item["start"]).astimezone(db.IST).date()
        waiting = [w for w in db.query(f"WAIT#{day}") if w["serviceId"] == item["serviceId"]]
        if waiting:
            first = min(waiting, key=lambda entry: entry["id"])
            actions += [message(first["patientId"], "A time has opened", f"{what}. Book it soon; others can take it."),
                        db.delete(first["PK"], first["SK"]),
                        feed("Waitlist", f"Offered the freed time to the first person waiting: {what}.")]
    once(key, *actions)


def completed(key: str, detail: dict) -> None:
    item, what = visit(detail)
    service = db.get("SERVICES", item["serviceId"])
    patient = db.get(f"PATIENT#{item['patientId']}", "PROFILE")
    lines = [{"description": service["name"], "amountPaise": int(service["startingPricePaise"])}]
    bill, actions = finance.new_invoice(patient, lines, ACTOR)
    once(key, *actions, message(item["patientId"], "Thank you for your visit",
                                f"Your bill of {rupees(bill['totalPaise'])} for {service['name']} is under Bills."),
         feed("Draft bill", f"Made a draft bill of {rupees(bill['totalPaise'])} for {item['patientName']}."))


def missed(key: str, detail: dict) -> None:
    item, what = visit(detail)
    once(key, message(item["patientId"], "We missed you", f"{what}. Book a new time whenever it suits you."),
         feed("Missed visit", f"Invited {item['patientName']} to book again."))


def paid(key: str, detail: dict) -> None:
    bill = db.get(f"INVOICE#{detail['invoiceId']}", fresh=True)
    if bill:
        how = " paid online (demo)" if bill.get("method", "").startswith("online_") else ""
        once(key, message(bill["patientId"], "Payment received", f"{rupees(bill['totalPaise'])}{how}. Thank you."),
             feed("Receipt", f"Sent {bill['patientName']} a receipt for {rupees(bill['totalPaise'])}{how}."))


def running_low(key: str, detail: dict) -> bool:
    item = db.get(f"STOCK#{detail['itemId']}", fresh=True)
    if not item or item["quantity"] > item["reorderLevel"]:
        return False
    orders = db.query("POS", index=True, newest=True)
    if any(line["itemId"] == item["id"] for order in orders if order["status"] in ("draft", "approved")
           for line in order["lines"]):
        return False  # Already on its way.
    quantity = max(int(item["reorderLevel"]) * 2 - int(item["quantity"]), 1)
    order, actions = stock.new_order(SUPPLIER, [{"itemId": item["id"], "quantity": quantity}], ACTOR)
    return once(key, *actions, feed("Low stock", f"{item['name']}: {int(item['quantity'])} left. Drafted an order for "
                                                 f"{quantity}; an admin approves it."))


def applied(key: str, detail: dict) -> None:
    job = db.get(f"JOB#{detail['jobId']}")
    if job:
        once(key, feed("Hiring", f"A new application arrived for {job['title']}."))


def role_requested(key: str, detail: dict) -> None:
    item = db.get(f"ROLE#{detail['requestId']}", fresh=True)
    if not item or not once(key, feed("Role request", f"{item['name']} asks to work as {item['role']}.")):
        return
    # The owner hears about it by email, but no visitor can fill their mailbox.
    today = db.today()
    if any(once(f"role-mail#{today}#{n}") for n in range(ROLE_MAILS_PER_DAY)):
        boto3.client("sns").publish(
            TopicArn=os.environ["ALERTS_TOPIC"], Subject="Demo clinic: someone asks for a role",
            Message=f"{item['name']} asks to work as {item['role']}.\n\nSign in with your owner account and open Team to "
                    "decide. The request disappears with tonight's reset.")


# --- Every morning ----------------------------------------------------------------

def morning(key: str, detail: dict) -> None:
    today = db.today()
    tomorrow, sent, bills, orders = today + timedelta(days=1), 0, 0, 0
    names = {doctor["id"]: doctor["name"] for doctor in db.query("DOCTORS")}

    def day(when: date) -> list[dict]:
        return db.get_many([f"APPT#{row['appointmentId']}" for row in db.query(f"DAY#{when}")])
    for item in day(tomorrow):
        if item["status"] == "booked":
            what = f"{item['serviceName']} with {names.get(item['doctorId'], '')}, {spoken(moment(item['start']))}"
            sent += once(f"remind#{item['id']}#{tomorrow}",
                         message(item["patientId"], "See you tomorrow", f"{what}. Please come ten minutes early."))
    last_month = today.replace(day=1) - timedelta(days=1)
    unpaid = [bill for month in (f"{today:%Y-%m}", f"{last_month:%Y-%m}")
              for bill in db.query(f"INVOICES#{month}", index=True, newest=True, limit=300) if bill["status"] != "paid"]
    for bill in unpaid:
        if bill["createdAt"] < db.iso(db.now() - timedelta(days=7)):
            bills += once(f"bill#{bill['id']}", message(bill["patientId"], "A bill is still open",
                                                        f"{rupees(bill['totalPaise'])} from {bill['createdAt'][:10]}."))
    items = db.query("STOCK", index=True)
    low = [item for item in items if item["quantity"] <= item["reorderLevel"]]
    for item in low:
        orders += running_low(f"stock#{item['id']}#{today}", {"itemId": item["id"]})
    soon = [item["name"] for item in items if item.get("nextExpiry", "9") <= str(today + timedelta(days=30))]
    once(f"morning#{key}", feed("Morning run", f"{sent} visit reminders, {bills} bill reminders, {orders} draft orders. "
                                               f"Expiring within 30 days: {', '.join(soon) or 'nothing'}."))
    # Marked first: one missing summary is better than two.
    if detail.get("email") and once(f"email#{today}"):
        visits = [item for item in day(today) if item["status"] != "cancelled"]
        boto3.client("sns").publish(
            TopicArn=os.environ["ALERTS_TOPIC"], Subject=f"Demo clinic: {today:%d %b %Y}",
            Message="\n".join([
                "Good morning. This is the daily summary of your demo clinic. All numbers are fictional.", "",
                f"Visits today: {len(visits)}", f"Reminders for tomorrow: {sent}",
                f"Unpaid bills: {len(unpaid)}, {rupees(sum(int(bill['totalPaise']) for bill in unpaid))}",
                f"Running low: {', '.join(item['name'] for item in low) or 'nothing'}",
                f"Expiring within 30 days: {', '.join(soon) or 'nothing'}"]))


RULES = {"appointment.booked": booked, "appointment.moved": moved, "appointment.cancelled": cancelled,
         "appointment.completed": completed, "appointment.no_show": missed, "invoice.paid": paid,
         "stock.low": running_low, "job.applied": applied, "role.requested": role_requested,
         "morning": morning}


def handler(event, context):
    rule, key = RULES.get(event["detail-type"]), event["id"]
    if not rule:
        return
    try:
        rule(key, event["detail"])
    except LookupError as error:
        print(json.dumps({"level": "warn", "event": event["detail-type"], "skipped": str(error)}))
