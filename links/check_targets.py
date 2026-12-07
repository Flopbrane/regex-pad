"""Offline preparation and result types for explicitly requested HTTP checks."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from links.classifier import LinkKind, classify_link
from links.html_links import HtmlLink


@dataclass(frozen=True)
class HttpCheckResult:
    requested_url: str
    final_url: str
    outcome: str
    status: int | None = None
    redirects: tuple[str, ...] = ()
    detail: str = ""


def canonical_check_url(href: str) -> str | None:
    """Prepare HTTP(S) only; preserve path/query, omit fragments, use HTTPS for //.

    Relative links require a trusted article URL and are deliberately excluded.
    No DNS, I/O, HTML decoding or percent decoding is performed here.
    """
    if classify_link(href).kind not in {LinkKind.INTERNAL, LinkKind.EXTERNAL}:
        return None
    absolute = "https:" + href if href.startswith("//") else href
    parts = urlsplit(absolute)
    host = classify_link(absolute).host
    authority = f"[{host}]" if ":" in host else host
    if parts.port is not None and parts.port != (443 if parts.scheme.lower() == "https" else 80):
        authority += f":{parts.port}"
    return urlunsplit((parts.scheme.lower(), authority, parts.path or "/", parts.query, ""))


def check_targets(links: tuple[HtmlLink, ...]) -> dict[str, tuple[int, ...]]:
    """Map unique canonical request URLs to all corresponding list rows."""
    targets: dict[str, list[int]] = {}
    for row, link in enumerate(links):
        url = canonical_check_url(link.value("href")) if link.editable else None
        if url is not None:
            targets.setdefault(url, []).append(row)
    return {url: tuple(rows) for url, rows in targets.items()}
