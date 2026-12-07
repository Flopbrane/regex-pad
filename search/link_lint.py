"""Offline link syntax and optional authoring recommendations; never edits HTML."""

from __future__ import annotations

from urllib.parse import unquote

from links.classifier import LinkKind, SiteDomainPolicy, classify_link
from links.html_links import inspect_document_links
from search.html_typo_lint import HtmlTypoLintMessage

LINK_BOUNDARY_ERRORS = frozenset({
    "html_typo_lint.missing_wordpress_closing_block",
    "html_typo_lint.missing_wordpress_html_closing_block",
    "html_typo_lint.mismatched_wordpress_block",
    "html_typo_lint.unexpected_wordpress_closing_block",
    "html_typo_lint.html_crosses_wordpress_boundary",
})


def lint_links(
    source: str, policy: SiteDomainPolicy | None = None, *, warn_missing_target: bool = False,
) -> list[HtmlTypoLintMessage]:
    links, anchor_ids = inspect_document_links(source)
    messages: list[HtmlTypoLintMessage] = []
    for link in links:
        for name in ("target", "rel"):
            repeated = [attribute for attribute in link.attributes if attribute.name == name]
            if len(repeated) > 1:
                attribute_start = link.start + repeated[1].start
                attribute_source = source[attribute_start:link.start + repeated[1].end]
                leading_space = len(attribute_source) - len(attribute_source.lstrip())
                line = source.count("\n", 0, attribute_start + leading_space) + 1
                messages.append(HtmlTypoLintMessage(
                    "error", "link_lint.duplicate_attribute", line, {"attribute": name}, "link_syntax",
                ))
        if not link.editable:
            continue  # Do not cascade recommendations after ambiguous HTML.
        kind = classify_link(link.value("href"), policy).kind
        if kind == LinkKind.PAGE:
            if link.value("target").lower() == "_blank":
                messages.append(HtmlTypoLintMessage(
                    "warning", "link_lint.fragment_blank", link.line, diagnostic_kind="link_policy",
                ))
            try:
                fragment = unquote(link.value("href")[1:].split(":~:", 1)[0], errors="strict")
            except UnicodeError:
                continue
            if fragment and fragment not in anchor_ids:
                messages.append(HtmlTypoLintMessage(
                    "warning", "link_lint.missing_anchor", link.line, {"anchor": fragment}, "link_reference",
                ))
        elif kind == LinkKind.EXTERNAL and policy is not None and policy.domains:
            if warn_missing_target and not link.value("target"):
                messages.append(HtmlTypoLintMessage(
                    "warning", "link_lint.external_target", link.line, diagnostic_kind="link_policy",
                ))
            if "noopener" not in {token.lower() for token in link.value("rel").split()}:
                messages.append(HtmlTypoLintMessage(
                    "info", "link_lint.external_noopener", link.line, diagnostic_kind="link_policy",
                ))
    return messages
