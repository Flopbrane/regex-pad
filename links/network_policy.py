"""Validate every resolved address and pin a manual link check to one IP."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

MAX_CHECK_URLS = 200
MAX_URL_LENGTH = 8192
MAX_RESPONSE_BYTES = 64 * 1024
MAX_CHECK_TIME_MS = 120_000
_HTTP_URL = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


class AddressBlocked(ValueError):
    """A destination cannot be used under the current per-run permission."""


def permitted_address(value: str, *, allow_private: bool = False) -> bool:
    """Reject special destinations, including embedded private IPv4 addresses."""
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    if "%" in value or address.is_unspecified or address.is_multicast:
        return False
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return permitted_address(str(address.ipv4_mapped), allow_private=allow_private)
        if address.sixtofour is not None and not permitted_address(str(address.sixtofour)):
            return False
        if address.teredo is not None:
            return False
        # Translation prefixes can embed private IPv4 targets. Public checks
        # accept native global unicast only, rather than guessing NAT64 routes.
        if not allow_private and address not in ipaddress.ip_network("2000::/3"):
            return False
    if allow_private:
        private_ranges = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16") if address.version == 4 else ("fc00::/7",)
        return (address.is_loopback or address.is_link_local
                or any(address in ipaddress.ip_network(network) for network in private_ranges)
                or (address.is_global and not address.is_reserved))
    return address.is_global and not getattr(address, "is_site_local", False)


@dataclass(frozen=True)
class PinnedTarget:
    network_url: str
    host_header: str
    peer_name: str


def pinned_target(url: str, addresses: list[str], *, allow_private: bool = False) -> PinnedTarget:
    """Reject mixed public/private DNS answers; never let Qt resolve a second time."""
    if not addresses or any(not permitted_address(a, allow_private=allow_private) for a in addresses):
        raise AddressBlocked("address_blocked")
    parts = urlsplit(url)
    host = parts.hostname or ""
    ip = ipaddress.ip_address(addresses[0]).compressed
    network_authority = f"[{ip}]" if ":" in ip else ip
    host_header = f"[{host}]" if ":" in host else host
    if parts.port is not None:
        network_authority += f":{parts.port}"
        host_header += f":{parts.port}"
    return PinnedTarget(
        urlunsplit((parts.scheme, network_authority, parts.path, parts.query, "")),
        host_header,
        host,
    )


def redacted_url(url: str) -> str:
    """Keep a useful origin without credentials, path, query values or fragments."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        authority = f"[{host}]" if ":" in host else host
        if parts.port is not None:
            authority += f":{parts.port}"
        return urlunsplit((parts.scheme, authority, "/[redacted]", "", ""))
    except ValueError:
        return "[redacted]"


def redact_urls(message: str) -> str:
    """Remove HTTP URL secrets from log messages, including exception text."""
    return _HTTP_URL.sub(lambda match: redacted_url(match.group()), message)
