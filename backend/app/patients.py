from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query

import db
import medicine
import schemas as s
from auth import User, allow
from events import announce

router = APIRouter(prefix="/patients")
ToothNumber = Annotated[str, Path(pattern="^[1-4][1-8]$")]


def find(patient_id: str, user: User) -> dict:
    """Someone else's record answers 404, so the API never confirms it exists."""
    own_only = not user.is_a("staff", "doctor", "admin")
    item = None if own_only and patient_id != user.patient_id else db.get(f"PATIENT#{patient_id}", "PROFILE")
    if not item:
        raise HTTPException(404, "No such patient.")
    return item | {"allergyAlert": ", ".join(item.get("allergies", [])) or None}


@router.get("", response_model=list[s.Patient])
def list_patients(name: Annotated[str | None, Query(min_length=2, max_length=80)] = None,
                  user: User = allow("staff", "doctor", "admin")):
    rows = db.query("PATIENTS", (name or "").strip().lower(), index=True)
    return [row | {"allergyAlert": ", ".join(row.get("allergies", [])) or None} for row in rows]


@router.post("", response_model=s.Patient, status_code=201)
def create_patient(body: s.PatientCreate, user: User = allow("staff", "admin")):
    if body.dateOfBirth > db.today():
        raise HTTPException(400, "Date of birth is in the future.")
    key = db.new_id()
    item = {"PK": f"PATIENT#{key}", "SK": "PROFILE", "GSI1PK": "PATIENTS", "GSI1SK": f"{body.name.lower()}#{key}",
            "id": key, **body.model_dump(mode="json")}
    db.write(db.put(item), db.audit(user.id, "patient.create", key))
    return item


@router.get("/{patientId}", response_model=s.Patient)
def get_patient(patientId: s.Id, user: User = allow("patient", "staff", "doctor", "admin")):
    return find(patientId, user)


@router.get("/{patientId}/record", response_model=s.ClinicalRecord)
def get_record(patientId: s.Id, user: User = allow("patient", "doctor", "admin")):
    profile, pk = find(patientId, user), f"PATIENT#{patientId}"
    if user.is_a("doctor", "admin"):
        db.write(db.audit(user.id, "record.read", patientId))
    return {"patientId": patientId, "allergies": profile.get("allergies", []),
            "notes": db.query(pk, "NOTE#", newest=True), "teeth": db.query(pk, "TOOTH#"),
            "prescriptions": db.query(pk, "RX#", newest=True), "reports": db.query(pk, "REPORT#", newest=True)}


@router.post("/{patientId}/notes", response_model=s.Note, status_code=201)
def add_note(patientId: s.Id, body: s.NoteCreate, user: User = allow("doctor")):
    find(patientId, user)
    key, at = db.new_id(), db.iso(db.now())
    item = {"PK": f"PATIENT#{patientId}", "SK": f"NOTE#{at}#{key}", "id": key, "text": body.text,
            "authorId": user.staff_id or user.id, "createdAt": at}
    db.write(db.put(item), db.audit(user.id, "note.add", patientId))
    return item


@router.put("/{patientId}/teeth/{tooth}", response_model=s.Tooth)
def set_tooth(patientId: s.Id, tooth: ToothNumber, body: s.ToothUpdate, user: User = allow("doctor")):
    find(patientId, user)
    item = {"PK": f"PATIENT#{patientId}", "SK": f"TOOTH#{tooth}", "tooth": tooth, "status": body.status}
    db.write(db.put(item), db.audit(user.id, f"tooth.{tooth}.{body.status}", patientId))
    return item


@router.post("/{patientId}/prescriptions", response_model=s.Prescription, status_code=201)
def add_prescription(patientId: s.Id, body: s.PrescriptionCreate, user: User = allow("doctor")):
    """What the clinic gives itself is reserved and billed in the same transaction as the prescription."""
    patient, medicines = find(patientId, user), body.model_dump(exclude_none=True)["medicines"]
    given = [m for m in medicines if "stockItemId" in m]
    record, actions, shelves = medicine.give(patient, given, user.id) if given else (None, [], [])
    key, at = db.new_id(), db.iso(db.now())
    item = {"PK": f"PATIENT#{patientId}", "SK": f"RX#{at}#{key}", "id": key, "doctorId": user.staff_id or user.id,
            "createdAt": at, "medicines": medicines}
    db.write(db.put(item), *actions, db.audit(user.id, "prescription.add", patientId))
    if record:
        announce("medicine.reserved", medicineId=record["id"])
    for shelf in shelves:
        if shelf.ran_low():
            announce("stock.low", itemId=shelf.item["id"])
    return item
