"""Who is calling, and what their role allows."""

import json
import os
import time
import urllib.request
from dataclasses import dataclass

import jwt
from fastapi import Depends, Header, HTTPException

import db

ROLES = ("patient", "staff", "accountant", "doctor", "admin")
_keys: dict = {}
_fetched = 0.0


@dataclass(frozen=True)
class User:
    id: str
    name: str
    roles: tuple[str, ...]
    patient_id: str | None = None
    staff_id: str | None = None

    def is_a(self, *roles: str) -> bool:
        return bool(set(roles) & set(self.roles))


def issuer() -> str:
    pool = os.environ["USER_POOL_ID"]
    return f"https://cognito-idp.{pool.split('_')[0]}.amazonaws.com/{pool}"


def _signing_key(kid: str):
    global _keys, _fetched
    # Unknown key: fetch again, but at most once a minute.
    if kid not in _keys and time.time() - _fetched > 60:
        with urllib.request.urlopen(issuer() + "/.well-known/jwks.json", timeout=3) as answer:
            _keys = {key["kid"]: jwt.PyJWK(key).key for key in json.load(answer)["keys"]}
        _fetched = time.time()
    return _keys[kid]


def read_token(token: str) -> dict:
    """Accepts Cognito ID tokens only. Unlike access tokens they cannot be used
    to change the account itself, so a shared demo login stays intact."""
    key = _signing_key(jwt.get_unverified_header(token)["kid"])
    claims = jwt.decode(token, key, algorithms=["RS256"], audience=os.environ["CLIENT_ID"],
                        issuer=issuer(), options={"require": ["exp", "iss", "aud", "sub"]})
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
    roles = tuple(role for role in claims.get("cognito:groups", []) if role in ROLES)
    return User(claims["sub"], link.get("name", "New user"), roles, link.get("patientId"), link.get("staffId"))


def allow(*roles: str):
    def check(user: User = Depends(signed_in)) -> User:
        if not user.is_a(*roles):
            raise HTTPException(403, "Your role cannot do this.")
        return user
    return Depends(check)
