"""Who is calling, and what their role allows."""

import json
import os
import time
import urllib.request
from collections import defaultdict
from dataclasses import dataclass

import jwt
from fastapi import Depends, Header, HTTPException

import db

ROLES = ("patient", "staff", "accountant", "doctor", "admin")
ON_REQUEST = ("staff", "accountant", "doctor")  # What an approved visitor can become. Never admin.
_keys: dict = {}
_fetched: defaultdict[str, float] = defaultdict(float)


@dataclass(frozen=True)
class User:
    id: str
    name: str
    roles: tuple[str, ...]
    patient_id: str | None = None
    staff_id: str | None = None
    # What a visitor called themselves at sign-up. Only /me returns it; everything else sees the alias in `name`.
    own_name: str | None = None
    # The Cognito user name of an account the visitor made. Empty for the shared demo logins, which nobody may change.
    account: str | None = None
    # The person who runs this site, not the demo admin that everyone can open. Set by scripts/set-owner.sh only.
    owner: bool = False

    def is_a(self, *roles: str) -> bool:
        return bool(set(roles) & set(self.roles))


def issuer(pool: str) -> str:
    return f"https://cognito-idp.{pool.split('_')[0]}.amazonaws.com/{pool}"


def doors() -> dict[str, str]:
    """The two places a login may come from, and the app each was made for: the shared demo logins, and
    the accounts that visitors create themselves."""
    pairs = (("USER_POOL_ID", "CLIENT_ID"), ("MEMBERS_POOL_ID", "MEMBERS_CLIENT_ID"))
    return {issuer(os.environ[pool]): os.environ[client] for pool, client in pairs if os.environ.get(pool)}


def is_member(claims: dict) -> bool:
    return bool(os.environ.get("MEMBERS_POOL_ID")) and claims["iss"] == issuer(os.environ["MEMBERS_POOL_ID"])


def _signing_key(source: str, kid: str):
    # Unknown key: fetch again, but at most once a minute from each door.
    if kid not in _keys and time.time() - _fetched[source] > 60:
        with urllib.request.urlopen(source + "/.well-known/jwks.json", timeout=3) as answer:
            _keys.update({key["kid"]: jwt.PyJWK(key).key for key in json.load(answer)["keys"]})
        _fetched[source] = time.time()
    return _keys[kid]


def read_token(token: str) -> dict:
    """Accepts Cognito ID tokens only. Unlike access tokens they cannot be used
    to change the account itself, so a shared demo login stays intact."""
    # Read without trust, only to choose between our own two doors. Everything is checked right after.
    source, allowed = jwt.decode(token, options={"verify_signature": False}).get("iss"), doors()
    if not isinstance(source, str) or source not in allowed:
        raise jwt.InvalidIssuerError("not one of ours")
    key = _signing_key(source, jwt.get_unverified_header(token)["kid"])
    claims = jwt.decode(token, key, algorithms=["RS256"], audience=allowed[source],
                        issuer=source, options={"require": ["exp", "iat", "iss", "aud", "sub"]})
    if claims.get("token_use") != "id":
        raise jwt.InvalidTokenError("wrong token type")
    return claims


def signed_in(x_clinic_token: str = Header(default="", max_length=4096)) -> User:
    # The Authorization header is taken: CloudFront uses it to sign requests.
    try:
        claims = read_token(x_clinic_token)
    except (jwt.PyJWTError, KeyError):
        raise HTTPException(401, "Please sign in again.") from None
    link = db.get(f"USER#{claims['sub']}", "LINK") or {}
    if is_member(claims):
        # Everyone who signs up is a patient until the owner approves another role, which is kept in our database and
        # never in the login. The nightly reset removes the link; signing in makes a new one, as a patient.
        # A new password ends every session that began before it.
        if not link.get("member") or claims["iat"] < link.get("since", 0):
            raise HTTPException(401, "Please sign in again.")
        owner = "owner" in claims.get("cognito:groups", [])
        role = "admin" if owner else link["role"] if link.get("role") in ON_REQUEST else "patient"
        return User(claims["sub"], link["name"], (role,), link["patientId"], link.get("staffId") or None,
                    own_name=claims.get("name"), account=claims["cognito:username"], owner=owner)
    roles = tuple(role for role in claims.get("cognito:groups", []) if role in ROLES)
    return User(claims["sub"], link.get("name", "New user"), roles, link.get("patientId"), link.get("staffId"))


def allow(*roles: str):
    def check(user: User = Depends(signed_in)) -> User:
        if not user.is_a(*roles):
            raise HTTPException(403, "Your role cannot do this.")
        return user
    return Depends(check)
