"""Pay now: what must happen after a payment, and every way to get a bill paid without one."""

import unittest
from datetime import timedelta
from unittest import mock

import test_api as t
from test_api import call, db

import payments  # noqa: E402
import worker  # noqa: E402


class Payments(t.Clinic):
    def setUp(self):
        self.told = []
        patch = mock.patch.object(payments, "announce", lambda kind, **detail: self.told.append((kind, detail)))
        patch.start()
        self.addCleanup(patch.stop)

    def bill(self, paise=50000, patient=None):
        return self.ok(201, "staff", "POST", "/api/invoices", {
            "patientId": patient or self.me["patient"]["patientId"],
            "lines": [{"description": "Test treatment", "amountPaise": paise}]})["id"]

    def start(self, bill, status=201):
        return self.ok(status, "patient", "POST", f"/api/invoices/{bill}/online-payments")

    def decide(self, bill, payment, status=200, code=None, **body):
        return self.ok(status, "patient", "POST", f"/api/invoices/{bill}/online-payments/{payment['id']}/decision",
                       {"approve": True, "method": "upi", "code": code or payment["demoCode"], **body})

    def wrong(self, payment):
        return f"{(int(payment['demoCode']) + 1) % 1_000_000:06}"

    def find(self, bill):
        return next(i for i in self.ok(200, "patient", "GET", "/api/invoices") if i["id"] == bill)

    def income(self):
        return self.ok(200, "admin", "GET", f"/api/reports/finance?month={db.today():%Y-%m}")

    def audit(self, bill, action):
        return [e for e in self.ok(200, "admin", "GET", f"/api/audit?date={db.today()}")
                if e["target"] == bill and e["action"] == action]

    def test_pay_now_updates_everything(self):
        for method in ("upi", "card", "netbanking"):
            bill, before = self.bill(), self.income()
            payment = self.start(bill)
            self.assertEqual((payment["amountPaise"], payment["status"]), (50000, "waiting"))
            self.assertEqual(self.find(bill)["status"], "draft", "starting is not paying")
            self.assertEqual(self.income(), before)
            done = self.decide(bill, payment, method=method)
            self.assertEqual(done["status"], "paid")
            paid = self.find(bill)
            self.assertEqual((paid["status"], paid["method"], paid["reference"]),
                             ("paid", f"online_{method}_demo", done["reference"]))
            self.assertTrue(paid["paidAt"])
            after = self.income()
            self.assertEqual(after["revenuePaise"], before["revenuePaise"] + 50000)
            self.assertEqual(after["profitPaise"], before["profitPaise"] + 50000)
            self.assertEqual(after["outstandingPaise"], before["outstandingPaise"] - 50000)
            self.assertEqual(self.audit(bill, "invoice.paid.online")[0]["actorName"], self.me["patient"]["name"])
            self.assertEqual(self.told.pop(), ("invoice.paid", {"invoiceId": bill}))
            # The same request again changes nothing.
            self.assertEqual(self.decide(bill, payment)["status"], "paid")
            self.assertEqual((self.income(), self.told), (after, []))
            self.assertEqual(len(self.audit(bill, "invoice.paid.online")), 1)
            self.start(bill, 409)
        for _ in range(2):
            worker.handler({"id": "event-1", "detail-type": "invoice.paid", "detail": {"invoiceId": bill}}, None)
        messages = self.ok(200, "patient", "GET", "/api/messages")
        self.assertEqual(sum("paid online (demo)" in m["text"] for m in messages), 1)
        self.assertTrue(any("paid online (demo)" in r["text"] for r in self.ok(200, "admin", "GET", "/api/automations")))

    def test_declined_and_tried_again(self):
        bill = self.bill()
        payment = self.start(bill)
        self.assertEqual(self.decide(bill, payment, approve=False)["status"], "failed")
        self.decide(bill, payment, 409)
        self.assertEqual((self.find(bill)["status"], self.told), ("draft", []))
        self.assertEqual(len(self.audit(bill, "invoice.payment.declined")), 1)
        self.assertEqual(self.decide(bill, self.start(bill))["status"], "paid")

    def test_guessing_the_code(self):
        bill = self.bill()
        payment = self.start(bill)
        self.assertIn("2 more times", self.decide(bill, payment, 400, self.wrong(payment))["message"])
        self.assertIn("1 more time.", self.decide(bill, payment, 400, self.wrong(payment))["message"])
        self.assertEqual(self.decide(bill, payment, 200, self.wrong(payment))["status"], "failed")
        self.decide(bill, payment, 409)  # Now even the right one is too late.
        late = self.start(bill)
        with mock.patch.object(db, "now", return_value=db.now() + timedelta(minutes=11)):
            self.decide(bill, late, 409)
        self.ok(400, "patient", "POST", f"/api/invoices/{bill}/online-payments/{late['id']}/decision",
                {"approve": True, "method": "upi"})
        self.assertEqual(self.find(bill)["status"], "draft")

    def test_attacks(self):
        cheap, dear = self.bill(100), self.bill(900000)
        small = self.start(cheap)
        self.decide(dear, small, 404)  # A payment of one rupee, offered for another bill.
        big = self.start(dear)
        for extra in ({"amountPaise": 100}, {"status": "paid"}, {"cardNumber": "4111111111111111"}, {"upiId": "a@b"},
                      {"method": "cash"}, {"code": "12345"}):
            self.ok(400, "patient", "POST", f"/api/invoices/{dear}/online-payments/{big['id']}/decision",
                    {"approve": True, "method": "upi", "code": big["demoCode"], **extra})
        answer = call("POST", f"/api/invoices/{dear}/online-payments", {"amountPaise": 100}, self.tokens["patient"])[1]
        self.assertEqual(answer["amountPaise"], 900000)
        self.decide(dear, {"id": "0" * 26, "demoCode": "000000"}, 404)
        self.assertEqual((self.find(dear)["status"], self.told), ("draft", []))

    def test_only_your_own_bill(self):
        other = next(p["id"] for p in self.ok(200, "staff", "GET", "/api/patients")
                     if p["id"] != self.me["patient"]["patientId"])
        bill = self.bill(patient=other)
        self.start(bill, 404)
        self.start("0" * 26, 404)
        self.start(self.bill(0), 400)
        for role in ("staff", "accountant", "doctor", "admin"):
            self.ok(403, role, "POST", f"/api/invoices/{bill}/online-payments")

    def test_the_desk_takes_the_money_at_the_same_time(self):
        desk = lambda bill: self.ok(200, "staff", "POST", f"/api/invoices/{bill}/payments", {"method": "cash"})  # noqa: E731
        bill, before = self.bill(), self.income()["revenuePaise"]
        payment, second = self.start(bill), self.start(bill)
        self.assertTrue(desk(bill)["paidAt"])
        self.decide(bill, payment, 409)
        self.decide(bill, second, 409)
        # Between reading the bill and writing it.
        bill, real = self.bill(), db.write
        payment = self.start(bill)

        def slow(*actions):
            real(db.update(f"INVOICE#{bill}", status="paid", method="cash"))
            return real(*actions)
        with mock.patch.object(db, "write", slow):
            self.decide(bill, payment, 409)
        self.assertEqual(self.find(bill)["method"], "cash")
        self.assertEqual(self.income()["revenuePaise"], before + 100000, "each bill counted once")
        self.assertEqual(self.told, [])


if __name__ == "__main__":
    unittest.main()
