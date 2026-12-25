"""Tells the rest of the clinic what just happened. worker.py listens."""

import json

import boto3
from botocore.config import Config

_client = None


def announce(kind: str, **detail) -> None:
    """Sent after the change is saved. If it fails, the change stands and only the automation is missed."""
    global _client
    try:
        if _client is None:
            _client = boto3.client("events", config=Config(connect_timeout=1, read_timeout=2,
                                                           retries={"total_max_attempts": 2}))
        answer = _client.put_events(Entries=[{"Source": "clinic.api", "DetailType": kind,
                                              "Detail": json.dumps(detail)}])
        if answer["FailedEntryCount"]:
            raise RuntimeError(answer["Entries"][0].get("ErrorCode", "refused"))
    except Exception as error:
        print(json.dumps({"level": "warn", "event": kind, "error": repr(error)[:300]}))
