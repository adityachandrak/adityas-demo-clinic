"""What the owner of an account can change after signing in: the authenticator app, and deleting the account.

Each change asks for the password again, so a session left open on a shared computer is not enough. The shared demo
logins have no settings.
"""

import os
from datetime import datetime, timedelta

from botocore.exceptions import ClientError
from fastapi import APIRouter, Depends, HTTPException

import accounts
import db
import schemas as s
from appointments import day_key
from auth import User, allow
from schedule import DAYS_AHEAD, lock_keys

router = APIRouter(prefix="/me")
AT_ONCE = 50  # DynamoDB takes at most 100 changes in one transaction.


def _owner(user: User = allow("patient")) -> User:
    if not user.account:
        raise HTTPException(403, "The shared demo logins have no account settings.")
    return user


Owner = Depends(_owner)


def confirm_password(user: User, password: str) -> dict:
    try:
        return accounts.check_password(user.account, password)
    except ClientError as error:
        if accounts.code_of(error) in ("NotAuthorizedException", "UserNotFoundException"):
            # Not 401: the session itself is fine.
            raise HTTPException(400, "Wrong password.") from None
        raise accounts.explain(error) from None


def prefer_app(access: str, on: bool) -> None:
    accounts.cognito().set_user_mfa_preference(
        AccessToken=access, SoftwareTokenMfaSettings={"Enabled": on, "PreferredMfa": on})


@router.get("/authenticator", response_model=s.Authenticator)
def get_authenticator(user: User = Owner):
    try:
        known = accounts.cognito().admin_get_user(UserPoolId=os.environ["MEMBERS_POOL_ID"], Username=user.account)
    except ClientError as error:
        raise accounts.explain(error) from None
    return {"active": "SOFTWARE_TOKEN_MFA" in known.get("UserMFASettingList", [])}


@router.post("/authenticator", response_model=s.AuthenticatorSetup, status_code=201)
def start_authenticator(body: s.PasswordCheck, user: User = Owner):
    """A new key for the app. Nothing changes until a code made with it comes back."""
    answer = confirm_password(user, body.password)
    if "AuthenticationResult" not in answer:
        raise HTTPException(409, "An authenticator app is already on. Turn it off first.")
    access = answer["AuthenticationResult"]["AccessToken"]
    try:
        secret = accounts.cognito().associate_software_token(AccessToken=access)["SecretCode"]
    except ClientError as error:
        raise accounts.explain(error) from None
    return {"secret": secret, "ticket": accounts.seal("authenticator", member=user.id, access=access)}


@router.put("/authenticator", status_code=204)
def turn_on_authenticator(body: s.SecondStepCode, user: User = Owner):
    ticket = accounts.unseal("authenticator", body.ticket)
    if not ticket or ticket["member"] != user.id:
        raise HTTPException(400, "That took too long. Please start the setup again.")
    try:
        answer = accounts.cognito().verify_software_token(AccessToken=ticket["access"], UserCode=body.code)
        if answer["Status"] != "SUCCESS":
            raise HTTPException(400, accounts.WRONG_APP_CODE)
        prefer_app(ticket["access"], True)
    except ClientError as error:
        code = accounts.code_of(error)
        if code in ("CodeMismatchException", "ExpiredCodeException", "EnableSoftwareTokenMFAException"):
            raise HTTPException(400, accounts.WRONG_APP_CODE) from None
        if code == "NotAuthorizedException":
            raise HTTPException(400, "That took too long. Please start the setup again.") from None
        raise accounts.explain(error) from None


@router.post("/authenticator/removal", status_code=204)
def turn_off_authenticator(body: s.PasswordAndCode, user: User = Owner):
    answer = confirm_password(user, body.password)
    if "AuthenticationResult" in answer:
        raise HTTPException(409, "No authenticator app is on.")
    try:
        prefer_app(accounts.check_app_code(user.account, answer["Session"], body.code)["AccessToken"], False)
    except ClientError as error:
        raise accounts.explain(error) from None


def everything_about(patient_id: str) -> list[dict]:
    """Deletes for all that the clinic holds on one patient. AI chats are not linked to it and end after a day;
    uploaded files are deleted by storage; the audit log keeps ids only."""
    own = f"PATIENT#{patient_id}"
    gone = []
    for row in db.query(own, limit=5000):
        gone.append(db.delete(row["PK"], row["SK"]))
        if row["SK"].startswith("INV#"):
            gone.append(db.delete(f"INVOICE#{row['invoiceId']}", "META"))
    for visit in db.query(f"{own}#APPTS", index=True, limit=5000):
        start = datetime.fromisoformat(visit["start"])
        gone += [db.delete(visit["PK"], "META"), db.delete(*day_key(start, visit["id"]))]
        if visit["status"] != "cancelled":  # A cancelled visit gave its time back, and someone else may have it.
            gone += [db.delete(*key) for key in lock_keys(visit["doctorId"], start, int(visit["durationMinutes"]))]
    for ahead in range(DAYS_AHEAD + 1):
        waiting = db.query(f"WAIT#{db.today() + timedelta(days=ahead)}", f"{patient_id}#")
        gone += [db.delete(entry["PK"], entry["SK"]) for entry in waiting]
    return gone


@router.post("/deletion", status_code=204)
def delete_account(body: s.PasswordCheck, user: User = Owner):
    """Everything at once and for good. If a step fails, the account is still there to try again."""
    confirm_password(user, body.password)
    gone = everything_about(user.patient_id)
    for first in range(0, len(gone), AT_ONCE):
        db.write(*gone[first:first + AT_ONCE])
    try:
        accounts.cognito().admin_delete_user(UserPoolId=os.environ["MEMBERS_POOL_ID"], Username=user.account)
    except ClientError as error:
        if accounts.code_of(error) != "UserNotFoundException":
            raise accounts.explain(error) from None
    db.write(db.delete(f"USER#{user.id}", "LINK"), db.audit(user.id, "account.delete", user.patient_id))
