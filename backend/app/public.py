"""Endpoints that need no sign-in."""

import os
from datetime import date, timedelta

import boto3
from fastapi import APIRouter, Header, HTTPException, Query

import db
import schemas as s
from auth import signed_in
from events import announce
from schedule import DAYS_AHEAD, lock_keys, openings

router = APIRouter()


def service(service_id: str) -> dict:
    item = db.get("SERVICES", service_id)
    if not item:
        raise HTTPException(404, "No such service.")
    return item


@router.get("/services", response_model=list[s.Service])
def list_services():
    return db.query("SERVICES")


@router.get("/doctors", response_model=list[s.Doctor])
def list_doctors():
    return db.query("DOCTORS")


@router.get("/slots", response_model=list[s.Slot])
def list_slots(date: date, serviceId: s.Id, doctorId: s.Id | None = None):
    if not 0 <= (date - db.today()).days <= DAYS_AHEAD:
        raise HTTPException(400, f"Choose a day within the next {DAYS_AHEAD} days.")
    minutes = int(service(serviceId)["durationMinutes"])
    soonest = db.now() + timedelta(minutes=30)
    starts = [start for start in openings(date, minutes) if start >= soonest]
    free = []
    for doctor in db.query("DOCTORS"):
        if doctorId and doctor["id"] != doctorId:
            continue
        taken = {(item["PK"], item["SK"]) for item in db.query(f"DOCTOR#{doctor['id']}#{date}", "SLOT#")}
        free += [{"doctorId": doctor["id"], "start": start} for start in starts
                 if not taken.intersection(lock_keys(doctor["id"], start, minutes))]
    return sorted(free, key=lambda slot: slot["start"])


@router.post("/contact", status_code=202)
def send_contact_message(body: s.ContactMessage):
    key = db.new_id()
    db.write(db.put({"PK": f"CONTACT#{db.today()}", "SK": key, "id": key, **body.model_dump(), "ttl": db.ttl(7)}))


@router.get("/jobs", response_model=list[s.Job])
def list_jobs(x_clinic_token: str = Header(default="", max_length=4096)):
    """The public page shows the clinic's own positions. What a visitor adds with the demo admin login
    is shown only inside the admin dashboard, so nobody can write on the public website."""
    ours = db.query("JOBS", "open#", index=True, newest=True)
    if x_clinic_token and signed_in(x_clinic_token).is_a("admin"):
        return db.query("JOBS", "visitor#", index=True, newest=True, limit=20) + ours
    return ours


@router.post("/jobs/{jobId}/applications", status_code=202)
def apply(jobId: s.Id, body: s.ApplicationCreate):
    job = db.get(f"JOB#{jobId}")
    if not job or job["status"] != "open" or not job["GSI1SK"].startswith("open#"):
        raise HTTPException(404, "This position is closed.")
    # Anyone can open the demo admin login, so a visitor's real contact details are masked before saving.
    box, domain = body.email.split("@")
    masked = {"email": f"{box[0]}***@{domain}", "phone": f"+91 ***** **{body.phone[-3:]}"}
    key = db.new_id()
    db.write(db.put({"PK": f"JOB#{jobId}", "SK": f"APP#{key}", "id": key, **body.model_dump(), **masked,
                     "stage": "applied", "ttl": db.ttl(30)}))
    announce("job.applied", jobId=jobId)


@router.post("/demo-session", response_model=s.DemoSession, status_code=201)
def demo_session(body: s.DemoSessionCreate):
    """One-click demo login. Only the ID token is returned; see auth.read_token."""
    result = boto3.client("cognito-idp").admin_initiate_auth(
        UserPoolId=os.environ["USER_POOL_ID"], ClientId=os.environ["CLIENT_ID"],
        AuthFlow="ADMIN_USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": f"demo-{body.role}@example.com", "PASSWORD": os.environ["DEMO_PASSWORD"]},
    )["AuthenticationResult"]
    return {"token": result["IdToken"], "expiresAt": db.now() + timedelta(seconds=result["ExpiresIn"])}


MonthQuery = Query(default=None, pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
