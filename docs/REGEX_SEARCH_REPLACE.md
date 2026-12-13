# Practical Find / Replace help

The Regex Help table contains 71 examples per language across six sections:
search basics/advanced, replacement basics/advanced, combined examples and
exclusion. Filter by section and select a row to read its full details.
Each example lists its required settings and the result of Replace All.
Double-click inserts only the search pattern. Copy Replacement / Copy Exclusion
copies the raw value for pasting into the corresponding field; no setting or
document is changed automatically. Empty deletion values and unused Unicode
normalization replacement fields have explicit labels, which are not input text.

| Goal | Search | Replacement | Settings |
| --- | --- | --- | --- |
| Reuse the entire match | `\d+` | `[\g<0>]` | Regex ON |
| Reuse a capture | `(\d+)` | `No.\1` | Regex ON |
| Append a digit to group 1 | `(\d+)` | `\g<1>0` | Regex ON |
| Swap fields | `(\w+),(\w+)` | `\2 \1` | Regex ON |
| Change every hyphen plus space | `- ` | `・` | Regex OFF, Whole word OFF |
| Change only bullet prefixes | `^([ \t]*)- ` | `\g<1>・` | Regex ON, Whole word OFF |

The last example preserves indentation and leaves in-sentence hyphens alone.
`/1` is literal text; backslash `\1` needs a capturing group. `\g<0>` does not.
`\d` belongs in search, not replacement. Regex-Pad also accepts replacement
references `$1`, `${name}` and literal `$$`. With regex OFF, replacement
backreferences and escapes are literal text.

OR uses ASCII `|` with regex ON. Full-width `｜` and regex-OFF `|` are literal.
Use `\|` to search for a literal ASCII bar in regex mode. Group alternatives
before a shared suffix: `(?:cat|dog)s`.

For AND across the entire document, enable regex, disable Whole word and use:

```regex
\A(?=[\s\S]*cat)(?=[\s\S]*dog)[\s\S]+\Z
```

Both terms can occur on different lines in either order. One absent term means
no match. These terms use substring matching; AND and && are not regex operators.
**This matches the entire document, so replacement changes the entire document.**
Use Find/Preview first. Disable selected-only and visible-only for a full-document
test; otherwise the test operates on the current search scope. Case sensitivity
is OFF by default and applies to both search and exclusion.

Whole word wraps the entire search expression in `\b(?:pattern)\b`. With Whole
word ON, `cat` matches `cat` but not the substring in `cats`, `scatter` or `cat_1`.
Unicode letters, digits and underscore belong to words. This is not Japanese
morphological analysis: `猫` matches a standalone `猫` but not the part in `猫です`.
Turn this option OFF for punctuation/space transformations such as `- ` to `・`.

Exclusion protects nonempty ranges in the original search scope. Any overlap
skips the entire search match. Regex and Case sensitive apply to exclusion;
Whole word does not add boundaries to the exclusion pattern.

| Protection | Exclusion | Settings |
| --- | --- | --- |
| Literal `[cat]` | `[cat]` | Regex OFF |
| Simple double-quoted strings | `"[^"\r\n]*"` | Regex ON |
| Simple tag attributes | `<[^>]*>` | Regex ON |
| Multiline code section | `(?s)<code>.*?</code>` | Regex ON |

These simple patterns do not fully parse escaped quotes, quoted `>` or nested
HTML. Zero-width exclusions such as `^|$` protect no characters. Check Preview,
especially when selected-only or visible-only cuts across protected structures.
The [Japanese guide](../docs_jp/REGEX_SEARCH_REPLACE.md) includes worked results.
