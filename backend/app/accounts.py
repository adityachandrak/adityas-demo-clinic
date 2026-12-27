"""Accounts that visitors create themselves: sign up, prove the email address, sign in, choose a new password.

Amazon Cognito keeps the passwords, sends the codes and stops guessing. Its app secret stays here, so the only way
to sign up is through this API and its limits. Every new account is a patient; nobody can ask for another role.
"""

import base64
import hashlib
import hmac
import json
import os
import re
from datetime import timedelta

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

import db
import finance
import schemas as s
from auth import read_token
from limits import share
from worker import message

router = APIRouter()
# Cognito sends 50 free emails a day for the whole AWS account, and its day starts at 09:00 UTC.
EMAILS_PER_DAY = 40
EMAILS_PER_VISITOR = 5
TICKET_SECONDS = 600
WRONG_APP_CODE = "That code is wrong or already used. Wait for the next one in your authenticator app."
_client = None

PROBLEMS = {
    "InvalidPasswordException": (400, "Use at least 12 characters with a capital letter, a small letter and a number."),
    "InvalidParameterException": (400, "Please check the email address and the password."),
    "CodeMismatchException": (400, "That code is wrong or too old. Check it, or ask for a new one."),
    "ExpiredCodeException": (400, "That code is wrong or too old. Check it, or ask for a new one."),
    "NotAuthorizedException": (401, "Wrong email or password."),
    "UserNotFoundException": (401, "Wrong email or password."),
    "UserNotConfirmedException": (409, "Confirm your email address first."),
    "CodeDeliveryFailureException": (503, "The email could not be sent. Please try again later."),
    "LimitExceededException": (429, "Too many tries. Please wait a while and try again."),
    "TooManyRequestsException": (429, "Too many tries. Please wait a while and try again."),
    "TooManyFailedAttemptsException": (429, "Too many tries. Please wait a while and try again."),
}


def cognito():
    global _client
    if _client is None:
        _client = boto3.client("cognito-idp", config=Config(connect_timeout=2, read_timeout=8,
                                                            retries={"total_max_attempts": 2}))
    return _client


def app(email: str) -> dict:
    """Proves to Cognito that the request comes from this API."""
    client, secret = os.environ["MEMBERS_CLIENT_ID"], os.environ["MEMBERS_CLIENT_SECRET"]
    proof = hmac.new(secret.encode(), (email + client).encode(), hashlib.sha256).digest()
    return {"ClientId": client, "SecretHash": base64.b64encode(proof).decode()}


def code_of(error: ClientError) -> str:
    return error.response["Error"]["Code"]


def explain(error: ClientError) -> HTTPException:
    if code_of(error) not in PROBLEMS:
        raise error
    return HTTPException(*PROBLEMS[code_of(error)])


def strong(password: str) -> None:
    """Cognito checks this too, but by then the try has used up an email or a code."""
    if not all(re.search(kind, password) for kind in ("[a-z]", "[A-Z]", "[0-9]")):
        raise HTTPException(*PROBLEMS["InvalidPasswordException"])


def _box() -> Fernet:
    key = hmac.new(os.environ["MEMBERS_CLIENT_SECRET"].encode(), b"tickets", hashlib.sha256).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def seal(purpose: str, **values) -> str:
    """Something the browser must bring back but may not read, because it could change the account itself."""
    return _box().encrypt(json.dumps({"for": purpose, **values}).encode()).decode()


def unseal(purpose: str, ticket: str) -> dict | None:
    """None if it is too old, made up, or meant for something else."""
    try:
        values = json.loads(_box().decrypt(ticket.encode(), ttl=TICKET_SECONDS))
    except InvalidToken:
        return None
    return values if values["for"] == purpose else None


def check_password(name: str, password: str) -> dict:
    """Cognito's answer: the tokens, or a question for the code from the authenticator app."""
    proof = app(name)
    return cognito().admin_initiate_auth(
        UserPoolId=os.environ["MEMBERS_POOL_ID"], ClientId=proof["ClientId"], AuthFlow="ADMIN_USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": name, "PASSWORD": password, "SECRET_HASH": proof["SecretHash"]})


def check_app_code(name: str, session: str, code: str) -> dict:
    """The tokens. `name` must be Cognito's own user name here; an email address is refused."""
    proof = app(name)
    try:
        return cognito().admin_respond_to_auth_challenge(
            UserPoolId=os.environ["MEMBERS_POOL_ID"], ClientId=proof["ClientId"], ChallengeName="SOFTWARE_TOKEN_MFA",
            Session=session, ChallengeResponses={"USERNAME": name, "SOFTWARE_TOKEN_MFA_CODE": code,
                                                 "SECRET_HASH": proof["SecretHash"]})["AuthenticationResult"]
    except ClientError as error:
        if code_of(error) in ("CodeMismatchException", "ExpiredCodeException"):
            raise HTTPException(400, WRONG_APP_CODE) from None
        if code_of(error) in ("NotAuthorizedException", "UserNotFoundException", "SoftwareTokenMFANotFoundException"):
            raise HTTPException(401, "That took too long. Please sign in again.") from None
        raise explain(error) from None


def one_email(request: Request) -> None:
    """Counts an email before it is sent, first for this visitor and then for everyone."""
    if not share(request, "codes", EMAILS_PER_VISITOR):
        raise HTTPException(429, "You have asked for enough codes today. The demo logins still work.")
    if not db.count_today("emails", EMAILS_PER_DAY, day=(db.now() - timedelta(hours=9)).date()):
        raise HTTPException(429, "The demo has sent all of today's free emails. Please use a demo login instead.")


@router.post("/accounts", status_code=202)
def create_account(body: s.AccountCreate, request: Request):
    """The answer is the same whether or not the address already has an account."""
    strong(body.password)
    one_email(request)
    pool, details = os.environ["MEMBERS_POOL_ID"], {
        "Username": body.email, "Password": body.password,
        "UserAttributes": [{"Name": "email", "Value": body.email}, {"Name": "name", "Value": body.name}]}
    try:
        try:
            cognito().sign_up(**app(body.email), **details)
        except cognito().exceptions.UsernameExistsException:
            known = cognito().admin_get_user(UserPoolId=pool, Username=body.email)
            if known["UserStatus"] == "UNCONFIRMED":
                # Nobody proved this address yet. Start again, or a stranger's password would stay on it.
                cognito().admin_delete_user(UserPoolId=pool, Username=body.email)
                cognito().sign_up(**app(body.email), **details)
    except ClientError as error:
        raise explain(error) from None


@router.post("/accounts/codes", status_code=202)
def send_code_again(body: s.CodeRequest, request: Request):
    one_email(request)
    try:
        cognito().resend_confirmation_code(**app(body.email), Username=body.email)
    except ClientError as error:
        # Unknown, or already confirmed. Saying so would tell strangers who has an account.
        if code_of(error) not in ("UserNotFoundException", "InvalidParameterException"):
            raise explain(error) from None


@router.post("/accounts/confirmation", status_code=204)
def confirm_account(body: s.AccountConfirm):
    try:
        cognito().confirm_sign_up(**app(body.email), Username=body.email, ConfirmationCode=body.code)
    except ClientError as error:
        if code_of(error) in ("UserNotFoundException", "NotAuthorizedException"):
            raise HTTPException(*PROBLEMS["CodeMismatchException"]) from None
        raise explain(error) from None


@router.post("/accounts/password-codes", status_code=202)
def forgot_password(body: s.CodeRequest, request: Request):
    """The answer is the same whether or not the address has an account."""
    one_email(request)
    try:
        cognito().forgot_password(**app(body.email), Username=body.email)
    except ClientError as error:
        # Unknown, or never confirmed.
        if code_of(error) not in ("UserNotFoundException", "InvalidParameterException", "NotAuthorizedException"):
            raise explain(error) from None


@router.post("/accounts/password", status_code=204)
def reset_password(body: s.PasswordReset):
    """A new password for whoever can read the address's email. The authenticator app, if any, stays on."""
    strong(body.password)
    started = int(db.now().timestamp())
    try:
        cognito().confirm_forgot_password(**app(body.email), Username=body.email, ConfirmationCode=body.code,
                                          Password=body.password)
        user = cognito().admin_get_user(UserPoolId=os.environ["MEMBERS_POOL_ID"], Username=body.email)
    except ClientError as error:
        if code_of(error) in ("UserNotFoundException", "NotAuthorizedException", "InvalidParameterException"):
            raise HTTPException(*PROBLEMS["CodeMismatchException"]) from None
        raise explain(error) from None
    member = next(a["Value"] for a in user["UserAttributes"] if a["Name"] == "sub")
    try:
        # Whoever is still signed in with the old password is out.
        db.write(db.update(f"USER#{member}", "LINK", since=started))
    except db.Conflict:
        pass  # Never signed in since the last reset, so there is nothing to end.


def welcome(member: str) -> None:
    """A patient record under an alias, with a sample bill. The team's demo logins are open to everyone, so
    neither the name nor the address of a real visitor may reach the clinic's database."""
    if db.get(f"USER#{member}", "LINK", fresh=True):
        return
    key = db.new_id()
    alias = f"Visitor {key[-4:]}"
    patient = {"PK": f"PATIENT#{key}", "SK": "PROFILE", "GSI1PK": "PATIENTS", "GSI1SK": f"{alias.lower()}#{key}",
               "id": key, "name": alias, "phone": "+91 00000 00000", "dateOfBirth": "2000-01-01", "allergies": []}
    check_up = next(service for service in db.query("SERVICES") if service["name"] == "Check-up and advice")
    _, bill = finance.new_invoice(patient, [{"description": f"{check_up['name']} (sample)",
                                             "amountPaise": int(check_up["startingPricePaise"])}], member)
    try:
        db.write(db.put({"PK": f"USER#{member}", "SK": "LINK", "member": True, "patientId": key, "name": alias},
                        only_new=True),
                 db.put(patient), *bill,
                 message(key, "Welcome to the clinic", "This is your own demo account. Book a visit, or open Bills."))
    except db.Conflict:
        pass  # A second tab signed in at the same moment and made it first.


def open_session(result: dict) -> dict:
    """Only the ID token is returned; see auth.read_token."""
    welcome(read_token(result["IdToken"])["sub"])
    return {"token": result["IdToken"], "expiresAt": db.now() + timedelta(seconds=result["ExpiresIn"])}


@router.post("/sessions", response_model=s.DemoSession, status_code=201, responses={202: {"model": s.SecondStep}})
def sign_in(body: s.SessionCreate):
    try:
        answer = check_password(body.email, body.password)
        if "AuthenticationResult" not in answer:
            user = cognito().admin_get_user(UserPoolId=os.environ["MEMBERS_POOL_ID"], Username=body.email)
            return JSONResponse({"ticket": seal("sign-in", name=user["Username"], session=answer["Session"])}, 202)
    except ClientError as error:
        raise explain(error) from None
    return open_session(answer["AuthenticationResult"])


@router.post("/sessions/code", response_model=s.DemoSession, status_code=201)
def finish_sign_in(body: s.SecondStepCode):
    """The second step, for accounts with an authenticator app. Cognito stops guessing."""
    ticket = unseal("sign-in", body.ticket)
    if not ticket:
        raise HTTPException(401, "That took too long. Please sign in again.")
    return open_session(check_app_code(ticket["name"], ticket["session"], body.code))
