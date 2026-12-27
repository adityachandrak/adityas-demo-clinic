"""Working at the clinic: a visitor asks for a role, and the owner decides.

The demo admin login is open to everyone, so it cannot be the one who says yes: a visitor could approve themselves.
It may decide on the fictional sample requests only. Requests from real accounts wait for the owner, an account that
only someone with access to AWS can appoint (scripts/set-owner.sh).
"""

import os

from botocore.exceptions import ClientError
from fastapi import APIRouter, Depends, HTTPException

import accounts
import db
import schemas as s
from auth import ROLES, User, allow
from events import announce

router = APIRouter()
ASKS_PER_DAY = 3
NEXT = {"pending": {"approved", "declined"}, "approved": {"ended"}}


def own_account(user: User = allow(*ROLES)) -> User:
    if not user.account:
        raise HTTPException(403, "The shared demo logins have no account settings.")
    return user


Own = Depends(own_account)


def has_app(user: User) -> bool:
    try:
        known = accounts.cognito().admin_get_user(UserPoolId=os.environ["MEMBERS_POOL_ID"], Username=user.account)
    except ClientError as error:
        raise accounts.explain(error) from None
    return "SOFTWARE_TOKEN_MFA" in known.get("UserMFASettingList", [])


def current(user: User) -> dict | None:
    """The visitor's newest request. Read fresh: a decision counts at once."""
    link = db.get(f"USER#{user.id}", "LINK", fresh=True) or {}
    return db.get(f"ROLE#{link['request']}", fresh=True) if link.get("request") else None


def open_request(user: User) -> dict | None:
    """A request that is waiting or was approved. While there is one, the authenticator app must stay on."""
    request = current(user)
    return request if request and request["status"] in NEXT else None


def team_member(key: str, name: str, role: str) -> dict:
    return db.put({"PK": f"STAFF#{key}", "SK": "PROFILE", "GSI1PK": "STAFF", "GSI1SK": f"{name.lower()}#{key}",
                   "id": key, "name": name, "role": role, "active": True, "email": "visitor@example.com"})


def off_the_team(staff_id: str | None) -> list[dict]:
    """Shifts and leave go together with the person."""
    return [db.delete(row["PK"], row["SK"]) for row in db.query(f"STAFF#{staff_id}")] if staff_id else []


@router.get("/me/role-request", response_model=s.MyRole)
def get_my_role(user: User = Own):
    return {"role": user.roles[0], "request": current(user)}


@router.post("/me/role-request", response_model=s.RoleRequest, status_code=201)
def ask_for_role(body: s.RoleRequestCreate, user: User = Own):
    if user.owner:
        raise HTTPException(409, "You are the owner. There is nothing to ask for.")
    old = current(user)
    if old and old["status"] in NEXT:
        raise HTTPException(409, "You already have a request. Take it back before you ask for another role.")
    if not has_app(user):
        raise HTTPException(409, "Turn on the authenticator app first. The clinic's team always signs in with it.")
    if not db.count_today("asks", ASKS_PER_DAY, user.id):
        raise HTTPException(429, "You have asked often enough today. Please try again tomorrow.")
    key, at = db.new_id(), db.iso(db.now())
    # Only the alias: the demo admin, who is anyone, sees this list.
    item = {"PK": f"ROLE#{key}", "SK": "META", "GSI1PK": "ROLES", "GSI1SK": key, "id": key, "memberId": user.id,
            "name": user.name, "role": body.role, "status": "pending", "createdAt": at, "sample": False}
    db.write(db.put(item), db.update(f"USER#{user.id}", "LINK", when={"request": old["id"] if old else None},
                                     request=key), db.audit(user.id, "role.request", key))
    announce("role.requested", requestId=key)
    return item


def finish(item: dict, status: str, actor: str) -> dict:
    """Ends an approved role, or a request that was never decided. Counts from the very next click."""
    actions = [db.update(item["PK"], when={"status": item["status"]}, status=status),
               db.audit(actor, f"role.{status}", item["id"])]
    if item["status"] == "approved":
        actions += off_the_team(item.get("staffId"))
        if not item["sample"]:
            actions.append(db.update(f"USER#{item['memberId']}", "LINK", when={"request": item["id"]},
                                     role="", staffId=""))
    db.write(*actions)
    return item | {"status": status}


@router.post("/me/role-request/withdrawal", response_model=s.MyRole)
def give_up_role(user: User = Own):
    item = open_request(user)
    if not item:
        raise HTTPException(409, "There is no open request.")
    return {"role": "patient", "request": finish(item, "ended", user.id)}


@router.get("/role-requests", response_model=list[s.RoleRequest])
def list_role_requests(user: User = allow("admin")):
    return [item | {"canDecide": item["status"] in NEXT and (item["sample"] or user.owner)}
            for item in db.query("ROLES", index=True, newest=True)]


@router.patch("/role-requests/{requestId}", response_model=s.RoleRequest)
def decide_role(requestId: s.Id, body: s.RoleDecision, user: User = allow("admin")):
    item = db.get(f"ROLE#{requestId}", fresh=True)
    if not item:
        raise HTTPException(404, "No such request.")
    if not (item["sample"] or user.owner):
        raise HTTPException(403, "Only the clinic's owner can decide this one. This demo admin login is open to "
                                 "everyone, so it can decide on the sample requests only.")
    if body.status not in NEXT.get(item["status"], ()):
        raise HTTPException(409, f"A request that is {item['status']} cannot become {body.status}.")
    if body.status != "approved":
        return finish(item, body.status, user.id) | {"canDecide": False}
    staff_id = db.new_id()
    actions = [db.update(item["PK"], when={"status": "pending"}, status="approved", staffId=staff_id),
               team_member(staff_id, item["name"], item["role"]), db.audit(user.id, "role.approved", requestId)]
    if not item["sample"]:
        # Sessions from before this moment end, so the first session with the new role starts with the app's code.
        actions.append(db.update(f"USER#{item['memberId']}", "LINK", when={"request": requestId}, role=item["role"],
                                 staffId=staff_id, since=int(db.now().timestamp())))
    db.write(*actions)
    return item | {"status": "approved", "canDecide": True}
