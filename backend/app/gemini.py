"""The only file that talks to Google. The key stays here and never reaches a browser."""

import json
import os
import time
import urllib.error
import urllib.request
from datetime import timedelta

import boto3
from botocore.exceptions import ClientError

import db

HOST = "generativelanguage.googleapis.com"
CHAT_MODELS = os.environ.get("CHAT_MODELS", "gemini-3.5-flash-lite,gemini-3.8-flash").split(",")
LIVE_MODEL = os.environ.get("LIVE_MODEL", "gemini-3.8-live")
_key, _read = "", 0.0


class Unavailable(Exception):
    """No answer from Google. `busy` means the free limit is used up for now."""

    def __init__(self, reason: str, busy: bool = False):
        super().__init__(reason)
        self.busy = busy


def key() -> str:
    """Read from Parameter Store, and again every five minutes, so deleting it switches the assistant off."""
    global _key, _read
    if time.monotonic() - _read > 300 or not _read:
        _read = time.monotonic()
        try:
            answer = boto3.client("ssm").get_parameter(Name=os.environ["GEMINI_KEY_NAME"], WithDecryption=True)
            _key = answer["Parameter"]["Value"].strip()
        except ClientError as error:
            if error.response["Error"]["Code"] != "ParameterNotFound":
                _read = 0.0
                raise
            _key = ""
    return _key


def post(path: str, body: dict, timeout: float) -> dict:
    request = urllib.request.Request(f"https://{HOST}/v1beta/{path}", json.dumps(body).encode(), method="POST",
                                     headers={"content-type": "application/json", "x-goog-api-key": key()})
    try:
        with urllib.request.urlopen(request, timeout=max(timeout, 0.1)) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as error:
        # Google's reason goes to our log, without the conversation or the key.
        print(json.dumps({"level": "warn", "google": error.code, "path": path,
                          "reason": error.read(600).decode(errors="replace")}))
        raise Unavailable(f"Google answered {error.code}", busy=error.code == 429) from None
    except (OSError, ValueError) as error:
        print(json.dumps({"level": "warn", "google": type(error).__name__, "path": path}))
        raise Unavailable("Google did not answer in time") from None


def generate(model: str, system: str, contents: list[dict], tools: list[dict], timeout: float) -> dict:
    """One model turn. Its content comes back untouched, because Google wants its own signatures returned."""
    answer = post(f"models/{model}:generateContent", {
        "systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
        "tools": [{"functionDeclarations": tools}],
        "generationConfig": {"maxOutputTokens": 2048, "thinkingConfig": {"thinkingLevel": "low"}}}, timeout)
    candidates = answer.get("candidates") or [{}]
    return candidates[0].get("content") or {"role": "model", "parts": []}


def call_token(system: str, tools: list[dict], seconds: int) -> str:
    """A one-time pass for one voice call. Model, instructions and tools are fixed inside it."""
    now = db.now()
    answer = post("auth_tokens", {
        "uses": 1, "newSessionExpireTime": db.iso(now + timedelta(seconds=60)),
        "expireTime": db.iso(now + timedelta(seconds=seconds)),
        "bidiGenerateContentSetup": {
            "model": f"models/{LIVE_MODEL}",
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Kore"}}}},
            "systemInstruction": {"role": "user", "parts": [{"text": system}]},
            "tools": [{"functionDeclarations": [tool | {"behavior": "BLOCKING"} for tool in tools]}],
            "inputAudioTranscription": {}, "outputAudioTranscription": {}}}, timeout=8)
    return answer["name"]
