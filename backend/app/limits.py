"""Fair shares: one visitor can never use up the demo for everyone else."""

import hashlib
import hmac
import ipaddress
import os

from fastapi import HTTPException, Request

import db
from regions import viewer

CHANGES_PER_DAY = int(os.environ.get("CHANGES_PER_VISITOR", "300"))
_full: set[tuple[str, str, str]] = set()  # Already refused today, so a flood costs no database writes.


def visitor(request: Request) -> str:
    """A code for the visitor's network. It changes every day, and the address itself is never stored."""
    try:
        ip = ipaddress.ip_address(viewer(request))
        # A home with IPv6 has a whole /64 of addresses.
        network = str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)
    except ValueError:
        network = "unknown"
    secret = os.environ.get("DEMO_PASSWORD", "local")
    return hmac.new(secret.encode(), f"{db.today()} {network}".encode(), hashlib.sha256).hexdigest()[:20]


def share(request: Request, name: str, most: int) -> bool:
    """Counts one use. False once this visitor has had their share of today."""
    key = (str(db.today()), name, visitor(request))
    if key in _full:
        return False
    if db.count_today(name, most, key[2]):
        return True
    if len(_full) > 5000:
        _full.clear()
    _full.add(key)
    return False


def fair_use(request: Request) -> None:
    """Runs before every request that could change something."""
    if request.method not in ("GET", "HEAD", "OPTIONS") and not share(request, "changes", CHANGES_PER_DAY):
        raise HTTPException(429, "You have made a lot of changes today. Please come back tomorrow.")
