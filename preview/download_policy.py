"""HTTPS origin and archive resource limits for optional runtime preparation."""

from __future__ import annotations

import stat
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

DOWNLOAD_HOSTS = frozenset({"nodejs.org", "wordpress.org", "downloads.wordpress.org"})
MAX_DOWNLOAD_BYTES = 256 * 1024 * 1024
MAX_ARCHIVE_BYTES = 2 * 1024 * 1024 * 1024
MAX_ARCHIVE_FILE_BYTES = 256 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 50_000


def validate_download_url(url: str) -> None:
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.hostname not in DOWNLOAD_HOSTS
            or parts.username is not None or parts.password is not None
            or parts.port not in (None, 443)):
        raise ValueError("Untrusted preview runtime download origin")


class DownloadRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_download_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_download(url: str, *, timeout: int = 15):
    validate_download_url(url)
    return build_opener(DownloadRedirect()).open(url, timeout=timeout)


def validate_archive(archive: zipfile.ZipFile, destination: Path) -> None:
    """Validate all metadata before extracting or testing CRCs."""
    entries = archive.infolist()
    if len(entries) > MAX_ARCHIVE_ENTRIES:
        raise ValueError("Preview archive has too many entries")
    total = 0
    seen: set[str] = set()
    root = destination.resolve()
    for entry in entries:
        name = entry.filename.replace("\\", "/")
        parts = PurePosixPath(name).parts
        target = destination / name
        if (not parts or name.startswith("/") or any(part in {"..", "."} or ":" in part for part in parts)
                or not target.resolve().is_relative_to(root)
                or stat.S_ISLNK(entry.external_attr >> 16)):
            raise ValueError("Unsafe preview archive path")
        key = name.rstrip("/").casefold()
        if key in seen:
            raise ValueError("Duplicate preview archive path")
        seen.add(key)
        total += entry.file_size
        if entry.file_size > MAX_ARCHIVE_FILE_BYTES or total > MAX_ARCHIVE_BYTES:
            raise ValueError("Preview archive exceeds extraction size limit")
