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
        brackets = ("#ff6b6b", "#40c4ff", "#b2ff59", "#e58cff", "#ffb74d", "#64ffda")
        if profile == "vivid":
            values = ("#80d8ff", "#b9f6ca", "#ffe57f", "#ea80fc", "#cfd8dc", "#ff8a80")
            brackets = ("#ff5252", "#00b0ff", "#76ff03", "#ea80fc", "#ff9100", "#00e5cf")
    else:
        values = ("#0b5cad", "#17663e", "#8b4500", "#7b1fa2", "#616161", "#b71c1c")
        brackets = ("#c62828", "#1565c0", "#2e7d32", "#7b1fa2", "#a34b00", "#00695c")
        if profile == "vivid":
            values = ("#003f9e", "#00612e", "#a23d00", "#8e006e", "#424242", "#c00000")
            brackets = ("#d00000", "#0047cc", "#007a21", "#9700b3", "#b34d00", "#007477")
    colors: dict[str, str] = dict(zip(("key", "string", "number", "literal", "punctuation", "error"), values, strict=True))
    colors.update({f"bracket{index}": value for index, value in enumerate(brackets)})
    colors["keyword"] = colors["key"]
    colors["comment"] = "#b0bec5" if dark else "#667085"
    return colors
