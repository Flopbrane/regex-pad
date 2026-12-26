# pylint: disable=C0301
# ruff: noqa: E501
"""挿入辞書からタグ定型文を読み込み、分類、検証、展開する。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal, Never

from editor.edit_mode import javascript_reference
from portable_runtime import bundled_base_dir

SELECTION_PLACEHOLDER = "{selection}"
CURSOR_PLACEHOLDER = "{cursor}"
VALID_PLACEHOLDERS: set[str] = {"selection", "cursor"}
PLACEHOLDER_PATTERN: re.Pattern[str] = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
WORDPRESS_GROUP_LABEL_KEY = "tag.group.wordpress_html"
WORDPRESS_MODE_NORMAL_KEY = "tag.wordpress_mode.normal"
WORDPRESS_MODE_BUSINESS_KEY = "tag.wordpress_mode.business"
WORDPRESS_MODE_HIGH_SECURITY_KEY = "tag.wordpress_mode.high_security"
WORDPRESS_MODE_LABEL_KEYS: tuple[Literal['tag.wordpress_mode.normal'], Literal['tag.wordpress_mode.business'], Literal['tag.wordpress_mode.high_security']] = (
    WORDPRESS_MODE_NORMAL_KEY,
    WORDPRESS_MODE_BUSINESS_KEY,
    WORDPRESS_MODE_HIGH_SECURITY_KEY,
)
WORDPRESS_BUSINESS_EXCLUDED_LABEL_KEYS: set[str] = {
    "tag.wordpress.html_code_box",
    "tag.wordpress.image_row_html_block",
    "tag.wordpress.float_left_image_block",
    "tag.wordpress.float_right_image_block",
}
WORDPRESS_HIGH_SECURITY_LABEL_KEYS: set[str] = {
    "tag.wordpress.paragraph_block",
    "tag.wordpress.heading2_block",
    "tag.wordpress.heading3_block",
    "tag.wordpress.soft_subheading_paragraph",
    "tag.wordpress.list_block",
    "tag.wordpress.quote_block",
    "tag.wordpress.code_block",
    "tag.wordpress.preformatted_block",
    "tag.wordpress.separator_block",
    "tag.wordpress.decorative_separator_block",
    "tag.wordpress.spacer_block",
    "tag.wordpress.link_block",
    "tag.wordpress.custom_frame_block",
    "tag.wordpress.notice_frame_block",
    "tag.wordpress.info_frame_block",
    "tag.wordpress.important_frame_block",
    "tag.wordpress.table_block",
    "tag.wordpress.columns_2_text_block",
    "tag.wordpress.columns_3_text_block",
}
WORDPRESS_DICTIONARY_FILE_NAME = "wordpress_html_dict.json"
JAVASCRIPT_DICTIONARY_FILE_NAME = "javascript_dict.json"
_EDITORIAL_LABEL_PREFIX = "tag.markdown.policy."
_EDITORIAL_STYLE_PREFIXES: tuple[Literal['tag.markdown.policy.style_'], Literal['tag.markdown.policy.frame_']] = (_EDITORIAL_LABEL_PREFIX + "style_", _EDITORIAL_LABEL_PREFIX + "frame_")


@dataclass(frozen=True)
class TagSnippetParameter:
    """タグ挿入時に使う定型文パラメーターを表す。"""
    name: str
    required: bool = False
    kind: str = "text"
    description_key: str = ""


@dataclass(frozen=True)
class TagSnippet:
    """挿入のテンプレートと表示用の翻訳キーを保持する。"""
    label_key: str
    hint_key: str
    template: str
    parameters: tuple[TagSnippetParameter, ...] = ()
    default_selection: str = ""
    label: str = ""
    hint: str = ""

    def render(self, selected_text: str) -> tuple[str, int]:
        """テンプレートに選択文字列を入れ、挿入後のカーソル位置を返す。"""
        replacement_text: str = selected_text if selected_text else self.default_selection
        rendered_text: str = self.template.replace(SELECTION_PLACEHOLDER, replacement_text)
        cursor_position: int = rendered_text.find(CURSOR_PLACEHOLDER)
        if cursor_position == -1:
            return rendered_text, len(rendered_text)
        return rendered_text.replace(CURSOR_PLACEHOLDER, ""), cursor_position

    def render_replacement(self, find_text: str, *, regex: bool) -> str:
        """置換欄用に展開し、正規表現では検索で一致した内容を再利用する。"""
        template: str = self.template.replace(CURSOR_PLACEHOLDER, "")
        if regex:
            template = template.replace("\\", "\\\\").replace("$", "$$")
            return template.replace(SELECTION_PLACEHOLDER, r"\g<0>")
        return template.replace(SELECTION_PLACEHOLDER, find_text)


@dataclass(frozen=True)
class TagSnippetGroup:
    """同種のタグ定型文をまとめる。"""
    label_key: str
    snippets: tuple[TagSnippet, ...]


def tag_snippet_groups(
    dictionaries_path: Path | None = None,
    resources_path: Path | None = None,
) -> tuple[TagSnippetGroup, ...]:
    """有効な挿入辞書から定型文グループを読み込む。"""
    dictionaries_path = (
        dictionaries_path or Path(__file__).resolve().parent.parent / "dictionaries"
    )
    resources_path = resources_path or Path(__file__).resolve().parent.parent / "resources"
    groups: tuple[TagSnippetGroup, TagSnippetGroup, TagSnippetGroup] = (
        TagSnippetGroup(
            "tag.group.html",
            _load_snippets_from_json(dictionaries_path / "html_dict.json"),
        ),
        TagSnippetGroup(
            "tag.group.markdown",
            _load_snippets_from_json(dictionaries_path / "markdown_dict.json"),
        ),
        TagSnippetGroup(
            WORDPRESS_GROUP_LABEL_KEY,
            _load_snippets_from_json(dictionaries_path / "wordpress_html_dict.json"),
        ),
    )
    _validate_translation_keys(groups, resources_path)
    return groups


def ordered_tag_snippet_groups(
    save_file_path: Path | None,
    dictionaries_path: Path | None = None,
    *,
    preferred_group: str | None = None,
) -> tuple[TagSnippetGroup, ...]:
    """ファイル形式に適したグループを優先して返す。"""
    groups: tuple[TagSnippetGroup, ...] = tag_snippet_groups(dictionaries_path)
    if dictionaries_path is not None:
        groups = tuple(
            replace(group, snippets=_add_missing_editorial_snippets(group.snippets))
            if group.label_key == "tag.group.markdown" else group
            for group in groups
        )
    preferred_label_key = preferred_group or _preferred_group_label_key(save_file_path)
    if preferred_label_key is None:
        return groups
    return tuple(
        sorted(
            groups,
            key=lambda group: 0 if group.label_key == preferred_label_key else 1,
        )
    )


def _add_missing_editorial_snippets(snippets: tuple[TagSnippet, ...]) -> tuple[TagSnippet, ...]:
    """既存の編集済み辞書を優先し、不足している記事用項目だけを補う。"""
    bundled_path: Path = bundled_base_dir() / "dictionaries" / "markdown_dict.json"
    supplied: set[str] = {item.label_key for item in snippets}
    return snippets + tuple(
        item for item in _load_snippets_from_json(bundled_path)
        if item.label_key.startswith(_EDITORIAL_LABEL_PREFIX) and item.label_key not in supplied
    )


def editorial_style_snippets(user_folder: Path | None = None) -> tuple[TagSnippet, ...]:
    """Markdown挿入辞書から、WordPress HTMLの置換に使える配色と枠を返す。"""
    load_file_path: Path | None = user_folder / "markdown_dict.json" if user_folder is not None else None
    snippets: tuple[TagSnippet, ...] | tuple[Never] = _load_snippets_from_json(load_file_path) if load_file_path and load_file_path.is_file() else ()
    return tuple(
        item for item in _add_missing_editorial_snippets(snippets)
        if item.label_key.startswith(_EDITORIAL_STYLE_PREFIXES)
    )


def javascript_snippet_group(user_folder: Path | None = None) -> TagSnippetGroup:
    """JavaScriptのユーザー辞書を優先して読み込み、表示キーを検証する。"""
    reference: dict[str, Any] = javascript_reference()
    bundled: Path = bundled_base_dir()
    file_name = reference["snippet_dictionary"]
    load_file_path = user_folder / file_name if user_folder is not None else bundled / "dictionaries" / file_name
    if not load_file_path.is_file():
        load_file_path = bundled / "dictionaries" / file_name
    group = TagSnippetGroup(reference["display_group"], _load_snippets_from_json(load_file_path, allow_literals=True))
    _validate_translation_keys((group,), bundled / "resources")
    return group


def wordpress_tag_snippet(
    label_key: str,
    dictionaries_path: Path | None = None,
) -> TagSnippet:
    """使用中の辞書からラベルキーでWordPressの定型項目を読み込む。"""
    dictionaries_path = (
        dictionaries_path or Path(__file__).resolve().parent.parent / "dictionaries"
    )
    load_file_path: Path = dictionaries_path / WORDPRESS_DICTIONARY_FILE_NAME
    for snippet in _load_snippets_from_json(load_file_path):
        if snippet.label_key == label_key:
            return snippet
    raise ValueError(
        f"WordPress dictionary item was not found: {label_key!r} ({load_file_path})"
    )


def tag_snippet_category_key(group_label_key: str, snippet: TagSnippet) -> str:
    """グループと定型文からサブメニューの分類キーを求める。"""
    label_key: str = snippet.label_key
    if group_label_key == "tag.group.html":
        return _html_category_key(label_key)
    if group_label_key == "tag.group.markdown":
        return _markdown_category_key(label_key)
    if group_label_key == WORDPRESS_GROUP_LABEL_KEY:
        return _wordpress_category_key(label_key)
    return "tag.category.utility"


def wordpress_mode_label_keys() -> tuple[str, ...]:
    """利用可能なWordPress編集モードのラベルキーを返す。"""
    return WORDPRESS_MODE_LABEL_KEYS


def wordpress_snippets_for_mode(
    snippets: tuple[TagSnippet, ...],
    mode_label_key: str,
) -> tuple[TagSnippet, ...]:
    """指定モードで利用できるWordPress定型文を返す。"""
    return tuple(
        snippet for snippet in snippets if mode_label_key in wordpress_mode_keys(snippet)
    )


def wordpress_mode_keys(snippet: TagSnippet) -> tuple[str, ...]:
    """定型文が表示対象になるWordPressモードを返す。"""
    mode_keys: list[str] = [WORDPRESS_MODE_NORMAL_KEY]
    if snippet.label_key not in WORDPRESS_BUSINESS_EXCLUDED_LABEL_KEYS:
        mode_keys.append(WORDPRESS_MODE_BUSINESS_KEY)
    if snippet.label_key in WORDPRESS_HIGH_SECURITY_LABEL_KEYS:
        mode_keys.append(WORDPRESS_MODE_HIGH_SECURITY_KEY)
    return tuple(mode_keys)


def _preferred_group_label_key(save_file_path: Path | None) -> str | None:
    """保存先の拡張子から優先表示する辞書グループを決める。"""
    if save_file_path is None:
        return None

    suffixes: list[str] = [suffix.lower() for suffix in save_file_path.suffixes]
    file_name: str = save_file_path.name.lower()
    if file_name.endswith(".wp.html"):
        return WORDPRESS_GROUP_LABEL_KEY
    if ".md" in suffixes or ".markdown" in suffixes:
        return "tag.group.markdown"
    if ".html" in suffixes or ".htm" in suffixes:
        return "tag.group.html"
    return None


def _html_category_key(label_key: str) -> str:
    """HTML定型文の分類キーを決める。"""
    if label_key in {
        "tag.html.paragraph",
        "tag.html.heading1",
        "tag.html.heading2",
        "tag.html.heading3",
        "tag.html.heading4",
        "tag.html.header",
        "tag.html.main",
    }:
        return "tag.category.basic"
    if label_key in {
        "tag.html.strong",
        "tag.html.emphasis",
        "tag.html.blockquote",
        "tag.html.small",
        "tag.html.mark",
        "tag.html.abbr",
        "tag.html.sub",
        "tag.html.sup",
    }:
        return "tag.category.text"
    if label_key in {
        "tag.html.link",
        "tag.html.link_blank",
        "tag.html.image",
        "tag.html.figure",
        "tag.html.video",
        "tag.html.audio",
    }:
        return "tag.category.link_image"
    if label_key in {
        "tag.html.unordered_list",
        "tag.html.ordered_list",
    }:
        return "tag.category.lists"
    if label_key in {
        "tag.html.code",
        "tag.html.pre_code",
        "tag.html.kbd",
        "tag.html.samp",
        "tag.html.var",
    }:
        return "tag.category.code"
    if label_key in {
        "tag.html.div",
        "tag.html.span",
        "tag.html.details",
        "tag.html.table_2x2",
        "tag.html.nav",
        "tag.html.section",
        "tag.html.article",
        "tag.html.aside",
        "tag.html.footer",
        "tag.html.form_basic",
        "tag.html.button",
    }:
        return "tag.category.layout"
    return "tag.category.utility"


def _markdown_category_key(label_key: str) -> str:
    """Markdown定型文の分類キーを決める。"""
    if label_key.startswith(_EDITORIAL_STYLE_PREFIXES):
        return "tag.category.editorial_style"
    if label_key.startswith(_EDITORIAL_LABEL_PREFIX + "marker_"):
        return "tag.category.markdown_markers"
    if label_key.startswith(_EDITORIAL_LABEL_PREFIX):
        return "tag.category.editorial_policy"
    if label_key in {
        "tag.markdown.heading1",
        "tag.markdown.heading2",
        "tag.markdown.heading3",
        "tag.markdown.heading4",
        "tag.markdown.bold",
        "tag.markdown.italic",
        "tag.markdown.strikethrough",
    }:
        return "tag.category.text"
    if label_key in {
        "tag.markdown.link",
        "tag.markdown.image",
    }:
        return "tag.category.link_image"
    if label_key in {
        "tag.markdown.inline_code",
        "tag.markdown.code_block",
        "tag.markdown.code_block_python",
        "tag.markdown.code_block_html",
        "tag.markdown.code_block_css",
        "tag.markdown.code_block_javascript",
        "tag.markdown.code_block_json",
        "tag.markdown.code_block_powershell",
        "tag.markdown.code_block_bash",
        "tag.markdown.code_block_sql",
    }:
        return "tag.category.code"
    if label_key in {
        "tag.markdown.quote",
        "tag.markdown.bullet",
        "tag.markdown.numbered",
        "tag.markdown.task_unchecked",
        "tag.markdown.task_checked",
    }:
        return "tag.category.lists"
    if label_key in {
        "tag.markdown.table_2x2",
        "tag.markdown.table_3x2",
    }:
        return "tag.category.layout"
    return "tag.category.utility"


def _wordpress_category_key(label_key: str) -> str:
    """WordPress定型文の分類キーを決める。"""
    if label_key in {
        "tag.wordpress.paragraph_block",
        "tag.wordpress.heading2_block",
        "tag.wordpress.heading3_block",
        "tag.wordpress.soft_subheading_paragraph",
        "tag.wordpress.list_block",
        "tag.wordpress.quote_block",
    }:
        return "tag.category.text"
    if label_key in {
        "tag.wordpress.link_block",
    }:
        return "tag.category.link_image"
    if label_key in {
        "tag.wordpress.image_block",
        "tag.wordpress.media_text_left_block",
        "tag.wordpress.media_text_right_block",
        "tag.wordpress.gallery_3_block",
        "tag.wordpress.columns_3_images_block",
        "tag.wordpress.image_row_html_block",
        "tag.wordpress.float_left_image_block",
        "tag.wordpress.float_right_image_block",
        "tag.wordpress.video_block",
        "tag.wordpress.audio_block",
    }:
        return "tag.category.media"
    if label_key in {
        "tag.wordpress.code_block",
        "tag.wordpress.preformatted_block",
        "tag.wordpress.html_code_box",
    }:
        return "tag.category.code"
    if label_key in {
        "tag.wordpress.separator_block",
        "tag.wordpress.decorative_separator_block",
        "tag.wordpress.spacer_block",
        "tag.wordpress.buttons_block",
        "tag.wordpress.custom_frame_block",
        "tag.wordpress.notice_frame_block",
        "tag.wordpress.info_frame_block",
        "tag.wordpress.important_frame_block",
        "tag.wordpress.table_block",
        "tag.wordpress.details_html_block",
        "tag.wordpress.columns_2_text_block",
        "tag.wordpress.columns_3_text_block",
    }:
        return "tag.category.layout"
    return "tag.category.utility"


def _load_snippets_from_json(load_file_path: Path, *, allow_literals: bool = False) -> tuple[TagSnippet, ...]:
    """JSONから定型文を読み込み、項目を検証する。"""
    load_data = json.loads(load_file_path.read_text(encoding="utf-8"))
    if not isinstance(load_data, list):
        raise TypeError(f"Dictionary must contain a list: {load_file_path}")

    snippets: list[TagSnippet] = []
    seen_label_keys: dict[str, int] = {}
    for index, item in enumerate(load_data, start=1):
        if not isinstance(item, dict):
            raise TypeError(
                "Dictionary item must be an object: "
                f"{_dictionary_item_context(load_file_path, index)}"
            )
        snippet: TagSnippet = _snippet_from_dict(item, load_file_path, index, allow_literals=allow_literals)
        key: str = snippet.label_key or snippet.label
        if key in seen_label_keys:
            raise ValueError(
                "Dictionary item has duplicated label_key "
                f"{key!r}: "
                f"{_dictionary_item_context(load_file_path, index)} "
                f"(first seen at item #{seen_label_keys[key]})"
            )
        seen_label_keys[key] = index
        snippets.append(snippet)
    return tuple(snippets)


def _snippet_from_dict(
    item: dict[str, Any],
    load_file_path: Path,
    index: int,
    *,
    allow_literals: bool = False,
) -> TagSnippet:
    """辞書項目の値を検証して定型文に変換する。"""
    context = _dictionary_item_context(load_file_path, index)
    if allow_literals and "label" in item:
        label, hint, template = item.get("label"), item.get("hint", ""), item.get("template")
        if not isinstance(label, str) or not label.strip() or not isinstance(hint, str) or not isinstance(template, str) or not template:
            raise ValueError(f"Dictionary item requires a label and template: {context}")
        _validate_template_placeholders(template, context)
        return TagSnippet("", "", template, label=label, hint=hint)
    missing_keys = [
        key for key in ("label_key", "hint_key", "template") if key not in item
    ]
    if missing_keys:
        raise ValueError(
            "Dictionary item is missing required key(s) "
            f"{', '.join(missing_keys)}: {context}"
        )
    label_key = item.get("label_key")
    hint_key = item.get("hint_key")
    template = item.get("template")
    if (
        not isinstance(label_key, str)
        or not isinstance(hint_key, str)
        or not isinstance(template, str)
    ):
        raise TypeError(
            "Dictionary item requires string label_key, hint_key, and template: "
            f"{context}"
        )
    if not label_key.strip() or not hint_key.strip() or not template:
        raise ValueError(
            "Dictionary item requires non-empty label_key, hint_key, and template: "
            f"{context}"
        )
    parameters: tuple[TagSnippetParameter, ...] = _parameters_from_dict(item, context)
    default_selection = item.get("default_selection", "")
    if not isinstance(default_selection, str):
        raise TypeError(
            "Dictionary item default_selection must be a string: "
            f"{context}"
        )
    _validate_template_placeholders(template, context)
    return TagSnippet(label_key, hint_key, template, parameters, default_selection)


def _parameters_from_dict(
    item: dict[str, Any],
    context: str,
) -> tuple[TagSnippetParameter, ...]:
    """辞書項目のテンプレートパラメーターを読み取る。"""
    raw_parameters = item.get("parameters", [])
    if not isinstance(raw_parameters, list):
        raise TypeError(f"Dictionary item parameters must be a list: {context}")

    parameters: list[TagSnippetParameter] = []
    seen_names: set[str] = set()
    for index, raw_parameter in enumerate(raw_parameters, start=1):
        parameter_context: str = f"{context} parameter #{index}"
        if not isinstance(raw_parameter, dict):
            raise TypeError(f"Dictionary parameter must be an object: {parameter_context}")

        name = raw_parameter.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(
                "Dictionary parameter requires non-empty name: "
                f"{parameter_context}"
            )
        clean_name: str = name.strip()
        if clean_name in seen_names:
            raise ValueError(
                "Dictionary parameter has duplicated name "
                f"{clean_name!r}: {parameter_context}"
            )
        seen_names.add(clean_name)

        required = raw_parameter.get("required", False)
        if not isinstance(required, bool):
            raise TypeError(
                "Dictionary parameter required must be true or false: "
                f"{parameter_context}"
            )

        kind = raw_parameter.get("kind", "text")
        description_key = raw_parameter.get("description_key", "")
        if not isinstance(kind, str) or not kind.strip():
            raise ValueError(
                "Dictionary parameter kind must be a non-empty string: "
                f"{parameter_context}"
            )
        if not isinstance(description_key, str):
            raise TypeError(
                "Dictionary parameter description_key must be a string: "
                f"{parameter_context}"
            )

        parameters.append(
            TagSnippetParameter(
                name=clean_name,
                required=required,
                kind=kind.strip(),
                description_key=description_key.strip(),
            )
        )
    return tuple(parameters)


def _validate_template_placeholders(template: str, context: str) -> None:
    """テンプレート内のプレースホルダーが有効かを確認する。"""
    cursor_count: int = template.count(CURSOR_PLACEHOLDER)
    if cursor_count > 1:
        raise ValueError(f"Dictionary item has duplicated cursor placeholder: {context}")

    broken_placeholders: list[str] = [
        placeholder
        for placeholder in ("selection", "cursor")
        if (
            f"{{{placeholder}" in template
            and f"{{{placeholder}}}" not in template
        )
        or (
            f"{placeholder}}}" in template
            and f"{{{placeholder}}}" not in template
        )
    ]
    if broken_placeholders:
        raise ValueError(
            "Dictionary item has broken placeholder(s) "
            f"{', '.join(broken_placeholders)}: {context}"
        )

    unknown_placeholders: list[Any] = sorted(
        {
            placeholder
            for placeholder in PLACEHOLDER_PATTERN.findall(template)
            if placeholder not in VALID_PLACEHOLDERS
        }
    )
    if unknown_placeholders:
        raise ValueError(
            "Dictionary item has unknown placeholder(s) "
            f"{', '.join(unknown_placeholders)}: {context}"
        )


def _validate_translation_keys(
    groups: tuple[TagSnippetGroup, ...],
    resources_path: Path,
) -> None:
    """説明と表示名の翻訳キーを検証する。"""
    required_keys: set[str] = {
        group.label_key
        for group in groups
    } | {
        key
        for group in groups
        for snippet in group.snippets
        for key in (snippet.label_key, snippet.hint_key)
        if key
    } | {
        parameter.description_key
        for group in groups
        for snippet in group.snippets
        for parameter in snippet.parameters
        if parameter.description_key
    }
    for language_code in ("ja", "en"):
        resource_path: Path = resources_path / f"app_text_{language_code}.json"
        resource_data = json.loads(resource_path.read_text(encoding="utf-8"))
        if not isinstance(resource_data, dict):
            raise TypeError(f"Translation resource must contain an object: {resource_path}")
        missing_keys: list[str] = sorted(key for key in required_keys if key not in resource_data)
        if missing_keys:
            raise ValueError(
                "Dictionary translation key(s) are missing from "
                f"{resource_path}: {', '.join(missing_keys)}"
            )


def _dictionary_item_context(load_file_path: Path, index: int) -> str:
    """エラー表示に使う辞書名と項目位置を組み立てる。"""
    return f"{load_file_path} item #{index}"
