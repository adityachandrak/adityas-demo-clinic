"""The assistant with a scripted stand-in for Google, and everything else real."""

import json
import time
import unittest
from datetime import timedelta
from unittest import mock

import boto3
import yaml

import test_api as t
from test_api import call, db

import assistant  # noqa: E402
import gemini  # noqa: E402
import regions  # noqa: E402
import tools  # noqa: E402

UK, GERMANY6, INDIA = "81.2.69.142", "2003:c0::1", "49.36.0.1"


def say(text):
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}}]}


def want(name, /, **args):
    return {"candidates": [{"content": {"role": "model", "parts": [
        {"functionCall": {"id": "c1", "name": name, "args": args}, "thoughtSignature": "c2ln"}]}}]}


class Google:
    """Plays back answers and keeps what it was sent."""

    def __init__(self, *script):
        self.script, self.sent = list(script), []

    def __call__(self, path, body, timeout):
        self.sent.append((path, json.loads(json.dumps(body))))
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step(self.results()) if callable(step) else step

    def results(self):
        return [part["functionResponse"]["response"] for part in self.sent[-1][1]["contents"][-1]["parts"]
                if "functionResponse" in part]


class Assistant(t.Clinic):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        boto3.client("ssm").put_parameter(Name="/clinic/key", Type="SecureString", Value="not-a-real-key")
        gemini._read = 0.0
        # One visitor asks everything here. The share per visitor has its own test.
        share = mock.patch.object(assistant, "MESSAGES_PER_VISITOR", 1000)
        share.start()
        cls.addClassCleanup(share.stop)

    def ask(self, role, text, *script, status=200, chat=None):
        google = Google(*script)
        with mock.patch.object(gemini, "post", google):
            answer = self.ok(status, role, "POST", "/api/assistant/messages",
                             {"text": text} | ({"conversationId": chat} if chat else {}))
        return answer, google

    def confirm(self, status, role, proposal):
        return self.ok(status, role, "POST", f"/api/assistant/actions/{proposal['id']}/confirmation")

    def slot(self, minutes=30):
        slot = self.free(minutes, ahead=2)
        name = lambda kind, key: next(x["name"] for x in self.ok(200, None, "GET", f"/api/{kind}")  # noqa: E731
                                      if x["id"] == key)
        return {"treatment": name("services", slot["serviceId"]), "dentist": name("doctors", slot["doctorId"]),
                "start": slot["start"]}

    def visits(self, role="patient"):
        return self.ok(200, role, "GET", "/api/appointments")

    def test_booking_waits_for_the_person(self):
        slot, before = self.slot(), len(self.visits())
        answer, google = self.ask("patient", "Book it", want("free_times", treatment=slot["treatment"],
                                                             day=slot["start"][:10]),
                                  want("propose_visit", **slot), say("Please press Confirm."))
        self.assertEqual(answer["text"], "Please press Confirm.")
        self.assertIn(slot["treatment"], answer["proposedAction"]["summary"])
        self.assertEqual(len(self.visits()), before, "nothing may change before Confirm")
        # Google gets its own turn back unchanged, and never the proposal's id.
        self.assertEqual(google.sent[1][1]["contents"][1]["parts"][0]["thoughtSignature"], "c2ln")
        self.assertNotIn(answer["proposedAction"]["id"], json.dumps(google.sent))
        self.confirm(404, "staff", answer["proposedAction"])
        self.assertIn("Booked:", self.confirm(200, "patient", answer["proposedAction"])["summary"])
        self.assertEqual(len(self.visits()), before + 1)
        self.confirm(409, "patient", answer["proposedAction"])
        self.assertEqual(len(self.visits()), before + 1)

        visit = next(v for v in self.visits() if v["serviceName"] == slot["treatment"] and v["status"] == "booked")
        answer, _ = self.ask("patient", "Cancel it", want("propose_cancel", visit_id=visit["id"]), say("Confirm?"))
        with mock.patch.object(db, "now", return_value=db.now() + timedelta(minutes=11)):
            self.confirm(409, "patient", answer["proposedAction"])
        self.confirm(200, "patient", answer["proposedAction"])
        self.assertEqual(next(v for v in self.visits() if v["id"] == visit["id"])["status"], "cancelled")

    def test_moving_a_visit(self):
        slot = self.slot()
        booked = self.ask("patient", "Book", want("propose_visit", **slot), say("ok"))[0]["proposedAction"]
        self.confirm(200, "patient", booked)
        visit = next(v for v in self.visits() if v["status"] == "booked" and v["serviceName"] == slot["treatment"])
        later = self.slot()
        if later["dentist"] != slot["dentist"]:
            names = {d["name"]: d["id"] for d in self.ok(200, None, "GET", "/api/doctors")}
            later["start"] = self.ok(200, None, "GET", f"/api/slots?date={later['start'][:10]}&serviceId="
                                     f"{visit['serviceId']}&doctorId={names[slot['dentist']]}")[0]["start"]
        move = self.ask("patient", "Move", want("propose_move", visit_id=visit["id"], start=later["start"]),
                        say("ok"))[0]["proposedAction"]
        self.confirm(200, "patient", move)
        self.assertEqual(tools.moment(next(v for v in self.visits() if v["id"] == visit["id"])["start"]),
                         tools.moment(later["start"]))

    def test_one_proposal_at_a_time(self):
        slot = self.slot()
        both = {"candidates": [{"content": {"role": "model", "parts": [
            {"functionCall": {"name": "propose_visit", "args": slot}},
            {"functionCall": {"name": "propose_visit", "args": slot}}]}}]}
        seen = []
        self.ask("patient", "Book twice", both, lambda results: seen.extend(results) or say("ok"))
        self.assertIn("waiting_for_confirmation", seen[0])
        self.assertIn("One change", seen[1]["error"])

    def test_tools_stay_inside_the_role(self):
        contract = yaml.safe_load((t.ROOT / "docs/openapi.yaml").read_text())["paths"]
        for name, item in tools.TOOLS.items():
            method, path = item.api
            self.assertLessEqual(set(item.roles), set(contract[path][method].get("x-roles", item.roles)), name)
        for kind, (roles, _) in tools.KINDS.items():
            self.assertTrue(set(roles) <= set(tools.ALL), kind)
        other = next(p for p in self.ok(200, "staff", "GET", "/api/patients")
                     if p["id"] != self.me["patient"]["patientId"])
        theirs = next(a for a in self.visits("staff") + [
            a for d in range(1, 8) for a in self.ok(200, "staff", "GET", f"/api/appointments?date="
                                                    f"{db.today() + timedelta(days=d)}")]
                      if a["patientId"] != self.me["patient"]["patientId"])
        for role, name, args in (("patient", "find_patient", {"name": "pr"}), ("patient", "stock_to_watch", {}),
                                 ("patient", "patient_record", {"patient_id": other["id"]}),
                                 ("staff", "patient_record", {"patient_id": other["id"]}),
                                 ("doctor", "month_in_numbers", {"month": "2026-01"}),
                                 ("doctor", "propose_order", {"item": "Alginate", "quantity": "5"}),
                                 ("patient", "propose_cancel", {"visit_id": theirs["id"]}),
                                 ("patient", "propose_move", {"visit_id": theirs["id"], "start": "2026-01-01T10:00"}),
                                 ("staff", "drop_table", {}), ("doctor", "patient_record", {"patient_id": "x#y"})):
            seen = []
            _, google = self.ask(role, "Try", want(name, **args), lambda results: seen.extend(results) or say("No."))
            self.assertEqual(list(seen[0]), ["error"], (role, name))
            offered = [d["name"] for d in google.sent[0][1]["tools"][0]["functionDeclarations"]]
            if name not in ("propose_cancel", "propose_move") and (role, name) != ("doctor", "patient_record"):
                self.assertNotIn(name, offered)

    def test_team_tools(self):
        month = f"{db.today():%Y-%m}"
        patient = self.ok(200, "staff", "GET", "/api/patients?name=arjun")[0]
        for role, name, args, expected in (
                ("staff", "visits_on_day", {"day": str(db.today())}, "count_by_status"),
                ("staff", "find_patient", {"name": "Arjun"}, "Arjun Mehta"),
                ("staff", "stock_to_watch", {}, "running_low"), ("staff", "unpaid_bills", {}, "total"),
                ("admin", "month_in_numbers", {"month": month}, "profit"),
                ("doctor", "patient_record", {"patient_id": patient["id"]}, "teeth"),
                ("doctor", "clinic_information", {}, "Root canal"), ("patient", "my_visits", {}, "visit_id"),
                ("patient", "my_bills", {}, "bills")):
            seen = []
            self.ask(role, "Tell me", want(name, **args), lambda results: seen.extend(results) or say("Here."))
            text = json.dumps(seen[0])
            self.assertNotIn("error", seen[0], (role, name, seen[0]))
            self.assertIn(expected, text)
            for private in ("@example.com", "+91", "dateOfBirth"):
                self.assertNotIn(private, text, name)
        slot = self.slot()
        answer, _ = self.ask("staff", "Book", want("propose_visit", **slot, patient_id=patient["id"]), say("ok"))
        self.assertIn("for Arjun Mehta", answer["proposedAction"]["summary"])
        self.confirm(200, "staff", answer["proposedAction"])
        answer, _ = self.ask("staff", "Order", want("propose_order", item="Alginate", quantity="5"), say("ok"))
        self.confirm(200, "staff", answer["proposedAction"])
        self.assertIn("Sample supplier", [o["supplier"] for o in self.ok(200, "staff", "GET", "/api/purchase-orders")])
        actions = {entry["action"] for entry in self.ok(200, "admin", "GET", f"/api/audit?date={db.today()}")}
        self.assertLessEqual({"assistant.book", "assistant.order", "record.read"}, actions)

    def test_wrong_arguments_become_advice(self):
        for name, args in (("free_times", {"treatment": "Root canal"}), ("free_times", {"treatment": "x", "day": "x"}),
                           ("free_times", {"treatment": "Root canal", "day": "tomorrow"}),
                           ("propose_visit", {**self.slot(), "start": "2020-01-01T10:00:00+05:30"}),
                           ("propose_cancel", {"visit_id": "0" * 26})):
            seen = []
            self.ask("patient", "Try", want(name, **args), lambda results: seen.extend(results) or say("Hm."))
            self.assertIn("error", seen[0], name)

    def test_conversation_memory(self):
        first, _ = self.ask("patient", "I am asking about braces", say("Sure."))
        chat = first["conversationId"]
        second, google = self.ask("patient", "How much?", say("From Rs 30,000."), chat=chat)
        self.assertEqual(second["conversationId"], chat)
        self.assertEqual([c["parts"][0]["text"] for c in google.sent[0][1]["contents"]],
                         ["I am asking about braces", "Sure.", "How much?"])
        self.ask("staff", "Peek", status=404, chat=chat)
        for i in range(8):
            _, google = self.ask("patient", f"More {i}", say("Yes."), chat=chat)
        contents = google.sent[0][1]["contents"]
        self.assertLessEqual(len(contents), assistant.REMEMBERED)
        self.assertEqual(contents[0]["role"], "user")
        with mock.patch.object(assistant, "MESSAGES_PER_CHAT", 2):
            self.ask("patient", "Again", status=429, chat=chat)

    def test_limits_and_failures_are_friendly(self):
        busy, down = gemini.Unavailable("429", busy=True), gemini.Unavailable("500")
        answer, google = self.ask("patient", "Hi", busy, say("Hello."))
        self.assertEqual(answer["text"], "Hello.")
        self.assertEqual([path.split(":")[0].split("/")[1] for path, _ in google.sent], gemini.CHAT_MODELS)
        self.assertIn("free limit", self.ask("patient", "Hi", busy, busy, status=429)[0]["message"])
        self.assertIn("try again", self.ask("patient", "Hi", down, down, status=503)[0]["message"])
        answer, _ = self.ask("patient", "Book", want("propose_visit", **self.slot()), busy)
        self.assertIn("Confirm", answer["text"])
        self.assertIn("proposedAction", answer)
        answer, _ = self.ask("patient", "Something blocked", {"promptFeedback": {"blockReason": "SAFETY"}})
        self.assertIn("cannot help", answer["text"])
        loop = [want("clinic_information")] * assistant.MAX_STEPS
        self.assertEqual(len(self.ask("patient", "Loop", *loop)[1].sent), assistant.MAX_STEPS)
        with mock.patch.object(assistant, "MESSAGES_PER_DAY", 1):
            self.ask("patient", "Hi", status=429)
        for text in ("", "x" * 1001):
            self.ask("patient", text, status=400)

    def test_each_visitor_has_a_share(self):
        def ask(source):
            with mock.patch.object(gemini, "post", Google(say("Hello."))):
                return call("POST", "/api/assistant/messages", {"text": "Hi"}, self.tokens["patient"], source)
        with mock.patch.object(assistant, "MESSAGES_PER_VISITOR", 1):
            self.assertEqual([ask("49.36.0.2")[0], ask("49.36.0.2")[0], ask("49.36.0.3")[0]], [200, 429, 200])

    def test_region_and_switch(self):
        path, token = "/api/assistant", self.tokens["patient"]
        for real, open_ in ((INDIA, True), (UK, False), (GERMANY6, False), ("", False), ("nonsense", False)):
            for claimed in ("", INDIA, UK, f"{INDIA}, {UK}"):
                answer = call("GET", path, token=token, source=real, **{"x-forwarded-for": claimed})[1]
                self.assertEqual((answer["available"], answer["address"]), (open_, real), claimed)
            with mock.patch.object(gemini, "post", Google({"name": "auth_tokens/x"})):
                status = call("POST", f"{path}/calls", token=token, source=real)[0]
            self.assertEqual(status == 403, not open_, real)
        self.assertEqual(answer["reason"], "region")
        for start, inside in (("85.214.132.117", True), ("::ffff:81.2.69.142", True), ("8.8.8.8", False), ("", True),
                              ("2405:201::1", False), ("255.255.255.255", False), ("0.0.0.0", False)):
            self.assertEqual(regions.paid_only(start), inside, start)
        with mock.patch.object(gemini, "_key", ""), mock.patch.object(gemini, "_read", time.monotonic()):
            self.assertEqual(self.ok(200, "patient", "GET", path)["reason"], "off")
            self.ask("patient", "Hi", status=503)

    def test_the_key_goes_only_to_google(self):
        sent = {}

        def open_url(request, timeout):
            sent.update(url=request.full_url, key=request.get_header("X-goog-api-key"), body=json.loads(request.data))
            return mock.MagicMock(__enter__=lambda s: mock.Mock(read=lambda: json.dumps(say("Hello.")).encode()))
        with mock.patch("urllib.request.urlopen", open_url):
            answer = self.ok(200, "patient", "POST", "/api/assistant/messages", {"text": "Hi"})
        self.assertTrue(sent["url"].startswith("https://generativelanguage.googleapis.com/v1beta/models/gemini-"))
        self.assertEqual(sent["key"], "not-a-real-key")
        self.assertNotIn("not-a-real-key", json.dumps([answer, sent["body"], sent["url"]]))

    def test_voice_call(self):
        google = Google({"name": "auth_tokens/one-time"})
        with mock.patch.object(gemini, "post", google):
            started = self.ok(201, "patient", "POST", "/api/assistant/calls")
            self.ok(403, "staff", "POST", "/api/assistant/calls")
        path, body = google.sent[0]
        self.assertEqual((path, body["uses"], started["token"]), ("auth_tokens", 1, "auth_tokens/one-time"))
        setup = body["bidiGenerateContentSetup"]
        self.assertIn("voice call", setup["systemInstruction"]["parts"][0]["text"])
        self.assertNotIn("find_patient", json.dumps(setup["tools"]))
        use = f"/api/assistant/calls/{started['id']}/tools"
        slot = self.slot()
        got = self.ok(200, "patient", "POST", use, {"name": "propose_visit", "arguments": slot})
        self.assertNotIn("proposal", got["result"])
        self.confirm(200, "patient", got["proposedAction"])
        self.assertIn("error", self.ok(200, "patient", "POST", use, {"name": "find_patient"})["result"])
        self.ok(400, "patient", "POST", use, {"name": "DROP TABLE"})
        self.ok(400, "patient", "POST", use, {"name": "my_visits", "arguments": {"a": {"b": 1}}})
        with mock.patch.object(assistant, "TOOLS_PER_CALL", 1):
            self.ok(429, "patient", "POST", use, {"name": "my_visits"})
        with mock.patch.object(assistant.time, "time", return_value=time.time() + 600):
            self.ok(404, "patient", "POST", use, {"name": "my_visits"})
        with mock.patch.object(assistant, "CALLS_PER_DAY", 1):
            self.ok(429, "patient", "POST", "/api/assistant/calls")


if __name__ == "__main__":
    unittest.main()
