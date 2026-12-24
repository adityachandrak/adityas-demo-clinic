"""Clinic API. Phase 2 answers the health check only; phase 3 adds FastAPI."""

import json
import os

import boto3
from botocore.config import Config

_table = None


def table():
    global _table
    if _table is None:
        config = Config(connect_timeout=2, read_timeout=2, retries={"total_max_attempts": 2})
        _table = boto3.resource("dynamodb", config=config).Table(os.environ["TABLE_NAME"])
    return _table


def reply(status, body):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": json.dumps(body),
    }


def handler(event, context):
    http = event.get("requestContext", {}).get("http", {})
    if (http.get("method"), event.get("rawPath")) != ("GET", "/api/health"):
        return reply(404, {"code": "not_found", "message": "No such endpoint."})

    try:
        table().get_item(Key={"PK": "HEALTH", "SK": "HEALTH"})
    except Exception as error:
        # The reason goes to the log, never to the visitor.
        print(json.dumps({"level": "error", "check": "database", "error": repr(error)}))
        return reply(503, {"status": "unhealthy", "database": "unreachable"})

    return reply(200, {"status": "healthy", "database": "ok"})
