"""Request and response shapes. Field names match docs/openapi.yaml."""

from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator


def text(limit: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=limit)]


def sensible(moment: datetime) -> datetime:
    """Python cannot move the first and last days of its calendar to another time zone."""
    if not 2000 <= moment.year <= 2100:
        raise ValueError("use a date between 2000 and 2100")
    return moment


When = Annotated[AwareDatetime, AfterValidator(sensible)]
# [0-9] and not \d, which would also accept digits of other scripts.
Id = Annotated[str, StringConstraints(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")]
Email = Annotated[str, StringConstraints(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)]
# Goes to Amazon Cognito, which sends mail there, so it is stricter than an address that is only stored.
AccountEmail = Annotated[str, StringConstraints(
    pattern=r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63}){1,4}$", to_lower=True, max_length=254)]
NewPassword = Annotated[str, Field(min_length=12, max_length=99)]
OldPassword = Annotated[str, Field(min_length=1, max_length=99)]
Code = Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]
Ticket = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_=-]+$", min_length=1, max_length=8000)]
Phone = Annotated[str, StringConstraints(pattern=r"^\+91[6-9][0-9]{9}$")]
Month = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")]
Paise = Annotated[int, Field(ge=0, le=100_000_000)]
Count = Annotated[int, Field(ge=1, le=100_000)]
Role = Literal["patient", "staff", "accountant", "doctor", "admin"]
TeamRole = Literal["staff", "accountant", "doctor", "admin"]
RequestedRole = Literal["staff", "accountant", "doctor"]
Stage = Literal["applied", "shortlisted", "interview", "offer", "hired", "rejected"]
ToothStatus = Literal["healthy", "decayed", "filled", "root_canal", "crown", "implant", "missing"]


class In(BaseModel):
    """Input: unknown fields are refused."""
    model_config = ConfigDict(extra="forbid")


class Out(BaseModel):
    """Output: anything not listed here never leaves the API."""
    model_config = ConfigDict(extra="ignore")


class Period(In):
    first: date = Field(alias="from")
    last: date = Field(alias="to")

    @model_validator(mode="after")
    def in_order(self):
        if not 0 <= (self.last - self.first).days <= 60:
            raise ValueError("'to' must be on or after 'from', within 60 days")
        return self


class Health(Out):
    status: str
    database: str


class Service(Out):
    id: str
    name: str
    category: str
    startingPricePaise: int
    durationMinutes: int


class Doctor(Out):
    id: str
    name: str
    qualification: str
    speciality: str


class Slot(Out):
    doctorId: str
    start: datetime


class ContactMessage(In):
    name: text(80)
    email: Email
    message: text(1000)


class DemoSessionCreate(In):
    role: Role


class DemoSession(Out):
    token: str
    expiresAt: datetime


class AccountCreate(In):
    name: text(80)
    email: AccountEmail
    password: NewPassword


class AccountConfirm(In):
    email: AccountEmail
    code: Code


class CodeRequest(In):
    email: AccountEmail


class SessionCreate(In):
    email: AccountEmail
    password: OldPassword


class PasswordReset(In):
    email: AccountEmail
    code: Code
    password: NewPassword


class SecondStep(Out):
    ticket: str


class SecondStepCode(In):
    ticket: Ticket
    code: Code


class PasswordCheck(In):
    password: OldPassword


class PasswordAndCode(In):
    password: OldPassword
    code: Code


class Authenticator(Out):
    active: bool


class AuthenticatorSetup(Out):
    secret: str
    ticket: str


class Me(Out):
    id: str
    name: str
    roles: list[Role]
    patientId: str | None = None
    staffId: str | None = None


class Appointment(Out):
    id: str
    patientId: str
    patientName: str
    doctorId: str
    serviceId: str
    serviceName: str
    start: datetime
    status: str
    notes: str | None = None


class AppointmentCreate(In):
    patientId: Id | None = None
    doctorId: Id
    serviceId: Id
    start: When
    notes: text(500) | None = None


class AppointmentUpdate(In):
    start: When | None = None
    status: Literal["checked_in", "completed", "cancelled", "no_show"] | None = None

    @model_validator(mode="after")
    def one_change(self):
        if (self.start is None) == (self.status is None):
            raise ValueError("send either 'start' or 'status'")
        return self


class WaitlistCreate(In):
    date: date
    serviceId: Id


class WaitlistEntry(Out):
    id: str
    date: date
    serviceId: str


class PatientCreate(In):
    name: text(80)
    phone: Phone
    email: Email | None = None
    dateOfBirth: date


class Patient(Out):
    id: str
    name: str
    phone: str
    email: str | None = None
    dateOfBirth: date
    allergyAlert: str | None = None


class NoteCreate(In):
    text: text(4000)


class Note(Out):
    id: str
    text: str
    authorId: str
    createdAt: datetime


class ToothUpdate(In):
    status: ToothStatus


class Tooth(Out):
    tooth: str
    status: ToothStatus


class Medicine(In):
    name: text(200)
    dosage: text(200)
    days: Annotated[int, Field(ge=1, le=90)]
    # Both together mean that the clinic gives this medicine itself. The name then comes from our stock list.
    stockItemId: Id | None = None
    quantity: Annotated[int, Field(ge=1, le=20)] | None = None

    @model_validator(mode="after")
    def given_or_not(self):
        if (self.stockItemId is None) != (self.quantity is None):
            raise ValueError("send 'stockItemId' and 'quantity' together, or neither")
        return self


class PrescriptionCreate(In):
    medicines: Annotated[list[Medicine], Field(min_length=1, max_length=10)]


class Prescription(Out):
    id: str
    medicines: list[Medicine]
    doctorId: str
    createdAt: datetime


class UploadCreate(In):
    contentType: Literal["application/pdf", "image/jpeg", "image/png"]
    sizeBytes: Annotated[int, Field(ge=1, le=4 * 1024 * 1024)]


class UploadLink(Out):
    id: str
    url: str
    fields: dict[str, str]
    expiresAt: datetime


class Report(Out):
    id: str
    title: str
    createdAt: datetime
    canOpen: bool


class ReportLink(Out):
    url: str


class ClinicalRecord(Out):
    patientId: str
    allergies: list[str]
    notes: list[Note]
    teeth: list[Tooth]
    prescriptions: list[Prescription]
    reports: list[Report]


class Line(In):
    description: text(200)
    amountPaise: Paise


class InvoiceCreate(In):
    patientId: Id
    lines: Annotated[list[Line], Field(min_length=1, max_length=20)]


class InvoiceLine(Out):
    description: str
    amountPaise: int
    medicineId: str | None = None


class Invoice(Out):
    id: str
    patientId: str
    patientName: str
    lines: list[InvoiceLine]
    totalPaise: int
    status: str
    createdAt: datetime
    method: str | None = None
    paidAt: datetime | None = None
    reference: str | None = None


class PaymentCreate(In):
    method: Literal["cash", "upi_demo", "card_demo"]


class OnlinePayment(Out):
    id: str
    amountPaise: int
    status: str
    demoCode: str
    triesLeft: int
    expiresAt: datetime
    reference: str | None = None


class PaymentDecision(In):
    approve: bool
    method: Literal["upi", "card", "netbanking"]
    code: Code | None = None


class ExpenseCreate(In):
    date: date
    category: text(60)
    amountPaise: Paise


class Expense(Out):
    id: str
    date: date
    category: str
    amountPaise: int


class FinanceReport(Out):
    month: str
    revenuePaise: int
    outstandingPaise: int
    expensesPaise: int
    profitPaise: int


class StockItem(Out):
    id: str
    name: str
    unit: str
    quantity: int
    reserved: int = 0
    reorderLevel: int
    nextExpiry: date | None = None
    pricePaise: int | None = None


class StockMovement(In):
    kind: Literal["receive", "use", "write_off"]
    quantity: Count
    batch: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{1,40}$")] | None = None
    expiry: date | None = None

    @model_validator(mode="after")
    def batch_details(self):
        if self.kind == "receive" and not (self.batch and self.expiry):
            raise ValueError("receiving stock needs 'batch' and 'expiry'")
        return self


class Supply(Out):
    itemId: str
    quantity: int


class TreatmentSupplies(Out):
    serviceId: str
    serviceName: str
    supplies: list[Supply]


class MedicineLine(Out):
    name: str
    quantity: int


class MedicineOrder(Out):
    id: str
    patientName: str
    lines: list[MedicineLine]
    totalPaise: int
    invoiceId: str
    status: Literal["reserved", "sold", "released"]
    createdAt: datetime
    takenAt: datetime | None = None


class OrderReceipt(In):
    batch: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{1,40}$")]
    expiry: date


class OrderLine(In):
    itemId: Id
    quantity: Count


class PurchaseOrderCreate(In):
    supplier: text(200)
    lines: Annotated[list[OrderLine], Field(min_length=1, max_length=40)]


class PurchaseOrder(Out):
    id: str
    supplier: str
    lines: list[OrderLine]
    status: str


class StaffCreate(In):
    name: text(80)
    email: Email
    role: TeamRole


class StaffMember(Out):
    id: str
    name: str
    email: str
    role: TeamRole
    active: bool


class RoleRequestCreate(In):
    role: RequestedRole


class RoleDecision(In):
    status: Literal["approved", "declined", "ended"]


class RoleRequest(Out):
    id: str
    name: str
    role: RequestedRole
    status: Literal["pending", "approved", "declined", "ended"]
    createdAt: datetime
    sample: bool
    canDecide: bool = False


class MyRole(Out):
    role: Role
    request: RoleRequest | None = None


class ShiftCreate(In):
    staffId: Id
    start: When
    end: When

    @model_validator(mode="after")
    def sensible(self):
        if not 0 < (self.end - self.start).total_seconds() <= 14 * 3600:
            raise ValueError("a shift ends after it starts and lasts at most 14 hours")
        return self


class Shift(Out):
    staffId: str
    staffName: str
    start: datetime
    end: datetime


class LeaveCreate(Period):
    reason: text(300) | None = None


class LeaveDecision(In):
    status: Literal["approved", "declined"]


class LeaveRequest(Out):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    id: str
    staffId: str
    staffName: str
    first: date = Field(alias="from")
    last: date = Field(alias="to")
    status: str


class JobCreate(In):
    title: text(200)
    description: text(4000)


class Job(Out):
    id: str
    title: str
    description: str
    status: str


class ApplicationCreate(In):
    name: text(80)
    email: Email
    phone: Phone
    summary: text(2000)


class Application(Out):
    id: str
    name: str
    email: str
    phone: str
    summary: str
    stage: Stage


class ApplicationUpdate(In):
    stage: Stage


class AuditEntry(Out):
    id: str
    at: datetime
    actorId: str
    actorName: str
    action: str
    target: str


class Message(Out):
    id: str
    at: datetime
    title: str
    text: str


class AutomationRun(Out):
    id: str
    at: datetime
    rule: str
    text: str


class AssistantStatus(Out):
    available: bool
    reason: Literal["region", "off"] | None = None
    message: str | None = None
    address: str


class AssistantMessage(In):
    text: text(1000)
    conversationId: Id | None = None


class ProposedAction(Out):
    id: str
    summary: str
    expiresAt: datetime


class AssistantReply(Out):
    conversationId: str
    text: str
    proposedAction: ProposedAction | None = None


class ActionResult(Out):
    summary: str


class Call(Out):
    id: str
    token: str
    model: str
    seconds: int


class ToolUse(In):
    name: Annotated[str, StringConstraints(pattern=r"^[a-z_]{1,40}$")]
    arguments: Annotated[dict[text(40), text(500)], Field(max_length=10)] = {}


class ToolResult(Out):
    result: dict[str, Any]
    proposedAction: ProposedAction | None = None
