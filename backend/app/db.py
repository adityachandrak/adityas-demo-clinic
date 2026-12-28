"""Small helpers around the single DynamoDB table."""

import os
import secrets
import time
from datetime import UTC, date, datetime, timedelta, timezone

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config
from botocore.exceptions import ClientError

IST = timezone(timedelta(hours=5, minutes=30))
_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_table = None


class Conflict(Exception):
    """Something changed between reading and writing."""


def table():
    global _table
    if _table is None:
        config = Config(connect_timeout=2, read_timeout=4, retries={"total_max_attempts": int(os.environ.get("DB_ATTEMPTS", "4"))})
        _table = boto3.resource("dynamodb", config=config).Table(os.environ["TABLE_NAME"])
    return _table


def new_id() -> str:
    """ULID: sortable by time, impossible to guess by counting."""
    value = (int(time.time() * 1000) << 80) | secrets.randbits(80)
    return "".join(_ALPHABET[(value >> shift) & 31] for shift in range(125, -5, -5))


def now() -> datetime:
    return datetime.now(UTC)


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def today() -> date:
    return datetime.now(IST).date()


def ttl(days: int) -> int:
    return int(time.time()) + days * 86400


def get(pk: str, sk: str = "META", fresh: bool = False) -> dict | None:
    return table().get_item(Key={"PK": pk, "SK": sk}, ConsistentRead=fresh).get("Item")


def query(pk: str, begins: str = "", index: bool = False, newest: bool = False,
          limit: int = 100, between: tuple[str, str] | None = None, fresh: bool = False) -> list[dict]:
    part, sort = ("GSI1PK", "GSI1SK") if index else ("PK", "SK")
    condition = Key(part).eq(pk)
    if between:
        condition &= Key(sort).between(*between)
    elif begins:
        condition &= Key(sort).begins_with(begins)
    args = {"KeyConditionExpression": condition, "ScanIndexForward": not newest}
    if index:
        args["IndexName"] = "GSI1"  # An index is always a moment behind.
    elif fresh:
        args["ConsistentRead"] = True
    items: list[dict] = []
    while len(items) < limit:
        page = table().query(**args, Limit=limit - len(items))
        items += page["Items"]
        if "LastEvaluatedKey" not in page:
            break
        args["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return items


def get_many(pks: list[str]) -> list[dict]:
    """Reads up to 100 META items and keeps the order asked for."""
    if not pks:
        return []
    name, found = table().name, {}
    request = {name: {"Keys": [{"PK": pk, "SK": "META"} for pk in dict.fromkeys(pks[:100])]}}
    for attempt in range(5):
        answer = table().meta.client.batch_get_item(RequestItems=request)
        found |= {item["PK"]: item for item in answer["Responses"].get(name, [])}
        request = answer.get("UnprocessedKeys")
        if not request:
            break
        time.sleep(0.05 * 2**attempt)
    return [found[pk] for pk in pks if pk in found]


def _still(when: dict) -> tuple[list[str], dict, dict]:
    """Checks that a row still looks as it did when it was read. None means: not set yet."""
    names, params, checks = {}, {}, ["attribute_exists(PK)"]
    for i, (key, value) in enumerate(when.items()):
        names[f"#w{i}"] = key
        if value is None:
            checks.append(f"attribute_not_exists(#w{i})")
            continue
        params[f":w{i}"] = value
        checks.append(f"#w{i} = :w{i}")
    return checks, names, params


def _only(when: dict) -> dict:
    checks, names, params = _still(when)
    return {"ConditionExpression": " AND ".join(checks), "ExpressionAttributeNames": names,
            "ExpressionAttributeValues": params}


def put(item: dict, only_new: bool = False, when: dict | None = None) -> dict:
    """Writes the whole row. `when` works as in `update`, and needs at least one value that is not None."""
    clean = {key: value for key, value in item.items() if value is not None}
    action = {"TableName": table().name, "Item": clean}
    if only_new:
        action["ConditionExpression"] = "attribute_not_exists(PK)"
    elif when:
        action |= _only(when)
    return {"Put": action}


def delete(pk: str, sk: str, when: dict | None = None) -> dict:
    return {"Delete": {"TableName": table().name, "Key": {"PK": pk, "SK": sk}, **(_only(when) if when else {})}}


def update(pk: str, sk: str = "META", when: dict | None = None, **values) -> dict:
    """Sets attributes, and only succeeds while `when` still holds. None in `when` means: not set yet."""
    checks, names, params = _still(when or {})
    sets = []
    for i, (key, value) in enumerate(values.items()):
        names[f"#s{i}"], params[f":s{i}"] = key, value
        sets.append(f"#s{i} = :s{i}")
    return {"Update": {
        "TableName": table().name, "Key": {"PK": pk, "SK": sk},
        "UpdateExpression": "SET " + ", ".join(sets), "ConditionExpression": " AND ".join(checks),
        "ExpressionAttributeNames": names, "ExpressionAttributeValues": params}}


def write(*actions: dict) -> None:
    """All actions succeed together or none does."""
    try:
        table().meta.client.transact_write_items(TransactItems=list(actions))
    except ClientError as error:
        if error.response["Error"]["Code"] == "TransactionCanceledException":
            codes = {reason.get("Code") for reason in error.response.get("CancellationReasons", [])}
            if codes & {"ConditionalCheckFailed", "TransactionConflict"}:
                raise Conflict from error
        raise


def count_today(name: str, most: int, who: str = "", day: date | None = None) -> bool:
    """Adds one to today's counter, for everyone or for one visitor. False once the day is full.
    `day` is for limits whose day does not start at midnight in India."""
    try:
        table().update_item(
            Key={"PK": f"COUNT#{day or today()}", "SK": f"{name.upper()}#{who}" if who else name.upper()},
            UpdateExpression="ADD #n :one SET #t = :ttl", ConditionExpression="attribute_not_exists(#n) OR #n < :max",
            ExpressionAttributeNames={"#n": name, "#t": "ttl"},
            ExpressionAttributeValues={":one": 1, ":max": most, ":ttl": ttl(2)})
    except ClientError as error:
        if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return False
    return True


def audit(actor: str, action: str, target: str) -> dict:
    moment, key = now(), new_id()
    return put({"PK": f"AUDIT#{today()}", "SK": f"{iso(moment)}#{key}", "id": key, "at": iso(moment),
                "actorId": actor, "action": action, "target": target, "ttl": ttl(90)})
