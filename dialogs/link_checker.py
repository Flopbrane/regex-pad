"""Cancelable asynchronous HTTP header checks, started only by the user.

One request at a time uses Qt's event-driven network API. The timer is an
absolute per-request deadline, never a document scan or background scheduler.
"""

from __future__ import annotations

from collections import deque
from urllib.parse import urljoin, urlsplit

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from links.check_targets import HttpCheckResult, canonical_check_url


class LinkChecker(QObject):
    result_ready = Signal(object)
    progress = Signal(int, int)
    finished = Signal()

    def __init__(self, parent: QObject | None = None, *, manager: QNetworkAccessManager | None = None) -> None:
        super().__init__(parent)
        self.manager = manager if manager is not None else QNetworkAccessManager(self)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._timeout)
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

    def start(self, urls: list[str], *, timeout_ms: int = 10000, redirect_limit: int = 5) -> None:
        if self.running:
            raise ValueError("check_already_running")
        if not 1 <= timeout_ms <= 60000 or not 0 <= redirect_limit <= 10:
            raise ValueError("invalid_check_limits")
        prepared = [canonical_check_url(url) for url in urls]
        self.queue = deque(dict.fromkeys(url for url in prepared if url is not None))
        self.timeout_ms, self.redirect_limit = timeout_ms, redirect_limit
        self.completed, self.total = 0, len(self.queue)
        self.running = True
        self.progress.emit(0, self.total)
        self._next()

    def _next(self) -> None:
        if not self.running:
            return
        if not self.queue:
            self.running = False
            self.finished.emit()
            return
        self.requested_url = self.current_url = self.queue.popleft()
        self.method = "HEAD"
        self.redirects = []
        self.seen = {self.current_url}
        self._request()

    def _request(self) -> None:
        request = QNetworkRequest(QUrl(self.current_url, QUrl.ParsingMode.StrictMode))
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
        self.timer.start(self.timeout_ms)

    def _release_reply(self, *, abort: bool = False) -> None:
        self.timer.stop()
        reply, self.reply = self.reply, None
        if reply is not None:
            reply.finished.disconnect(self._reply_finished)
            reply.metaDataChanged.disconnect(self._headers_received)
            if abort:
                reply.abort()
            reply.deleteLater()

    def _headers_received(self) -> None:
        # GET is only a HEAD fallback. Headers suffice; do not download articles.
        if self.method == "GET" and self.reply is not None:
            status = self.reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            if isinstance(status, int) and status >= 200:
                self._handle_reply(early=True)

    def _reply_finished(self) -> None:
        self._handle_reply()

    def _handle_reply(self, *, early: bool = False) -> None:
        reply = self.reply
        if reply is None or not self.running:
            return
        raw_status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        status = raw_status if isinstance(raw_status, int) else None
        redirect = reply.attribute(QNetworkRequest.Attribute.RedirectionTargetAttribute)
        error, detail = reply.error(), reply.errorString()
        self._release_reply(abort=early)
        if status is None or (error != QNetworkReply.NetworkError.NoError and status < 400):
            self._complete("network_error", status, detail)
        elif status in {301, 302, 303, 307, 308}:
            self._redirect(redirect, status)
        elif status in {405, 501} and self.method == "HEAD":
            self.method = "GET"
            self._request()
        else:
            outcome = "ok" if 200 <= status < 300 else "restricted" if status in {401, 403, 429} else "http_error"
            self._complete(outcome, status)

    def _redirect(self, destination: object, status: int) -> None:
        raw = bytes(destination.toEncoded().data()).decode("ascii") if isinstance(destination, QUrl) else ""
        target = canonical_check_url(urljoin(self.current_url, raw)) if raw else None
        if target is None or (urlsplit(self.current_url).scheme == "https" and urlsplit(target).scheme != "https"):
            self._complete("redirect_blocked", status, raw)
        elif target in self.seen:
            self._complete("redirect_loop", status, target)
        elif len(self.redirects) >= self.redirect_limit:
            self._complete("redirect_limit", status, target)
        else:
            self.redirects.append(target)
            self.seen.add(target)
            self.current_url = target
            self._request()

    def _complete(self, outcome: str, status: int | None = None, detail: str = "") -> None:
        result = HttpCheckResult(self.requested_url, self.current_url, outcome,
                                 status, tuple(self.redirects), detail)
        self.completed += 1
        self.result_ready.emit(result)
        self.progress.emit(self.completed, self.total)
        self._next()

    def _timeout(self) -> None:
        if self.reply is not None and self.running:
            self._release_reply(abort=True)
            self._complete("timeout")

    def cancel(self) -> None:
        if not self.running:
            return
        pending = ([self.requested_url] if self.reply is not None else []) + list(self.queue)
        self.running = False
        self.queue.clear()
        self._release_reply(abort=True)
        for url in pending:
            self.completed += 1
            self.result_ready.emit(HttpCheckResult(url, url, "cancelled"))
        self.progress.emit(self.completed, self.total)
        self.finished.emit()
