"""Who may work at the clinic: asking, deciding, and all the ways to approve yourself that must not exist."""

import json
import os
import unittest
from datetime import timedelta
from unittest import mock

import test_accounts
from test_accounts import GOOD
from test_api import Clinic, app_code, call

import accounts
import auth
import db
import seed
import worker


class Roles(Clinic):
    visitors = 0
    setUpAccounts = test_accounts.Accounts.setUp
    post, join = test_accounts.Accounts.post, test_accounts.Accounts.join
    own, with_app = test_accounts.Accounts.own, test_accounts.Accounts.with_app

    def setUp(self):
        self.setUpAccounts()
        self.source = f"203.0.114.{test_accounts.Accounts.visitors % 250}"

    def enter(self, name, secret):
        """Signs in with password and app, as every member of the team must."""
        accounts._client.used.clear()
        accounts._client.secret = secret
        step = self.post(202, "sessions", email=f"{name}@example.com", password=GOOD)
        return self.post(201, "sessions/code", ticket=step["ticket"], code=app_code(secret))["token"]

    def appoint(self, name):
        token, secret = self.with_app(name)
        accounts._client.real.admin_add_user_to_group(UserPoolId=os.environ["MEMBERS_POOL_ID"],
                                                      Username=f"{name}@example.com", GroupName="owner")
        return self.enter(name, secret)

    def decide(self, status, token, request, answer):
        got, body = call("PATCH", f"/api/role-requests/{request}", {"status": answer}, token, self.source)
        self.assertEqual(got, status, body)
        return body

    def test_from_request_to_dashboard_and_back(self):
        owner = self.appoint("olga")
        token, secret = self.with_app("dev")
        self.assertEqual(self.own(200, token, "GET", "role-request"), {"role": "patient", "request": None})
        asked = self.own(201, token, "POST", "role-request", role="doctor")
        self.assertEqual((asked["status"], asked["sample"]), ("pending", False))
        self.own(409, token, "POST", "role-request", role="staff")
        self.assertEqual(call("GET", "/api/patients", token=token)[0], 403)  # Asking opens nothing.
        self.assertTrue(self.decide(200, owner, asked["id"], "approved")["canDecide"])
        # The old session is over: the first one with the new role has to start with the app's code.
        real = auth.read_token
        with mock.patch.object(auth, "read_token", lambda t: {**real(t), "iat": real(t)["iat"] - 60}):
            self.assertEqual(call("GET", "/api/me", token=token)[0], 401)
        doctor = self.enter("dev", secret)
        me = call("GET", "/api/me", token=doctor)[1]
        self.assertEqual(me["roles"], ["doctor"])
        for status, path in ((200, "patients"), (200, "stock"), (200, "leave-requests"), (403, "expenses"),
                             (403, "audit?date=2026-01-01"), (403, "staff"), (403, "role-requests")):
            self.assertEqual(call("GET", f"/api/{path}", token=doctor)[0], status, path)
        self.assertIn(me["staffId"], [p["id"] for p in self.ok(200, "admin", "GET", "/api/staff")])
        self.own(409, doctor, "POST", "authenticator/removal", password=GOOD, code=app_code(secret, 1))
        # Giving it up counts at once, in the same session.
        self.assertEqual(self.own(200, doctor, "POST", "role-request/withdrawal")["role"], "patient")
        self.assertEqual(call("GET", "/api/patients", token=doctor)[0], 403)
        self.assertEqual(call("GET", "/api/me", token=doctor)[1]["staffId"], None)
        self.assertNotIn(me["staffId"], [p["id"] for p in self.ok(200, "admin", "GET", "/api/staff")])
        self.own(201, doctor, "POST", "role-request", role="staff")

    def test_the_open_demo_admin_cannot_approve_a_visitor(self):
        """The attack this phase is about: ask for a role, open the demo admin, and say yes to yourself."""
        token = self.with_app("mallory")[0]
        asked = self.own(201, token, "POST", "role-request", role="doctor")
        listed = {r["id"]: r for r in self.ok(200, "admin", "GET", "/api/role-requests")}
        self.assertEqual((listed[asked["id"]]["canDecide"], listed[asked["id"]]["sample"]), (False, False))
        for answer in ("approved", "declined", "ended"):
            self.assertIn("owner", self.decide(403, self.tokens["admin"], asked["id"], answer)["message"])
        for mine in (token, self.tokens["doctor"], self.tokens["staff"], ""):
            self.assertIn(call("PATCH", f"/api/role-requests/{asked['id']}", {"status": "approved"}, mine)[0], (401, 403))
        self.assertEqual(call("GET", "/api/me", token=token)[1]["roles"], ["patient"])
        self.assertNotIn("mallory", json.dumps(self.ok(200, "admin", "GET", "/api/role-requests")).lower())

    def test_what_cannot_be_asked_for(self):
        plain = self.join("nora")
        self.assertIn("authenticator", self.own(409, plain, "POST", "role-request", role="doctor")["message"])
        token = self.with_app("omkar")[0]
        for body in ({"role": "admin"}, {"role": "owner"}, {"role": "patient"}, {}, {"role": "staff", "status": "approved"},
                     {"role": "staff", "sample": True}):
            self.assertEqual(call("POST", "/api/me/role-request", body, token, self.source)[0], 400, body)
        for role in ("patient", "admin"):
            self.own(403, self.tokens[role], "POST", "role-request", role="doctor")
        for _ in range(3):
            self.own(201, token, "POST", "role-request", role="staff")
            self.own(200, token, "POST", "role-request/withdrawal")
        self.own(429, token, "POST", "role-request", role="staff")

    def test_roles_written_elsewhere_do_not_count(self):
        token, real = self.join("pavan"), auth.read_token
        for groups in (["admin"], ["doctor", "staff"]):
            with mock.patch.object(auth, "read_token", lambda t: {**real(t), "cognito:groups": groups}):
                self.assertEqual(call("GET", "/api/me", token=token)[1]["roles"], ["patient"])
        member = call("GET", "/api/me", token=token)[1]["id"]
        for role in ("admin", "owner"):
            db.write(db.update(f"USER#{member}", "LINK", role=role))
            self.assertEqual(call("GET", "/api/me", token=token)[1]["roles"], ["patient"])
        # And "owner" means nothing on the side of the demo logins.
        with mock.patch.object(auth, "read_token", lambda t: {**real(t), "cognito:groups": ["admin", "owner"]}):
            self.assertFalse(auth.signed_in(self.tokens["admin"]).owner)

    def test_the_owner_ends_a_role(self):
        owner = self.appoint("omar")
        token, secret = self.with_app("priya")
        asked = self.own(201, token, "POST", "role-request", role="accountant")
        self.decide(200, owner, asked["id"], "approved")
        self.decide(409, owner, asked["id"], "declined")
        books = self.enter("priya", secret)
        self.assertEqual(call("GET", "/api/expenses", token=books)[0], 200)
        self.decide(200, owner, asked["id"], "ended")
        self.assertEqual(call("GET", "/api/expenses", token=books)[0], 403)
        self.own(409, owner, "POST", "role-request", role="doctor")
        self.own(409, owner, "POST", "authenticator/removal", password=GOOD, code="000000")

    def test_samples_show_the_whole_way(self):
        samples = [r for r in self.ok(200, "admin", "GET", "/api/role-requests") if r["sample"]]
        self.assertEqual(len(samples), 3)
        self.assertTrue(all(r["canDecide"] for r in samples))
        yes, no = samples[:2]
        self.decide(200, self.tokens["admin"], yes["id"], "approved")
        self.decide(200, self.tokens["admin"], no["id"], "declined")
        self.decide(409, self.tokens["admin"], no["id"], "approved")
        names = [p["name"] for p in self.ok(200, "admin", "GET", "/api/staff")]
        self.assertIn(yes["name"], names)
        self.assertNotIn(no["name"], names)
        self.decide(200, self.tokens["admin"], yes["id"], "ended")
        self.assertNotIn(yes["name"], [p["name"] for p in self.ok(200, "admin", "GET", "/api/staff")])

    def test_deleting_the_account_ends_the_role(self):
        owner = self.appoint("oscar")
        token, secret = self.with_app("rahul")
        asked = self.own(201, token, "POST", "role-request", role="staff")
        self.decide(200, owner, asked["id"], "approved")
        desk = self.enter("rahul", secret)
        me = call("GET", "/api/me", token=desk)[1]
        self.own(204, desk, "POST", "deletion", password=GOOD)
        self.assertEqual(call("GET", "/api/patients", token=desk)[0], 401)
        left = json.dumps([r for r in db.table().scan()["Items"] if not r["PK"].startswith(("AUDIT#", "COUNT#"))], default=str)
        for gone in (asked["id"], me["staffId"], me["id"]):
            self.assertNotIn(gone, left)

    def test_the_night_ends_roles_but_keeps_the_owner(self):
        owner = self.appoint("odile")
        token, secret = self.with_app("sana")
        asked = self.own(201, token, "POST", "role-request", role="doctor")
        self.decide(200, owner, asked["id"], "approved")
        seed.handler({}, None)
        self.assertEqual(call("GET", "/api/me", token=self.enter("sana", secret))[1]["roles"], ["patient"])
        with mock.patch.object(db, "now", lambda now=db.now(): now + timedelta(hours=25)):
            seed.old_accounts()
        self.post(401, "sessions", email="sana@example.com", password=GOOD)
        self.post(202, "sessions", email="odile@example.com", password=GOOD)

    def test_the_owner_is_told_but_not_flooded(self):
        token = self.with_app("tina")[0]
        with mock.patch("roles.announce") as announce:
            asked = self.own(201, token, "POST", "role-request", role="doctor")
        announce.assert_called_once_with("role.requested", requestId=asked["id"])
        with mock.patch.dict(os.environ, {"ALERTS_TOPIC": "arn"}), mock.patch.object(worker.boto3, "client") as client:
            for key in ["same", "same", *"abcdefgh"]:
                worker.handler({"id": key, "detail-type": "role.requested", "detail": {"requestId": asked["id"]}}, None)
        self.assertEqual(client.return_value.publish.call_count, worker.ROLE_MAILS_PER_DAY)
        self.assertNotIn("tina", str(client.return_value.publish.call_args).lower())


if __name__ == "__main__":
    unittest.main()
