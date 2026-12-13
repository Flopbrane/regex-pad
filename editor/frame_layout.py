"""Position a content-width frame independently from its text alignment."""

from __future__ import annotations


def frame_outer_style(alignment: str = "center", spacing: str = "1.5em 0 2em 0") -> str:
    """Retain vertical spacing while explicitly positioning the outer box."""
    left, right = {"left": ("0", "auto"), "right": ("auto", "0")}.get(alignment, ("auto", "auto"))
    return (
        "display: block; width: fit-content; max-width: 100%; box-sizing: border-box; "
        f"margin: {spacing}; margin-left: {left}; margin-right: {right}; text-align: left;"
    )
