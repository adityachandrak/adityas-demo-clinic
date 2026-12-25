from datetime import date, datetime, timedelta

from fastapi import APIRouter, HTTPException

import db
import schemas as s
from auth import User, allow
from events import announce
from public import service
from schedule import DAYS_AHEAD, lock_keys, openings

router = APIRouter()
NEXT = {"booked": {"checked_in", "cancelled", "no_show"}, "checked_in": {"completed", "cancelled"}}
MAX_OPEN_PER_PATIENT = 20  # Generous, because all demo visitors share one patient.


def day_key(start: datetime, appointment_id: str) -> tuple[str, str]:
    return f"DAY#{start.astimezone(db.IST).date()}", f"{db.iso(start)}#{appointment_id}"


def check_start(start: datetime, minutes: int) -> None:
    day = start.astimezone(db.IST).date()
    if start < db.now() or (day - db.today()).days > DAYS_AHEAD:
        raise HTTPException(400, f"Choose a time within the next {DAYS_AHEAD} days.")
    if start not in openings(day, minutes):
        raise HTTPException(400, "The clinic is closed then, or the treatment would not finish in time.")


def locks(doctor_id: str, start: datetime, minutes: int, appointment_id: str) -> dict:
    return {key: db.put({"PK": key[0], "SK": key[1], "appointmentId": appointment_id}, only_new=True)
            for key in lock_keys(doctor_id, start, minutes)}


@router.get("/appointments", response_model=list[s.Appointment])
def list_appointments(date: date | None = None, doctorId: s.Id | None = None,
                      user: User = allow("patient", "staff", "doctor", "admin")):
    if user.is_a("staff", "doctor", "admin"):
        rows = db.query(f"DAY#{date or db.today()}")
        found = db.get_many([f"APPT#{row['appointmentId']}" for row in rows])
    else:
        found = db.query(f"PATIENT#{user.patient_id}#APPTS", index=True, newest=True)
        if date:
            found = [a for a in found if datetime.fromisoformat(a["start"]).astimezone(db.IST).date() == date]
    return [a for a in found if not doctorId or a["doctorId"] == doctorId]


@router.post("/appointments", response_model=s.Appointment, status_code=201)
def book_appointment(body: s.AppointmentCreate, user: User = allow("patient", "staff", "doctor", "admin")):
    team = user.is_a("staff", "doctor", "admin")
    patient_id = body.patientId if team else user.patient_id
    if not patient_id:
        raise HTTPException(400, "Choose a patient.")
    patient = db.get(f"PATIENT#{patient_id}", "PROFILE")
    if not patient or not db.get("DOCTORS", body.doctorId):
        raise HTTPException(404, "No such patient or doctor.")
    treatment = service(body.serviceId)
    minutes = int(treatment["durationMinutes"])
    check_start(body.start, minutes)
    if not team:
        mine = db.query(f"PATIENT#{patient_id}#APPTS", index=True, between=(db.iso(db.now()), "9"))
        if sum(a["status"] == "booked" for a in mine) >= MAX_OPEN_PER_PATIENT:
            raise HTTPException(409, f"You already have {MAX_OPEN_PER_PATIENT} upcoming visits.")
    key, start = db.new_id(), db.iso(body.start)
    item = {"PK": f"APPT#{key}", "SK": "META", "GSI1PK": f"PATIENT#{patient_id}#APPTS", "GSI1SK": start,
            "id": key, "patientId": patient_id, "patientName": patient["name"], "doctorId": body.doctorId,
            "serviceId": body.serviceId, "serviceName": treatment["name"], "durationMinutes": minutes,
            "start": start, "status": "booked", "notes": body.notes}
    day_pk, day_sk = day_key(body.start, key)
    db.write(*locks(body.doctorId, body.start, minutes, key).values(), db.put(item),
             db.put({"PK": day_pk, "SK": day_sk, "appointmentId": key}),
             db.audit(user.id, "appointment.book", key))
    announce("appointment.booked", appointmentId=key)
    return item


@router.patch("/appointments/{appointmentId}", response_model=s.Appointment)
def update_appointment(appointmentId: s.Id, body: s.AppointmentUpdate,
                       user: User = allow("patient", "staff", "doctor", "admin")):
    item = db.get(f"APPT#{appointmentId}", fresh=True)
    team = user.is_a("staff", "doctor", "admin")
    if not item or not (team or item["patientId"] == user.patient_id):
        raise HTTPException(404, "No such appointment.")
    if not team and body.status not in (None, "cancelled"):
        raise HTTPException(403, "Patients can only move or cancel a visit.")
    start, minutes = datetime.fromisoformat(item["start"]), int(item["durationMinutes"])
    if not team and start < db.now():
        raise HTTPException(409, "This visit has already started.")
    old = set(lock_keys(item["doctorId"], start, minutes))
    same = {"status": item["status"], "start": item["start"]}

    if body.status:
        if body.status not in NEXT.get(item["status"], ()):
            raise HTTPException(409, f"A visit that is {item['status']} cannot become {body.status}.")
        freed = [db.delete(*key) for key in old] if body.status == "cancelled" else []
        db.write(db.update(item["PK"], when=same, status=body.status), *freed,
                 db.audit(user.id, f"appointment.{body.status}", appointmentId))
        announce(f"appointment.{body.status}", appointmentId=appointmentId)
        return item | {"status": body.status}

    if item["status"] != "booked":
        raise HTTPException(409, "Only a booked visit can be moved.")
    check_start(body.start, minutes)
    if body.start == start:
        return item
    new, moved = locks(item["doctorId"], body.start, minutes, appointmentId), db.iso(body.start)
    day_pk, day_sk = day_key(body.start, appointmentId)
    db.write(db.update(item["PK"], when=same, start=moved, GSI1SK=moved),
             *[action for key, action in new.items() if key not in old],
             *[db.delete(*key) for key in old - set(new)],
             db.delete(*day_key(start, appointmentId)),
             db.put({"PK": day_pk, "SK": day_sk, "appointmentId": appointmentId}),
             db.audit(user.id, "appointment.move", appointmentId))
    announce("appointment.moved", appointmentId=appointmentId)
    return item | {"start": moved}


@router.post("/waitlist", response_model=s.WaitlistEntry, status_code=201)
def join_waitlist(body: s.WaitlistCreate, user: User = allow("patient")):
    if not user.patient_id:
        raise HTTPException(400, "Finish your profile first.")
    if not 0 <= (body.date - db.today()).days <= DAYS_AHEAD:
        raise HTTPException(400, f"Choose a day within the next {DAYS_AHEAD} days.")
    service(body.serviceId)
    # One entry per patient, day and service, however often they press the button.
    key = db.new_id()
    item = {"PK": f"WAIT#{body.date}", "SK": f"{user.patient_id}#{body.serviceId}", "id": key,
            "patientId": user.patient_id, "date": str(body.date), "serviceId": body.serviceId,
            "ttl": db.ttl((body.date - db.today() + timedelta(days=1)).days)}
    db.write(db.put(item))
    return item
