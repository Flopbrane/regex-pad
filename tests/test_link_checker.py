"""Manual-only asynchronous checks, with fakes and a local HTTP server."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import cast

import pytest
from PySide6.QtCore import QEventLoop, QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import (
    QHostAddress,
    QHostInfo,
    QNetworkAccessManager,
    QNetworkReply,
    QNetworkRequest,
)
from PySide6.QtWidgets import QApplication

from dialogs.link_checker import LinkChecker
from dialogs.link_dialogs import LinkManagerDialog
from dialogs.link_document_session import LinkDocumentSession
from editor.text_editor import TextEditor
from links.check_targets import HttpCheckResult, canonical_check_url, check_targets
from links.classifier import SiteDomainPolicy
from links.html_links import find_links
from links.network_policy import (
    MAX_CHECK_URLS,
    MAX_RESPONSE_BYTES,
    MAX_URL_LENGTH,
    permitted_address,
    pinned_target,
)

_NATIVE_LOOKUP = QHostInfo.lookupHost


@pytest.fixture
def app() -> QApplication:
    instance = QApplication.instance() or QApplication([])
    assert isinstance(instance, QApplication)
    return instance


class FakeReply(QObject):
    finished = Signal()
    metaDataChanged = Signal()
    downloadProgress = Signal(int, int)

    def __init__(self) -> None:
        super().__init__()
        self.status: int | None = None
        self.redirect: QUrl | None = None
        self.network_error = QNetworkReply.NetworkError.NoError
        self.aborted = False
        self.buffer_size = 0

    def attribute(self, key: QNetworkRequest.Attribute) -> object:
        if key == QNetworkRequest.Attribute.HttpStatusCodeAttribute:
            return self.status
        return self.redirect

    def error(self) -> QNetworkReply.NetworkError:
        return self.network_error

    def errorString(self) -> str:
        return "simulated error"

    def setReadBufferSize(self, size: int) -> None:
        self.buffer_size = size

    def rawHeaderPairs(self) -> list[tuple[bytes, bytes]]:
        return []

    def abort(self) -> None:
        self.aborted = True
        self.finished.emit()

    def respond(self, status: int | None, redirect: str = "", *, headers_only: bool = False) -> None:
        self.status = status
        self.redirect = QUrl(redirect) if redirect else None
        if headers_only:
            self.metaDataChanged.emit()
        else:
            self.finished.emit()


class FakeNetwork:
    def __init__(self) -> None:
        self.requests: list[tuple[str, QNetworkRequest]] = []
        self.replies: list[FakeReply] = []

    def _request(self, method: str, request: QNetworkRequest) -> FakeReply:
        self.requests.append((method, request))
        reply = FakeReply()
        self.replies.append(reply)
        return reply

    def head(self, request: QNetworkRequest) -> FakeReply:
        return self._request("HEAD", request)

    def get(self, request: QNetworkRequest) -> FakeReply:
        return self._request("GET", request)


def fake_checker() -> tuple[LinkChecker, FakeNetwork, list[HttpCheckResult]]:
    network = FakeNetwork()
    checker = LinkChecker(manager=cast(QNetworkAccessManager, network))
    results: list[HttpCheckResult] = []
    checker.result_ready.connect(results.append)
    return checker, network, results


@pytest.fixture(autouse=True)
def controlled_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unit tests use a fixed public answer and never query an external resolver."""
    def lookup(host: str, callback: Callable[[QHostInfo], None]) -> int:
        info = QHostInfo()
        info.setAddresses([QHostAddress("93.184.216.34")])
        callback(info)
        return -1

    monkeypatch.setattr(QHostInfo, "lookupHost", lookup)


@pytest.mark.parametrize(("href", "expected"), [
    ("HTTPS://EXAMPLE.COM:443/p?a=1&b=2#one", "https://example.com/p?a=1&b=2"),
    ("https://example.com", "https://example.com/"),
    ("http://example.com:80/", "http://example.com/"),
    ("//example.com/p#one", "https://example.com/p"),
    ("http://[::1]:8080/a", "http://[::1]:8080/a"),
    ("https://例え.テスト/記事", "https://xn--r8jz45g.xn--zckzah/記事"),
    ("/p", None), ("#id", None), ("mailto:x@y.test", None),
    ("javascript:alert(1)", None), ("https://user:pass@example.com", None),
])
def test_canonical_check_urls(href: str, expected: str | None) -> None:
    assert canonical_check_url(href) == expected


def test_preparation_deduplicates_rows_and_skips_ambiguous_anchors() -> None:
    source = ('<a href="https://example.com/p#one">1</a><a href="//EXAMPLE.COM/p#two">2</a>'
              '<a href="/relative">r</a><a href="https://bad.test" href="/x">bad</a>')
    assert check_targets(find_links(source)) == {"https://example.com/p": (0, 1)}


def test_checker_is_idle_until_start_and_deduplicates_requests(app: QApplication) -> None:
    checker, network, results = fake_checker()
    assert not network.requests
    assert not checker.timer.isActive()
    checker.start(["https://example.com#one", "https://EXAMPLE.COM:443/#two", "/relative"])
    assert len(network.requests) == 1
    network.replies[0].respond(200)
    assert not checker.running
    assert len(results) == 1 and results[0].outcome == "ok"
    assert results[0].requested_url == "https://example.com/"


@pytest.mark.parametrize(("status", "outcome"), [
    (204, "ok"), (404, "http_error"), (500, "http_error"),
    (401, "restricted"), (403, "restricted"), (429, "restricted"),
])
def test_http_results_do_not_call_access_denied_a_broken_link(
    app: QApplication, status: int, outcome: str,
) -> None:
    checker, network, results = fake_checker()
    checker.start(["https://example.com"])
    network.replies[0].respond(status)
    assert results[0].status == status
    assert results[0].outcome == outcome


@pytest.mark.parametrize("status", [405, 501])
def test_head_fallback_get_stops_after_headers(app: QApplication, status: int) -> None:
    checker, network, results = fake_checker()
    checker.start(["https://example.com"])
    network.replies[0].respond(status)
    assert [method for method, _ in network.requests] == ["HEAD", "GET"]
    assert network.requests[1][1].rawHeader("Range").data() == b"bytes=0-0"
    network.replies[1].respond(200, headers_only=True)
    assert network.replies[1].aborted
    assert network.replies[1].buffer_size == 1024
    assert results[0].outcome == "ok"


@pytest.mark.parametrize(("redirect", "outcome"), [
    ("file:///tmp/x", "redirect_blocked"),
    ("javascript:alert(1)", "redirect_blocked"),
    ("https://user:pass@example.com", "redirect_blocked"),
    ("http://example.com/p", "redirect_blocked"),
    ("/", "redirect_loop"),
    ("", "redirect_blocked"),
])
def test_redirect_boundaries(app: QApplication, redirect: str, outcome: str) -> None:
    checker, network, results = fake_checker()
    checker.start(["https://example.com"])
    network.replies[0].respond(302, redirect)
    assert len(network.requests) == 1
    assert results[0].outcome == outcome


def test_redirect_chain_and_limit(app: QApplication) -> None:
    checker, network, results = fake_checker()
    checker.start(["https://example.com"], redirect_limit=1)
    network.replies[0].respond(301, "/new")
    assert network.requests[1][1].url().toString() == "https://93.184.216.34/new"
    assert network.requests[1][1].rawHeader("Host").data() == b"example.com"
    assert network.requests[1][1].peerVerifyName() == "example.com"
    network.replies[1].respond(302, "/further")
    assert results[0].outcome == "redirect_limit"
    assert results[0].redirects == ("https://example.com/new",)
    assert results[0].final_url == "https://example.com/new"


def test_percent_encoded_redirect_is_not_decoded_into_invalid_whitespace(app: QApplication) -> None:
    checker, network, results = fake_checker()
    checker.start(["https://example.com"])
    network.replies[0].respond(302, "/a%20b?value=%2F")
    assert network.requests[1][1].url().toEncoded().data() == b"https://93.184.216.34/a%20b?value=%2F"
    network.replies[1].respond(200)
    assert results[0].outcome == "ok"


@pytest.mark.parametrize("error", [QNetworkReply.NetworkError.HostNotFoundError,
                                   QNetworkReply.NetworkError.SslHandshakeFailedError])
def test_network_errors_remain_distinct_from_http_errors(
    app: QApplication, error: QNetworkReply.NetworkError,
) -> None:
    checker, network, results = fake_checker()
    checker.start(["https://example.com"])
    network.replies[0].network_error = error
    network.replies[0].respond(None)
    assert results[0].outcome == "network_error"
    assert results[0].status is None


def test_timeout_releases_request_and_continues_queue(app: QApplication) -> None:
    checker, network, results = fake_checker()
    checker.start(["https://example.com", "https://other.test"])
    checker._timeout()
    assert network.replies[0].aborted
    assert results[0].outcome == "timeout"
    assert len(network.requests) == 2
    network.replies[1].respond(200)
    assert not checker.running and not checker.timer.isActive()


def test_cancel_aborts_inflight_and_never_starts_remaining_requests(app: QApplication) -> None:
    checker, network, results = fake_checker()
    checker.start(["https://example.com", "https://other.test"])
    checker.cancel()
    assert network.replies[0].aborted
    assert len(network.requests) == 1
    assert len(results) == 2 and all(result.outcome == "cancelled" for result in results)
    assert not checker.running and not checker.timer.isActive()
    checker.start(["https://again.test"])
    network.replies[1].respond(200)
    assert results[-1].outcome == "ok"


def test_credentials_and_cookies_are_not_automatically_reused(app: QApplication) -> None:
    checker, network, _ = fake_checker()
    checker.start(["https://example.com"])
    request = network.requests[0][1]
    for attribute in (QNetworkRequest.Attribute.CookieLoadControlAttribute,
                      QNetworkRequest.Attribute.CookieSaveControlAttribute,
                      QNetworkRequest.Attribute.AuthenticationReuseAttribute):
        assert request.attribute(attribute) == QNetworkRequest.LoadControl.Manual
    assert request.attribute(QNetworkRequest.Attribute.RedirectPolicyAttribute) == QNetworkRequest.RedirectPolicy.ManualRedirectPolicy
    checker.cancel()


def test_manager_checks_are_explicit_map_duplicates_and_preserve_source(app: QApplication) -> None:
    editor = TextEditor()
    source = '<a href="https://example.com#one">1</a><a href="https://example.com#two">2</a>'
    editor.setPlainText(source)
    editor.document().setModified(False)
    dialog = LinkManagerDialog(LinkDocumentSession(editor, lambda: True), SiteDomainPolicy(), lambda key: key, editor)
    checker, network, _ = fake_checker()
    dialog.checker.deleteLater()
    dialog.checker = checker
    checker.result_ready.connect(dialog.check_result)
    checker.finished.connect(dialog.check_finished)
    assert not network.requests
    dialog.start_checks()
    network.replies[0].respond(200)
    for row in (0, 1):
        item = dialog.tree.topLevelItem(row)
        assert item is not None and "200" in item.text(7)
        assert item.text(8) == "https://example.com/"
    assert editor.toPlainText() == source and not editor.document().isModified()
    assert not editor.document().isUndoAvailable()


def test_manager_discards_stale_results_and_closing_cancels(app: QApplication) -> None:
    editor = TextEditor()
    editor.setPlainText('<a href="https://example.com">x</a>')
    dialog = LinkManagerDialog(LinkDocumentSession(editor, lambda: True), SiteDomainPolicy(), lambda key: key, editor)
    checker, network, _ = fake_checker()
    dialog.checker.deleteLater()
    dialog.checker = checker
    checker.result_ready.connect(dialog.check_result)
    dialog.start_checks()
    editor.insertPlainText("changed")
    network.replies[0].respond(200)
    assert dialog.error.text() == "links.operation_failed"
    item = dialog.tree.topLevelItem(0)
    assert item is not None and "200" not in item.text(7)
    dialog.refresh()
    dialog.start_checks()
    dialog.reject()
    assert not checker.running and network.replies[-1].aborted


@pytest.fixture
def http_server() -> Iterator[tuple[str, list[tuple[str, str]]]]:
    requests: list[tuple[str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_HEAD(self) -> None:
            self.respond()

        def do_GET(self) -> None:
            self.respond()

        def respond(self) -> None:
            requests.append((self.command, self.path))
            if self.path == "/slow":
                time.sleep(0.2)
            status = 302 if self.path == "/redirect" else 405 if self.path == "/fallback" and self.command == "HEAD" else 404 if self.path == "/missing" else 200
            self.send_response(status)
            if status == 302:
                self.send_header("Location", "/ok")
            self.send_header("Content-Length", "0")
            try:
                self.end_headers()
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.05), daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def run_real_check(checker: LinkChecker, urls: list[str], timeout_ms: int = 1000) -> list[HttpCheckResult]:
    results: list[HttpCheckResult] = []
    checker.result_ready.connect(results.append)
    loop = QEventLoop()
    watchdog = QTimer()
    watchdog.setSingleShot(True)
    watchdog.timeout.connect(loop.quit)
    checker.finished.connect(loop.quit)
    watchdog.start(5000)
    checker.start(urls, timeout_ms=timeout_ms, allow_private_network=True)
    if checker.running:
        loop.exec()
    watchdog.stop()
    try:
        assert not checker.running, "Local HTTP check did not finish within test deadline"
    finally:
        checker.cancel()
    return results


def test_real_qt_http_requests_redirect_and_head_fallback(
    app: QApplication, http_server: tuple[str, list[tuple[str, str]]],
) -> None:
    base, requests = http_server
    checker = LinkChecker()
    results = run_real_check(checker, [base + "/redirect", base + "/fallback", base + "/missing"])
    assert [result.outcome for result in results] == ["ok", "ok", "http_error"]
    assert results[0].final_url == base + "/ok"
    assert results[0].redirects == (base + "/ok",)
    assert ("HEAD", "/fallback") in requests and ("GET", "/fallback") in requests
    assert ("HEAD", "/ok") in requests


def test_real_request_timeout_keeps_event_loop_responsive(
    app: QApplication, http_server: tuple[str, list[tuple[str, str]]],
) -> None:
    base, _ = http_server
    checker = LinkChecker()
    heartbeat = QTimer()
    ticks: list[bool] = []
    heartbeat.timeout.connect(lambda: ticks.append(True))
    heartbeat.start(5)
    try:
        results = run_real_check(checker, [base + "/slow"], timeout_ms=40)
    finally:
        heartbeat.stop()
    assert results[0].outcome == "timeout"
    assert ticks


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254",
    "0.0.0.0", "224.0.0.1", "::1", "fe80::1", "fc00::1", "::ffff:127.0.0.1",
    "64:ff9b::7f00:1", "2002:7f00:1::", "2001::1", "fe80::1%3", "not-an-ip",
])
def test_default_policy_blocks_special_addresses(address: str) -> None:
    assert not permitted_address(address)


def test_dns_pinning_preserves_host_tls_name_path_and_query() -> None:
    target = pinned_target("https://example.com:8443/a%2Fb?key=secret", ["93.184.216.34"])
    assert target.network_url == "https://93.184.216.34:8443/a%2Fb?key=secret"
    assert target.host_header == "example.com:8443" and target.peer_name == "example.com"


def test_mixed_dns_answers_and_redirect_to_private_are_blocked(app: QApplication) -> None:
    from links.network_policy import AddressBlocked
    with pytest.raises(AddressBlocked):
        pinned_target("https://example.com/", ["93.184.216.34", "127.0.0.1"])
    checker, network, results = fake_checker()
    checker.start(["https://example.com/"])
    network.replies[0].respond(302, "https://127.0.0.1/private")
    app.processEvents()
    assert results[0].outcome == "address_blocked" and len(network.requests) == 1
    assert not checker.running


def test_loopback_is_blocked_without_explicit_permission(
    app: QApplication, http_server: tuple[str, list[tuple[str, str]]],
) -> None:
    base, requests = http_server
    checker = LinkChecker()
    results: list[HttpCheckResult] = []
    checker.result_ready.connect(results.append)
    checker.start([base])
    app.processEvents()
    assert results[0].outcome == "address_blocked" and not requests and not checker.running


def test_dns_callback_after_cancel_cannot_retarget_next_run(app: QApplication, monkeypatch: pytest.MonkeyPatch) -> None:
    callbacks: list[Callable[[QHostInfo], None]] = []
    monkeypatch.setattr(QHostInfo, "lookupHost", lambda host, callback: callbacks.append(callback) or -1)
    checker, network, results = fake_checker()
    checker.start(["https://first.example/"])
    checker.cancel()
    checker.start(["https://second.example/"])
    info = QHostInfo()
    info.setAddresses([QHostAddress("93.184.216.34")])
    callbacks[0](info)
    assert not network.requests
    callbacks[1](info)
    assert network.requests[0][1].rawHeader("Host") == b"second.example"
    checker.cancel()
    assert all(result.outcome == "cancelled" for result in results)


def test_dns_and_entire_queue_have_deadlines(app: QApplication, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(QHostInfo, "lookupHost", lambda host, callback: -1)
    checker, network, results = fake_checker()
    checker.start(["https://one.example/", "https://two.example/"])
    checker._timeout()
    assert results[0].outcome == "timeout" and not network.requests
    checker._total_timeout()
    assert results[1].outcome == "total_timeout" and not checker.running


@pytest.mark.parametrize("urls", [["https://example.com/"] * (MAX_CHECK_URLS + 1),
                                  ["https://example.com/" + "a" * MAX_URL_LENGTH]])
def test_input_limit_rejected_before_network(app: QApplication, urls: list[str]) -> None:
    checker, network, _ = fake_checker()
    with pytest.raises(ValueError, match="check_input_limit"):
        checker.start(urls)
    assert not checker.running and not network.requests


def test_response_limit_aborts_and_total_deadline_cancels_queue(app: QApplication) -> None:
    checker, network, results = fake_checker()
    checker.start(["https://one.example/", "https://two.example/"])
    network.replies[0].downloadProgress.emit(MAX_RESPONSE_BYTES + 1, -1)
    assert results[0].outcome == "response_limit" and network.replies[0].aborted
    checker._total_timeout()
    assert results[1].outcome == "total_timeout" and network.replies[1].aborted


def test_real_dns_lookup_for_localhost_requires_private_permission(
    app: QApplication, monkeypatch: pytest.MonkeyPatch,
    http_server: tuple[str, list[tuple[str, str]]],
) -> None:
    monkeypatch.setattr(QHostInfo, "lookupHost", _NATIVE_LOOKUP)
    base, _ = http_server
    checker, network, _ = fake_checker()
    checker.start([base.replace("127.0.0.1", "localhost")], allow_private_network=True)
    loop = QEventLoop()
    QTimer.singleShot(1000, loop.quit)
    loop.exec()
    try:
        assert len(network.requests) == 1
        assert network.requests[0][1].rawHeader("Host").startsWith(b"localhost:")
    finally:
        checker.cancel()
