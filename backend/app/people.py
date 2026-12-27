"""Team, shifts, leave, hiring and the audit log."""

from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query

import db
import schemas as s
from auth import User, allow

router = APIRouter()


@router.get("/me", response_model=s.Me)
def get_me(user: User = allow("patient", "staff", "accountant", "doctor", "admin")):
    return {"id": user.id, "name": user.own_name or user.name, "roles": user.roles, "patientId": user.patient_id,
            "staffId": user.staff_id}


@router.get("/staff", response_model=list[s.StaffMember])
def list_staff(user: User = allow("admin")):
    return db.query("STAFF", index=True)


@router.post("/staff", response_model=s.StaffMember, status_code=201)
def add_staff(body: s.StaffCreate, user: User = allow("admin")):
    """Adds the person to the clinic's records. It never creates a login."""
    key = db.new_id()
    item = {"PK": f"STAFF#{key}", "SK": "PROFILE", "GSI1PK": "STAFF", "GSI1SK": f"{body.name.lower()}#{key}",
            "id": key, "active": True, **body.model_dump()}
    db.write(db.put(item), db.audit(user.id, "staff.add", key))
    return item


@router.get("/roster", response_model=list[s.Shift])
def get_roster(first: date = Query(alias="from"), last: date = Query(alias="to"),
               user: User = allow("staff", "accountant", "doctor", "admin")):
    days = (last - first).days
    if not 0 <= days <= 13:
        raise HTTPException(400, "Ask for one to fourteen days.")
    if not user.is_a("admin"):
        return db.query(f"STAFF#{user.staff_id}", between=(f"SHIFT#{first}", f"SHIFT#{last}~"))
    return [shift for i in range(days + 1) for shift in db.query(f"ROSTER#{first + timedelta(days=i)}", index=True)]


@router.post("/shifts", response_model=s.Shift, status_code=201)
def add_shift(body: s.ShiftCreate, user: User = allow("admin")):
    person = db.get(f"STAFF#{body.staffId}", "PROFILE")
    if not person:
        raise HTTPException(404, "No such team member.")
    day = body.start.astimezone(db.IST).date()
    item = {"PK": person["PK"], "SK": f"SHIFT#{day}", "GSI1PK": f"ROSTER#{day}", "GSI1SK": body.staffId,
            "staffId": body.staffId, "staffName": person["name"], "start": db.iso(body.start), "end": db.iso(body.end)}
    db.write(db.put(item, only_new=True), db.audit(user.id, "shift.add", body.staffId))
    return item


@router.get("/leave-requests", response_model=list[s.LeaveRequest])
def list_leave(user: User = allow("staff", "accountant", "doctor", "admin")):
    if user.is_a("admin"):
        return db.query("LEAVES", index=True, newest=True)
    return db.query(f"STAFF#{user.staff_id}", "LEAVE#", newest=True)


@router.post("/leave-requests", response_model=s.LeaveRequest, status_code=201)
def request_leave(body: s.LeaveCreate, user: User = allow("staff", "accountant", "doctor", "admin")):
    if not user.staff_id:
        raise HTTPException(400, "Only team members can ask for leave.")
    if body.first < db.today():
        raise HTTPException(400, "Leave starts today or later.")
    key = db.new_id()
    item = {"PK": f"STAFF#{user.staff_id}", "SK": f"LEAVE#{key}", "GSI1PK": "LEAVES", "GSI1SK": key, "id": key,
            "staffId": user.staff_id, "staffName": user.name, "status": "pending",
            **body.model_dump(mode="json", by_alias=True)}
    db.write(db.put(item), db.audit(user.id, "leave.request", key))
    return item


@router.patch("/staff/{staffId}/leave-requests/{leaveId}", response_model=s.LeaveRequest)
def decide_leave(staffId: s.Id, leaveId: s.Id, body: s.LeaveDecision, user: User = allow("admin")):
    item = db.get(f"STAFF#{staffId}", f"LEAVE#{leaveId}", fresh=True)
    if not item:
        raise HTTPException(404, "No such request.")
    if item["status"] != "pending":
        raise HTTPException(409, "This request is already decided.")
    db.write(db.update(item["PK"], item["SK"], when={"status": "pending"}, status=body.status),
             db.audit(user.id, f"leave.{body.status}", leaveId))
    return item | {"status": body.status}


@router.post("/jobs", response_model=s.Job, status_code=201)
def create_job(body: s.JobCreate, user: User = allow("admin")):
    key = db.new_id()
    item = {"PK": f"JOB#{key}", "SK": "META", "GSI1PK": "JOBS", "GSI1SK": f"visitor#{key}", "id": key,
            "status": "open", **body.model_dump()}
    db.write(db.put(item), db.audit(user.id, "job.create", key))
    return item


@router.get("/jobs/{jobId}/applications", response_model=list[s.Application])
def list_applications(jobId: s.Id, user: User = allow("admin")):
    if not db.get(f"JOB#{jobId}"):
        raise HTTPException(404, "No such position.")
    return db.query(f"JOB#{jobId}", "APP#")


@router.patch("/jobs/{jobId}/applications/{applicationId}", response_model=s.Application)
def move_application(jobId: s.Id, applicationId: s.Id, body: s.ApplicationUpdate, user: User = allow("admin")):
    item = db.get(f"JOB#{jobId}", f"APP#{applicationId}", fresh=True)
    if not item:
        raise HTTPException(404, "No such application.")
    db.write(db.update(item["PK"], item["SK"], stage=body.stage),
             db.audit(user.id, f"application.{body.stage}", applicationId))
    return item | {"stage": body.stage}


@router.get("/audit", response_model=list[s.AuditEntry])
def list_audit(date: date, user: User = allow("admin")):
    entries = db.query(f"AUDIT#{date}", newest=True)
    names = {actor: (db.get(f"USER#{actor}", "LINK") or {}).get("name", "Former user")
             for actor in {entry["actorId"] for entry in entries}} | {"automation": "Automation"}
    return [entry | {"actorName": names[entry["actorId"]]} for entry in entries]
