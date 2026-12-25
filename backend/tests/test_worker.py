"""Automation, driven by the very events the API sends."""

import json
import os
import unittest
from datetime import timedelta
from unittest import mock

import boto3

import test_api as t
from test_api import call, db

import events  # noqa: E402
import worker  # noqa: E402


class Bus:
    """Stands in for EventBridge and keeps what the API announced."""

    def __init__(self):
        self.sent = []

    def put_events(self, Entries):
        self.sent += Entries
        return {"FailedEntryCount": 0, "Entries": [{}]}


class Automation(t.Clinic):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.topic = boto3.client("sns").create_topic(Name="alerts")["TopicArn"]
        os.environ["ALERTS_TOPIC"] = cls.topic

    def setUp(self):
        self.bus = Bus()
        patch = mock.patch.object(events, "_client", self.bus)
        patch.start()
        self.addCleanup(patch.stop)

    def deliver(self, times=2):
        """Hands every event to the worker, twice, as AWS sometimes does."""
        kinds = []
        for entry in self.bus.sent:
            event = {"id": db.new_id(), "source": entry["Source"], "detail-type": entry["DetailType"],
                     "detail": json.loads(entry["Detail"])}
            for _ in range(times):
                worker.handler(event, None)
            kinds.append(entry["DetailType"])
        self.bus.sent.clear()
        return kinds

    def titles(self):
        return [m["title"] for m in self.ok(200, "patient", "GET", "/api/messages")]

    def runs(self):
        return [r["rule"] for r in self.ok(200, "admin", "GET", "/api/automations")]

    def test_a_visit_from_booking_to_receipt(self):
        visit = self.ok(201, "patient", "POST", "/api/appointments", self.free(30, ahead=2))
        path = f"/api/appointments/{visit['id']}"
        self.assertEqual(self.deliver(), ["appointment.booked"])
        self.assertEqual(self.titles().count("Your visit is booked"), 1, "two deliveries, one message")
        later = self.free(30, ahead=4)
        slots = f"/api/slots?date={later['start'][:10]}&serviceId={visit['serviceId']}&doctorId={visit['doctorId']}"
        self.ok(200, "patient", "PATCH", path, {"start": self.ok(200, None, "GET", slots)[0]["start"]})
        self.assertEqual(self.deliver(), ["appointment.moved"])
        bills = lambda: self.ok(200, "patient", "GET", "/api/invoices")  # noqa: E731
        before = len(bills())
        self.ok(200, "staff", "PATCH", path, {"status": "checked_in"})
        self.ok(200, "staff", "PATCH", path, {"status": "completed"})
        self.deliver()
        self.assertEqual(len(bills()), before + 1, "one draft bill, not two")
        bill = max(bills(), key=lambda b: b["id"])
        self.assertEqual((bill["status"], bill["lines"][0]["description"]), ("draft", visit["serviceName"]))
        self.ok(200, "staff", "POST", f"/api/invoices/{bill['id']}/payments", {"method": "cash"})
        self.assertEqual(self.deliver(), ["invoice.paid"])
        for title in ("Your visit was moved", "Thank you for your visit", "Payment received"):
            self.assertEqual(self.titles().count(title), 1, title)
        self.assertIn("Automation", [entry["actorName"] for entry in
                                     self.ok(200, "admin", "GET", f"/api/audit?date={db.today()}")])

    def test_waitlist_offers_a_freed_time_once(self):
        slot = self.free(60, ahead=6)
        visit = self.ok(201, "patient", "POST", "/api/appointments", slot)
        day = str(worker.moment(slot["start"]).astimezone(db.IST).date())
        self.ok(201, "patient", "POST", "/api/waitlist", {"date": day, "serviceId": slot["serviceId"]})
        self.ok(200, "patient", "PATCH", f"/api/appointments/{visit['id']}", {"status": "cancelled"})
        self.deliver()
        self.assertEqual(self.titles().count("A time has opened"), 1)
        self.assertEqual(db.query(f"WAIT#{day}"), [])
        self.assertIn("Waitlist", self.runs())

    def test_low_stock_drafts_one_order(self):
        item = next(i for i in self.ok(200, "staff", "GET", "/api/stock") if i["name"] == "Suture 3-0")
        use = {"kind": "use", "quantity": item["quantity"] - item["reorderLevel"]}
        self.ok(200, "staff", "POST", f"/api/stock/{item['id']}/movements", use)
        self.assertEqual(self.deliver(), ["stock.low"])
        self.ok(200, "staff", "POST", f"/api/stock/{item['id']}/movements", {"kind": "use", "quantity": 1})
        self.assertEqual(self.deliver(), [], "only crossing the level counts")
        mine = [o for o in self.ok(200, "admin", "GET", "/api/purchase-orders") if o["lines"][0]["itemId"] == item["id"]]
        self.assertEqual([(o["status"], o["lines"][0]["quantity"]) for o in mine], [("draft", item["reorderLevel"])])

    def test_morning(self):
        self.ok(202, "admin", "POST", "/api/automations/morning")
        self.assertEqual(self.deliver(), ["morning"])
        self.assertEqual(self.runs().count("Morning run"), 1)
        orders = len(self.ok(200, "admin", "GET", "/api/purchase-orders"))
        with mock.patch("boto3.client") as client:
            for key in ("a", "b"):
                worker.handler({"id": key, "source": "clinic.schedule", "detail-type": "morning",
                                "detail": {"email": True}}, None)
            client.return_value.publish.assert_called_once()
            letter = client.return_value.publish.call_args.kwargs
        self.assertIn("Visits today", letter["Message"])
        self.assertLess(len(letter["Subject"]), 100)
        self.assertNotIn("@", letter["Message"])
        self.assertEqual(len(self.ok(200, "admin", "GET", "/api/purchase-orders")), orders, "ordered once a day")
        tomorrow = [db.get(f"APPT#{r['appointmentId']}") for r in db.query(f"DAY#{db.today() + timedelta(days=1)}")]
        for visit in tomorrow:
            got = [m for m in db.query(f"PATIENT#{visit['patientId']}", "MSG#") if m["title"] == "See you tomorrow"
                   and worker.spoken(worker.moment(visit["start"])) in m["text"]]
            self.assertEqual(len(got), int(visit["status"] == "booked"))
        with mock.patch.object(t.main.automation, "RUNS_PER_DAY", 1):
            self.ok(429, "admin", "POST", "/api/automations/morning")

    def test_other_events(self):
        job = self.ok(200, None, "GET", "/api/jobs")[0]["id"]
        self.ok(202, None, "POST", f"/api/jobs/{job}/applications", {
            "name": "Secret Name", "email": "v@example.org", "phone": "+919876543210", "summary": "Hello"})
        self.assertEqual(self.deliver(), ["job.applied"])
        self.assertNotIn("Secret Name", json.dumps(self.ok(200, "staff", "GET", "/api/automations")))
        for kind, detail in (("unknown", {}), ("appointment.booked", {"appointmentId": "0" * 26}),
                             ("invoice.paid", {"invoiceId": "0" * 26}), ("stock.low", {"itemId": "0" * 26})):
            with mock.patch("builtins.print"):
                worker.handler({"id": "x", "detail-type": kind, "detail": detail}, None)

    def test_a_failure_never_blocks_a_booking(self):
        with mock.patch.object(self.bus, "put_events", side_effect=RuntimeError("down")), mock.patch("builtins.print"):
            self.ok(201, "patient", "POST", "/api/appointments", self.free(30, ahead=9))
        visit = self.ok(201, "patient", "POST", "/api/appointments", self.free(30, ahead=9))
        # A real database error is raised, so AWS tries again and finally reports it.
        with mock.patch.object(db, "write", side_effect=db.Conflict()), self.assertRaises(db.Conflict):
            worker.handler({"id": "retry", "detail-type": "appointment.booked",
                            "detail": {"appointmentId": visit["id"]}}, None)


if __name__ == "__main__":
    unittest.main()
