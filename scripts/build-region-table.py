#!/usr/bin/env python3
"""Rebuilds backend/app/regions.bin, the internet addresses of the EEA, the UK and Switzerland.

Google's terms allow only its paid service for people there, so the free assistant is switched
off for them. Source: DB-IP Lite (https://db-ip.com, CC BY 4.0), as the CSV files of
https://github.com/sapics/ip-location-db.

Usage: scripts/build-region-table.py dbip-country-ipv4-num.csv dbip-country-ipv6-num.csv
"""

import csv
import pathlib
import sys
import zlib
from array import array

COUNTRIES = set("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE "
                "IS LI NO CH GB AX GF GP MQ RE YT MF SJ GI".split())


def bounds(path: str, shift: int) -> array:
    """start, end, start, end ... sorted, with neighbours joined."""
    joined: list[list[int]] = []
    rows = sorted((int(a) >> shift, int(b) >> shift) for a, b, code in csv.reader(open(path)) if code in COUNTRIES)
    for start, end in rows:
        if joined and start <= joined[-1][1] + 1:
            joined[-1][1] = max(joined[-1][1], end)
        else:
            joined.append([start, end])
    return array("Q", [value for pair in joined for value in pair])


v4, v6 = bounds(sys.argv[1], 0), bounds(sys.argv[2], 64)
if sys.byteorder != "little":
    v4.byteswap(), v6.byteswap()
target = pathlib.Path(__file__).parents[1] / "backend/app/regions.bin"
target.write_bytes(zlib.compress(len(v4).to_bytes(8, "little") + v4.tobytes() + v6.tobytes(), 9))
print(f"{target.name}: {len(v4) // 2} IPv4 and {len(v6) // 2} IPv6 ranges, {target.stat().st_size // 1024} KB")
