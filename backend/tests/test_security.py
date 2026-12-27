"""Attacks and accidents that phase 9 tried. Each one stays here, so it can never work again."""

import base64
import json
import os
import unittest
from collections import defaultdict
from unittest import mock

import auth
import db
import limits
import tools
from test_api import Clinic, call


def part(value) -> str:
    return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")


class Security(Clinic):
    def setUp(self):
        limits._full.clear()

    def test_forged_tokens_are_refused(self):
        header, body, signature = self.tokens["patient"].split(".")
        kid = json.loads(base64.urlsafe_b64decode(header + "=="))["kid"]
        claims = json.loads(base64.urlsafe_b64decode(body + "=="))
        admin = part({**claims, "cognito:groups": ["admin"]})
        forged = {
            "role changed": f"{header}.{admin}.{signature}",
            "no signature": f"{part({'alg': 'none', 'kid': kid})}.{admin}.",
            "public key used as a password": f"{part({'alg': 'HS256', 'kid': kid})}.{admin}.{signature}",
            "no key named": f"{part({'alg': 'RS256'})}.{admin}.{signature}",
            "strange key name": f"{part({'alg': 'RS256', 'kid': ['x']})}.{admin}.{signature}",
            "nonsense": "...", "not text": "é.é.é"}
        with mock.patch.object(auth, "_fetched", defaultdict(lambda: float("inf"))):  # No new keys from the network.
            for name, token in forged.items():
                self.assertEqual(call("GET", "/api/audit?date=2026-01-01", token=token)[0], 401, name)

    def test_the_edges_of_the_calendar(self):
        """Year 9999 used to end in a server error, which also sent an alarm email."""
        slot, person = self.free(), self.ok(200, "admin", "GET", "/api/staff")[0]["id"]
        for when in ("9999-12-31T23:59:59Z", "0001-01-01T00:00:00+14:00"):
            self.ok(400, "patient", "POST", "/api/appointments", {**slot, "start": when})
            self.ok(400, "admin", "POST", "/api/shifts", {"staffId": person, "start": when, "end": when})
            user = auth.User("x", "x", ("patient",), self.me["patient"]["patientId"])
            doctor = self.ok(200, None, "GET", "/api/doctors")[0]["name"]
            self.assertIn("error", tools.use(user, "propose_visit", {
                "treatment": "Consultation", "dentist": doctor, "start": when}))

    def test_only_plain_digits_are_a_phone_number(self):
        person = {"name": "A", "phone": "+919" + "\u0967" * 9, "dateOfBirth": "2000-01-01"}
        self.ok(400, "staff", "POST", "/api/patients", person)

    def test_nobody_can_write_on_the_public_website(self):
        job = self.ok(201, "admin", "POST", "/api/jobs", {"title": "Rude words", "description": "x"})["id"]
        self.assertNotIn("Rude words", json.dumps(self.ok(200, None, "GET", "/api/jobs")))
        self.assertNotIn("Rude words", json.dumps(self.ok(200, "patient", "GET", "/api/jobs")))
        self.assertIn("Rude words", json.dumps(self.ok(200, "admin", "GET", "/api/jobs")))
        self.ok(404, None, "POST", f"/api/jobs/{job}/applications", {
            "name": "A", "email": "a@example.com", "phone": "+919876543210", "summary": "x"})

    def test_one_visitor_cannot_use_up_the_demo(self):
        def contact(source):
            return call("POST", "/api/contact", {"name": "A", "email": "a@example.com", "message": "Hi"},
                        source=source)[0]
        with mock.patch.object(limits, "CHANGES_PER_DAY", 3):
            # One home with IPv6 has many addresses, and still one share.
            self.assertEqual([contact(f"2001:db8:1:1::{i}") for i in range(5)], [202, 202, 202, 429, 429])
            self.assertEqual(contact("2001:db8:1:2::1"), 202)
            self.assertEqual(contact("198.51.100.7"), 202)
            with mock.patch.object(db, "count_today") as counted:
                self.assertEqual(contact("2001:db8:1:1::9"), 429)
                counted.assert_not_called()
            self.assertEqual(call("GET", "/api/services", source="2001:db8:1:1::1")[0], 200)

    def test_addresses_are_never_stored(self):
        call("POST", "/api/contact", {"name": "A", "email": "a@example.com", "message": "Hi"}, source="198.51.100.77")
        saved = json.dumps(db.table().scan()["Items"], default=str)
        self.assertIn("CHANGES#", saved)
        self.assertNotIn("198.51.100.77", saved)

    def test_todays_limits_survive_the_reset(self):
        import seed
        db.count_today("messages", 150)
        seed.handler({}, None)
        self.assertTrue(db.get(f"COUNT#{db.today()}", "MESSAGES"))

    def test_answers_never_carry_secrets(self):
        answers = json.dumps([self.ok(200, role, "GET", f"/api/{path}") for role, path in (
            ("admin", "staff"), ("admin", "patients"), ("admin", "jobs"), (None, "doctors"), ("admin", "me"))])
        for secret in (os.environ["DEMO_PASSWORD"], "\"PK\"", "GSI1", "CONTACT#"):
            self.assertNotIn(secret, answers)


if __name__ == "__main__":
    unittest.main()
