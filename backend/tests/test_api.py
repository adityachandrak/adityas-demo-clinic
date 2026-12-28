"""End-to-end tests: real requests through the Lambda handler, with a fake AWS."""

import base64
import gzip
import hashlib
import hmac
import json
import os
import pathlib
import sys
import time
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

import boto3
import jwt
import moto
import yaml
from botocore.exceptions import ClientError
from moto import mock_aws

ROOT = pathlib.Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "backend/app"))
os.environ |= {"AWS_DEFAULT_REGION": "ap-south-1", "AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test",
               "TABLE_NAME": "clinic", "DEMO_PASSWORD": "Local-test-only-1", "REPORTS_BUCKET": "reports", "GEMINI_KEY_NAME": "/clinic/key"}

import account_settings  # noqa: E402
import accounts  # noqa: E402
import auth  # noqa: E402
import db  # noqa: E402
import main  # noqa: E402
import public  # noqa: E402
import reports  # noqa: E402
import roles  # noqa: E402
import seed  # noqa: E402

ROLES = auth.ROLES
PUBLIC_KEYS = pathlib.Path(moto.__file__).parent / "cognitoidp/resources/jwks-public.json.gz"
KEYS = json.loads(gzip.decompress(PUBLIC_KEYS.read_bytes()))["keys"]


def app_code(secret: str, steps: int = 0) -> str:
    """What an authenticator app shows, now or some 30-second steps from now (RFC 6238)."""
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, (int(time.time()) // 30 + steps).to_bytes(8), hashlib.sha1).digest()
    start = digest[-1] & 15
    return f"{(int.from_bytes(digest[start:start + 4]) & 0x7FFFFFFF) % 1_000_000:06}"


class Members:
    """The pretend Cognito accepts any code, lets in people who never typed one, and cannot send a second one.
    The real one is stricter, so all of that is done here."""
    CODE = "482913"

    def __init__(self):
        self.real, self.sent, self.used, self.secret = boto3.client("cognito-idp"), [], set(), ""

    def check_app_code(self, code, operation):
        """Like the real one: 30 seconds early or late is fine, and no code works twice."""
        if not self.secret or code not in [app_code(self.secret, step) for step in (-1, 0, 1)]:
            self.refuse("CodeMismatchException", operation)
        if code in self.used:
            self.refuse("ExpiredCodeException", operation)
        self.used.add(code)

    def __getattr__(self, name):
        return getattr(self.real, name)

    @staticmethod
    def refuse(code, operation):
        raise ClientError({"Error": {"Code": code, "Message": "secret detail"}}, operation)

    def sign_up(self, **details):
        answer = self.real.sign_up(**details)
        self.sent.append(details["Username"])
        return answer

    def confirm_sign_up(self, **details):
        if details["ConfirmationCode"] != self.CODE:
            self.refuse("CodeMismatchException", "ConfirmSignUp")
        return self.real.confirm_sign_up(**details)

    def confirmed(self, name):
        user = self.real.admin_get_user(UserPoolId=os.environ["MEMBERS_POOL_ID"], Username=name)
        return user["UserStatus"] == "CONFIRMED"

    def forgot_password(self, **details):
        if not self.confirmed(details["Username"]):
            self.refuse("InvalidParameterException", "ForgotPassword")
        self.sent.append(details["Username"])

    def confirm_forgot_password(self, **details):
        if details["ConfirmationCode"] != self.CODE or not self.confirmed(details["Username"]):
            self.refuse("CodeMismatchException", "ConfirmForgotPassword")
        return self.real.confirm_forgot_password(**details)

    def associate_software_token(self, **details):
        self.real.associate_software_token(**details)
        self.secret = base64.b32encode(os.urandom(20)).decode()
        return {"SecretCode": self.secret}

    def verify_software_token(self, **details):
        self.check_app_code(details["UserCode"], "VerifySoftwareToken")
        return self.real.verify_software_token(**details)

    def admin_respond_to_auth_challenge(self, **details):
        if "@" in details["ChallengeResponses"]["USERNAME"]:
            self.refuse("NotAuthorizedException", "AdminRespondToAuthChallenge")
        self.check_app_code(details["ChallengeResponses"]["SOFTWARE_TOKEN_MFA_CODE"], "AdminRespondToAuthChallenge")
        try:
            return self.real.admin_respond_to_auth_challenge(**details)
        except self.real.exceptions.ResourceNotFoundException:  # The session was used before.
            self.refuse("NotAuthorizedException", "AdminRespondToAuthChallenge")

    def admin_initiate_auth(self, **details):
        answer, name = self.real.admin_initiate_auth(**details), details["AuthParameters"]["USERNAME"]
        if self.real.admin_get_user(UserPoolId=details["UserPoolId"], Username=name)["UserStatus"] != "CONFIRMED":
            self.refuse("UserNotConfirmedException", "AdminInitiateAuth")
        return answer

    def resend_confirmation_code(self, **details):
        user = self.real.admin_get_user(UserPoolId=os.environ["MEMBERS_POOL_ID"], Username=details["Username"])
        if user["UserStatus"] != "UNCONFIRMED":
            self.refuse("InvalidParameterException", "ResendConfirmationCode")
        self.sent.append(details["Username"])


def make_aws():
    boto3.client("dynamodb").create_table(
        TableName="clinic", BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in ("PK", "SK", "GSI1PK", "GSI1SK")],
        KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"}, {"AttributeName": "SK", "KeyType": "RANGE"}],
        GlobalSecondaryIndexes=[{"IndexName": "GSI1", "Projection": {"ProjectionType": "ALL"}, "KeySchema": [
            {"AttributeName": "GSI1PK", "KeyType": "HASH"}, {"AttributeName": "GSI1SK", "KeyType": "RANGE"}]}])
    cognito = boto3.client("cognito-idp")
    pool = cognito.create_user_pool(PoolName="clinic", UsernameAttributes=["email"])["UserPool"]["Id"]
    client = cognito.create_user_pool_client(UserPoolId=pool, ClientName="web", ExplicitAuthFlows=[
        "ALLOW_ADMIN_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"])["UserPoolClient"]["ClientId"]
    for role in ROLES:
        cognito.create_group(UserPoolId=pool, GroupName=role)
    boto3.client("s3").create_bucket(Bucket="reports", CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
    members = cognito.create_user_pool(PoolName="clinic-members", UsernameAttributes=["email"], Policies={
        "PasswordPolicy": {"MinimumLength": 12, "RequireLowercase": True, "RequireUppercase": True,
                           "RequireNumbers": True, "RequireSymbols": False}})["UserPool"]["Id"]
    cognito.create_group(UserPoolId=members, GroupName="owner")
    own = cognito.create_user_pool_client(UserPoolId=members, ClientName="api", GenerateSecret=True, ExplicitAuthFlows=[
        "ALLOW_ADMIN_USER_PASSWORD_AUTH"])["UserPoolClient"]
    os.environ |= {"USER_POOL_ID": pool, "CLIENT_ID": client, "MEMBERS_POOL_ID": members,
                   "MEMBERS_CLIENT_ID": own["ClientId"], "MEMBERS_CLIENT_SECRET": own["ClientSecret"]}
    accounts._client = Members()


def call(method, path, body=None, token="", source="203.0.113.1", **headers):
    path, _, query = path.partition("?")
    raw = "" if body is None else base64.b64encode(json.dumps(body).encode()).decode()
    event = {"version": "2.0", "rawPath": path, "rawQueryString": query, "isBase64Encoded": True, "body": raw,
             "headers": {"content-type": "application/json", "x-clinic-token": token, "x-viewer-address": source, **headers},
             "requestContext": {"http": {"method": method, "path": path, "sourceIp": "203.0.113.1"}}}
    result = main.handler(event, None)
    return result["statusCode"], json.loads(result["body"]) if result.get("body", "null") else None


class Clinic(unittest.TestCase):
    """A freshly seeded clinic with one signed-in user per role."""

    @classmethod
    def setUpClass(cls):
        cls.aws = mock_aws()
        cls.aws.start()
        cls.addClassCleanup(cls.aws.stop)
        make_aws()
        db._table = None
        auth._keys = {key["kid"]: jwt.PyJWK(key).key for key in KEYS}
        cls.seeded = seed.handler({}, None)
        cls.tokens = {role: call("POST", "/api/demo-session", {"role": role})[1]["token"] for role in ROLES}
        cls.me = {role: call("GET", "/api/me", token=cls.tokens[role])[1] for role in ROLES}

    def ok(self, status, role, method, path, body=None):
        got, answer = call(method, path, body, self.tokens.get(role, ""))
        self.assertEqual(got, status, (method, path, answer))
        return answer

    def free(self, minutes=30, ahead=1):
        service = next(s for s in self.ok(200, None, "GET", "/api/services") if s["durationMinutes"] == minutes)
        for offset in range(ahead, 60):
            day = db.today() + timedelta(days=offset)
            slots = self.ok(200, None, "GET", f"/api/slots?date={day}&serviceId={service['id']}")
            if slots:
                return {"serviceId": service["id"], **slots[0]}
        self.fail("no free slot")


class Api(Clinic):
    def test_health_hides_the_reason(self):
        self.assertEqual(self.ok(200, None, "GET", "/api/health"), {"status": "healthy", "database": "ok"})
        with mock.patch.object(db, "get", side_effect=RuntimeError("secret detail")), mock.patch("builtins.print"):
            self.assertNotIn("secret", json.dumps(self.ok(503, None, "GET", "/api/health")))
            self.assertNotIn("secret", json.dumps(self.ok(500, None, "GET", "/api/slots?date=" + str(db.today())
                                                          + "&serviceId=" + "0" * 26)))

    def test_every_role_can_open_its_own_screens(self):
        for role in ROLES:
            self.assertEqual(self.me[role]["roles"], [role])
        month, days = f"{db.today():%Y-%m}", f"from={db.today()}&to={db.today() + timedelta(days=6)}"
        for path in ("appointments", "patients", "invoices", "expenses", f"reports/finance?month={month}", "stock",
                     "stock?filter=low", "stock?filter=expiring", "purchase-orders", "staff", f"roster?{days}",
                     "leave-requests", f"audit?date={db.today()}"):
            answer = self.ok(200, "admin", "GET", f"/api/{path}")
            if path != "appointments" or db.today().weekday() != 6:  # Closed on Sundays, so nothing is planned.
                self.assertTrue(answer, path)
        self.assertEqual({s["staffId"] for s in self.ok(200, "staff", "GET", f"/api/roster?{days}")},
                         {self.me["staff"]["staffId"]})

    def test_roles_match_the_contract(self):
        """Every signed-in operation refuses strangers and every role the contract does not list."""
        contract, checked = yaml.safe_load((ROOT / "docs/openapi.yaml").read_text())["paths"], 0
        for path, operations in contract.items():
            real = "/api" + path.replace("{tooth}", "11")
            while "{" in real:
                real = real[:real.index("{")] + "0" * 26 + real[real.index("}") + 1:]
            for method, operation in operations.items():
                if method == "parameters":
                    continue
                if "x-roles" not in operation:
                    continue
                self.ok(401, None, method.upper(), real)
                for role in ROLES:
                    with mock.patch.object(db, "write"):
                        status = call(method.upper(), real, None, self.tokens[role])[0]
                    allowed = role in operation["x-roles"] and not operation.get("x-own-account")
                    (self.assertNotIn if allowed else self.assertIn)(status, (403,), (role, path))
                checked += 1
        self.assertGreater(checked, 25)

    def test_shapes_match_the_contract(self):
        contract, app = yaml.safe_load((ROOT / "docs/openapi.yaml").read_text()), main.FastAPI()
        for module in (public, accounts, account_settings, roles, main.appointments, main.patients, reports, main.finance,
                       main.payments, main.medicine, main.stock, main.people, main.assistant, main.automation):
            app.include_router(module.router, prefix="/api")
        live = app.openapi()

        def operations(document, prefix):
            return {(method, path.removeprefix(prefix)): {code for code in operation["responses"] if code < "300"}
                    for path, methods in document["paths"].items() for method, operation in methods.items()
                    if method != "parameters"}
        written = {k: v for k, v in operations(contract, "").items() if k != ("get", "/health")}
        self.assertEqual(written, operations(live, "/api"))
        for name, schema in live["components"]["schemas"].items():
            if name in contract["components"]["schemas"]:
                self.assertEqual(set(schema["properties"]),
                                 set(contract["components"]["schemas"][name]["properties"]), name)

    def test_tokens(self):
        good = self.tokens["admin"]
        head, body, sign = good.split(".")
        forged = base64.urlsafe_b64encode(json.dumps({"alg": "none"}).encode()).decode().rstrip("=")
        for bad in ("", "nonsense", f"{head}.{body}.{sign[:-6]}AAAAAA", f"{forged}.{body}.", "a.b.c"):
            self.assertEqual(call("GET", "/api/me", token=bad)[0], 401, bad[:20])
        for name, value in (("USER_POOL_ID", "ap-south-1_other"), ("CLIENT_ID", "other")):
            with mock.patch.dict(os.environ, {name: value}):
                self.assertEqual(call("GET", "/api/me", token=good)[0], 401)
        access = boto3.client("cognito-idp").admin_initiate_auth(
            UserPoolId=os.environ["USER_POOL_ID"], ClientId=os.environ["CLIENT_ID"],
            AuthFlow="ADMIN_USER_PASSWORD_AUTH", AuthParameters={
                "USERNAME": "demo-admin@example.com", "PASSWORD": os.environ["DEMO_PASSWORD"]},
        )["AuthenticationResult"]["AccessToken"]
        self.assertEqual(call("GET", "/api/me", token=access)[0], 401)

    def test_same_slot_is_never_sold_twice(self):
        slot = self.free(60)
        mine = self.ok(201, "patient", "POST", "/api/appointments", slot)
        self.assertEqual(self.ok(409, "patient", "POST", "/api/appointments", slot)["code"], "conflict")
        half = datetime.fromisoformat(slot["start"]) + timedelta(minutes=30)
        short = self.free(30)["serviceId"]
        self.ok(409, "patient", "POST", "/api/appointments", {**slot, "serviceId": short, "start": half.isoformat()})
        path = f"/api/appointments/{mine['id']}"
        self.ok(403, "patient", "PATCH", path, {"status": "completed"})
        moved = self.free(60, ahead=3)["start"]
        doctor_slots = f"/api/slots?date={moved[:10]}&serviceId={slot['serviceId']}&doctorId={slot['doctorId']}"
        moved = self.ok(200, None, "GET", doctor_slots)[0]["start"]
        self.assertEqual(datetime.fromisoformat(self.ok(200, "patient", "PATCH", path, {"start": moved})["start"]),
                         datetime.fromisoformat(moved))
        again = self.ok(201, "patient", "POST", "/api/appointments", slot)
        for visit in (mine, again):
            self.ok(200, "patient", "PATCH", f"/api/appointments/{visit['id']}", {"status": "cancelled"})
        self.assertIn(moved, [s["start"] for s in self.ok(200, None, "GET", doctor_slots)])
        self.ok(409, "patient", "PATCH", path, {"status": "cancelled"})

    def test_a_patient_sees_only_their_own_data(self):
        mine = self.me["patient"]["patientId"]
        other = next(p["id"] for p in self.ok(200, "staff", "GET", "/api/patients") if p["id"] != mine)
        self.ok(200, "patient", "GET", f"/api/patients/{mine}/record")
        for path in (f"patients/{other}", f"patients/{other}/record"):
            self.ok(404, "patient", "GET", f"/api/{path}")
        self.assertEqual({i["patientId"] for i in self.ok(200, "patient", "GET", "/api/invoices")} - {mine}, set())
        self.assertEqual({a["patientId"] for a in self.ok(200, "patient", "GET", "/api/appointments")} - {mine}, set())
        slot = self.free()
        booked = self.ok(201, "patient", "POST", "/api/appointments", {**slot, "patientId": other})
        self.assertEqual(booked["patientId"], mine)
        theirs = self.ok(201, "staff", "POST", "/api/appointments", {**self.free(), "patientId": other})
        self.ok(404, "patient", "PATCH", f"/api/appointments/{theirs['id']}", {"status": "cancelled"})

    def test_clinical_work_is_audited(self):
        patient = self.ok(200, "doctor", "GET", "/api/patients?name=priya")[0]["id"]
        self.ok(201, "doctor", "POST", f"/api/patients/{patient}/notes", {"text": "All well."})
        self.ok(200, "doctor", "PUT", f"/api/patients/{patient}/teeth/36", {"status": "filled"})
        self.ok(400, "doctor", "PUT", f"/api/patients/{patient}/teeth/99", {"status": "filled"})
        medicine = {"name": "Sample", "dosage": "As directed", "days": 3}
        self.ok(201, "doctor", "POST", f"/api/patients/{patient}/prescriptions", {"medicines": [medicine]})
        record = self.ok(200, "doctor", "GET", f"/api/patients/{patient}/record")
        self.assertEqual(record["notes"][0]["text"], "All well.")
        self.assertIn({"tooth": "36", "status": "filled"}, record["teeth"])
        actions = {entry["action"] for entry in self.ok(200, "admin", "GET", f"/api/audit?date={db.today()}")}
        self.assertIn("Dr. Ananya Rao", [entry["actorName"] for entry in
                                         self.ok(200, "admin", "GET", f"/api/audit?date={db.today()}")])
        self.assertLessEqual({"record.read", "note.add", "prescription.add", "tooth.36.filled"}, actions)

    def test_reports(self):
        patient = self.me["patient"]["patientId"]
        listed = lambda: self.ok(200, "patient", "GET", f"/api/patients/{patient}/record")["reports"]  # noqa: E731
        sample = listed()[0]
        link = self.ok(200, "patient", "GET", f"/api/patients/{patient}/reports/{sample['id']}")["url"]
        self.assertTrue(link.startswith("https://reports.s3.ap-south-1.amazonaws.com/samples/"), link)
        self.assertIn("X-Amz-Expires=60", link)

        ask = {"contentType": "application/pdf", "sizeBytes": 100}
        start = lambda: self.ok(201, "patient", "POST", f"/api/patients/{patient}/uploads", ask)  # noqa: E731
        form = start()
        self.assertEqual(form["url"], "https://reports.s3.ap-south-1.amazonaws.com/")
        policy = json.loads(base64.b64decode(form["fields"]["policy"]))["conditions"]
        self.assertIn(["content-length-range", 1, 100], policy)
        self.assertIn({"key": f"visitor/{form['id']}"}, policy)
        path = f"/api/patients/{patient}/uploads/{form['id']}"
        self.ok(409, "patient", "PUT", path)
        store = boto3.client("s3")
        store.put_object(Bucket="reports", Key=f"visitor/{form['id']}", Body=b"<script>alert(1)</script>")
        self.ok(400, "patient", "PUT", path)
        store.put_object(Bucket="reports", Key=f"visitor/{form['id']}", Body=b"%PDF-1.7 test")
        self.assertFalse(self.ok(200, "patient", "PUT", path)["canOpen"])
        self.assertIn(form["id"], [r["id"] for r in listed()])
        self.ok(403, "patient", "GET", f"/api/patients/{patient}/reports/{form['id']}")
        self.ok(404, "patient", "PUT", path)

        for bad in ({**ask, "sizeBytes": 5_000_000}, {**ask, "contentType": "text/html"}):
            self.ok(400, "patient", "POST", f"/api/patients/{patient}/uploads", bad)
        other = next(p["id"] for p in self.ok(200, "staff", "GET", "/api/patients") if p["id"] != patient)
        self.ok(404, "patient", "POST", f"/api/patients/{other}/uploads", ask)
        with mock.patch.object(reports, "MAX_PER_DAY", 1):
            self.ok(429, "patient", "POST", f"/api/patients/{patient}/uploads", ask)

    def test_money(self):
        month = f"{db.today():%Y-%m}"
        report = lambda: self.ok(200, "accountant", "GET", f"/api/reports/finance?month={month}")  # noqa: E731
        before, patient = report(), self.me["patient"]["patientId"]
        lines = [{"description": "Cleaning", "amountPaise": 100000}, {"description": "X-ray", "amountPaise": 25000}]
        self.ok(400, "staff", "POST", "/api/invoices", {"patientId": patient, "lines": lines, "totalPaise": 1})
        bill = self.ok(201, "staff", "POST", "/api/invoices", {"patientId": patient, "lines": lines})
        self.assertEqual(bill["totalPaise"], 125000)
        self.assertEqual(report()["outstandingPaise"], before["outstandingPaise"] + 125000)
        self.ok(200, "staff", "POST", f"/api/invoices/{bill['id']}/payments", {"method": "upi_demo"})
        self.ok(409, "staff", "POST", f"/api/invoices/{bill['id']}/payments", {"method": "upi_demo"})
        self.ok(201, "accountant", "POST", "/api/expenses",
                {"date": str(db.today()), "category": "Tea", "amountPaise": 5000})
        after = report()
        self.assertEqual(after["revenuePaise"], before["revenuePaise"] + 125000)
        self.assertEqual(after["profitPaise"], before["profitPaise"] + 120000)

    def test_stock_uses_the_earliest_expiry_first(self):
        item = next(i for i in self.ok(200, "staff", "GET", "/api/stock") if i["name"] == "Nitrile gloves")
        path = f"/api/stock/{item['id']}/movements"
        first = item["quantity"] // 3
        used = self.ok(200, "staff", "POST", path, {"kind": "use", "quantity": first + 1})
        self.assertEqual(used["quantity"], item["quantity"] - first - 1)
        self.assertGreater(used["nextExpiry"], item["nextExpiry"])
        self.ok(409, "staff", "POST", path, {"kind": "use", "quantity": 9999})
        self.ok(400, "staff", "POST", path, {"kind": "receive", "quantity": 5})
        soon = str(db.today() + timedelta(days=5))
        got = self.ok(200, "staff", "POST", path, {"kind": "receive", "quantity": 5, "batch": "N-1", "expiry": soon})
        self.assertEqual((got["quantity"], got["nextExpiry"]), (used["quantity"] + 5, soon))
        order = self.ok(201, "staff", "POST", "/api/purchase-orders",
                        {"supplier": "Sample", "lines": [{"itemId": item["id"], "quantity": 10}]})
        self.assertEqual(self.ok(200, "admin", "POST", f"/api/purchase-orders/{order['id']}/approval")["status"],
                         "approved")

    def test_people_and_hiring(self):
        start = db.today() + timedelta(days=20)
        leave = self.ok(201, "staff", "POST", "/api/leave-requests", {"from": str(start), "to": str(start)})
        path = f"/api/staff/{leave['staffId']}/leave-requests/{leave['id']}"
        self.assertEqual(self.ok(200, "admin", "PATCH", path, {"status": "approved"})["status"], "approved")
        self.ok(409, "admin", "PATCH", path, {"status": "declined"})
        person = self.ok(201, "admin", "POST", "/api/staff",
                         {"name": "New Person", "email": "new@example.com", "role": "admin"})
        self.assertEqual(len(boto3.client("cognito-idp").list_users(UserPoolId=os.environ["USER_POOL_ID"])["Users"]), 5)
        shift = {"staffId": person["id"], "start": f"{start}T10:00:00+05:30", "end": f"{start}T18:00:00+05:30"}
        self.ok(201, "admin", "POST", "/api/shifts", shift)
        self.ok(409, "admin", "POST", "/api/shifts", shift)
        job = self.ok(200, None, "GET", "/api/jobs")[0]["id"]
        self.ok(202, None, "POST", f"/api/jobs/{job}/applications", {
            "name": "Real Visitor", "email": "visitor@example.org", "phone": "+919876543210", "summary": "Hello"})
        seen = json.dumps(self.ok(200, "admin", "GET", f"/api/jobs/{job}/applications"))
        self.assertIn("Real Visitor", seen)
        self.assertNotIn("visitor@example.org", seen)
        self.assertNotIn("9876543210", seen)

    def test_bad_input_is_refused(self):
        slot = self.free()
        closed = db.today() + timedelta(days=(6 - db.today().weekday()) or 7)
        self.assertEqual(self.ok(200, None, "GET", f"/api/slots?date={closed}&serviceId={slot['serviceId']}"), [])
        for change in ({"start": f"{closed}T10:00:00+05:30"}, {"start": "2020-01-06T10:00:00+05:30"},
                       {"doctorId": "x"}, {"status": "completed"}):
            self.ok(400, "patient", "POST", "/api/appointments", {**slot, **change})
        self.ok(400, None, "POST", "/api/contact", {"name": "A", "email": "wrong", "message": "Hi"})
        self.ok(202, None, "POST", "/api/contact", {"name": "A", "email": "a@example.com", "message": "Hi"})
        self.ok(404, None, "GET", "/api/openapi.json")
        self.ok(404, None, "GET", "/api/docs")

    def test_reset_starts_fresh(self):
        self.ok(201, "admin", "POST", "/api/jobs", {"title": "Visitor job", "description": "x"})
        again = seed.handler({}, None)
        self.assertEqual(again["logins"], 5)
        self.assertNotIn("Visitor job", json.dumps(self.ok(200, None, "GET", "/api/jobs")))
        type(self).me = {role: self.ok(200, role, "GET", "/api/me") for role in ROLES}
        self.assertTrue(self.ok(200, "patient", "GET", f"/api/patients/{self.me['patient']['patientId']}"))


if __name__ == "__main__":
    unittest.main()
