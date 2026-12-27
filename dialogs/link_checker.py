"""Cancelable asynchronous HTTP header checks, started only by the user.

One request at a time uses Qt's event-driven network API. The timer is an
absolute per-request deadline, never a document scan or background scheduler.
"""

from __future__ import annotations

import ipaddress
from collections import deque
from collections.abc import Callable
from typing import cast
from urllib.parse import urljoin, urlsplit

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtNetwork import (
    QHostInfo,
    QNetworkAccessManager,
    QNetworkProxy,
    QNetworkReply,
    QNetworkRequest,
)

from links.check_targets import HttpCheckResult, canonical_check_url
from links.network_policy import (
    MAX_CHECK_TIME_MS,
    MAX_CHECK_URLS,
    MAX_RESPONSE_BYTES,
    MAX_URL_LENGTH,
    AddressBlocked,
    PinnedTarget,
    pinned_target,
)


class LinkChecker(QObject):
    result_ready = Signal(object)
    progress = Signal(int, int)
    finished = Signal()
    _advance = Signal()

    def __init__(self, parent: QObject | None = None, *, manager: QNetworkAccessManager | None = None) -> None:
        super().__init__(parent)
        self.manager = manager if manager is not None else QNetworkAccessManager(self)
        if isinstance(self.manager, QNetworkAccessManager):
            # A proxy could resolve the original Host again, defeating IP pinning.
            self.manager.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._timeout)
        self.total_timer = QTimer(self)
        self.total_timer.setSingleShot(True)
        self.total_timer.timeout.connect(self._total_timeout)
        self._advance.connect(self._next, Qt.ConnectionType.QueuedConnection)
        self.lookup_id = -1
        self.generation = 0
        self.active = False
        self.allow_private_network = False
        self.reply: QNetworkReply | None = None
        self.queue: deque[str] = deque()
        self.running = False
        self.timeout_ms = 10000
        self.redirect_limit = 5
        self.requested_url = ""
        self.current_url = ""
        self.method = "HEAD"
        self.redirects: list[str] = []
        self.seen: set[str] = set()
        self.completed = 0
        self.total = 0

    def start(
        self, urls: list[str], *, timeout_ms: int = 10000, redirect_limit: int = 5,
        allow_private_network: bool = False, total_timeout_ms: int = MAX_CHECK_TIME_MS,
    ) -> None:
        if self.running:
            raise ValueError("check_already_running")
        if (not 1 <= timeout_ms <= 60000 or not 0 <= redirect_limit <= 10
                or not 1 <= total_timeout_ms <= MAX_CHECK_TIME_MS):
            raise ValueError("invalid_check_limits")
        if len(urls) > MAX_CHECK_URLS or any(len(url) > MAX_URL_LENGTH for url in urls):
            raise ValueError("check_input_limit")
        prepared = [canonical_check_url(url) for url in urls]
        self.queue = deque(dict.fromkeys(url for url in prepared if url is not None))
        self.timeout_ms, self.redirect_limit = timeout_ms, redirect_limit
        self.completed, self.total = 0, len(self.queue)
        self.running = True
        self.active = False
        self.allow_private_network = allow_private_network
        self.total_timer.start(total_timeout_ms)
        self.progress.emit(0, self.total)
        self._next()

    def _next(self) -> None:
        if not self.running or self.active:
            return
        if not self.queue:
            self.running = False
            self.total_timer.stop()
            self.finished.emit()
            return
        self.requested_url = self.current_url = self.queue.popleft()
        self.active = True
        self.method = "HEAD"
        self.redirects = []
        self.seen = {self.current_url}
        self.timer.start(self.timeout_ms)
        self._request()

    def _request(self) -> None:
        self.generation += 1
        generation = self.generation
        host = urlsplit(self.current_url).hostname or ""
        try:
            ipaddress.ip_address(host)
        except ValueError:
            def resolved(info: QHostInfo) -> None:
                if not self.running or generation != self.generation:
                    return
                self.lookup_id = -1
                if info.error() != QHostInfo.HostInfoError.NoError:
                    self._complete("dns_error", defer_next=True)
                    return
                self._resolved([address.toString() for address in info.addresses()])

            # PySide's stub mislabels the callable overload as an instance
            # method; the native binding returns a cancellable lookup ID.
            lookup = cast(Callable[[str, Callable[[QHostInfo], None]], int], QHostInfo.lookupHost)
            self.lookup_id = lookup(host, resolved)
        else:
            self._resolved([host])

    def _resolved(self, addresses: list[str]) -> None:
        try:
            target = pinned_target(self.current_url, addresses, allow_private=self.allow_private_network)
        except AddressBlocked:
            self._complete("address_blocked", defer_next=True)
            return
        self._send_request(target)

    def _send_request(self, target: PinnedTarget) -> None:
        request = QNetworkRequest(QUrl(target.network_url, QUrl.ParsingMode.StrictMode))
        request.setRawHeader(b"Host", target.host_header.encode("ascii"))
        request.setPeerVerifyName(target.peer_name)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setAttribute(QNetworkRequest.Attribute.CookieLoadControlAttribute, QNetworkRequest.LoadControl.Manual)
        request.setAttribute(QNetworkRequest.Attribute.CookieSaveControlAttribute, QNetworkRequest.LoadControl.Manual)
        request.setAttribute(QNetworkRequest.Attribute.AuthenticationReuseAttribute, QNetworkRequest.LoadControl.Manual)
        request.setRawHeader(b"User-Agent", b"RegexPad-LinkCheck/1.0")
        if self.method == "GET":
            request.setRawHeader(b"Range", b"bytes=0-0")
            reply = self.manager.get(request)
        else:
            reply = self.manager.head(request)
        self.reply = reply
        reply.setReadBufferSize(1024)
        reply.finished.connect(self._reply_finished)
        reply.metaDataChanged.connect(self._headers_received)
        reply.downloadProgress.connect(self._download_progress)

    def _cancel_lookup(self) -> None:
        self.generation += 1
        if self.lookup_id >= 0:
            QHostInfo.abortHostLookup(self.lookup_id)
            self.lookup_id = -1

    def _release_reply(self, *, abort: bool = False) -> None:
        self.timer.stop()
        self._cancel_lookup()
        reply, self.reply = self.reply, None
        if reply is not None:
            reply.finished.disconnect(self._reply_finished)
            reply.metaDataChanged.disconnect(self._headers_received)
            reply.downloadProgress.disconnect(self._download_progress)
            if abort:
                reply.abort()
            reply.deleteLater()

    def _headers_received(self) -> None:
        if self.reply is None:
            return
        header_bytes = sum(k.size() + v.size() + 4 for k, v in self.reply.rawHeaderPairs())
        if header_bytes > MAX_RESPONSE_BYTES:
            self._release_reply(abort=True)
            self._complete("response_limit")
            return
        # GET is only a HEAD fallback. Headers suffice; do not download articles.
        if self.method == "GET" and self.reply is not None:
            status = self.reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            if isinstance(status, int) and status >= 200:
                self._handle_reply(early=True)

    def _download_progress(self, received: int, total: int) -> None:
        if self.running and self.reply is not None and received > MAX_RESPONSE_BYTES:
            self._release_reply(abort=True)
            self._complete("response_limit")

    def _reply_finished(self) -> None:
        self._handle_reply()

    def _handle_reply(self, *, early: bool = False) -> None:
        reply = self.reply
        if reply is None or not self.running:
            return
        raw_status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        status = raw_status if isinstance(raw_status, int) else None
        redirect = reply.attribute(QNetworkRequest.Attribute.RedirectionTargetAttribute)
        error = reply.error()
        detail = error.name  # Never retain URL-bearing server/Qt error strings.
        remaining_ms = max(1, self.timer.remainingTime())
        self._release_reply(abort=early)
        if status is None or (error != QNetworkReply.NetworkError.NoError and status < 400):
            self._complete("network_error", status, detail)
        elif status in {301, 302, 303, 307, 308}:
            self.timer.start(remaining_ms)
            self._redirect(redirect, status)
        elif status in {405, 501} and self.method == "HEAD":
            self.method = "GET"
            self.timer.start(remaining_ms)
            self._request()
        else:
            outcome = "ok" if 200 <= status < 300 else "restricted" if status in {401, 403, 429} else "http_error"
            self._complete(outcome, status)

    def _redirect(self, destination: object, status: int) -> None:
        raw = bytes(destination.toEncoded().data()).decode("ascii") if isinstance(destination, QUrl) else ""
        target = canonical_check_url(urljoin(self.current_url, raw)) if raw else None
        if target is None or (urlsplit(self.current_url).scheme == "https" and urlsplit(target).scheme != "https"):
            self._complete("redirect_blocked", status)
        elif target in self.seen:
            self._complete("redirect_loop", status)
        elif len(self.redirects) >= self.redirect_limit:
            self._complete("redirect_limit", status)
        else:
            self.redirects.append(target)
            self.seen.add(target)
            self.current_url = target
            self._request()

    def _complete(
        self, outcome: str, status: int | None = None, detail: str = "", *, defer_next: bool = False,
    ) -> None:
        self.timer.stop()
        self.active = False
        result = HttpCheckResult(self.requested_url, self.current_url, outcome,
                                 status, tuple(self.redirects), detail)
        self.completed += 1
        self.result_ready.emit(result)
        self.progress.emit(self.completed, self.total)
        if defer_next:
            self._advance.emit()
        else:
            self._next()

    def _timeout(self) -> None:
        if self.active and self.running:
            self._release_reply(abort=True)
            self._complete("timeout")

    def _total_timeout(self) -> None:
        self._stop("total_timeout")

    def cancel(self) -> None:
        self._stop("cancelled")

    def _stop(self, outcome: str) -> None:
        if not self.running:
            return
        pending = ([self.requested_url] if self.active else []) + list(self.queue)
        self.running = False
        self.active = False
        self.total_timer.stop()
        self.queue.clear()
        self._release_reply(abort=True)
        for url in pending:
            self.completed += 1
            self.result_ready.emit(HttpCheckResult(url, url, outcome))
        self.progress.emit(self.completed, self.total)
        self.finished.emit()
