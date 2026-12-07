"""Classify decoded href values without rewriting text or accessing the network.

This is a conservative classification policy, not a browser URL parser or a
security sanitizer. Callers extract/decode HTML attributes exactly once before
calling it. SPECIAL never means safe to open (it includes javascript and data).
"""

from __future__ import annotations

import ipaddress
import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlsplit

_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_BAD_PERCENT = re.compile(r"%(?![0-9a-fA-F]{2})")
_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")


class LinkKind(StrEnum):
    """Categories are disjoint; relative links are not assumed to be internal."""

    EXTERNAL = "external"
    INTERNAL = "internal"
    PAGE = "page"
    RELATIVE = "relative"
    SPECIAL = "special"
    EMPTY = "empty"
    INVALID = "invalid"


def _has_forbidden_characters(value: str) -> bool:
    return any(
        char.isspace()
        or unicodedata.category(char) in {"Cc", "Cf", "Cs"}
        or char in '\\<>"`{}|^'
        for char in value
    )


def _canonical_host(host: str) -> str:
    """Normalize a host only, never a URL, port, path or wildcard."""
    if not host or _has_forbidden_characters(host) or "%" in host:
        raise ValueError("invalid_host")
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
        return ipaddress.IPv6Address(host).compressed
    if ":" in host:
        return ipaddress.IPv6Address(host).compressed
    try:
        return str(ipaddress.IPv4Address(host))
    except ValueError:
        pass
    # Reject lossy IDNA 2003 mappings (e.g. sharp-s -> ss) rather than risk
    # classifying a different browser host as internal. This is not UTS #46.
    host = host.lower().translate(str.maketrans({"。": ".", "．": ".", "｡": "."}))
    for label in host.split("."):
        if not label:
            continue  # Empty labels are checked below; one trailing dot is OK.
        encoded = label.encode("idna")
        decoded = encoded.decode("idna")
        if not label.isascii() and decoded != unicodedata.normalize("NFC", label):
            raise ValueError("ambiguous_idna_mapping")
    host = host.encode("idna").decode("ascii").lower()
    host = host.removesuffix(".")
    if (
        not host
        or len(host) > 253
        or all(char in "0123456789." for char in host)
        or any(not _DNS_LABEL.fullmatch(label) for label in host.split("."))
    ):
        raise ValueError("invalid_host")
    # Browsers may interpret hexadecimal or abbreviated numeric hosts as IPs.
    if re.fullmatch(r"(?:0x[0-9a-f]+|[0-9]+)(?:\.(?:0x[0-9a-f]+|[0-9]+))*", host):
        raise ValueError("ambiguous_numeric_host")
    return host


def _is_ip_address(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


@dataclass(frozen=True)
class SiteDomainPolicy:
    """Validated host names for a future local settings adapter.

    Domains contain no scheme, port, path, credentials or wildcard. Matching
    ignores HTTP/HTTPS and port. Subdomains (including www) require an explicit
    entry or include_subdomains=True; IP addresses always match exactly.
    Invalid configuration raises ValueError instead of being silently ignored.
    """

    domains: tuple[str, ...] = ()
    include_subdomains: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "domains", tuple(dict.fromkeys(_canonical_host(host) for host in self.domains))
        )

    def matches(self, host: str) -> bool:
        """Match a canonical host returned by the classifier."""
        if host in self.domains:
            return True
        return self.include_subdomains and not _is_ip_address(host) and any(
            not _is_ip_address(domain) and host.endswith("." + domain)
            for domain in self.domains
        )


@dataclass(frozen=True)
class LinkClassification:
    """Original input and classification, with a stable diagnostic reason."""

    href: str
    kind: LinkKind
    scheme: str = ""
    host: str = ""
    reason: str = ""


def classify_link(
    href: str, policy: SiteDomainPolicy | None = None,
) -> LinkClassification:
    """Classify one href; never trim, repair, resolve, decode or open it.

    HTTP(S) and //host URLs are compared with the supplied domain policy.
    Without configured domains they are EXTERNAL; future bulk editing must
    require user configuration first. Fragment-only references (including #)
    are PAGE; paths and query-only references are RELATIVE, without resolving
    against a base URL. All other syntactically named schemes are SPECIAL;
    their protocol-specific syntax and safety are deliberately not validated.
    """
    if not href:
        return LinkClassification(href, LinkKind.EMPTY)
    if _has_forbidden_characters(href):
        return LinkClassification(href, LinkKind.INVALID, reason="forbidden_character")
    if _BAD_PERCENT.search(href):
        return LinkClassification(href, LinkKind.INVALID, reason="invalid_percent_escape")
    if href.startswith("#"):
        return LinkClassification(href, LinkKind.PAGE)
    scheme_match = _SCHEME.match(href)
    scheme = scheme_match.group()[:-1].lower() if scheme_match else ""
    if scheme and scheme not in {"http", "https"}:
        # Windows drive paths must not be confused with custom URI schemes.
        if len(scheme) == 1:
            return LinkClassification(href, LinkKind.INVALID, scheme, reason="drive_or_scheme")
        return LinkClassification(href, LinkKind.SPECIAL, scheme)
    if not scheme and not href.startswith("//"):
        if ":" in re.split(r"[/\?#]", href, maxsplit=1)[0]:
            return LinkClassification(href, LinkKind.INVALID, reason="invalid_scheme")
        return LinkClassification(href, LinkKind.RELATIVE)
    try:
        parts = urlsplit(href)
        if not parts.netloc or not parts.hostname:
            raise ValueError("missing_host")
        if "@" in parts.netloc:
            raise ValueError("credentials_not_supported")
        port = parts.port  # Access explicitly: urllib validates ports lazily.
        if parts.netloc.endswith(":") or port == 0:
            raise ValueError("invalid_port")
        # urlsplit tolerates suffix text after a closing IPv6 bracket.
        if parts.netloc.startswith("[") and not re.fullmatch(
            r"\[[^\]]+\](?::[0-9]+)?", parts.netloc
        ):
            raise ValueError("invalid_authority")
        if parts.netloc.startswith("["):
            # IPvFuture is outside the supported HTTP host policy.
            ipaddress.IPv6Address(parts.hostname)
        host = _canonical_host(parts.hostname)
    except (ValueError, UnicodeError):
        return LinkClassification(href, LinkKind.INVALID, scheme, reason="invalid_http_url")
    kind = LinkKind.INTERNAL if policy is not None and policy.matches(host) else LinkKind.EXTERNAL
    return LinkClassification(href, kind, scheme, host)
