import hashlib
from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network

from fastapi import Request

NETWORK = 64


def outside(address: str) -> IPv4Address | IPv6Address | None:
    try:
        place = ip_address(address)
    except ValueError:
        return None
    return None if place.is_loopback else place


def address_of(request: Request, behind_proxy: bool) -> str:
    seen = request.client.host if request.client else ""
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded if forwarded and (behind_proxy or not outside(seen)) else seen


def visitor_of(address: str, secret: str) -> str:
    place = outside(address)
    if not place:
        return ""
    if place.version == 6:
        address = str(ip_network(f"{place}/{NETWORK}", strict=False).network_address)
    return hashlib.blake2b(address.encode(), key=secret.encode()[:64], digest_size=12).hexdigest()
