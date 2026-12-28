"""Throws thousands of machine-made requests at the API: right ones, wrong ones and odd ones.

    python3 -m pip install -r backend/requirements-fuzz.txt
    python3 backend/tests/fuzz.py [requests for each operation]

Fails if any answer is a server error, or a status that docs/openapi.yaml does not promise.
"""

import base64
import json
import os
import sys
from collections import Counter
from unittest import mock
from urllib.parse import urlencode

import schemathesis
import yaml
from hypothesis import HealthCheck, Phase, given, settings

os.environ["CHANGES_PER_VISITOR"] = "1000000"
from test_api import ROOT, Clinic, Members, call  # noqa: E402

import events  # noqa: E402
import gemini  # noqa: E402
import main  # noqa: E402

EACH = int(sys.argv[1]) if len(sys.argv) > 1 else 40
seen, wrong = Counter(), {}


def send(case, path: str, token: str) -> int:
    body = case.body
    raw = b"" if type(body).__name__ == "NotSet" else body if isinstance(body, bytes) else json.dumps(body).encode()
    event = {"version": "2.0", "rawPath": path, "rawQueryString": urlencode(case.query or {}, doseq=True),
             "isBase64Encoded": True, "body": base64.b64encode(raw).decode(),
             "headers": {"content-type": "application/json", "x-clinic-token": token, "x-viewer-address": "203.0.113.1"},
             "requestContext": {"http": {"method": case.method, "path": path, "sourceIp": "203.0.113.1"}}}
    with mock.patch("builtins.print"):
        return main.handler(event, None)["statusCode"]


def own_account() -> str:
    """The login of a visitor who signed up. The shared demo logins are turned away from its settings at once."""
    who = {"email": "fuzz@example.com", "password": "Correct-horse-9"}
    for path, body in (("accounts", {**who, "name": "Fuzz"}), ("accounts/confirmation", {
            "email": who["email"], "code": Members.CODE}), ("sessions", who)):
        answer = call("POST", f"/api/{path}", body, source="203.0.113.2")[1]
    return answer["token"]


def real_ids(clinic) -> dict[str, str]:
    """Half of the requests use things that exist, so they reach the code behind the first check."""
    def first(path):
        return clinic.ok(200, "admin", "GET", f"/api/{path}")[0]["id"]
    return {"patientId": clinic.me["patient"]["patientId"], "jobId": first("jobs"), "itemId": first("stock"),
            "invoiceId": first("invoices"), "orderId": first("purchase-orders"), "staffId": first("staff"),
            "tooth": "11", "medicineId": first("medicines"), "requestId": first("role-requests")}


def attack(operation, clinic, ids: dict[str, str]) -> None:
    about = operation.definition.raw
    roles = about.get("x-roles", [])
    token = clinic.tokens["admin" if "admin" in roles else roles[0]] if roles else ""
    if about.get("x-own-account"):
        token = clinic.own
    promised = {int(status) for status in about["responses"]} | {404, 405}  # A made-up path can miss every route.
    good, bad = schemathesis.GenerationMode.POSITIVE, schemathesis.GenerationMode.NEGATIVE

    @settings(max_examples=EACH, deadline=None, database=None, phases=[Phase.generate],
              suppress_health_check=list(HealthCheck))
    @given(case=operation.as_strategy(generation_mode=good) | operation.as_strategy(generation_mode=bad))
    def one(case):
        path = "/api" + operation.path
        for name, value in (case.path_parameters or {}).items():
            known = ids.get(name) if seen.total() % 2 else None
            path = path.replace(f"{{{name}}}", str(known or value).replace("/", "_").replace("?", "_"))
        status = send(case, path, token)
        seen[status] += 1
        if status not in promised:
            wrong.setdefault((case.method, operation.path, status), repr(case.body)[:300])
    one()


def run() -> int:
    Clinic.setUpClass()
    clinic = Clinic()
    ids, clinic.own = real_ids(clinic), own_account()
    schema = schemathesis.openapi.from_dict(yaml.safe_load((ROOT / "docs/openapi.yaml").read_text()))
    fakes = (mock.patch.object(gemini, "key", lambda: "test"),
             mock.patch.object(gemini, "post", side_effect=gemini.Unavailable("not in this test")),
             mock.patch.object(events, "announce"))
    for fake in fakes:
        fake.start()
    for result in schema.get_all_operations():
        attack(result.ok(), clinic, ids)
    print(f"{seen.total()} requests:", dict(sorted(seen.items())))
    for (method, path, status), body in wrong.items():
        print(f"  FAIL  {method} {path} answered {status}. Body: {body}")
    # The clinic still works after all that.
    clinic.ok(200, None, "GET", "/api/health")
    print("SOMETHING FAILED" if wrong else "NO SERVER ERRORS")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(run())
