"""Automation. Runs as its own Lambda function, started by events from the API and by a clock.

Every rule may be started twice for the same event, because AWS promises "at least once". So each
result is saved together with a DONE marker in one transaction, and a second run changes nothing.
"""

import json
import os
import random
import time
from datetime import date, timedelta

import boto3

import db
import finance
import medicine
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


def patiently(work):
    """Someone else is changing the same shelf or bill at this moment, so read it again and retry."""
    for attempt in range(5):
        try:
            return work()
        except db.Conflict:
            if attempt == 4:
                raise  # AWS tries the whole event again.
            time.sleep(random.uniform(0.05, 0.1) * 2**attempt)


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
    supplies = service.get("supplies", [])

    def save() -> None:
        lines = [{"description": service["name"], "amountPaise": int(service["startingPricePaise"])}]
        bill, actions = finance.new_invoice(patient, lines, ACTOR)
        used, short = [], []
        for supply in supplies:
            shelf, needed = stock.Shelf(supply["itemId"]), int(supply["quantity"])
            got = min(needed, shelf.usable())
            if got:
                shelf.take(got)
                actions += shelf.save()
                used.append(f"{got} × {shelf.item['name']}")
            if got < needed:
                short.append(f"{needed - got} × {shelf.item['name']}")
        if used:
            actions += [feed("Treatment supplies", f"{service['name']}: {', '.join(used)} left the stock."),
                        db.audit(ACTOR, "stock.use.visit", item["id"])]
        if short:  # The visit is over, so the shelf was wrong. A person has to look.
            actions.append(feed("Stock warning", f"{service['name']} needed {', '.join(short)} more than the stock "
                                                 "shows. Please count it."))
        once(key, *actions, message(item["patientId"], "Thank you for your visit",
                                    f"Your bill of {rupees(bill['totalPaise'])} for {service['name']} is under Bills."),
             feed("Draft bill", f"Made a draft bill of {rupees(bill['totalPaise'])} for {item['patientName']}."))
    patiently(save)
    for supply in supplies:
        running_low(f"{key}#{supply['itemId']}", supply)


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
        for medicine_id in dict.fromkeys(line["medicineId"] for line in bill["lines"] if line.get("medicineId")):
            patiently(lambda medicine_id=medicine_id: sold(medicine_id))


def names(record: dict) -> str:
    return ", ".join(f"{int(line['quantity'])} × {line['name']}" for line in record["lines"])


def sold(medicine_id: str) -> None:
    record = db.get(f"MEDICINE#{medicine_id}", fresh=True)
    if record and record["status"] == "reserved":  # The record itself makes a second run harmless.
        db.write(*medicine.sell(record, ACTOR), feed("Medicine sold", f"{names(record)} paid, so it left the stock."))


def reserved(key: str, detail: dict) -> None:
    record = db.get(f"MEDICINE#{detail['medicineId']}", fresh=True)
    if record and record["status"] != "released":
        once(key, message(record["patientId"], "Your medicine is ready",
                          f"{names(record)}, {rupees(record['totalPaise'])}. It is on your bill and waits at the front "
                          "desk."),
             feed("Medicine reserved", f"Kept {names(record)} for {record['patientName']} and added it to the bill."))


def back_on_the_shelf(record: dict) -> list[dict]:
    return [message(record["patientId"], "Medicine taken off your bill", f"{names(record)}. Nothing to pay for it."),
            feed("Medicine released", f"{names(record)} is free again and off {record['patientName']}'s bill.")]


def released(key: str, detail: dict) -> None:
    record = db.get(f"MEDICINE#{detail['medicineId']}", fresh=True)
    if record:
        once(key, *back_on_the_shelf(record))


def uncollected() -> int:
    """Gives back what nobody collected or paid. Also ends a sale whose own event got lost."""
    given_back = 0
    for row in medicine.open_records():
        def check(row=row) -> int:
            record = db.get(row["PK"], fresh=True)
            if not record or record["status"] != "reserved":
                return 0
            bill = medicine.bill_of(record)
            if bill and bill["status"] == "paid":
                sold(record["id"])
            elif not record.get("takenAt") and moment(record["createdAt"]) < db.now() - medicine.RELEASE_AFTER:
                db.write(*medicine.release(record, bill, ACTOR), *back_on_the_shelf(record))
                return 1
            return 0
        given_back += patiently(check)
    return given_back


def received(key: str, detail: dict) -> None:
    order = db.get(f"PO#{detail['orderId']}", fresh=True)
    if order:
        items = {item["id"]: item["name"] for item in db.get_many([f"STOCK#{line['itemId']}" for line in order["lines"]])}
        what = ", ".join(f"{int(line['quantity'])} × {items.get(line['itemId'], 'item')}" for line in order["lines"][:5])
        once(key, feed("Stock arrived", f"{what} from {order['supplier']}. The stock went up."))


def running_low(key: str, detail: dict) -> bool:
    item = db.get(f"STOCK#{detail['itemId']}", fresh=True)
    if not item or not stock.is_low(item):
        return False
    orders = db.query("POS", index=True, newest=True)
    if any(line["itemId"] == item["id"] for order in orders if order["status"] in ("draft", "approved")
           for line in order["lines"]):
        return False  # Already on its way.
    quantity = max(int(item["reorderLevel"]) * 2 - stock.free(item), 1)
    order, actions = stock.new_order(SUPPLIER, [{"itemId": item["id"], "quantity": quantity}], ACTOR)
    return once(key, *actions, feed("Low stock", f"{item['name']}: {stock.free(item)} left. Drafted an order for "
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
    given_back = uncollected()  # First, so the counts below are right.
    dentists = {doctor["id"]: doctor["name"] for doctor in db.query("DOCTORS")}

    def day(when: date) -> list[dict]:
        return db.get_many([f"APPT#{row['appointmentId']}" for row in db.query(f"DAY#{when}")])
    for item in day(tomorrow):
        if item["status"] == "booked":
            what = f"{item['serviceName']} with {dentists.get(item['doctorId'], '')}, {spoken(moment(item['start']))}"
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
    low = [item for item in items if stock.is_low(item)]
    for item in low:
        orders += running_low(f"stock#{item['id']}#{today}", {"itemId": item["id"]})
    soon = [item["name"] for item in items if item.get("nextExpiry", "9") <= str(today + timedelta(days=30))]
    owed = [record for record in medicine.open_records() if record["status"] == "reserved" and record.get("takenAt")]
    once(f"morning#{key}", feed("Morning run", f"{sent} visit reminders, {bills} bill reminders, {orders} draft orders, {given_back} medicines "
                                               f"given back, {len(owed)} taken but unpaid. "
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
                f"Medicine taken but not paid: {len(owed)}, {rupees(sum(int(r['totalPaise']) for r in owed))}",
                f"Running low: {', '.join(item['name'] for item in low) or 'nothing'}",
                f"Expiring within 30 days: {', '.join(soon) or 'nothing'}"]))


RULES = {"appointment.booked": booked, "appointment.moved": moved, "appointment.cancelled": cancelled,
         "appointment.completed": completed, "appointment.no_show": missed, "invoice.paid": paid,
         "stock.low": running_low, "medicine.reserved": reserved, "medicine.released": released,
         "order.received": received, "job.applied": applied, "role.requested": role_requested,
         "morning": morning}


def handler(event, context):
    rule, key = RULES.get(event["detail-type"]), event["id"]
    if not rule:
        return
    try:
        rule(key, event["detail"])
    except LookupError as error:
        print(json.dumps({"level": "warn", "event": event["detail-type"], "skipped": str(error)}))
