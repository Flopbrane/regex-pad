"""WordPressでレンダリングした結果を、PHPサーバー不要の自己完結した表示用ファイルにする。"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import threading
import time
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

from preview.css_assets import rewrite_css_assets
from preview.html_policy import (
    MAX_HTML_BYTES,
    allowed_attributes,
    content_security_policy,
    policy,
    safe_url,
    srcset_candidates,
)

MAX_ASSET_BYTES = 20 * 1024 * 1024
MAX_TOTAL_BYTES = 80 * 1024 * 1024
MAX_ASSETS = 128

# Restrict the standalone snapshot before any untrusted markup is parsed.
# Locally embedded data resources and inline CSS remain available.
SNAPSHOT_CSP = content_security_policy()


class SnapshotCancelled(Exception):
    """書き出し中に利用者がプレビューを停止した場合に発生する。"""


class LocalAssetRedirect(HTTPRedirectHandler):
    """静的プレビューの資材が外部へ転送されないようリダイレクトを検査する。"""
    def __init__(self, origin: str) -> None:
        """リダイレクトを許可する取得先を設定する。"""
        super().__init__()
        self.origin = urlsplit(origin)

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """転送先が許可範囲内の場合にだけリダイレクトを処理する。"""
        target = urlsplit(newurl)
        if (target.scheme, target.netloc) != (self.origin.scheme, self.origin.netloc):
            raise ValueError("Unexpected preview asset redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class SnapshotAssets:
    """プレビューに埋め込むCSSと関連資材を収集する。"""
    def __init__(self, origin: str, cancel: threading.Event, *, allow_external_assets: bool = False) -> None:
        """資材の取得元と中止条件を設定する。"""
        self.origin = origin
        self.cancel = cancel
        self.allow_external_assets = allow_external_assets
        self.cached: dict[str, str] = {}
        self.visiting: set[str] = set()
        self.total_bytes = 0
        self.deadline = time.monotonic() + 30
        self.opener = build_opener(ProxyHandler({}), LocalAssetRedirect(origin))

    def check_cancel(self) -> None:
        """プレビューの書き出しが中止されたか確認する。"""
        if self.cancel.is_set():
            raise SnapshotCancelled()
        if time.monotonic() > self.deadline:
            raise TimeoutError("Preview asset export timed out")

    def css(self, text: str, base_url: str) -> str:
        """CSSを取得し、依存する資材の参照を解決する。"""
        return rewrite_css_assets(text, lambda value: self.asset(value, base_url), self.check_cancel)

    def asset(self, value: str, base_url: str) -> str:
        """プレビューに含める資材を取得する。"""
        self.check_cancel()
        permitted = safe_url(value, base_url, resource=True, allow_external=self.allow_external_assets)
        if permitted is None:
            return ""
        if permitted.startswith(("data:", "#")):
            return permitted
        url = permitted
        parts = urlsplit(url)
        if (parts.scheme, parts.netloc) != (urlsplit(self.origin).scheme, urlsplit(self.origin).netloc):
            return url  # Explicitly allowed resources are fetched by the browser only.
        if url in self.cached:
            return self.cached[url]
        if url in self.visiting:
            raise ValueError("Circular local CSS dependency in preview snapshot")
        if len(self.cached) + len(self.visiting) >= MAX_ASSETS:
            raise ValueError("Too many local assets in preview snapshot")
        self.visiting.add(url)
        try:
            with self.opener.open(url, timeout=5) as response:
                if urlsplit(response.url).netloc != parts.netloc:
                    raise ValueError("Unexpected preview asset redirect")
                mime = response.headers.get_content_type()
                chunks: list[bytes] = []
                size = 0
                while True:
                    self.check_cancel()
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    self.total_bytes += len(chunk)
                    if size > MAX_ASSET_BYTES or self.total_bytes > MAX_TOTAL_BYTES:
                        raise ValueError("Preview snapshot assets exceed the size limit")
                    chunks.append(chunk)
                data = b"".join(chunks)
            if mime == "text/css":
                data = self.css(data.decode("utf-8-sig"), url).encode("utf-8")
            result = f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
            self.cached[url] = result
            return result
        finally:
            self.visiting.remove(url)


class SnapshotHTML(HTMLParser):
    """表示用HTMLとネイティブのコントロールを保持し、実行されるスクリプトは除く。"""

    def __init__(self, page_url: str, assets: SnapshotAssets, *, allow_external_links: bool = False) -> None:
        """プレビューHTMLの出力と解析状態を初期化する。"""
        super().__init__(convert_charrefs=False)
        self.page_url = page_url
        self.assets = assets
        self.output: list[str] = []
        self.allow_external_links = allow_external_links
        self.suppressed: list[str] = []
        self.in_style = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """開始タグを処理し、表示に必要なHTMLを組み立てる。"""
        self._tag(tag, attrs, False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """自己終了タグを処理し、表示用の出力に加える。"""
        self._tag(tag, attrs, True)

    def _tag(self, tag: str, attrs: list[tuple[str, str | None]], self_closing: bool) -> None:
        """タグと属性を静的プレビュー用に変換する。"""
        self.assets.check_cancel()
        definitions = policy()
        if self.suppressed:
            if tag == self.suppressed[-1] and not self_closing:
                self.suppressed.append(tag)
            return
        if tag in definitions["drop_contents"]:
            if not self_closing:
                self.suppressed.append(tag)
            return
        if tag not in definitions["tags"]:
            return
        cleaned = allowed_attributes(tag, attrs)
        attributes = dict(cleaned)
        if tag in {"meta", "input"} and not cleaned:
            return
        if tag == "link" and (attributes.get("rel") or "").lower() not in {"stylesheet", "icon"}:
            return
        rendered: list[str] = []
        external_link = False
        for name, value in cleaned:
            if value is None:
                rendered.append(name)
                continue
            if name == "style":
                value = self.assets.css(value, self.page_url)
            elif tag == "a" and name == "href":
                permitted = safe_url(value, self.page_url, resource=False, allow_external=self.allow_external_links)
                if permitted is None:
                    continue
                value = permitted
                external_link = not value.startswith("#")
            elif name in {"target", "rel"} and tag == "a":
                continue
            elif tag == "use" and name in {"href", "xlink:href"}:
                if not value.startswith("#"):
                    continue
            elif name in {"src", "poster"} or tag == "link" and name == "href":
                value = self.assets.asset(value, self.page_url)
                if not value:
                    continue
            elif name == "srcset":
                candidates = []
                for candidate, descriptor in srcset_candidates(value):
                    resource = self.assets.asset(candidate, self.page_url)
                    if resource:
                        candidates.append(resource + (" " + descriptor if descriptor else ""))
                value = ", ".join(candidates)
                if not value:
                    continue
            rendered.append(f'{name}="{escape(value, quote=True)}"')
        if external_link:
            rendered.extend(['target="_blank"', 'rel="noopener noreferrer"'])
        suffix = " /" if self_closing else ""
        self.output.append(f"<{tag}{' ' if rendered else ''}{' '.join(rendered)}{suffix}>")
        if tag == "style":
            self.in_style = True

    def handle_endtag(self, tag: str) -> None:
        """終了タグを処理し、表示用の出力を組み立てる。"""
        if self.suppressed:
            if tag == self.suppressed[-1]:
                self.suppressed.pop()
            return
        if tag in policy()["tags"] and tag not in policy()["void_tags"]:
            self.output.append(f"</{tag}>")
        if tag == "style":
            self.in_style = False

    def handle_data(self, data: str) -> None:
        """表示に必要な本文を出力に加える。"""
        if not self.suppressed:
            if self.in_style:
                self.output.append(self.assets.css(data, self.page_url).replace("<", "\\3C "))
            else:
                self.output.append(escape(data, quote=False))

    def handle_entityref(self, name: str) -> None:
        """名前付き文字参照を出力に加える。"""
        if not self.suppressed:
            self.output.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        """数値文字参照を出力に加える。"""
        if not self.suppressed:
            self.output.append(f"&#{name};")

    def handle_comment(self, data: str) -> None:
        """HTMLコメントを解析したときの処理を行う。"""
        # Comments are not required for already-rendered WordPress display.

    def handle_decl(self, decl: str) -> None:
        """文書型などの宣言を処理する。"""
        # Emit only the fixed HTML doctype in write_snapshot.


def write_snapshot(
    html: str, page_url: str, save_file_path: Path,
    metadata: dict[str, object], cancel: threading.Event,
    *, allow_external_assets: bool = False, allow_external_links: bool = False,
) -> None:
    """WordPressから得たHTMLを静的プレビューとして書き出す。"""
    parts = urlsplit(page_url)
    if (parts.scheme != "http" or parts.hostname != "127.0.0.1" or not parts.port
            or parts.username is not None or parts.password is not None):
        raise ValueError("Unexpected WordPress snapshot origin")
    if len(html.encode("utf-8")) > MAX_HTML_BYTES:
        raise ValueError("Preview HTML exceeds the size limit")
    assets = SnapshotAssets(f"{parts.scheme}://{parts.netloc}", cancel, allow_external_assets=allow_external_assets)
    parser = SnapshotHTML(page_url, assets, allow_external_links=allow_external_links)
    parser.feed(html)
    parser.close()
    assets.check_cancel()
    rendered = "".join(parser.output)
    # A CSP meta tag is enforced only in the document head. A leading meta
    # causes HTML parsers to create the head before reading untrusted markup.
    rendered = re.sub(r"^\s*<!doctype\s+html\s*>", "", rendered, count=1, flags=re.IGNORECASE)
    csp = escape(content_security_policy(allow_external_assets=allow_external_assets), quote=True)
    data = f'<!doctype html><meta http-equiv="Content-Security-Policy" content="{csp}">{rendered}'.encode()
    save_file_path.parent.mkdir(parents=True, exist_ok=True)
    saved = {**metadata, "sha256": hashlib.sha256(data).hexdigest(),
             "allow_external_assets": allow_external_assets, "allow_external_links": allow_external_links}
    metadata_path = save_file_path.with_suffix(".json")
    html_temporary = save_file_path.with_suffix(".html.tmp")
    metadata_temporary = metadata_path.with_suffix(".json.tmp")
    try:
        html_temporary.write_bytes(data)
        metadata_temporary.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
        assets.check_cancel()
        html_temporary.replace(save_file_path)
        metadata_temporary.replace(metadata_path)
    finally:
        html_temporary.unlink(missing_ok=True)
        metadata_temporary.unlink(missing_ok=True)


