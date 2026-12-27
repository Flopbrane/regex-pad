"""Display-only HTML policy shared with the disposable WordPress renderer."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from fileio.bounded_json import read_json

MAX_HTML_BYTES = 8 * 1024 * 1024


@lru_cache(maxsize=1)
def policy() -> dict:
    return read_json(Path(__file__).resolve().parents[1] / "resources/wordpress_preview/security-policy.json")


def content_security_policy(*, live: bool = False, allow_external_assets: bool = False) -> str:
    local = "'self' " if live else ""
    external = " http: https:" if allow_external_assets else ""
    framing = "frame-ancestors 'none'; " if live else ""
    return (
        "default-src 'none'; script-src 'none'; object-src 'none'; frame-src 'none'; "
        "connect-src 'none'; base-uri 'none'; form-action 'none'; " + framing +
        f"style-src {local}'unsafe-inline' data:{external}; img-src {local}data:{external}; "
        f"font-src {local}data:{external}; media-src {local}data:{external}"
    )


def safe_url(value: str, page_url: str, *, resource: bool, allow_external: bool = False) -> str | None:
    value = value.strip()
    if not value or "\\" in value or any(ord(char) < 32 or ord(char) == 127 for char in value):
        return None
    if value.startswith("#"):
        return value
    if resource and value.lower().startswith("data:"):
        mime = value[5:].split(";", 1)[0].split(",", 1)[0].lower()
        return value if mime in policy()["data_mimes"] and "," in value else None
    try:
        url = urljoin(page_url, value)
        parsed, origin = urlsplit(url), urlsplit(page_url)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username is not None or parsed.password is not None):
            return None
        same_origin = (parsed.scheme, parsed.hostname, parsed.port) == (origin.scheme, origin.hostname, origin.port)
        if not allow_external and (not resource or not same_origin):
            return None
        return url
    except ValueError:
        return None


def srcset_candidates(value: str) -> list[tuple[str, str]]:
    """Keep commas within data URLs; reject unsupported/ambiguous descriptors."""
    result = []
    position = 0
    while position < len(value) and len(result) < 128:
        while position < len(value) and value[position] in " \t\r\n\f,":
            position += 1
        start = position
        while position < len(value) and value[position] not in " \t\r\n\f":
            position += 1
        url = value[start:position]
        if not url:
            break
        descriptor = ""
        if url.endswith(","):
            url = url.rstrip(",")
        else:
            start = position
            while position < len(value) and value[position] != ",":
                position += 1
            descriptor = value[start:position].strip()
        if not descriptor or re.fullmatch(r"(?:[1-9]\d*[wh]|(?:\d+(?:\.\d+)?|\.\d+)x)", descriptor):
            result.append((url, descriptor))
    return result


def allowed_attributes(tag: str, attrs: list[tuple[str, str | None]]) -> list[tuple[str, str | None]]:
    definitions = policy()
    allowed = set(definitions["global_attributes"]) | set(definitions["tags"][tag])
    # HTML keeps the first duplicate attribute; preserve the same interpretation.
    result = {}
    for name, value in attrs:
        if name not in result and (name in allowed or re.fullmatch(r"(?:aria|data)-[a-z0-9_-]+", name)):
            result[name] = value
    if tag == "meta" and any(name == "http-equiv" for name, _ in attrs):
        return []
    if tag == "input":
        if (result.get("type") or "").lower() not in {"checkbox", "radio"}:
            return []
        result["disabled"] = None
    if tag == "button":
        result.update(type="button", disabled=None)
    return list(result.items())
