"""Stock that moves by itself: supplies with a visit, medicine with a payment, and goods that arrive."""

import json
import unittest
from datetime import timedelta
from unittest import mock

import test_api as t
from test_api import db
from test_worker import Bus

import events  # noqa: E402
import medicine  # noqa: E402
import seed  # noqa: E402
import stock  # noqa: E402
import worker  # noqa: E402


class Stock(t.Clinic):
    def setUp(self):
        self.bus = Bus()
        patch = mock.patch.object(events, "_client", self.bus)
        patch.start()
        self.addCleanup(patch.stop)

    def deliver(self):
        """Every event twice, as AWS sometimes does."""
        while self.bus.sent:
            entry = self.bus.sent.pop(0)
            event = {"id": db.new_id(), "detail-type": entry["DetailType"], "detail": json.loads(entry["Detail"])}
            for _ in range(2):
                worker.handler(event, None)

    def item(self, name):
        found = next(i for i in self.ok(200, "admin", "GET", "/api/stock") if i["name"] == name)
        rows = db.query(f"STOCK#{found['id']}", "BATCH#", fresh=True)
        for field in ("quantity", "reserved"):
            self.assertEqual(found[field], sum(int(r.get(field, 0)) for r in rows), f"{name}: batches and total agree")
        self.assertTrue(all(0 <= int(r.get("reserved", 0)) <= r["quantity"] for r in rows), name)
        return found

    def counts(self, name):
        found = self.item(name)
        return found["quantity"], found["reserved"]

    def runs(self, rule):
        return [r["text"] for r in self.ok(200, "admin", "GET", "/api/automations") if r["rule"] == rule]

    def patient(self):
        """A new one each time, so no test meets the bills of another."""
        return self.ok(201, "staff", "POST", "/api/patients", {
            "name": "Stock Test", "phone": "+919876543210", "dateOfBirth": "1990-01-01"})["id"]

    def bills(self, patient):
        return [db.get(f"INVOICE#{row['invoiceId']}") for row in db.query(f"PATIENT#{patient}", "INV#")]

    def give(self, patient, name="Amoxicillin 500 mg", quantity=2, status=201, **more):
        return self.ok(status, "doctor", "POST", f"/api/patients/{patient}/prescriptions", {"medicines": [{
            "name": "Anything", "dosage": "Twice a day", "days": 3, "stockItemId": self.item(name)["id"],
            "quantity": quantity, **more}]})

    def waiting(self, patient):
        """What the front desk sees of this patient's medicine."""
        mine = {r["id"] for r in db.query("MEDICINES", index=True) if r["patientId"] == patient}
        return [m for m in self.ok(200, "staff", "GET", "/api/medicines") if m["id"] in mine]

    def pay(self, bill):
        self.ok(200, "staff", "POST", f"/api/invoices/{bill}/payments", {"method": "cash"})
        self.deliver()

    def complete(self, service):
        found = next(s for s in self.ok(200, None, "GET", "/api/services") if s["name"] == service)
        for ahead in range(1, 40):
            day = db.today() + timedelta(days=ahead)
            slots = self.ok(200, None, "GET", f"/api/slots?date={day}&serviceId={found['id']}")
            if slots:
                break
        patient = self.patient()
        visit = self.ok(201, "staff", "POST", "/api/appointments", {
            **slots[0], "serviceId": found["id"], "patientId": patient})["id"]
        for status in ("checked_in", "completed"):
            self.ok(200, "staff", "PATCH", f"/api/appointments/{visit}", {"status": status})
        self.deliver()
        return patient

    def test_a_completed_visit_uses_its_supplies_once(self):
        names = ("Lidocaine 2% cartridge", "Nitrile gloves", "Surgical masks", "Gutta-percha points")
        before = {name: self.item(name)["quantity"] for name in names}
        patient = self.complete("Root canal")
        self.assertEqual([before[name] - self.item(name)["quantity"] for name in names], [2, 2, 2, 4])
        self.assertEqual(len(self.bills(patient)), 1)
        # The demo starts just above the reorder level, so this one visit also drafts the order.
        points = self.item("Gutta-percha points")
        orders = [o for o in self.ok(200, "staff", "GET", "/api/purchase-orders")
                  if o["lines"][0]["itemId"] == points["id"]]
        self.assertEqual([(o["status"], o["lines"][0]["quantity"]) for o in orders], [("draft", 32)])
        self.assertIn("4 × Gutta-percha points", self.runs("Treatment supplies")[0])

        path = f"/api/purchase-orders/{orders[0]['id']}"
        goods = {"batch": "NEW-1", "expiry": str(db.today() + timedelta(days=400))}
        self.ok(409, "staff", "POST", f"{path}/receipt", goods)  # Not approved yet.
        self.ok(200, "admin", "POST", f"{path}/approval")
        self.ok(400, "staff", "POST", f"{path}/receipt", {**goods, "expiry": str(db.today())})
        self.assertEqual(self.ok(200, "staff", "POST", f"{path}/receipt", goods)["status"], "received")
        self.ok(409, "staff", "POST", f"{path}/receipt", goods)
        self.deliver()
        self.assertEqual(self.item("Gutta-percha points")["quantity"], points["quantity"] + 32)
        self.assertEqual(len(self.runs("Stock arrived")), 1)

    def test_an_empty_shelf_never_stops_a_visit(self):
        item = self.item("Suture 3-0")
        left = item["quantity"] - item["reserved"]
        self.ok(200, "staff", "POST", f"/api/stock/{item['id']}/movements", {"kind": "write_off", "quantity": left})
        patient = self.complete("Tooth removal")
        self.assertEqual((self.item("Suture 3-0")["quantity"], len(self.bills(patient))), (0, 1))
        self.assertIn("1 × Suture 3-0", self.runs("Stock warning")[0])

    def test_medicine_is_reserved_then_sold(self):
        patient, (quantity, held) = self.patient(), self.counts("Amoxicillin 500 mg")
        written = self.give(patient)
        self.assertEqual(written["medicines"][0]["name"], "Amoxicillin 500 mg", "the stock list has the last word")
        self.deliver()
        self.assertEqual(self.counts("Amoxicillin 500 mg"), (quantity, held + 2))
        bill, = self.bills(patient)
        self.assertEqual((bill["lines"][0]["description"], bill["totalPaise"]), ("Amoxicillin 500 mg × 2", 18000))
        order, = self.waiting(patient)
        self.assertEqual((order["status"], order["takenAt"], order["totalPaise"]), ("reserved", None, 18000))
        self.assertNotIn("dosage", json.dumps(order), "the desk does not see the prescription")

        self.pay(bill["id"])
        self.assertEqual(self.counts("Amoxicillin 500 mg"), (quantity - 2, held))
        self.assertEqual(self.waiting(patient)[0]["status"], "sold")
        path = f"/api/medicines/{order['id']}"
        self.ok(409, "staff", "POST", f"{path}/cancellation")  # It is theirs now.
        self.ok(200, "staff", "POST", f"{path}/handover")
        self.ok(409, "staff", "POST", f"{path}/handover")
        self.assertEqual(self.waiting(patient), [])
        titles = [m["title"] for m in db.query(f"PATIENT#{patient}", "MSG#")]
        self.assertEqual(sorted(titles), ["Payment received", "Your medicine is ready"])

    def test_only_prescribed_medicine_changes_nothing(self):
        patient, before = self.patient(), self.counts("Amoxicillin 500 mg")
        self.ok(201, "doctor", "POST", f"/api/patients/{patient}/prescriptions", {
            "medicines": [{"name": "Amoxicillin 500 mg", "dosage": "Twice a day", "days": 3}]})
        self.deliver()
        self.assertEqual((self.counts("Amoxicillin 500 mg"), self.bills(patient), self.waiting(patient)),
                         (before, [], []))

    def test_medicine_joins_an_open_bill_and_leaves_it_again(self):
        patient, before = self.patient(), self.counts("Amoxicillin 500 mg")
        bill = self.ok(201, "staff", "POST", "/api/invoices", {
            "patientId": patient, "lines": [{"description": "Cleaning", "amountPaise": 100000}]})
        self.give(patient)
        self.assertEqual([b["totalPaise"] for b in self.bills(patient)], [118000])
        order = self.waiting(patient)[0]["id"]
        self.ok(200, "staff", "POST", f"/api/medicines/{order}/cancellation")
        self.ok(409, "staff", "POST", f"/api/medicines/{order}/cancellation")
        self.deliver()
        after, = self.bills(patient)
        self.assertEqual((after["id"], after["totalPaise"], len(after["lines"])), (bill["id"], 100000, 1))
        self.assertEqual((self.counts("Amoxicillin 500 mg"), self.waiting(patient)), (before, []))
        # A bill that held nothing else goes away.
        other = self.patient()
        self.give(other)
        self.ok(200, "staff", "POST", f"/api/medicines/{self.waiting(other)[0]['id']}/cancellation")
        self.assertEqual((self.bills(other), self.counts("Amoxicillin 500 mg")), ([], before))

    def test_the_morning_gives_back_what_nobody_collected(self):
        waits, took, paid = self.patient(), self.patient(), self.patient()
        before = self.counts("Paracetamol 650 mg")
        for patient in (waits, took, paid):
            self.give(patient, "Paracetamol 650 mg", 1)
        self.ok(200, "staff", "POST", f"/api/medicines/{self.waiting(took)[0]['id']}/handover")
        self.ok(200, "staff", "POST", f"/api/invoices/{self.bills(paid)[0]['id']}/payments", {"method": "cash"})
        self.bus.sent.clear()  # The news of this payment is lost.
        self.assertEqual(worker.uncollected() >= 1, True, "the demo starts with one from yesterday")
        self.assertEqual([len(self.waiting(p)) for p in (waits, took, paid)], [1, 1, 1], "24 hours are not over")
        with mock.patch.object(db, "now", lambda now=db.now(): now + timedelta(hours=25)):
            worker.uncollected()
        self.assertEqual((self.waiting(waits), self.bills(waits)), ([], []))
        self.assertEqual(self.waiting(took)[0]["status"], "reserved", "it is not on the shelf, so it stays on the list")
        self.assertEqual(self.waiting(paid)[0]["status"], "sold", "a lost event is made good")
        # One was sold, one is in the patient's hands but unpaid, and the seed's two went back.
        self.assertEqual(self.counts("Paracetamol 650 mg"), (before[0] - 1, before[1] - 2 + 1))
        self.pay(self.bills(took)[0]["id"])
        self.assertEqual((self.counts("Paracetamol 650 mg"), self.waiting(took)), ((before[0] - 2, before[1] - 2), []))

    def test_someone_deletes_their_account(self):
        keeps, took, before = self.patient(), self.patient(), self.counts("Amoxicillin 500 mg")
        for patient in (keeps, took):
            self.give(patient, quantity=1)
        self.ok(200, "staff", "POST", f"/api/medicines/{self.waiting(took)[0]['id']}/handover")
        for patient in (keeps, took):
            medicine.forget(patient, "test")
            self.assertEqual([r for r in db.query("MEDICINES", index=True) if r["patientId"] == patient], [])
        self.assertEqual(self.counts("Amoxicillin 500 mg"), (before[0] - 1, before[1]), "what was taken is gone")

    def test_what_is_refused(self):
        patient, item = self.patient(), self.item("Ibuprofen 400 mg")
        free = item["quantity"] - item["reserved"]
        self.give(patient, "Nitrile gloves", status=400)  # Not for sale.
        self.give(patient, "Ibuprofen 400 mg", 21, status=400)
        self.give(patient, "Ibuprofen 400 mg", free + 1, status=409)
        self.give(patient, "Ibuprofen 400 mg", 1, status=400, amountPaise=1)
        self.give(patient, "Ibuprofen 400 mg", None, status=400)
        medicines = [{"name": "x", "dosage": "x", "days": 1, "stockItemId": item["id"], "quantity": 1}] * 2
        self.ok(400, "doctor", "POST", f"/api/patients/{patient}/prescriptions", {"medicines": medicines})
        self.assertEqual((self.bills(patient), self.counts("Ibuprofen 400 mg")), ([], (free, item["reserved"])))
        # Reserved units cannot be used up or thrown away by hand.
        self.give(patient, "Ibuprofen 400 mg", 3)
        path = f"/api/stock/{item['id']}/movements"
        for kind in ("use", "write_off"):
            self.ok(409, "staff", "POST", path, {"kind": kind, "quantity": free - 2})
        for role in ("patient", "doctor", "accountant"):
            self.ok(403, role, "GET", "/api/medicines")
        self.ok(404, "staff", "POST", f"/api/medicines/{'0' * 26}/handover")

    def test_expired_stock_can_only_be_thrown_away(self):
        item = self.item("Alginate")
        path = f"/api/stock/{item['id']}/movements"
        old = str(db.today() - timedelta(days=1))
        self.ok(200, "staff", "POST", path, {"kind": "receive", "quantity": 3, "batch": "OLD", "expiry": old})
        self.assertEqual(stock.Shelf(item["id"]).usable(), item["quantity"])
        self.ok(409, "staff", "POST", path, {"kind": "use", "quantity": 1, "batch": "OLD"})
        self.ok(200, "staff", "POST", path, {"kind": "write_off", "quantity": 3, "batch": "OLD"})

    def test_two_people_at_the_same_moment(self):
        item = self.item("Fluoride varnish")
        one, two = stock.Shelf(item["id"]), stock.Shelf(item["id"])
        one.take(1)
        two.take(1)
        db.write(*one.save())
        with self.assertRaises(db.Conflict):
            db.write(*two.save())
        # A payment and a cancellation: whichever comes first wins, and the other changes nothing.
        patient = self.patient()
        self.give(patient)
        record = db.get(f"MEDICINE#{self.waiting(patient)[0]['id']}")
        stale = medicine.release(record, medicine.bill_of(record), "test")
        self.pay(record["invoiceId"])
        with self.assertRaises(db.Conflict):
            db.write(*stale)
        # The worker reads again instead of giving up.
        tries = mock.Mock(side_effect=[db.Conflict(), db.Conflict(), "done"])
        with mock.patch.object(worker.time, "sleep"):
            self.assertEqual(worker.patiently(tries), "done")

    def test_the_demo_starts_consistent(self):
        names = {name for name, *_ in seed.STOCK}
        used = {item for supplies in (seed.ALWAYS, *seed.SUPPLIES.values()) for item in supplies}
        self.assertLessEqual(used, names)
        self.assertLessEqual(set(seed.SUPPLIES), {name for name, *_ in seed.SERVICES})
        for role in ("staff", "doctor", "admin"):
            self.assertEqual(len(self.ok(200, role, "GET", "/api/treatment-supplies")), len(seed.SERVICES))
        for name in names:
            self.item(name)
        self.assertNotIn("supplies", self.ok(200, None, "GET", "/api/services")[0])


if __name__ == "__main__":
    unittest.main()
