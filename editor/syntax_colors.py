"""Language-independent syntax palette definitions, shared by views and settings."""

from __future__ import annotations

import re

SYNTAX_LANGUAGES = ("json", "javascript")
SYNTAX_PROFILES = ("standard", "vivid", "off")


def normalize_syntax_profiles(value: object) -> dict[str, str]:
    """Preserve safe future language IDs and ignore malformed settings."""
    if not isinstance(value, dict):
        return {}
    return {key: profile for key, profile in value.items()
            if isinstance(key, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", key)
            and isinstance(profile, str) and profile in SYNTAX_PROFILES}


def syntax_palette(profile: str, background: str = "#ffffff") -> dict[str, str]:
    """Choose readable foregrounds for the actual surface; never change its text."""
    from PySide6.QtGui import QColor

    dark = QColor(background).lightness() < 128
    if dark:
        values = ("#82b1ff", "#a5d6a7", "#ffcc80", "#ce93d8", "#b0bec5", "#ff8a80")
        brackets = ("#ffd180", "#80deea", "#ce93d8", "#a5d6a7", "#ffab91", "#82b1ff")
        if profile == "vivid":
            values = ("#80d8ff", "#b9f6ca", "#ffe57f", "#ea80fc", "#cfd8dc", "#ff8a80")
    else:
        values = ("#0b5cad", "#17663e", "#8b4500", "#7b1fa2", "#616161", "#b71c1c")
        brackets = ("#a34b00", "#007587", "#7b1fa2", "#2e7d32", "#b71c1c", "#1565c0")
        if profile == "vivid":
            values = ("#003f9e", "#00612e", "#a23d00", "#8e006e", "#424242", "#c00000")
    colors: dict[str, str] = dict(zip(("key", "string", "number", "literal", "punctuation", "error"), values, strict=True))
    colors.update({f"bracket{index}": value for index, value in enumerate(brackets)})
    colors["keyword"] = colors["key"]
    colors["comment"] = "#b0bec5" if dark else "#667085"
    return colors
