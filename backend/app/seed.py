"""Fills the table with fictional data and prepares the five demo logins.

Runs as its own Lambda function that no visitor can reach. Running it again
wipes visitors' changes and starts fresh; a schedule does so every night.
"""

import os
import random
from datetime import datetime, timedelta

import boto3
from boto3.dynamodb.conditions import Attr

import db
from schedule import lock_keys, openings

SERVICES = [
    ("Check-up and advice", "General", 300, 30), ("Digital X-ray", "General", 250, 30),
    ("Cleaning and polishing", "General", 1000, 30), ("Children's dentistry", "General", 500, 30),
    ("Tooth filling", "Treatment", 1200, 30), ("Root canal", "Treatment", 4500, 60),
    ("Tooth removal", "Treatment", 1000, 30), ("Gum treatment", "Treatment", 2500, 60),
    ("Same-day pain relief", "Treatment", 500, 30), ("Crown and bridge", "Replacement", 4000, 60),
    ("Dental implant", "Replacement", 25000, 90), ("Dentures", "Replacement", 12000, 60),
    ("Teeth whitening", "Cosmetic", 6000, 60), ("Veneers", "Cosmetic", 8000, 60),
    ("Braces", "Alignment", 30000, 60), ("Clear aligners", "Alignment", 60000, 60)]
TEAM = [("Ananya Rao", "doctor"), ("Vikram Sethi", "doctor"), ("Meera Joshi", "staff"), ("Rohan Das", "staff"),
        ("Kavita Nair", "staff"), ("Sana Khan", "staff"), ("Imran Shaikh", "accountant"), ("Aditya Kumar", "admin")]
PATIENTS = ["Priya Sharma", "Arjun Mehta", "Neha Verma", "Karan Patel", "Ritu Singh", "Suresh Yadav", "Anjali Gupta",
            "Deepak Sahu", "Pooja Mishra", "Rahul Tiwari", "Sunita Devi", "Manish Agrawal", "Kiran Bai", "Nikhil Jain",
            "Farah Ali", "George Thomas", "Lakshmi Iyer", "Harpreet Kaur", "Sanjay Dubey", "Tara Bose"]
# Name, unit, how many, reorder at, and a price in rupees for what may go home with a patient.
STOCK = [("Lidocaine 2% cartridge", "cartridge", 120, 50, None), ("Amoxicillin 500 mg", "strip", 40, 30, 90),
         ("Ibuprofen 400 mg", "strip", 18, 25, 25), ("Paracetamol 650 mg", "strip", 60, 30, 30),
         ("Chlorhexidine mouthwash", "bottle", 14, 10, 120), ("Composite resin", "capsule", 9, 10, None),
         ("Nitrile gloves", "pair", 320, 150, None), ("Surgical masks", "piece", 250, 100, None),
         ("Gutta-percha points", "piece", 32, 30, None), ("Suture 3-0", "piece", 45, 20, None),
         ("Fluoride varnish", "dose", 6, 8, None), ("Alginate", "pack", 11, 5, None)]
# What one visit uses up. A made-up list for the demo: change it here, and the next reset puts it in place.
ALWAYS = {"Nitrile gloves": 2, "Surgical masks": 2}
SUPPLIES = {
    "Cleaning and polishing": {"Fluoride varnish": 1}, "Children's dentistry": {"Fluoride varnish": 1},
    "Tooth filling": {"Lidocaine 2% cartridge": 1, "Composite resin": 1},
    "Root canal": {"Lidocaine 2% cartridge": 2, "Gutta-percha points": 4},
    "Tooth removal": {"Lidocaine 2% cartridge": 2, "Suture 3-0": 1}, "Gum treatment": {"Lidocaine 2% cartridge": 2},
    "Crown and bridge": {"Lidocaine 2% cartridge": 1, "Alginate": 1},
    "Dental implant": {"Lidocaine 2% cartridge": 3, "Suture 3-0": 2}, "Dentures": {"Alginate": 2},
    "Veneers": {"Lidocaine 2% cartridge": 1, "Alginate": 1}, "Braces": {"Alginate": 1}, "Clear aligners": {"Alginate": 1}}


def rows(rng: random.Random, today) -> tuple[list[dict], dict]:
    out, ids = [], {}
    new = db.new_id

    def stamp(day, hour=12):
        return db.iso(datetime(day.year, day.month, day.day, hour, tzinfo=db.IST))

    stock_ids = {name: new() for name, *_ in STOCK}
    services = []
    for name, category, rupees, minutes in SERVICES:
        services.append({"PK": "SERVICES", "SK": (key := new()), "id": key, "name": name, "category": category,
                         "startingPricePaise": rupees * 100, "durationMinutes": minutes,
                         "supplies": [{"itemId": stock_ids[item], "quantity": count}
                                      for item, count in {**SUPPLIES.get(name, {}), **ALWAYS}.items()]})
    out += services

    team = []
    for name, role in TEAM:
        title = f"Dr. {name}" if role == "doctor" else name
        key = new()
        team.append({"PK": f"STAFF#{key}", "SK": "PROFILE", "GSI1PK": "STAFF", "GSI1SK": f"{title.lower()}#{key}",
                     "id": key, "name": title, "role": role, "active": True,
                     "email": f"{name.split()[0].lower()}@example.com"})
        ids.setdefault(role, {"staffId": key, "name": title})
    out += team
    doctors = [member for member in team if member["role"] == "doctor"]
    for member, (degree, field) in zip(doctors, [("BDS, MDS", "Root canals, crowns and implants"),
                                                 ("BDS, MDS", "Braces and children's dentistry")]):
        out.append({"PK": "DOCTORS", "SK": member["id"], "id": member["id"], "name": member["name"],
                    "qualification": degree, "speciality": field})

    patients = []
    for i, name in enumerate(PATIENTS):
        key = new()
        patients.append({"PK": f"PATIENT#{key}", "SK": "PROFILE", "GSI1PK": "PATIENTS",
                         "GSI1SK": f"{name.lower()}#{key}", "id": key, "name": name,
                         "phone": f"+91 00000 {i + 1:05d}", "email": f"{name.split()[0].lower()}@example.com",
                         "dateOfBirth": f"{rng.randint(1955, 2005)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
                         "allergies": [["Penicillin"], ["Latex"], ["Ibuprofen"]][i % 3] if i % 5 == 0 else []})
    out += patients
    ids["patient"] = {"patientId": patients[0]["id"], "name": patients[0]["name"]}

    def invoice(patient, day, paid, *lines):
        key, at = new(), min(stamp(day, 13), db.iso(db.now()))  # Never later than a bill made after the reset.
        out.append({"PK": f"INVOICE#{key}", "SK": "META", "GSI1PK": f"INVOICES#{day:%Y-%m}", "GSI1SK": f"{day}#{key}",
                    "id": key, "patientId": patient["id"], "patientName": patient["name"], "createdAt": at,
                    "lines": list(lines), "totalPaise": sum(line["amountPaise"] for line in lines),
                    "status": "paid" if paid else "issued"})
        out.append({"PK": patient["PK"], "SK": f"INV#{at}#{key}", "invoiceId": key})
        return key

    def visit_line(service):
        return {"description": service["name"], "amountPaise": service["startingPricePaise"]}

    common = [service for service in services if service["durationMinutes"] <= 60 and
              service["startingPricePaise"] <= 800000]
    now, upcoming = db.now(), 0
    # The demo patient is always in the chair for a root canal, so the front desk can press Complete and see the stock,
    # the order and the bill change. Today, or on a Sunday the day before.
    in_chair = next(day for day in (today - timedelta(days=back) for back in range(7)) if openings(day, 60))
    for offset in range(-14, 11):
        day = today + timedelta(days=offset)
        for doctor in doctors:
            taken: set = set()
            for turn in range(5 if offset <= 0 else 3):
                here = day == in_chair and doctor is doctors[0] and turn == 0
                # The demo patient gets two upcoming visits, so visitors have something to move or cancel.
                demo = offset in (2, 3, 5, 6) and doctor is doctors[0] and not taken and upcoming < 2
                patient = patients[0] if demo or here else rng.choice(patients if offset <= 0 else patients[1:])
                service = next(s for s in services if s["name"] == "Root canal") if here else rng.choice(common)
                minutes = service["durationMinutes"]
                options = [start for start in openings(day, minutes)
                           if not taken.intersection(lock_keys(doctor["id"], start, minutes))]
                if not options:
                    continue
                start, key = rng.choice(options), new()
                upcoming += demo
                taken.update(lock_keys(doctor["id"], start, minutes))
                past = start < now
                status = rng.choices(["completed", "no_show"], [9, 1])[0] if past else "booked"
                status = "checked_in" if here else status
                out.append({"PK": f"APPT#{key}", "SK": "META", "GSI1PK": f"{patient['PK']}#APPTS",
                            "GSI1SK": db.iso(start), "id": key, "patientId": patient["id"],
                            "patientName": patient["name"], "doctorId": doctor["id"], "serviceId": service["id"],
                            "serviceName": service["name"], "durationMinutes": minutes, "start": db.iso(start),
                            "status": status})
                out.append({"PK": f"DAY#{day}", "SK": f"{db.iso(start)}#{key}", "appointmentId": key})
                out += [{"PK": pk, "SK": sk, "appointmentId": key}
                        for pk, sk in lock_keys(doctor["id"], start, minutes)]
                if status == "completed":
                    invoice(patient, day, rng.random() < 0.8, visit_line(service))

    for back in [day for day in range(15, 90) for _ in range(2)]:
        invoice(rng.choice(patients), today - timedelta(days=back), rng.random() < 0.95, visit_line(rng.choice(common)))
    for name in ("Check-up and advice", "Digital X-ray", "Cleaning and polishing"):
        # So the demo patient always has something to try Pay now on.
        invoice(patients[0], today, False, visit_line(next(s for s in services if s["name"] == name)))
    for month in range(3):
        day = today.replace(year=today.year - (today.month <= month), month=(today.month - month - 1) % 12 + 1, day=1)
        for category, rupees in [("Rent", 25000), ("Electricity", 4200), ("Dental supplies", 9800), ("Lab fees", 6500)]:
            key = new()
            out.append({"PK": f"EXPENSES#{day:%Y-%m}", "SK": f"{day}#{key}", "id": key, "date": str(day),
                        "category": category, "amountPaise": rupees * 100})

    for i, patient in enumerate(patients):
        at, key, doctor = stamp(today - timedelta(days=20 + i)), new(), doctors[i % 2]
        out.append({"PK": patient["PK"], "SK": f"NOTE#{at}#{key}", "id": key, "authorId": doctor["id"],
                    "createdAt": at, "text": rng.choice(["Mild sensitivity in the lower left. Review in six months.",
                                                         "Filling placed, bite checked. No pain on follow-up.",
                                                         "Early gum inflammation. Cleaning advised."])})
        for tooth in rng.sample([f"{q}{n}" for q in range(1, 5) for n in range(1, 9)], 4):
            out.append({"PK": patient["PK"], "SK": f"TOOTH#{tooth}", "tooth": tooth,
                        "status": rng.choice(["filled", "decayed", "crown", "root_canal", "missing"])})
        if i % 2 == 0:
            key = new()
            out.append({"PK": patient["PK"], "SK": f"RX#{at}#{key}", "id": key, "doctorId": doctor["id"],
                        "createdAt": at, "medicines": [{"name": "Chlorhexidine mouthwash (sample)",
                                                        "dosage": "As directed by the dentist", "days": 7}]})

    for i, patient in enumerate(patients):
        for title, sample, back in [("Sample blood test report", "blood-test.pdf", 30 + i),
                                    ("Sample X-ray report", "xray.pdf", 21 + i)][:2 if i % 3 == 0 else 1]:
            key, at = new(), stamp(today - timedelta(days=back))
            out.append({"PK": patient["PK"], "SK": f"REPORT#{at}#{key}", "id": key, "title": title,
                        "createdAt": at, "sample": sample, "canOpen": True})

    demo, at = patients[0], stamp(today - timedelta(days=1), 9)
    for title, text in [("Welcome to the clinic", "Confirmations, reminders and receipts arrive here by themselves."),
                        ("Your report is ready", "Sample blood test report. Open it under My record.")]:
        key = new()
        out.append({"PK": demo["PK"], "SK": f"MSG#{at}#{key}", "id": key, "at": at, "title": title, "text": text})

    # Medicine from yesterday: one that nobody collected, which the morning work gives back, and one still to be paid.
    held = {}
    for name, count, patient, taken in [("Paracetamol 650 mg", 2, patients[3], False),
                                        ("Chlorhexidine mouthwash", 1, patients[6], True)]:
        key, i = new(), [item[0] for item in STOCK].index(name)
        price, at = STOCK[i][4] * 100 * count, db.iso(now - timedelta(hours=26))
        held[name] = count
        out.append({"PK": f"MEDICINE#{key}", "SK": "META", "GSI1PK": "MEDICINES", "GSI1SK": key, "id": key,
                    "patientId": patient["id"], "patientName": patient["name"], "status": "reserved", "createdAt": at,
                    "lines": [{"itemId": stock_ids[name], "name": name, "quantity": count,
                               "parts": [{"batch": f"A{100 + i}", "quantity": count}]}], "totalPaise": price,
                    "invoiceId": invoice(patient, today - timedelta(days=1), False, {
                        "description": f"{name} × {count}", "amountPaise": price, "medicineId": key}),
                    **({"takenAt": at} if taken else {})})

    items = []
    for i, (name, unit, quantity, level, rupees) in enumerate(STOCK):
        key, first = stock_ids[name], quantity // 3
        near, far = today + timedelta(days=12 + 9 * i), today + timedelta(days=300 + 20 * i)
        batches = [("A" + str(100 + i), first, near), ("B" + str(100 + i), quantity - first, far)]
        items.append({"PK": f"STOCK#{key}", "SK": "META", "GSI1PK": "STOCK", "GSI1SK": f"{name.lower()}#{key}",
                      "id": key, "name": name, "unit": unit, "quantity": quantity, "reserved": held.get(name, 0),
                      "reorderLevel": level, "nextExpiry": str(near), "version": 1,
                      **({"pricePaise": rupees * 100} if rupees else {})})
        out += [{"PK": f"STOCK#{key}", "SK": f"BATCH#{batch}", "batch": batch, "quantity": count,
                 "reserved": held.get(name, 0) if batch[0] == "A" else 0, "expiry": str(expiry)} for batch, count, expiry in batches]
    out += items
    for supplier, status, item in [("Sample Dental Supplies", "draft", items[2]),
                                   ("Sample Dental Supplies", "approved", items[5]),
                                   ("Demo Pharma Distributors", "received", items[0])]:
        key = new()
        out.append({"PK": f"PO#{key}", "SK": "META", "GSI1PK": "POS", "GSI1SK": key, "id": key, "supplier": supplier,
                    "status": status, "lines": [{"itemId": item["id"], "quantity": 50}]})

    for offset in range(-3, 11):
        day = today + timedelta(days=offset)
        if day.weekday() == 6:
            continue
        for i, member in enumerate(team[:7]):
            opens, closes = (10, 18) if i % 2 else (13, 21)
            out.append({"PK": member["PK"], "SK": f"SHIFT#{day}", "GSI1PK": f"ROSTER#{day}", "GSI1SK": member["id"],
                        "staffId": member["id"], "staffName": member["name"], "start": stamp(day, opens),
                        "end": stamp(day, closes)})
    for member, status, after in [(team[3], "pending", 6), (team[4], "approved", 9)]:
        key, day = new(), today + timedelta(days=after)
        out.append({"PK": member["PK"], "SK": f"LEAVE#{key}", "GSI1PK": "LEAVES", "GSI1SK": key, "id": key,
                    "staffId": member["id"], "staffName": member["name"], "from": str(day),
                    "to": str(day + timedelta(days=1)), "status": status, "reason": "Family function"})

    for title, text, people in [
        ("Dental assistant", "Chairside support, instrument care and patient comfort. Sample listing.",
         [("Asha Kulkarni", "applied"), ("Mohit Rawat", "interview")]),
        ("Front desk executive", "Greets patients, manages the queue and bills. Sample listing.",
         [("Leela Menon", "shortlisted")])]:
        job = new()
        out.append({"PK": f"JOB#{job}", "SK": "META", "GSI1PK": "JOBS", "GSI1SK": f"open#{job}", "id": job,
                    "title": title, "description": text, "status": "open"})
        for i, (name, stage) in enumerate(people):
            key = new()
            out.append({"PK": f"JOB#{job}", "SK": f"APP#{key}", "id": key, "name": name, "stage": stage,
                        "email": f"{name.split()[0].lower()}@example.com", "phone": f"+91 00000 {900 + i:05d}",
                        "summary": "Two years of clinic experience. Fictional applicant."})

    # The demo admin can try the approval on these. Real accounts wait for the owner; see roles.py.
    for name, role in [("Nisha Kapoor (sample)", "doctor"), ("Rohan Das (sample)", "staff"),
                       ("Pooja Iyer (sample)", "accountant")]:
        key = new()
        out.append({"PK": f"ROLE#{key}", "SK": "META", "GSI1PK": "ROLES", "GSI1SK": key, "id": key, "name": name,
                    "role": role, "status": "pending", "createdAt": stamp(today - timedelta(days=1), 11),
                    "sample": True})
    return out, ids


def demo_logins(ids: dict) -> list[dict]:
    cognito, pool = boto3.client("cognito-idp"), os.environ["USER_POOL_ID"]
    links = []
    for role, person in ids.items():
        name = f"demo-{role}@example.com"
        try:
            cognito.admin_create_user(UserPoolId=pool, Username=name, MessageAction="SUPPRESS", UserAttributes=[
                {"Name": "email", "Value": name}, {"Name": "email_verified", "Value": "true"}])
        except cognito.exceptions.UsernameExistsException:
            pass
        cognito.admin_set_user_password(UserPoolId=pool, Username=name, Password=os.environ["DEMO_PASSWORD"],
                                        Permanent=True)
        cognito.admin_add_user_to_group(UserPoolId=pool, Username=name, GroupName=role)
        user = cognito.admin_get_user(UserPoolId=pool, Username=name)
        sub = next(a["Value"] for a in user["UserAttributes"] if a["Name"] == "sub")
        links.append({"PK": f"USER#{sub}", "SK": "LINK", **person})
    return links


def old_accounts() -> int:
    """Deletes the accounts visitors made more than a day ago. A demo has no reason to keep an address.
    The owner's account stays."""
    pool = os.environ.get("MEMBERS_POOL_ID")
    if not pool:
        return 0
    cognito, before, old = boto3.client("cognito-idp"), db.now() - timedelta(hours=24), []
    for page in cognito.get_paginator("list_users").paginate(UserPoolId=pool, AttributesToGet=["sub"]):
        old += [user["Username"] for user in page["Users"] if user["UserCreateDate"] < before]
    owners = {user["Username"] for user in
              cognito.list_users_in_group(UserPoolId=pool, GroupName="owner", Limit=60)["Users"]} if old else set()
    old = set(old) - owners
    for name in old:
        try:
            cognito.admin_delete_user(UserPoolId=pool, Username=name)
        except cognito.exceptions.UserNotFoundException:
            pass
    return len(old)


def handler(event, context):
    today = db.today()
    fresh, ids = rows(random.Random(str(today)), today)
    fresh += demo_logins(ids)
    table = db.table()
    # Logins are kept, so a real administrator's link survives a reset. So are today's limits.
    # A visitor's own link goes: it points at a patient record that is wiped too. Signing in makes both again.
    keep = (Attr("PK").begins_with("USER#") & Attr("member").not_exists()) | Attr("PK").begins_with("COUNT#")
    scan, removed = {"ProjectionExpression": "PK, SK", "FilterExpression": ~keep}, 0
    with table.batch_writer() as batch:
        while True:
            page = table.scan(**scan)
            for key in page["Items"]:
                batch.delete_item(Key=key)
                removed += 1
            if "LastEvaluatedKey" not in page:
                break
            scan["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    with table.batch_writer() as batch:
        for item in fresh:
            batch.put_item(Item=item)
    return {"removed": removed, "written": len(fresh), "logins": len(ids), "accounts_deleted": old_accounts()}
