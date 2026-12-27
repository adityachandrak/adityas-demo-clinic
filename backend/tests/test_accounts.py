"""Visitors' own accounts: the normal way in, and the ways in that must not exist."""

import json
import os
import unittest
from datetime import timedelta
from unittest import mock

from test_api import Clinic, Members, call  # First: it puts the app on the path.

import accounts
import assistant
import auth
import db
import limits
import seed

GOOD = "Correct-horse-9"


class Accounts(Clinic):
    visitors = 0

    def setUp(self):
        # Each test is another visitor, with their own share of emails.
        Accounts.visitors += 1
        self.source = f"198.51.100.{self.visitors}"
        limits._full.clear()
        accounts._client.sent.clear()
        for day in (db.today(), (db.now() - timedelta(hours=9)).date()):
            db.table().delete_item(Key={"PK": f"COUNT#{day}", "SK": "EMAILS"})

    def post(self, status, path, source="", **body):
        got, answer = call("POST", f"/api/{path}", body, source=source or self.source)
        self.assertEqual(got, status, (path, answer))
        return answer

    def join(self, name):
        """Signs up, confirms and signs in. Returns the token."""
        email = f"{name}@example.com"
        self.post(202, "accounts", name=f"Real {name}", email=email, password=GOOD)
        self.post(204, "accounts/confirmation", email=email, code=Members.CODE)
        return self.post(201, "sessions", email=email, password=GOOD)["token"]

    def test_a_visitor_makes_an_account_and_uses_it(self):
        token = self.join("asha")
        status, me = call("GET", "/api/me", token=token)
        self.assertEqual((status, me["roles"]), (200, ["patient"]))
        bills = call("GET", "/api/invoices", token=token)[1]
        self.assertEqual([line["description"] for bill in bills for line in bill["lines"]],
                         ["Check-up and advice (sample)"])
        self.assertEqual([m["title"] for m in call("GET", "/api/messages", token=token)[1]], ["Welcome to the clinic"])
        slot = self.free()
        self.assertEqual(call("POST", "/api/appointments", slot, token)[0], 201)
        self.assertEqual(len(call("GET", "/api/appointments", token=token)[1]), 1)
        # A second sign-in finds the same record and adds no second bill.
        again = self.post(201, "sessions", email="ASHA@example.com", password=GOOD)["token"]
        self.assertEqual(call("GET", "/api/me", token=again)[1]["patientId"], me["patientId"])
        self.assertEqual(len(call("GET", "/api/invoices", token=again)[1]), 1)

    def test_no_code_no_account(self):
        self.post(202, "accounts", name="B", email="binu@example.com", password=GOOD)
        self.post(409, "sessions", email="binu@example.com", password=GOOD)
        self.post(400, "accounts/confirmation", email="binu@example.com", code="000000")
        self.post(400, "accounts/confirmation", email="nobody@example.com", code=Members.CODE)
        self.post(409, "sessions", email="binu@example.com", password=GOOD)
        self.post(202, "accounts/codes", email="binu@example.com")
        self.assertEqual(accounts._client.sent, ["binu@example.com"] * 2)

    def test_what_is_typed_wrong(self):
        # More tries than emails in a visitor's share: a refused password must not use one up.
        for bad in ("short", "alllowercase123", "ALLCAPITALS123", "NoDigitsHereAtAll", "x" * 100, "", "A1" * 6):
            self.post(400, "accounts", name="C", email="c@example.com", password=bad)
        for email in ("c", "c@example", "c@exa mple.com", "\u0915@example.com", "a@b.com\nBcc: x@example.com"):
            self.post(400, "accounts", name="C", email=email, password=GOOD)
        for code in ("12345", "1234567", "\u0967\u0968\u0969\u096a\u096b\u096c"):
            self.post(400, "accounts/confirmation", email="c@example.com", code=code)
        self.post(400, "accounts", name="C", email="c@example.com", password=GOOD, role="admin")
        self.assertEqual(accounts._client.sent, [])

    def test_strangers_learn_nothing_about_an_address(self):
        self.join("deepa")
        same = self.post(202, "accounts", name="X", email="deepa@example.com", password="Another-pass-1")
        self.assertEqual(same, self.post(202, "accounts", name="X", email="fresh@example.com", password=GOOD))
        self.post(202, "accounts/codes", email="deepa@example.com")
        self.post(202, "accounts/codes", email="unknown@example.com")
        wrong = self.post(401, "sessions", email="deepa@example.com", password="Another-pass-1")
        self.assertEqual(wrong, self.post(401, "sessions", email="unknown@example.com", password=GOOD))
        self.assertNotIn("secret", json.dumps(wrong))

    def test_a_stranger_cannot_wait_inside_an_address(self):
        """Someone signs up with your address first. Once you confirm it, only your own password works."""
        self.post(202, "accounts", name="Thief", email="esha@example.com", password="Thief-password-1")
        self.post(202, "accounts", name="Esha", email="esha@example.com", password=GOOD)
        self.post(204, "accounts/confirmation", email="esha@example.com", code=Members.CODE)
        self.post(401, "sessions", email="esha@example.com", password="Thief-password-1")
        self.post(201, "sessions", email="esha@example.com", password=GOOD)

    def test_an_account_is_only_ever_a_patient(self):
        token = self.join("farid")
        other = self.me["patient"]["patientId"]
        for path in ("patients", "stock", "audit?date=2026-01-01", "expenses", "staff"):
            self.assertEqual(call("GET", f"/api/{path}", token=token)[0], 403, path)
        for path in (f"patients/{other}", f"patients/{other}/record"):
            self.assertEqual(call("GET", f"/api/{path}", token=token)[0], 404, path)
        # Even a group inside the login does not help: roles count only on the demo logins' side.
        real = auth.read_token
        with mock.patch.object(auth, "read_token", lambda t: {**real(t), "cognito:groups": ["admin"]}):
            self.assertEqual(call("GET", "/api/audit?date=2026-01-01", token=token)[0], 403)

    def test_a_login_opens_only_its_own_door(self):
        token = self.join("gita")
        with mock.patch.dict(os.environ, {"MEMBERS_CLIENT_ID": "other"}):
            self.assertEqual(call("GET", "/api/me", token=token)[0], 401)
        with mock.patch.dict(os.environ, {"MEMBERS_POOL_ID": ""}):
            self.assertEqual(call("GET", "/api/me", token=token)[0], 401)
            self.assertEqual(call("GET", "/api/me", token=self.tokens["admin"])[0], 200)

    def test_real_names_and_addresses_stay_out_of_the_clinic(self):
        token, real = self.join("harini"), auth.read_token
        with mock.patch.object(auth, "read_token", lambda t: {**real(t), "name": "Real harini"}):
            self.assertEqual(call("GET", "/api/me", token=token)[1]["name"], "Real harini")
            user = auth.signed_in(token)
        self.assertRegex(user.name, "^Visitor [0-9A-Z]{4}$")
        self.assertNotIn("harini", assistant.instructions(user, ""))
        self.assertNotIn("harini", json.dumps(db.table().scan()["Items"], default=str).lower())
        seen = json.dumps(self.ok(200, "admin", "GET", "/api/patients"))
        self.assertIn(user.name, seen)

    def test_emails_run_out_politely(self):
        for i in range(accounts.EMAILS_PER_VISITOR):
            self.post(202, "accounts/codes", "203.0.113.71", email=f"n{i}@example.com")
        self.assertIn("demo logins", self.post(429, "accounts/codes", "203.0.113.71", email="n@example.com")["message"])
        with mock.patch.object(accounts, "EMAILS_PER_DAY", 6):
            self.post(202, "accounts/codes", "203.0.113.72", email="n@example.com")
            self.post(429, "accounts", "203.0.113.73", name="N", email="n@example.com", password=GOOD)
        self.assertEqual(accounts._client.sent, [])

    def test_the_nightly_reset_forgets_visitors(self):
        old = self.join("indu")
        seed.handler({}, None)
        # Younger than a day: the account stays, its old record is gone, and signing in makes a new one.
        self.assertEqual(call("GET", "/api/me", token=old)[0], 401)
        token = self.post(201, "sessions", email="indu@example.com", password=GOOD)["token"]
        self.assertEqual(len(call("GET", "/api/invoices", token=token)[1]), 1)
        with mock.patch.object(db, "now", lambda now=db.now(): now + timedelta(hours=25)):
            self.assertGreaterEqual(seed.old_accounts(), 1)
        self.post(401, "sessions", email="indu@example.com", password=GOOD)
        self.assertEqual(call("POST", "/api/demo-session", {"role": "admin"})[0], 201)


if __name__ == "__main__":
    unittest.main()
