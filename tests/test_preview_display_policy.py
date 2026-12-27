"""Display policy, CSS compatibility and failure preservation contracts."""
from __future__ import annotations

import threading
from pathlib import Path

import pytest

from preview.css_assets import rewrite_css_assets
from preview.html_policy import safe_url, srcset_candidates
from preview.static_snapshot import SnapshotCancelled, write_snapshot


@pytest.mark.parametrize("value", ["javascript:void(0)", "file:///C:/private", "mailto:x@example.invalid",
    "http://user:pass@example.invalid/", "https://example.invalid/\nimage", r"http:\\example.invalid/image"])
def test_non_display_urls_remain_blocked_with_permission(value: str) -> None:
    for resource in (False, True):
        assert safe_url(value, "http://127.0.0.1:1234/", resource=resource, allow_external=True) is None


def test_assets_and_navigation_permissions_are_independent(tmp_path: Path) -> None:
    source = '<img src="https://example.invalid/image"><a href="https://example.invalid/link">Link</a><a href="#toc">TOC</a>'
    for assets, links in ((False, False), (True, False), (False, True), (True, True)):
        path = tmp_path / f"{assets}-{links}.html"
        write_snapshot(source, "http://127.0.0.1:1234/", path, {}, threading.Event(),
                       allow_external_assets=assets, allow_external_links=links)
        output = path.read_text(encoding="utf-8")
        assert ('src="https://example.invalid/image"' in output) == assets
        assert ('href="https://example.invalid/link"' in output) == links
        assert 'href="#toc"' in output
        assert ('target="_blank" rel="noopener noreferrer"' in output) == links
        assert "script-src &#x27;none&#x27;" in output


def test_passive_styles_tables_details_and_svg_survive_without_source_edits(tmp_path: Path) -> None:
    source = '''<div id="frame" style="border-radius:8px;padding:12px 14px;color:#24445C;background:linear-gradient(90deg,#79b7d8,#f0b84a)">
    <table><tbody><tr><td>日本語 😀 &amp; text</td></tr></tbody></table>
    <details><summary>Open</summary>Details</details><svg viewBox="0 0 10 10"><path d="M0 0L10 10" /></svg>
    <script>REMOVE_SCRIPT</script><iframe>REMOVE_FRAME</iframe><form action="/submit"><input type="text"><button>Go</button></form>
    <div onclick="REMOVE_HANDLER">Kept</div><meta http-equiv="refresh" content="0;url=https://example.invalid"></div>'''
    original = source.encode()
    path = tmp_path / "display.html"
    write_snapshot(source, "http://127.0.0.1:1234/", path, {}, threading.Event())
    output = path.read_text(encoding="utf-8")
    assert source.encode() == original
    for text in ('border-radius:8px;padding:12px 14px;color:#24445C', 'linear-gradient(90deg,#79b7d8,#f0b84a)',
                 '<table><tbody><tr><td>', '<details><summary>Open</summary>Details</details>', '<path d="M0 0L10 10" />', '日本語 😀 &amp; text'):
        assert text in output
    for text in ('REMOVE_', '<script', '<iframe', '<form', 'http-equiv="refresh"', 'type="text"'):
        assert text not in output
    assert '<button type="button" disabled>Go</button>' in output


def test_css_rewriter_preserves_comments_strings_gradients_and_resolves_assets() -> None:
    seen: list[str] = []
    def resolve(value: str) -> str:
        seen.append(value)
        return "data:image/gif;base64,R0lGODlh"
    source = '''/* url(comment.png) */ .x{content:"url(text.png)";border-radius:8px;
    background:linear-gradient(90deg,#79b7d8,#f0b84a),url("im\\61 ge.png")} @import 'theme.css';'''
    output = rewrite_css_assets(source, resolve, lambda: None)
    assert seen == ["image.png", "theme.css"]
    assert '/* url(comment.png) */' in output and 'content:"url(text.png)"' in output
    assert 'border-radius:8px;' in output and 'linear-gradient(90deg,#79b7d8,#f0b84a)' in output
    malformed = '.x{background:url("unterminated)}'
    assert rewrite_css_assets(malformed, resolve, lambda: None) == malformed
    assert len(seen) == 2


def test_srcset_keeps_data_url_commas_and_filters_descriptors() -> None:
    assert srcset_candidates("data:image/png;base64,AAAA 1x, /two.png 2x, /bad.png 1x junk") == [
        ("data:image/png;base64,AAAA", "1x"), ("/two.png", "2x")]


def test_snapshot_serialization_failure_keeps_old_files_and_cleans_staging(tmp_path: Path) -> None:
    path = tmp_path / "existing.html"
    metadata = path.with_suffix(".json")
    path.write_bytes(b"old html")
    metadata.write_bytes(b"old metadata")
    with pytest.raises(TypeError):
        write_snapshot("<p>New</p>", "http://127.0.0.1:1234/", path, {"invalid": object()}, threading.Event())
    assert path.read_bytes() == b"old html" and metadata.read_bytes() == b"old metadata"
    assert not list(tmp_path.glob("*.tmp"))
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(SnapshotCancelled):
        write_snapshot("<p>New</p>", "http://127.0.0.1:1234/", path, {}, cancel)
    assert path.read_bytes() == b"old html" and metadata.read_bytes() == b"old metadata"
    assert not list(tmp_path.glob("*.tmp"))
