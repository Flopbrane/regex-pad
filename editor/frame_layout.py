"""Position a content-width frame independently from its text alignment."""

from __future__ import annotations

CONTENT_FRAME_OPEN = '<div style="text-align: left; margin: 0.75em 0 1em 0;">'


def wrap_frame_html(source: str) -> str:
    """Add the article container inside a Custom HTML block, retaining its body."""
    core = source.strip()
    leading = source[:len(source) - len(source.lstrip())]
    trailing = source[len(source.rstrip()):]
    opening, closing = '<!-- wp:html -->\n', '\n<!-- /wp:html -->'
    wordpress = core.startswith(opening) and core.endswith(closing)
    body = core[len(opening):-len(closing)] if wordpress else core
    if body.startswith(CONTENT_FRAME_OPEN + '\n') and body.endswith('\n</div>'):
        return source
    wrapped = CONTENT_FRAME_OPEN + '\n' + body + '\n</div>'
    return leading + (opening + wrapped + closing if wordpress else wrapped) + trailing


def frame_outer_style(alignment: str = "center", spacing: str = "1.5em 0 2em 0") -> str:
    """Retain vertical spacing while explicitly positioning the outer box."""
    left, right = {"left": ("0", "auto"), "right": ("auto", "0")}.get(alignment, ("auto", "auto"))
    return (
        "display: block; width: fit-content; max-width: 100%; box-sizing: border-box; "
        f"margin: {spacing}; margin-left: {left}; margin-right: {right}; text-align: left;"
    )
