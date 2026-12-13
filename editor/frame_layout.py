"""Position a content-width frame independently from its text alignment."""

from __future__ import annotations

CONTENT_FRAME_OPEN = '<div style="text-align: left; margin: 0.75em 0 1em 0;">'


def wrap_frame_html(source: str, *, alignment: str | None = None, spacing: str | None = None) -> str:
    """Add the article container inside a Custom HTML block, retaining its body."""
    core = source.strip()
    leading = source[:len(source) - len(source.lstrip())]
    trailing = source[len(source.rstrip()):]
    opening, closing = '<!-- wp:html -->\n', '\n<!-- /wp:html -->'
    wordpress = core.startswith(opening) and core.endswith(closing)
    body = core[len(opening):-len(closing)] if wordpress else core
    if body.startswith(CONTENT_FRAME_OPEN + '\n') and body.endswith('\n</div>'):
        if alignment is None and spacing is None:
            return source
        body = body[len(CONTENT_FRAME_OPEN) + 1:-len('\n</div>')]
    container = (CONTENT_FRAME_OPEN if alignment is None and spacing is None else
                 f'<div style="{frame_outer_style(alignment or "left", spacing or "0.75em 0 1em 0")}">')
    if body.startswith(container + '\n') and body.endswith('\n</div>'):
        return source
    wrapped = container + '\n' + body + '\n</div>'
    return leading + (opening + wrapped + closing if wordpress else wrapped) + trailing


def frame_outer_style(alignment: str = "center", spacing: str = "1.5em 0 2em 0") -> str:
    """Position the child frame and apply spacing once on its container."""
    alignment = alignment if alignment in {'left', 'center', 'right'} else 'center'
    return f'text-align: {alignment}; margin: {spacing};'
