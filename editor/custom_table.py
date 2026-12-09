"""表の内容と既存属性を保持し、内容幅を基準にした装飾を適用する。"""

from __future__ import annotations

from html import escape
from html.parser import HTMLParser

from search.css_lint import parse_inline_style_values

WRAPPER_STYLE = (
    "display:inline-block;width:auto;max-width:100%;overflow-x:auto;"
    "box-sizing:border-box;margin:1.5em 0;"
)


class CustomTableParser(HTMLParser):
    """表の構造タグだけを変更し、セル内容のHTMLとエンティティを保持する。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in {"figure", "table", "th", "td"}:
            self.parts.append(self.get_starttag_text() or "")
            return
        attributes = dict(attrs)
        previous = attributes.get("style") or ""
        parsed = parse_inline_style_values(previous)
        values = parsed or {}
        if tag == "figure":
            forced = "margin:0;width:max-content;max-width:none;overflow:visible;"
            defaults = ""
        elif tag == "table":
            forced = (
                "display:table;border-collapse:collapse;width:max-content;min-width:0;"
                "max-width:none;table-layout:auto;white-space:nowrap;font-weight:bold;"
            )
            defaults = ""
            classes = (attributes.get("class") or "").split()
            attributes["class"] = " ".join(item for item in classes if item != "has-fixed-layout")
        else:
            alignment = values.get("text-align", "center" if tag == "th" else "left")
            defaults = (
                "border:1px solid #CCCCCC;background-color:#FFFFFF;color:#333333;"
                if tag == "td" else
                "border:1px solid #b9cad4;background-color:#edf9ed;color:#24445c;"
            )
            forced = (
                f"padding:5px 10px;vertical-align:middle;text-align:{alignment};"
                "white-space:nowrap;font-weight:bold;"
            )
        # Existing unrelated styles win over defaults; requested layout wins last.
        overrides = parse_inline_style_values(forced) or {}
        if parsed is not None:
            retained = {
                key: value for key, value in parsed.items()
                if key not in overrides and not (tag in {"th", "td"} and key.startswith("padding-"))
            }
            merged = (parse_inline_style_values(defaults) or {}) | retained
            # Layout properties go last, including padding after old longhands.
            merged = {key: value for key, value in merged.items() if key not in overrides} | overrides
            attributes["style"] = "".join(f"{key}:{value};" for key, value in merged.items())
        else:
            attributes["style"] = defaults + previous.rstrip("; ") + ";" + forced
        serialized = "".join(
            f' {key}="{escape(value, quote=True)}"' if value is not None else f" {key}"
            for key, value in attributes.items() if value != ""
        )
        self.parts.append(f"<{tag}{serialized}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.parts.append(self.get_starttag_text() or "")

    def handle_endtag(self, tag: str) -> None:
        self.parts.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def handle_entityref(self, name: str) -> None:
        self.parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        self.parts.append(f"&#{name};")

    def handle_comment(self, data: str) -> None:
        self.parts.append(f"<!--{data}-->")


def style_custom_table(table_html: str) -> str:
    parser = CustomTableParser()
    parser.feed(table_html)
    parser.close()
    return f'<div class="wp-converter-table-scroll" style="{WRAPPER_STYLE}">' + "".join(parser.parts) + "</div>"
