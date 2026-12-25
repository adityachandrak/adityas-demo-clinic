"""Where the visitor is, only as far as Google's terms for its free service need it.

IP Geolocation by DB-IP (https://db-ip.com), CC BY 4.0. Rebuilt by scripts/build-region-table.py.
"""

import ipaddress
import pathlib
import zlib
from array import array
from bisect import bisect_right

from fastapi import Request

_tables: tuple[array, array] | None = None


def tables() -> tuple[array, array]:
    global _tables
    if _tables is None:
        raw = zlib.decompress(pathlib.Path(__file__).with_name("regions.bin").read_bytes())
        split = 8 + 8 * int.from_bytes(raw[:8], "little")
        v4, v6 = array("Q"), array("Q")
        v4.frombytes(raw[8:split])
        v6.frombytes(raw[split:])
        _tables = v4, v6
    return _tables


def viewer(request: Request) -> str:
    """CloudFront adds the visitor's real address last. Everything before it is only the visitor's claim."""
    hops = request.headers.get("x-forwarded-for", "").split(",")
    return hops[-1].strip() or (request.client.host if request.client else "")


def needs_paid_service(request: Request) -> bool:
    """Looks at both addresses we did not get from the visitor: CloudFront's and the connection's own."""
    return paid_only(viewer(request)) or paid_only(request.client.host if request.client else "")


def paid_only(address: str) -> bool:
    """True in the EEA, the UK and Switzerland, and whenever the address cannot be read."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return True
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    table, value = (tables()[0], int(ip)) if ip.version == 4 else (tables()[1], int(ip) >> 64)
    place = bisect_right(table, value)
    # An odd place is inside a range. A range's own last value lands just after it.
    return place % 2 == 1 or (place > 0 and table[place - 1] == value)
