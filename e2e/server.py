"""The whole clinic on this computer, for browser tests: the built website, the real API code, a pretend AWS
and a scripted stand-in for Google. Start: python3 e2e/server.py"""

import asyncio
import base64
import hashlib
import json
import mimetypes
import os
import pathlib
import sys
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/tests"))
os.environ["CHANGES_PER_VISITOR"] = "1000000"

import boto3  # noqa: E402
from test_api import Clinic  # noqa: E402

import accounts  # noqa: E402
import db  # noqa: E402
import events  # noqa: E402
import gemini  # noqa: E402
import main  # noqa: E402
import worker  # noqa: E402

PORT, SITE = 8124, ROOT / "frontend/dist"
one_at_a_time = threading.Lock()  # The pretend database cannot take two at once.
accounts.EMAILS_PER_VISITOR = 1000  # Every test comes from the same address.
mimetypes.add_type("font/woff2", ".woff2")


def work(event: dict) -> None:
    with one_at_a_time:
        worker.handler(event, None)


def say(text: str) -> dict:
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}}]}


def use(name: str, **args) -> dict:
    return {"candidates": [{"content": {"role": "model", "parts": [
        {"functionCall": {"id": "1", "name": name, "args": args}, "thoughtSignature": "x"}]}}]}


def google(path: str, body: dict, timeout: float = 0) -> dict:
    """Books a cleaning when asked, and otherwise knows one price."""
    parts = body["contents"][-1]["parts"]
    results = [part["functionResponse"] for part in parts if "functionResponse" in part]
    if not results:
        if "cleaning" not in parts[-1]["text"].lower():
            return say("A root canal starts at Rs 4,500.")
        day = db.today() + timedelta(days=2)
        return use("free_times", treatment="Cleaning and polishing", day=str(day + timedelta(days=day.weekday() == 6)))
    if results[0]["name"] == "free_times":
        dentist, times = next(iter(results[0]["response"]["free"].items()))
        return use("propose_visit", treatment="Cleaning and polishing", dentist=dentist, start=times[-1])
    return say("Please check this visit and press Confirm.")


def announce(kind: str, **detail) -> None:
    event = {"id": db.new_id(), "detail-type": kind, "detail": detail}
    threading.Timer(0.5, lambda: work(event)).start()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def api(self, path: str, query: str, body: bytes) -> tuple[int, str, bytes]:
        # CloudFront refuses a request whose fingerprint is wrong, so this does too.
        if self.command != "GET" and self.headers["x-amz-content-sha256"] != hashlib.sha256(body).hexdigest():
            return 403, "text/html", b"<html>"
        headers = {name.lower(): value for name, value in self.headers.items()} | {"x-viewer-address": "49.36.0.1"}
        event = {"version": "2.0", "rawPath": path, "rawQueryString": query, "isBase64Encoded": True,
                 "body": base64.b64encode(body).decode(), "headers": headers,
                 "requestContext": {"http": {"method": self.command, "path": path, "sourceIp": "127.0.0.1"}}}
        with one_at_a_time:
            asyncio.set_event_loop(asyncio.new_event_loop())
            result = main.handler(event, None)
        return result["statusCode"], "application/json", (result.get("body") or "").encode()

    def answer(self):
        body = self.rfile.read(int(self.headers.get("content-length", 0)))
        path, _, query = self.path.partition("?")
        if path == "/appoint-owner":  # Stands in for scripts/set-owner.sh. The real API has nothing like this.
            boto3.client("cognito-idp").admin_add_user_to_group(
                UserPoolId=os.environ["MEMBERS_POOL_ID"], Username=body.decode(), GroupName="owner")
        file = SITE / (path.lstrip("/") or "index.html")
        if path.startswith("/api/"):
            status, kind, out = self.api(path, query, body)
        elif file.is_file() and file.resolve().is_relative_to(SITE):
            status, kind, out = 200, mimetypes.guess_type(file)[0] or "text/plain", file.read_bytes()
        else:
            status, kind, out = 403, "text/plain", b""
        self.send_response(status)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_POST = do_PATCH = do_PUT = answer

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    Clinic.setUpClass()
    boto3.client("ssm").put_parameter(Name=os.environ["GEMINI_KEY_NAME"], Type="SecureString", Value="test")
    gemini.post = google
    original = events.announce
    for module in list(sys.modules.values()):
        if getattr(module, "announce", None) is original:
            module.announce = announce
    print(json.dumps({"ready": f"http://127.0.0.1:{PORT}"}), flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
