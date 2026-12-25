"""Medical reports: PDF and photo files in a private bucket.

Anyone can open the demo logins, so a file from a visitor is only ever received and
checked. Nobody can open it, not even the uploader, and it is deleted within a day.
The files that can be downloaded are our own fictional samples.
"""

import os
import re
from datetime import timedelta

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from fastapi import APIRouter, HTTPException

import db
import schemas as s
from auth import User, allow
from patients import find

router = APIRouter(prefix="/patients/{patientId}")
LINK_SECONDS = 300
MAX_BYTES = 4 * 1024 * 1024
MAX_PER_DAY = 60  # For the whole demo. Keeps storage free and unattractive to abuse.
# The first bytes of a real file of each type.
SIGNATURES = {"application/pdf": b"%PDF-", "image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n"}
_client = None


def bucket() -> str:
    return os.environ["REPORTS_BUCKET"]


def s3():
    global _client
    if _client is None:
        region = boto3.Session().region_name
        _client = boto3.client("s3", region_name=region, endpoint_url=f"https://s3.{region}.amazonaws.com",
                               config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"},
                                             connect_timeout=2, read_timeout=4))
    return _client


def count_upload() -> None:
    """Adds one to today's counter, and refuses once the day is full."""
    try:
        db.table().update_item(
            Key={"PK": f"COUNT#{db.today()}", "SK": "UPLOADS"},
            UpdateExpression="ADD #n :one SET #t = :ttl", ConditionExpression="attribute_not_exists(#n) OR #n < :max",
            ExpressionAttributeNames={"#n": "uploads", "#t": "ttl"},
            ExpressionAttributeValues={":one": 1, ":max": MAX_PER_DAY, ":ttl": db.ttl(2)})
    except ClientError as error:
        if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        raise HTTPException(429, "The demo has received enough files today. Please try tomorrow.") from None


@router.post("/uploads", response_model=s.UploadLink, status_code=201)
def create_upload(patientId: s.Id, body: s.UploadCreate, user: User = allow("patient", "doctor")):
    """A form that lets the browser send one file straight to storage, with type and size fixed."""
    find(patientId, user)
    count_upload()
    key = db.new_id()
    form = s3().generate_presigned_post(
        bucket(), f"visitor/{key}", ExpiresIn=LINK_SECONDS, Fields={"Content-Type": body.contentType},
        Conditions=[{"Content-Type": body.contentType}, ["content-length-range", 1, body.sizeBytes]])
    db.write(db.put({"PK": f"PATIENT#{patientId}", "SK": f"UPLOAD#{key}", "id": key,
                     "contentType": body.contentType, "ttl": db.ttl(1)}))
    return {"id": key, **form, "expiresAt": db.now() + timedelta(seconds=LINK_SECONDS)}


@router.put("/uploads/{uploadId}", response_model=s.Report)
def finish_upload(patientId: s.Id, uploadId: s.Id, user: User = allow("patient", "doctor")):
    """Looks at the file itself before listing it. The name and type a browser sends prove nothing."""
    find(patientId, user)
    pk = f"PATIENT#{patientId}"
    waiting = db.get(pk, f"UPLOAD#{uploadId}", fresh=True)
    if not waiting:
        raise HTTPException(404, "No such upload.")
    try:
        start = s3().get_object(Bucket=bucket(), Key=f"visitor/{uploadId}", Range="bytes=0-7")["Body"].read()
    except ClientError as error:
        if error.response["Error"]["Code"] not in ("NoSuchKey", "AccessDenied", "404", "403"):
            raise
        raise HTTPException(409, "The file has not arrived yet. Try again.") from None
    if not start.startswith(SIGNATURES[waiting["contentType"]]):
        raise HTTPException(400, "This is not a real PDF, JPG or PNG file.")
    at = db.iso(db.now())
    # The file's own name may hold personal details, so it is never stored.
    title = "Uploaded PDF" if waiting["contentType"] == "application/pdf" else "Uploaded photo"
    item = {"PK": pk, "SK": f"REPORT#{at}#{uploadId}", "id": uploadId, "title": title, "createdAt": at,
            "canOpen": False, "ttl": db.ttl(1)}
    db.write(db.put(item), db.delete(pk, f"UPLOAD#{uploadId}"), db.audit(user.id, "report.upload", patientId))
    return item


@router.get("/reports/{reportId}", response_model=s.ReportLink)
def open_report(patientId: s.Id, reportId: s.Id, user: User = allow("patient", "doctor", "admin")):
    find(patientId, user)
    found = [r for r in db.query(f"PATIENT#{patientId}", "REPORT#") if r["id"] == reportId]
    if not found:
        raise HTTPException(404, "No such report.")
    if not found[0].get("sample"):
        raise HTTPException(403, "Files from visitors cannot be opened in this public demo.")
    db.write(db.audit(user.id, "report.open", patientId))
    name = re.sub(r"[^a-z0-9]+", "-", found[0]["title"].lower()).strip("-")
    url = s3().generate_presigned_url("get_object", ExpiresIn=60, Params={
        "Bucket": bucket(), "Key": f"samples/{found[0]['sample']}",
        "ResponseContentDisposition": f'attachment; filename="{name}.pdf"'})
    return {"url": url}
