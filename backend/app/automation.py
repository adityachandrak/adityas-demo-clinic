"""What automation did, for the people it did it for."""

from datetime import timedelta

from fastapi import APIRouter, HTTPException

import db
import schemas as s
from auth import User, allow
from events import announce

router = APIRouter()
RUNS_PER_DAY = 20


@router.get("/messages", response_model=list[s.Message])
def list_messages(user: User = allow("patient")):
    return db.query(f"PATIENT#{user.patient_id}", "MSG#", newest=True, limit=30)


@router.get("/automations", response_model=list[s.AutomationRun])
def list_automations(user: User = allow("staff", "admin")):
    days = [db.today() - timedelta(days=back) for back in range(2)]
    return [run for day in days for run in db.query(f"FEED#{day}", newest=True, limit=50)]


@router.post("/automations/morning", status_code=202)
def run_morning(user: User = allow("admin")):
    """The same work as the 8:31 clock, without the email."""
    if not db.count_today("mornings", RUNS_PER_DAY):
        raise HTTPException(429, "The morning work ran often enough today. Please try tomorrow.")
    announce("morning", email=False)
