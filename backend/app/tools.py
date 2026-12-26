"""What the assistant can do. Each tool runs an ordinary API function as the signed-in user.

Tools either read, or propose. Nothing here changes a visit or an order: a proposal waits in the
database until the person presses Confirm, and its wording is written by this file, not by the model.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from pydantic import ValidationError

import appointments
import db
import finance
import patients
import public
import schemas as s
import stock
from auth import User

PROPOSAL_MINUTES = 10
TEAM = ("staff", "doctor", "admin")
ALL = ("patient", *TEAM)


@dataclass(frozen=True)
class Tool:
    about: str
    roles: tuple[str, ...]
    api: tuple[str, str]  # The contract operation it stands on. A test compares the roles.
    fields: dict[str, str]  # Name to description; a name ending in ? is optional.
    run: Callable[[User, dict], dict]


TOOLS: dict[str, Tool] = {}


def tool(about: str, roles: tuple[str, ...], api: tuple[str, str], **fields: str):
    def keep(run):
        TOOLS[run.__name__] = Tool(about, roles, api, fields, run)
        return run
    return keep


def declarations(user: User) -> list[dict]:
    found = []
    for name, item in TOOLS.items():
        if not user.is_a(*item.roles):
            continue
        shape = {"name": name, "description": item.about}
        if item.fields:
            shape["parameters"] = {
                "type": "OBJECT",
                "properties": {field: {"type": "STRING", "description": text.removeprefix("Optional. ")}
                               for field, text in item.fields.items()},
                "required": [field for field, text in item.fields.items() if not text.startswith("Optional.")]}
        found.append(shape)
    return found


def use(user: User, name: str, given: dict) -> dict:
    """Runs one tool. Problems come back as text the model can explain."""
    item = TOOLS.get(name)
    if not item or not user.is_a(*item.roles):
        return {"error": "This tool does not exist for this user."}
    values = {field: str(given[field]).strip()[:500] for field in item.fields if str(given.get(field) or "").strip()}
    missing = [field for field, text in item.fields.items() if field not in values and not text.startswith("Optional.")]
    if missing:
        return {"error": f"Missing: {', '.join(missing)}."}
    try:
        return item.run(user, values)
    except HTTPException as error:
        return {"error": str(error.detail)}
    except ValidationError as error:
        return {"error": f"Not valid: {error.errors()[0]['msg']}"[:300]}
    except (ValueError, OverflowError):
        return {"error": "Not valid. Dates look like 2026-01-31 and times like 2026-01-31T10:30:00+05:30."}


# --- Small helpers -----------------------------------------------------------

def rupees(paise) -> str:
    return f"Rs {int(paise) / 100:,.0f}"


def moment(iso: str) -> datetime:
    value = datetime.fromisoformat(iso)
    return value if value.tzinfo else value.replace(tzinfo=db.IST)


def spoken(value: datetime) -> str:
    local = value.astimezone(db.IST)
    return f"{local:%A} {local.day} {local:%B}, {local:%I:%M %p}".replace(", 0", ", ")


def pick(rows: list[dict], name: str, what: str) -> dict:
    """Finds a service or doctor by name, so the model never has to copy an id."""
    def plain(value):
        return value.lower().removeprefix("dr.").removeprefix("dr ").strip()
    wanted = plain(name)
    found = [row for row in rows if plain(row["name"]) == wanted] or [r for r in rows if wanted in plain(r["name"])]
    if len(found) != 1:
        raise HTTPException(404, f"Name one {what} exactly: {', '.join(row['name'] for row in rows)}.")
    return found[0]


def visit_view(visit: dict, doctors: dict[str, str], user: User) -> dict:
    view = {"visit_id": visit["id"], "treatment": visit["serviceName"], "when": spoken(moment(visit["start"])),
            "start": moment(visit["start"]).astimezone(db.IST).isoformat(),
            "doctor": doctors.get(visit["doctorId"], ""), "status": visit["status"]}
    return view if user.is_a("patient") else view | {"patient": visit["patientName"], "patient_id": visit["patientId"]}


def doctor_names() -> dict[str, str]:
    return {doctor["id"]: doctor["name"] for doctor in public.list_doctors()}


def propose(user: User, kind: str, verb: str, done: str, what: str, args: dict) -> dict:
    key, expires = db.new_id(), db.iso(db.now() + timedelta(minutes=PROPOSAL_MINUTES))
    summary = f"{verb} {what}"[:300]
    db.write(db.put({"PK": f"ACTION#{key}", "SK": "META", "id": key, "userId": user.id, "kind": kind, "args": args,
                     "summary": summary, "done": f"{done} {what}"[:300], "status": "waiting", "expiresAt": expires,
                     "ttl": db.ttl(1)}))
    return {"waiting_for_confirmation": summary, "note": "Nothing has changed yet. The person must press Confirm.",
            "proposal": {"id": key, "summary": summary, "expiresAt": expires}}


# --- Reading -----------------------------------------------------------------

@tool("Treatments with starting price and length, the dentists, opening hours and address.",
      ALL, ("get", "/services"))
def clinic_information(user: User, given: dict) -> dict:
    return {"treatments": [{"name": x["name"], "from": rupees(x["startingPricePaise"]),
                            "minutes": int(x["durationMinutes"])} for x in public.list_services()],
            "dentists": [{"name": x["name"], "field": x["speciality"]} for x in public.list_doctors()],
            "hours": "Monday to Saturday, 10 am to 2 pm and 5 pm to 9 pm. Closed on Sunday.",
            "address": "Nehru Nagar, Bhilai (fictional)", "booking": f"Up to {appointments.DAYS_AHEAD} days ahead."}


@tool("Free appointment times for one treatment on one day.", ALL, ("get", "/slots"),
      treatment="Treatment name from clinic_information.", day="Date as YYYY-MM-DD.",
      dentist="Optional. Dentist's name.")
def free_times(user: User, given: dict) -> dict:
    treatment = pick(public.list_services(), given["treatment"], "treatment")
    names = doctor_names()
    dentist = pick(public.list_doctors(), given["dentist"], "dentist")["id"] if "dentist" in given else None
    slots = public.list_slots(date.fromisoformat(given["day"]), treatment["id"], dentist)
    by_doctor: dict[str, list[str]] = {}
    for slot in slots:
        by_doctor.setdefault(names[slot["doctorId"]], []).append(slot["start"].isoformat())
    return {"treatment": treatment["name"], "free": by_doctor or "Nothing free that day."}


@tool("The patient's own visits, past and upcoming.", ("patient",), ("get", "/appointments"))
def my_visits(user: User, given: dict) -> dict:
    names = doctor_names()
    return {"visits": [visit_view(v, names, user) for v in appointments.list_appointments(None, None, user)[:12]]}


@tool("The patient's own bills.", ("patient",), ("get", "/invoices"))
def my_bills(user: User, given: dict) -> dict:
    return {"bills": [bill_view(bill) for bill in finance.list_invoices(None, user)[:12]]}


def bill_view(bill: dict) -> dict:
    return {"date": bill["createdAt"][:10], "patient": bill["patientName"], "total": rupees(bill["totalPaise"]),
            "for": ", ".join(line["description"] for line in bill["lines"]), "status": bill["status"]}


@tool("Everyone's visits on one day.", TEAM, ("get", "/appointments"), day="Date as YYYY-MM-DD.",
      dentist="Optional. Only this dentist's visits.")
def visits_on_day(user: User, given: dict) -> dict:
    names = doctor_names()
    dentist = pick(public.list_doctors(), given["dentist"], "dentist")["id"] if "dentist" in given else None
    found = appointments.list_appointments(date.fromisoformat(given["day"]), dentist, user)
    counts: dict[str, int] = {}
    for visit in found:
        counts[visit["status"]] = counts.get(visit["status"], 0) + 1
    return {"count_by_status": counts, "visits": [visit_view(visit, names, user) for visit in found[:40]]}


@tool("Finds patients by the start of their name.", TEAM, ("get", "/patients"), name="At least two letters.")
def find_patient(user: User, given: dict) -> dict:
    if len(given["name"]) < 2:
        return {"error": "Use at least two letters."}
    found = patients.list_patients(given["name"], user)[:8]
    # Phone, email and date of birth are left out on purpose: the assistant does not need them.
    return {"patients": [{"patient_id": p["id"], "name": p["name"], "allergies": p["allergyAlert"] or "none recorded"}
                         for p in found]}


@tool("One patient's clinical record: allergies, notes, dental chart, prescriptions and report titles.",
      ("doctor", "admin"), ("get", "/patients/{patientId}/record"), patient_id="From find_patient or visits_on_day.")
def patient_record(user: User, given: dict) -> dict:
    record = patients.get_record(clean_id(given["patient_id"]), user)
    names = doctor_names()
    return {"allergies": record["allergies"] or "none recorded",
            "notes": [{"date": n["createdAt"][:10], "by": names.get(n["authorId"], ""), "text": n["text"][:800]}
                      for n in record["notes"][:6]],
            "teeth": {tooth["tooth"]: tooth["status"] for tooth in record["teeth"]},
            "prescriptions": [{"date": r["createdAt"][:10], "by": names.get(r["doctorId"], ""), "medicines": [
                f"{m['name']}, {m['dosage']}, {int(m['days'])} days" for m in r["medicines"]]}
                for r in record["prescriptions"][:6]],
            "reports": [{"date": r["createdAt"][:10], "title": r["title"]} for r in record["reports"][:6]]}


def clean_id(value: str) -> str:
    """Ids are part of a database key, so anything else is refused first."""
    if len(value) != 26 or not value.isalnum():
        raise HTTPException(404, "Use an id from one of the other tools.")
    return value.upper()


@tool("Medicine and supplies that are running low or expire within 30 days.", TEAM, ("get", "/stock"))
def stock_to_watch(user: User, given: dict) -> dict:
    def view(item):
        return {"item": item["name"], "left": f"{int(item['quantity'])} {item['unit']}",
                "reorder_at": int(item["reorderLevel"]), "next_expiry": item.get("nextExpiry")}
    return {"running_low": [view(item) for item in stock.list_stock("low", user)],
            "expiring_soon": [view(item) for item in stock.list_stock("expiring", user)]}


@tool("Bills of one month that are not paid yet.", TEAM, ("get", "/invoices"), month="Optional. YYYY-MM.")
def unpaid_bills(user: User, given: dict) -> dict:
    month = f"{date.fromisoformat(given.get('month', finance.this_month()) + '-01'):%Y-%m}"
    found = [bill for bill in finance.list_invoices(month, user) if bill["status"] != "paid"]
    return {"month": month, "count": len(found), "total": rupees(sum(int(b["totalPaise"]) for b in found)),
            "bills": [bill_view(bill) for bill in found[:20]]}


@tool("Income, costs, profit and unpaid total of one month.", ("admin",), ("get", "/reports/finance"),
      month="YYYY-MM.")
def month_in_numbers(user: User, given: dict) -> dict:
    report = finance.finance_report(f"{date.fromisoformat(given['month'] + '-01'):%Y-%m}", user)
    return {name.removesuffix("Paise"): value if name == "month" else rupees(value) for name, value in report.items()}


# --- Proposing ---------------------------------------------------------------

@tool("Prepares a new visit. The person confirms it on the screen.", ALL, ("post", "/appointments"),
      treatment="Treatment name.", dentist="Dentist's name.", start="A start time from free_times, copied exactly.",
      patient_id="Optional. Needed when a team member books for a patient.")
def propose_visit(user: User, given: dict) -> dict:
    treatment = pick(public.list_services(), given["treatment"], "treatment")
    dentist = pick(public.list_doctors(), given["dentist"], "dentist")
    start = moment(given["start"])
    whose = ""
    args = {"serviceId": treatment["id"], "doctorId": dentist["id"], "start": db.iso(start)}
    if user.is_a(*TEAM):
        if "patient_id" not in given:
            return {"error": "Ask which patient, and find them first."}
        person = patients.find(clean_id(given["patient_id"]), user)
        args["patientId"], whose = person["id"], f" for {person['name']}"
    must_be_free(treatment["id"], dentist["id"], start)
    return propose(user, "book", "Book", "Booked:", f"{treatment['name']} with {dentist['name']}{whose}, {spoken(start)}",
                   args)


def must_be_free(service_id: str, doctor_id: str, start: datetime) -> None:
    free = public.list_slots(start.astimezone(db.IST).date(), service_id, doctor_id)
    if start not in [slot["start"] for slot in free]:
        raise HTTPException(409, "That time is not free. Offer a time from free_times.")


def own_visit(user: User, visit_id: str) -> dict:
    visit = db.get(f"APPT#{clean_id(visit_id)}")
    if not visit or not (user.is_a(*TEAM) or visit["patientId"] == user.patient_id):
        raise HTTPException(404, "No such visit.")
    return visit


def described(visit: dict, user: User) -> str:
    whose = f" for {visit['patientName']}" if user.is_a(*TEAM) else ""
    return f"{visit['serviceName']}{whose}, {spoken(moment(visit['start']))}"


@tool("Prepares moving a booked visit to another time.", ALL, ("patch", "/appointments/{appointmentId}"),
      visit_id="From my_visits or visits_on_day.", start="The new start time from free_times, copied exactly.")
def propose_move(user: User, given: dict) -> dict:
    visit, start = own_visit(user, given["visit_id"]), moment(given["start"])
    if visit["status"] != "booked":
        return {"error": "Only a booked visit can be moved."}
    must_be_free(visit["serviceId"], visit["doctorId"], start)
    return propose(user, "move", "Move", "Moved:", f"{described(visit, user)} to {spoken(start)}",
                   {"id": visit["id"], "start": db.iso(start)})


@tool("Prepares cancelling a booked visit.", ALL, ("patch", "/appointments/{appointmentId}"),
      visit_id="From my_visits or visits_on_day.")
def propose_cancel(user: User, given: dict) -> dict:
    visit = own_visit(user, given["visit_id"])
    if visit["status"] != "booked":
        return {"error": f"This visit is {visit['status']}, so it cannot be cancelled."}
    return propose(user, "cancel", "Cancel", "Cancelled:", described(visit, user), {"id": visit["id"]})


@tool("Prepares a draft purchase order for one stock item. An admin approves drafts later.", ("staff", "admin"),
      ("post", "/purchase-orders"), item="Item name from stock_to_watch.", quantity="Whole number.",
      supplier="Optional. Supplier's name.")
def propose_order(user: User, given: dict) -> dict:
    item = pick(stock.list_stock(None, user), given["item"], "item")
    supplier = given.get("supplier", "Sample supplier")
    body = s.PurchaseOrderCreate(supplier=supplier, lines=[{"itemId": item["id"], "quantity": int(given["quantity"])}])
    line = body.lines[0]
    return propose(user, "order", "Draft an order:", "Drafted:",
                   f"{line.quantity} {item['unit']} of {item['name']} from {body.supplier}",
                   {"supplier": body.supplier, "itemId": item["id"], "quantity": line.quantity})


# --- After Confirm -----------------------------------------------------------

def _update(user, args, **change):
    appointments.update_appointment(args["id"], s.AppointmentUpdate(**change), user)


KINDS: dict[str, tuple[tuple[str, ...], Callable]] = {
    "book": (ALL, lambda user, a: appointments.book_appointment(s.AppointmentCreate(**a), user)),
    "move": (ALL, lambda user, a: _update(user, a, start=a["start"])),
    "cancel": (ALL, lambda user, a: _update(user, a, status="cancelled")),
    "order": (("staff", "admin"), lambda user, a: stock.create_purchase_order(s.PurchaseOrderCreate(
        supplier=a["supplier"], lines=[{"itemId": a["itemId"], "quantity": int(a["quantity"])}]), user))}


def confirm(user: User, action_id: str) -> str:
    item = db.get(f"ACTION#{action_id}", fresh=True)
    if not item or item["userId"] != user.id:
        raise HTTPException(404, "No such suggestion.")
    roles, run = KINDS[item["kind"]]
    if not user.is_a(*roles):
        raise HTTPException(403, "Your role cannot do this.")
    if item["status"] != "waiting":
        raise HTTPException(409, "This was already confirmed.")
    if item["expiresAt"] < db.iso(db.now()):
        raise HTTPException(409, "This suggestion is too old. Ask the assistant again.")
    # Marked first, so pressing twice can never do it twice.
    db.write(db.update(item["PK"], when={"status": "waiting"}, status="used"),
             db.audit(user.id, f"assistant.{item['kind']}", action_id))
    run(user, item["args"])
    return item["done"]
