# RegexPad User Guide

Read-only partial viewing (source version): at 2 MiB and above, choose Open partial view, Open entire file for editing, or Cancel (the default). Full loading still asks for additional confirmation at 10 MiB and refuses files over 64 MiB. Partial viewing also supports files over 64 MiB. Size alone does not determine whether a file is malicious.

The separate read-only window shows up to 32,768 characters per page, including files consisting of one very long line. Use Previous/Next or a page number; the status shows original line/column and character positions. Wrap display adds visual line breaks only. Copy original page text copies decoded text without adding display line breaks (file metadata such as the BOM is excluded). This window does not save over the source, run syntax checks, replace the entire document, or execute HTML.

Input is read in 4 KiB chunks with decoding state preserved. Distant pages may require rescanning; progress and Cancel read are available. At most 128 navigation checkpoints are kept. A change in file identity, size or modification time stops viewing; use Reload from start explicitly. Closing during a read cancels the task before disposal. This is not a proof of whole-file safety. Physical GUI, 8GB hardware and packaged EXE acceptance remain separate.

Large-document protection (source version): opening, reloading and restoring saved-document text backups asks for confirmation at 10 MiB and above, and refuses files over 64 MiB (1 MiB = 1,048,576 bytes). No is the default. Cancellation or refusal preserves the current text and edit history. Size is checked again after approval, and files that grow past the unapproved threshold are refused. Small ordinary documents get no extra prompt. Unsaved-session JSON restoration retains its separate existing protections.

A Python MemoryError during input cancels the read with a warning. Direct inputs with font extensions (ttf/otf/ttc/otc/woff/woff2/fon/fnt) are refused as text documents. This is not font validation or a guarantee against native Qt crashes or OS vulnerabilities. Font-family text in manuscripts and normal font settings remain unchanged.

In Save As, choose All files (*) to save with an arbitrary extension or no extension. This filter adds no automatic suffix; the content remains text in the selected encoding. Existing overwrite confirmation remains enabled. The EXE has not been rebuilt for these source checks and changes.

Source update, December 27: link checks block private destinations by default. Enable the per-dialog private-network option only for trusted intranet checks.
Checks allow at most 200 URLs and two minutes overall. Configuration and dictionary JSON now have resource limits. [Details and build restrictions (Japanese)](PREVIEW_GUIDE.md). The released EXE is unchanged.

**Prepared for Ver.1.14.2 (EXE build and acceptance pending)**

Documentation updated: December 26, 2026. Plain-text quick guide: `../howtouse.txt`.

[README](../README.md) · [日本語の使い方](../docs_jp/HOW_TO_USE_jp.md)

This guide covers the Windows EXE distribution and the equivalent source
application. Paths below are relative to the folder containing `regex-pad.exe`,
unless described otherwise. Menu names use the English interface; choose
**Language > English** to match them.

## Contents

- [First launch](#first-launch)
- [Files, tabs, and encodings](#files-tabs-and-encodings)
- [Search and replace](#search-and-replace)
- [Tags, CSS, and article conversion](#tags-css-and-article-conversion)
- [Grammar Check](#grammar-check)
- [WordPress previews](#wordpress-previews)
- [Appearance and reference tools](#appearance-and-reference-tools)
- [Backups and recovery](#backups-and-recovery)
- [Storage and cleanup](#storage-and-cleanup)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [Troubleshooting](#troubleshooting)
- [Development and packaging](#development-and-packaging)

## First launch

1. Extract the entire ZIP to a writable folder. Keep the EXEs and `_internal`
   in their supplied arrangement.
2. Start `regex-pad.exe`. The complete bundle needs no separate Python or
   WordPress installation.
3. Choose the interface language from **Language**.
4. Open your document with `Ctrl+O`, or create a tab with `Ctrl+N`.
5. Use `Ctrl+,` to review Options, including encoding, line endings, appearance,
   checks, and backups.

Ordinary editing does not need internet access. The complete bundle supplies
the local preview engine. A lightweight build downloads the missing engine on
the first explicit Preview request; initial preparation can take time.

![English editor with WordPress source and the WP status indicator](images/editor-en.png)

The editor area displays source text. The status bar shows position/count
information on the left and WordPress state on the right. Screen colors and
visible whitespace depend on your settings.

## Files, tabs, and encodings

| Task | Operation |
|---|---|
| Create a document | **File > New**, `Ctrl+N` |
| Open a document in a tab | **File > Open**, `Ctrl+O` |
| Save the active document | **File > Save**, `Ctrl+S` |
| Choose a destination, file type, or output encoding | **File > Save As**, `Ctrl+Shift+S` |
| Reload from disk | **File > Reload**, or **Reload with Encoding** |
| Close, duplicate, or move a tab | Right-click its tab label |

The main title bar shows the active file's full path by default. Toggle this in
**Options > View > Show full file path in title bar**. For an untitled tab,
Save suggests a filename based on the first line and selects Markdown (.md).
Choose an extension under **Files of type**. If you enter only a base name, the
selected extension is appended. An extension you type is kept. Choose
**All files** to save a name without an extension.

An asterisk (`*`) on a tab/title indicates unsaved changes. Save explicitly
when you want the original document updated; automatic recovery copies do not
save the original file. A duplicated tab is an unsaved copy. Tab closing uses
the recovery mechanism for modified content, so save before closing rather
than relying on a conventional Save prompt.

For garbled text, use **Open with Encoding** or **Reload with Encoding**.
Available encodings are UTF-8, UTF-8 with BOM, CP932 / Shift_JIS, Shift_JIS,
EUC-JP, UTF-16, UTF-16 LE, and UTF-16 BE. Save retains the encoding selected
when opening/reloading until another is chosen. Options also controls the
line-ending style used on save: LF, CRLF, or CR. Select the intended encoding
before saving a document that was displayed incorrectly.

Undo is `Ctrl+Z`; Redo is `Ctrl+Y` or `Ctrl+Shift+Z`. For rectangular copy,
select text whose endpoints define the opposite corners, then choose
**Edit > Copy as Rectangle** (`Ctrl+Alt+C`). This copies a column slice without
deleting the source.

## Search and replace

Open **Search > Find / Replace** (`Ctrl+F`). The fields are **Find text**,
**Exclude**, then **Replace with**.
The file name shown at the top is the target captured when the dialog opens.
Dialog actions return to that tab even if you switch tabs. Close and reopen the dialog
to target another tab. Closing the target tab also closes the dialog.

1. Enter a literal search string, or enable **Regular expression** for Python
   `re` syntax.
2. Set case sensitivity and whole-word matching as needed.
3. For a limited operation, select the target text before enabling
   **Search only selected text**, or use **Search only visible text**.
4. Use **Find** or the previous/next arrows to inspect matches.
5. Choose **Preview** to compare before/after replacement rows.
   Click a preview row to jump to that line in the original tab. Editing the
   source manually clears outdated preview rows; run Preview again after editing
   or replacing to update them.
   Clearing the search text clears the preview immediately, including in reduced
   error-check mode.
6. Use **Replace** for a match, **Replace All** for the selected scope, or
   **Replace Marked** for the current search markers.

Search, highlighting, and Preview do not alter the document. Invalid patterns
or replacement references produce an error. After a replacement, use Undo if
the result is unwanted. Selection/visible options constrain searches to that
scope; clear them to return to a whole-document operation.
Turning off selected-text scope keeps the editor selection. While the scope is
enabled, use **Reset selection scope** to capture a new selection. Closing the
dialog clears search, exclusion, and scope markers. Reopening keeps the text
fields and checkboxes, even if another passage is selected in the editor. The
search text becomes empty only when you delete it or press **Clear**. A successful
Find or Replace clears old result markers, preview rows, and the old selected-scope
reference while keeping the input fields and checkboxes. Find brings the current
match near the center of the editor and marks it. Select a new passage
or use **Reset selection scope** before another selected-only operation.

### Search/Replace Presets in the current source build

The **Search > Search/Replace Presets** submenu has **Create New Preset**,
**Open and Run Preset**, **Edit Preset**, and **Delete Preset**. A saved preset
is a local JSON file. **Open and Run Preset** opens that file in the preset
editor for inspection; it does not change the article immediately.

To capture the current search, exclusion, replacement and checkbox settings,
click **Save Current Search/Replace Conditions as Preset** below the Find/Replace
buttons. The preset editor opens with one populated step. Enter a preset name,
adjust the step if needed, then click **Save** to choose a new JSON file. The
default save location is `macro/preset_json_files/` beside the application. You
can click the capture button again while the preset editor is open to fill a
blank first step or append to the current definition, including a saved preset. You
can add, duplicate, delete and reorder steps; definition Undo/Redo is separate
from the article's Undo. The ordinary replacement field is retained in JSON
even when Unicode normalization makes it temporarily inactive.

To run a saved preset, open it, inspect the steps and diagnostics, then press
**Run Preview**. The preview applies enabled steps in order to a detached copy
of the active article. Selected/visible options use the selection and visible
area at preview time. **Apply to document** commits the reviewed result as one
Undo operation; Cancel leaves the article unchanged. **Delete Preset** asks
before moving the JSON into `.deleted_presets` beside the original file.

For numbered Markdown headings, add a step, then check
**Number items under numbered Markdown headings**. The search, exclusion, and
replacement fields are disabled while the box is checked; their text is kept
for when it is unchecked. This operation reads the
document from top to bottom and uses the latest numbered `#` to `######`
heading. For example, under `## 3. Plans`, `1. First` becomes `## 3-1. First`;
under `## 4. Next`, it becomes `## 4-1. First`. The existing item number is
used; numbering is not generated from a counter. An unnumbered heading ends
the current section. Fenced code and indented items remain unchanged. This
operation always uses the whole document and saves in preset format 3. Check
the result with **Run Preview** before applying it.

The Python source build has been checked. A new packaged EXE has not yet been
built or accepted for these preset changes.

### Regex examples

| Goal | Find text | Replace with |
|---|---|---|
| Find one or more digits | `\d+` | Leave unused for search |
| Collapse repeated ordinary spaces | ` {2,}` | One ordinary space |
| Convert a date from year-month-day | `(\d{4})-(\d{2})-(\d{2})` | `\g<3>/\g<2>/\g<1>` |

Enable regex mode for these examples. Python replacement references such as
`\1` and `\g<1>` are supported, as are `$1` and `${name}` compatibility forms.
Use `$$` for a literal dollar sign in regex replacement. In literal mode, input
is treated as literal text. The **Insert Regex**, **Regex Recipes**, and
**Regex Help** buttons provide candidates and explanations; review the chosen
recipe before executing a replacement.

Preview and replacement evaluate lookahead and lookbehind in the current
search scope. Preview and **Replace All** also support insertions at
zero-width matches, such as a line end matched by `$`.

### Exclude matches

With regex mode enabled, this example finds newlines except those immediately
following the given tags:

```text
Find text:   \n
Exclude:     <br><br>\n|>\n
```

`|` joins alternatives. A leading `-` has no exclusion meaning. A search match
is skipped when its character range overlaps an exclusion match. Exclude does
not protect an entire line, and a zero-width exclusion protects no characters.
Leave Exclude empty to disable it.

Regex mode and case sensitivity apply to Exclude; whole-word applies to Find
text only. With regex mode off, Exclude is one literal string. Exclusions also
apply to search highlights, replacement Preview, and the search replacement
commands. In selection/visible scope, exclusions are evaluated within that
scope. For text containing CRLF characters, use `\r?\n` consistently in both
patterns. Dialog inputs are retained for the session, not across restarts.

### Regex Rewrite

**Regex Rewrite** is a separate, explicit text transformation. It offers
Japanese punctuation/width conversions, including half-width katakana and
full-width letters, digits, symbols, and spaces. It applies to the active
selection/visible scope, or the whole document when no scope is enabled.
It changes document text when selected; inspect the result and use Undo as
needed. The Exclude field belongs to search/replace and does not protect text
from this separate transformation.

## Per-tab edit modes

Click the edit mode in the status bar to change the active tab. **Automatic**
recognizes WordPress HTML, HTML, CSS, Markdown, and JavaScript by extension.
An unsaved tab starts in WordPress HTML mode, and an unrecognized extension
uses plain text. **Save As** re-evaluates automatic mode. A manual choice stays
with that tab while it is open.

JavaScript mode gives `.js`, `.mjs` and `.cjs` basic syntax colors and
insertion snippets. Edit `javascript_dict.json` in the preset editor's
dictionary editor to customize them. JavaScript and plain text have no grammar
checker. The JavaScript colorizer treats template literals as strings.

### Rendering trace window

In an HTML or WordPress HTML tab, click **Open rendering trace...** in the heading dock. Selecting a heading moves the source editor to it and shows a quick rendering of that section. The source pane shares the original document: edits and Undo/Redo immediately update the original tab and the rendering. The footer shows the heading ID, the number of matching `href` references, and the WordPress heading block's `anchor`. Switching tabs closes the trace window.

Qt's quick rendering does not reproduce every theme style or Gutenberg's saved output. Verify the result with the existing WordPress preview and the published site before posting.

### Heading outline

After converting to WordPress HTML, place the editor cursor on the blank line where the TOC should go, then click **Create table of contents...** in the heading dock. A nonblank line or a blank line inside a WordPress block cannot be used. Select headings and hierarchy, review the HTML and ID mapping, then choose **Insert TOC and IDs**. H1 is unchecked by default. The TOC goes at the selected blank line. Existing IDs are reused; Gutenberg `id` and `anchor` are kept in sync. Duplicate IDs, conflicting anchors, and an existing Regex-Pad TOC prevent insertion. Undo restores the whole operation in one step.

Choose sequential IDs (`toc-1`) or IDs based on heading titles (`toc-overview`); repeated titles receive numeric suffixes. Existing IDs always take precedence. Use the background, text, and link buttons to set TOC colors, or leave them unset to inherit the article's colors. Clear colors restores the unset state. Choose the manual hierarchy mode to set a depth of 1–6 per heading in the right column. These options only modify the document when you select **Insert TOC and IDs**.

Numbered and unnumbered headings may be mixed. An unnumbered `## Notes` returns to the same parent level as `## 1. Overview` after `## 1-1. Details`. Auto hierarchy still nests an unnumbered `###` below its `##` parent; Chapter numbers treats every unnumbered heading as parent level.

Choose **View > Heading Outline** to show the dock. It follows the current tab and lists Markdown ATX headings or HTML/WordPress HTML `h1`–`h6`. Click a row to jump to the heading in the editor. Select **Auto hierarchy**, **Heading levels**, or **Chapter numbers** above the tree. The last option recognizes numbering such as `## 2-1.`. Closing the dock does not change the text. Table-of-contents creation and anchor-ID editing are separate future features.

## Tags, CSS, and article conversion

### Article editing policy

Open **Insert Tag > Markdown > Article editing policy** for the three article
outlines and pre-publication checklist. Use **Insert Tag > Markdown > @@@
markers** from the editor context menu for the spacer, individual role
markers, TOC marker, or closing marker. A role marker wraps the selection
with its opening line and `@@@END`. Insert **Enable
article policy checks** near the start of an existing draft to include policy
notes in **Grammar Check** (F7). The article outlines already include the
opt-in comment. Keep the comment in, or insert it into, the WordPress HTML
copy to check that copy. Notes cover H3 headings, Markdown role marker pairs
and spelling, and mismatched inline colors when a policy palette color is used.

**Insert Tag > Markdown > Article colors and frames** inserts the HTML for
six role colors and five frames. In a WordPress HTML tab, **Find / Replace >
Article style** also puts a chosen template in the replacement field. With
regex on it uses `\g<0>` to retain the original match. With regex off it
copies the current find text into the template. Check the Preview before
applying, or capture the settings as a search/replace preset.

Open the saved Markdown in a marker-aware version of **wp-conv** to expand
the cues. Standalone `@@@` becomes a 25 px spacer, and paired role markers
become styled frames. Use Regex-Pad's table of contents builder for the contents.
Keep the post title in WordPress's title field and use `##` for body sections.
When replacing spacer markers manually in Regex Pad, use the exact-line
pattern `^@@@[ \t]*$`.

### Paragraph Split shortcuts

| Default key | Menu action |
| --- | --- |
| `Ctrl+Shift+F1` | Insert Spacer |
| `Ctrl+Shift+F2` | Insert HTML |
| `Ctrl+Shift+F3` | Decorated Frame |
| `Ctrl+Shift+F4` | Convert table |
| `Ctrl+Shift+F5` | Convert list |
| `Ctrl+Shift+F6` | Convert list to frame |
| `Ctrl+Shift+F7` | Convert Markdown tables/lists to WordPress blocks |

Change these under **Options > Shortcut Key Settings**. A default already
used by an existing binding is left available to that binding.

Right-click inside the document for **Insert Tag**, **Text Color**,
**Insert CSS**, **Paragraph Split**, and **HTML Escape Transform**.
**Edit > Insert Tag...** (`Ctrl+Shift+T`) opens a searchable snippet selector.
Candidates include HTML, Markdown, and WordPress HTML; their ordering depends
on document type. Review the explanation and inserted parameters.

![English context menu showing CSS insertion choices](images/css-insertion-en.png)

In the preset editor, open **Edit insertion dictionaries** and choose
`css_insert_dict.json`. In the JSON tab, append an item with a `label` and a
single-line `template`, for example
`{"label":"Line height","template":"line-height: {cursor}1.6;"}`.
Save the file to see the entry under **Insert CSS > User additions**.
The built-in sections are **Text**, **Colors**, **Spacing**,
**Borders and decoration**, and **Layout and dimensions**.
Use `css_reference_extension.json` to register additional properties for
`.css` files, HTML `style` attributes, and `<style>` elements.

- Select text and press `Ctrl+B` for a `<strong>` wrapper or `Ctrl+U` for `<u style="">`.
- **Text Color** and the default `Ctrl+Alt+1` through `Ctrl+Alt+7` shortcuts
  wrap selected text with colored spans. `Ctrl+Alt+R` is the default red alias.
- **Insert CSS > Colors** offers swatches for **color: ;** and **background-color: ;**. Press
  `Esc` to dismiss the palette and enter a custom CSS color.
- `F8` inserts `<br>`; `F9` inserts `<br><br>`. These shortcuts also work in
  the Find/Replace input where supported.
- **HTML Escape** turns selected markup into display text; **HTML Unescape**
  reverses entity escaping. **WordPress Code Block** prepares a code example.

For Markdown conversion, select a table or list, then open **Paragraph Split**.
Choose **Table Transform**, **List Transform**, or **Markdown Table/List to
WordPress Blocks** as appropriate. The embedded converter replaces the
selection with WordPress block HTML. **List to Framed Block** accepts a
Markdown list or WordPress list block and produces one Custom HTML frame with
visible bullet/number text. Check the converted structure with `F7` and Preview.

The converters, wrappers, and insertion helpers intentionally edit source.
Review their output before saving or pasting into WordPress.

### Dictionaries and color presets

The snippet dictionaries are `html_dict.json`, `markdown_dict.json`, and
`wordpress_html_dict.json` under `dictionaries` in source runs, or the bundled
data area in EXE runs. Options can select a user dictionary folder and enable
dictionary validation. Use a copy for customization.

To edit an insertion dictionary, open **Search > Search/Replace Presets**, then
choose **Edit insertion dictionaries** in the preset editor. Choose an HTML,
Markdown, WordPress, or paragraph/shortcut dictionary. Edit a text field in the
outline, or use the JSON tab for structural changes, then **Validate** and
**Save**. The editor writes a validated user copy in `user_dictionaries/`
beside the application (or in the user dictionary folder already selected in
Options), and activates that folder. Bundled files stay intact. The Linter
reference dictionary and `standards/` are not available in this editor.
For example, change the HTML `tag.html.strong` template to `<strong >` for
Insert Tag, and the paragraph dictionary's `inline_strong` template for Ctrl+B.
Syntax errors in inserted HTML or CSS can still be reported by the Linter.

The editable `color_presets.json` is beside the EXE; a missing editable copy is
created from the bundled default. `text_colors` controls text palettes and
shortcuts; `background_colors` controls background palettes. Entries have an
`id`, English/Japanese names, and a CSS `value`; text entries can specify
`shortcuts`. Restart after editing. Invalid editable JSON is preserved, with
the bundled default used for that launch.

The hover-hint option controls tag menu and insertion-dialog hints. The
selected candidate's explanation remains available with hints off. Editor
text and lint markers currently do not provide hover explanations.

## Grammar Check

For supported WordPress repair suggestions in the current source build, use
**Search > Core Block Check / Repair**. Select a row to see why it was proposed
and compare before and after. Check only the candidates you want, then choose
**Apply selected repairs**. One Undo restores the selected edits together.
The window can stay open while you edit. When the document changes or you
switch tabs, the previous selection cannot be applied. Return to the original
tab and choose **Recheck** to refresh the list. Applying repairs recomputes
the candidates and clears their checks.

Verified examples cover missing heading `level`, selected Group spacing and
borders and Paragraph border widths, empty Group `style=""`, Button link
classes and border width, and the Accordion toggle's `type="button"`.
For supported conflicts involving heading levels, font-size classes, Group
spacing and borders, Paragraph border widths, or Button link border widths,
choose **Use HTML in JSON** or **Use JSON in HTML**. The two options for the
same conflict are mutually exclusive. **Reference only** and **Unsupported**
rows display the differing values and evidence without a check box. The app
language can be changed while the window is open. Review the result after
saving and reopening it in the target Gutenberg environment.

1. Activate the document's tab and choose **Search > Grammar Check** (`F7`).
2. Review findings in severity order. Click a result to jump to its source line.
3. Keep the window open while editing, then use **Refresh** or run `F7` again.
4. Use **Copy Results** to retain/share the report. Results belong to each tab;
   edits invalidate an older result.

| Severity | Meaning |
|---|---|
| Error | Structural or syntax damage requiring attention, such as a broken block boundary |
| Warning | Suspicious spelling, placement, or compatibility that needs review |
| Info | Supplementary guidance; Info alone does not trigger the pre-save confirmation |

The consistency check runs from the block type and its explicit JSON attributes
to the corresponding HTML. For example, `"level":3` expects an `<h3>` and
paragraph `"fontSize":"medium"` expects `has-medium-font-size`.
Additional HTML formatting, color choices, and styled underlines are allowed.
Missing closing tags still count as structural errors.

CSS warnings include empty `color:` or `background-color:`, malformed hex
colors such as `#1234567`, and missing units such as `font-size:20`.
Hex colors accept 3, 4, 6, or 8 hexadecimal digits after `#`.

Checks include HTML tag/attribute typos and nesting, incomplete tags, misplaced
attributes after an opener, CSS structure/properties/values, Gutenberg comment
pairs, selected parent/child constraints, root element shapes, and JSON syntax
and selected attribute values in WordPress comments. `.css` documents use the
CSS checker; inline `style` and `<style>` content are also checked. JSON checking
here concerns WordPress block attributes, not a general JSON-file validation
command. Optional HTML/WP typo checking before save can be changed in Options.

Multiline HTML attributes, including quoted `style` values, are supported.
Source newlines and the spelling difference between `<br>` and `<br />` alone
are not errors. Syntax colors are a separate display function.

There is no automatic repair button in this checker. Correct the source and
run it again. Its bundled rules do not reproduce every Gutenberg block's
`save()` output, theme CSS, custom plugin schema, or browser parsing behavior.
WordPress execution feedback from Preview appears separately and does not
replace the structural findings: a page can render despite damaged markup.

When transferring an article to a real site, keep your source copy and inspect
the code editor and visual result before saving. Gutenberg's **Attempt
Recovery** belongs to WordPress; its recovered serialization can differ from
the original text. See the [preview and release guidance](PREVIEW_GUIDE.md)
for operating and verification notes.

## WordPress previews

Both modes render the **current unsaved contents of the active tab** using
local WordPress. Nothing is published to a real site and the editor source is
not changed. Use article/block source, rather than expecting a production
site's templates, plugins, and database to be present.

| Mode | Simple | Live theme |
|---|---|---|
| Menu | **View > WordPress Preview (simple / auto stop)** | **View > WordPress Preview (Twenty Twenty-Five / live)** |
| Shortcut | `Ctrl+Alt+P` | `Ctrl+Alt+Shift+P` |
| Layout | Neutral article-only theme, core block CSS, inline styles | Standard Twenty Twenty-Five theme page |
| Process lifetime | Stops after export, before browser opening | Remains running until Exit WordPress or its editor window closes |
| Use | Text, colors, layout, borders, and spacing | Theme layout and static display |

Both modes omit scripts and event handlers and restrict active embeds and forms.
External assets and HTTP(S) navigation are restricted by default. **View > Preview
external access** grants resources and links separately for this window only.
Changing permission stops current work. Close and regenerate existing static pages.
Permission does not enable scripts, frames or form submission. The editor source
and undo history are unchanged. These changes describe source behavior awaiting an EXE build.

### Simple preview

Request Simple Preview and wait for the browser to open the exported HTML.
The neutral theme displays `post-content`, uses full content/wide widths,
zero theme block gap, and `2em` left/right padding (about two full-width
characters). It does not add a site header, author/category, More Posts, or
footer. A block explicitly in the article, such as Latest Posts, still renders.

The export is under `Temp/WordPressPreview/`. Local display CSS, CSS imports,
fonts, and images are embedded where exported. Unpermitted external asset and link
attributes are omitted; CSP also restricts external loading. Explicitly permitted
assets are loaded by the browser and require the corresponding network connection.
Scripts, frames, embedded objects, form submission, and automatic refresh are blocked.
JavaScript and event handlers are omitted; native HTML `details` controls can
still operate. The page remains viewable after WordPress exits. Copy a needed
export elsewhere before cleaning preview data.

### Live theme preview

Request Live Preview for the standard theme page. Keep RegexPad open while
checking display that needs the local server. Theme/core scripts are blocked, as
are article scripts. Widgets requiring JavaScript or production plugins cannot be verified.
Some interactions are pure browser behavior and do not themselves require
WordPress, but live pages and server-backed requests need the running engine.

Further live previews reuse the process. **View > Exit WordPress** stops both
local preview modes early; closing the owning editor window also stops its
processes. An old live browser tab cannot refresh once that server has stopped.
A simple export does not terminate a separate live preview.

### Reflecting edits and understanding startup

After changing the article, invoke the desired Preview action again. Every
invocation submits the current text. Reloading an old simple export shows that
snapshot; refreshing a live page does not transfer new text from RegexPad.
Only the pristine pre-article demo database is reused for startup acceleration.
Rendered article HTML is not reused across preview requests.

About ten seconds after startup, an already-prepared Simple environment starts
quietly without article input. Missing components are prepared after an explicit
Preview action, not by this automatic timer. Download, extraction,
initialization, and startup can extend beyond ten seconds. A manual preview or
Exit WordPress cancels the pending delayed action.

Watch **WP** on the right of the status bar: waiting, not prepared, preparing,
downloading, starting, ready, rendering/exporting, stopped, or failed. Simple
and live states are tracked separately. Ready means the engine acknowledged
startup. Hover over the status for timing guidance and failure details.

The preview server listens only on `127.0.0.1` and rejects HTTP writes.
WordPress core and Twenty Twenty-Five are not modified. The live working
database/article stays in the disposable runtime; a clean startup database is
cached before article input. PHP-side external API/oEmbed processing is outside
this local baseline. Live theme preview can still request remote browser assets.

## Appearance and reference tools

In the current source build, enable **Show inline color swatches** in Options
(off by default). Swatches appear after supported six-digit hex colors in
`.css` files, HTML `<style>` elements, and `style` attributes in tags that
span multiple lines. Six-digit color stops in CSS gradients are also supported.
Click a swatch to open the picker at that color. **Apply** updates that one code,
and Undo restores the original. If the target changes while the picker is open,
select the swatch again. Only the color code is copied or saved.

**View** toggles line numbers, word wrap, and the ruler. **Options > Options**
(`Ctrl+,`) controls font, tab width, colors, search markers, visible spaces,
tabs/newlines, fixed-column wrapping, and other settings. Visible whitespace
markers and wrapping change the display; they do not insert source characters.
Click a ruler column to choose the column used when fixed-column wrap is enabled.

In the current source build, **View > Unicode Character Information** displays the code point, Unicode name,
category, and NFKC result for the first selected character. With no selection,
it inspects the character at the cursor (or the preceding one at the document
end). The unit is one Unicode code point, so a combining mark can be inspected
separately. The document is not changed.

`F1` opens the built-in help. **Help > HTML / CSS / WordPress Reference Tables**
opens a modeless reference you can keep beside the editable document. Choose
**Category** to show only the topic you need, such as **Text**, **Colors**,
or **Spacing** on the CSS tab. **All categories** displays the complete tables.
The tables are generated from the bundled lint schemas. The standalone guide
you are reading is also available in Japanese.

## Backups and recovery

In Ver.1.14.2, recovery includes pending marker ranges, colors, and deletions,
including marker-only edits to otherwise saved text. Each window keeps a separate
journal under `_internal/autosave/sessions/`. Abandoned windows can be restored
together at startup; journals owned by live windows are skipped. Confirm startup
restoration, inspect each recovered tab, then save. Original files and adjacent
marker JSON are never rewritten just by restoring. If either changed externally,
Save is refused before replacing the text; use Save As or explicitly review marker
repair. Failed disk writes leave the previous checkpoint and current edits intact.
Recovery covers the last successful checkpoint, not guaranteed recovery of every
keystroke or sudden power loss. After a durable new checkpoint, old records are
retained in `sessions/recovered/`; keep them until the recovered work is verified.

Markers use `<filename>.marker.json` beside the source. Same-folder renames can be
followed when filesystem identity and saved content agree. Old-name JSON is kept
when publishing a new adjacent JSON. A copied file, ambiguous match, cross-folder
move, or legacy rename without identity is not inferred from matching text alone.
For legacy data, retain the original JSON, copy it beside the intended file using
the current `<filename>.marker.json` name, then explicitly reassign or remove each
entry in the marker repair screen and Apply. Inspect the displayed old/new names.

Options > View selects the ruler/wrap unit: the width of `0`, the width of `あ`,
or a Qt logical pixel. Ruler ticks and the wrap guide use the same width; ruler
labels stay 9 pt. Proportional text wraps by rendered width, not literal count.

Two kinds of backup serve different purposes:

| Kind | Default location | Purpose |
|---|---|---|
| Previous saved version | `_internal/backup/` | Latest pre-overwrite copy of each file |
| Unsaved session and history | `_internal/autosave/` | Recovery copies of modified tabs; latest data includes `unsaved_backup.json` |

In **Options**, set the saved-file backup folder, automatic backup interval,
and startup restore. The automatic snapshot interval defaults to 3 minutes. Each successful
snapshot keeps the 10 most recent unsaved-session history files. The separate latest
recovery data is updated during editing and before operations that may discard it.
These copies supplement explicit saving; they do not update the original file.

To recover, activate the relevant file tab and choose **File > Restore from
Backup**. Select a saved-file backup, or an available unsaved-session
snapshot. Inspect the restored content, then save it (or use Save As to retain
both versions). Restoring a saved-file backup loads it into the editor as a
modified document; it does not immediately overwrite the original file.
Startup restoration is offered when enabled and a recovery session is available.

## Storage and cleanup

| Path | Contents |
|---|---|
| `config.json` | Local application settings |
| `color_presets.json` | Editable text/background colors and shortcuts |
| `_internal/` | Required bundled resources and default backup locations |
| `_internal/runtime/wordpress-preview/` | Complete EXE's bundled preview engine |
| `runtime/wordpress-preview/` | On-demand/source preview downloads and dependencies |
| `Temp/WordPressPreview/` | Exported pages, startup cache, and preview working files |
| `modules/`, `runtime/venv/` | App-local optional Python additions where used |
| `install_records/` | Installation/cleanup records and readable path inventory |

Settings are local files. The application does not create persistent system
environment variables or registry keys. Runtime overrides apply to its process.
Temporary lint reports are under the Windows temporary directory's
`regex_pad/lint_results` area and are cleared when the last editor window closes.

The EXE generates `_internal/DELET_ITEMS_LIST.md` and a companion
`install_records/DELET_ITEMS_LIST.md` on startup. Resource preparation, export,
module installation, and normal editor close refresh them. The JSON record is
`install_records/deletion_inventory.json`. It records known/scoped paths,
package names/versions, configuration paths, and relevant environment references,
including incomplete preparation. It does not read configuration contents or
inventory the entire computer. Notes outside the generated markers are retained.

Potentially shared paths are grouped at the end under:

```text
# (警告)共有する可能性が高いファイル
## 以下のファイル・フォルダなどは、他のソフトから共有されている可能性が有ります。
```

Those references are not automatic cleaner targets. Check ownership and other
applications' use before deciding on manual removal. Save the list elsewhere
before removing the application folder.

For preview/module cleanup, close RegexPad, then run beside its EXE:

```powershell
.\module_cleaner.exe --dry-run
.\module_cleaner.exe --clean
```

Dry-run lists candidates only. Clean asks you to type `DELETE` before deleting.
It includes recorded app-owned additions and the three WordPress folders shown
above, so exported pages under `Temp/WordPressPreview/` are included. It is not
a command to delete every app file or backup. Use `--app-root <folder>` for
another portable folder/source checkout. Outside paths and links/junctions are
rejected; locked-file failures are reported in
`install_records/cleaner_report.json` with a nonzero exit status. Cleaning a
bundled preview environment makes later preview use require preparation again.

## Keyboard shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+N` / `Ctrl+O` | New / Open |
| `Ctrl+S` / `Ctrl+Shift+S` | Save / Save As |
| `Ctrl+Z` | Undo |
| `Ctrl+Y` / `Ctrl+Shift+Z` | Redo |
| `Ctrl+A` | Select All |
| `Ctrl+Alt+C` | Copy as Rectangle |
| `Ctrl+F` | Find / Replace |
| `F7` | Grammar Check |
| `F8` / `F9` | Insert `<br>` / `<br><br>` |
| `Ctrl+B` / `Ctrl+U` | Wrap selection in `<strong>` / `<u style="">` |
| `Ctrl+Alt+1` ... `Ctrl+Alt+7` | Default text colors: red, blue, green, orange, purple, pink, gray |
| `Ctrl+Alt+R` | Default red text alias |
| `Ctrl+Shift+T` | Insert Tag dialog |
| `Ctrl+Alt+P` | Simple WordPress Preview |
| `Ctrl+Alt+Shift+P` | Live WordPress Theme Preview |
| `Ctrl+,` | Options |
| `F1` | Built-in help |
| `Alt+F4` | Close the window |

Color shortcuts can change in `color_presets.json`. Standard clipboard
shortcuts are also available in the editor.

Open **Options > Shortcut key settings** to review all assigned keys. Fixed rows
have purple text (`#4C3163`) and a gray background (`#DEDEDE`). `Ctrl+N`,
`Ctrl+O`, `Ctrl+S`, `Ctrl+Shift+S`, and `Ctrl+F` are fixed. Select an
editable application action and press **Edit** to change its main key. Use
**Add** to give a named plain-text snippet its own key, **Edit** to revise it,
and **Delete** to remove a custom snippet. **OK** saves changes to
`shortcutkey_ref.json` beside `config.json`; **Cancel** discards them. A snippet
replaces any selected text when inserted. Fixed application actions and Windows
and standard editing keys appear as **Cannot change**; duplicate or reserved
keys are rejected.

## Troubleshooting

| Symptom | What to check |
|---|---|
| Startup/resources fail after copying the EXE | Extract the whole distribution, including `_internal`, to a writable folder |
| Text is garbled | Reopen/reload using the correct encoding before saving |
| A replacement misses some matches | Inspect Exclude, case/whole-word options, selection/visible scope, and markers |
| Preview still shows old content | Run Preview again from the edited tab; browser reload alone does not submit text |
| WP is not ready after ten seconds | Read the WP status; initial download/setup and engine startup take additional time |
| Preview preparation fails | Review the status tooltip and `runtime/wordpress-preview/` preparation logs; check connectivity for missing resources |
| A simple preview button does nothing | Check in live mode when JavaScript is needed; production plugins are absent in both modes |
| Theme spacing changes the article | Use Simple Preview to examine it with the neutral theme |
| Lint and browser results differ | Rendering can succeed with structural damage; review both and recheck after editing |
| Lint hover text does not appear | Editor lint markers have no hover explanations; open `F7` and click a finding |
| Cleaner cannot delete a path | Close owning processes and consult `cleaner_report.json` and `DELET_ITEMS_LIST.md` |

## Licensing information

RegexPad's original application code is **GPL-3.0-only**. Read the full
[LICENSE](../LICENSE), [license notice](../LICENSE.txt), and
[third-party notices](../THIRD_PARTY_NOTICES.md). GPL terms allow modification
and redistribution, including distribution for a fee; separate dependency and
material notices remain in force.

The [public repository](https://github.com/Flopbrane/regex-pad) is the
source entry point. [SOURCE_CODE.md](../SOURCE_CODE.md) describes matching an
EXE to its actual source commit/tag and providing build/dependency source
information. The planned `v1.14.2` tag and a matching binary have not been
published by this documentation task. Qt Virtual Keyboard is handled under
the GPLv3 route when included, with [upstream texts and notices](../LICENSES/qt-virtual-keyboard/SOURCES.md).
Do not treat a Public repository alone as proof of complete source delivery.

## Development and packaging

The maintained source environment is Python 3.12/PySide6. From the project
folder, use the specified interpreter:

```powershell
& "D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe" main.py
& "D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe" -m pytest
& "D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe" -m ruff check .
& "D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe" -m pyright --pythonpath "D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe"
```

`./build.ps1` prepares WordPress and portable Node, then builds the full
`dist/v1_14_2-rc312/regex-pad/` folder as local version `1.14.2-rc`.
Normal packaging does not run pytest, linting or dependency audits. Resource,
license, portable-data and frozen Qt import checks remain enabled.

The validation scripts named below are optional local tools, currently excluded
from the public checkout. Public packaging does not call them; it uses
`regex-pad.spec` and `build_metadata.py` from the project.
Use
`./build312.ps1 -DistSubdirectory verified312` to retain the full source/security
gate, including the Qt advisory HOLD. `build314.ps1` delegates to that validated
path. A normal local build retains the known Qt issue and is not a security-cleared
release. `-BuildVersion` can label a different version and `-DistSubdirectory`
selects a separate output. `./build.ps1 -SkipWordPressRuntime` skips the preview
bundle. The default build includes a portable Node even when the build machine
already has Node; recipients need no global Node installation. Initial
preparation needs network access. Runtime/component license files accompany
the bundle. Keep the complete onedir folder when distributing it.

For Python 3.14, use the separate entry point:

```powershell
./build314.ps1
# Optional: another output, smaller bundle, or a different 3.14 interpreter
./build314.ps1 -DistSubdirectory py314-rc1 -SkipWordPressRuntime
./build314.ps1 -PythonExecutable "D:\Dev\venvs\venv_txt_edit314\Scripts\python.exe"
```

It defaults to that 3.14 interpreter, checks its actual major/minor version,
audits `requirements_314.txt`, and delegates to the shared build with
`regex-pad314.spec`. Default output is `dist/py314/regex-pad/`; custom output
names must start with `py314-` or `py314_`. The EXE name remains `regex-pad.exe`.
Pyright uses the selected interpreter and Python language version, rather than
the repository's default 3.12 target. The inherited Qt/audit checks can still
hold the build. No packages are upgraded and no application version is changed
by this entry point. Verify the actual packaged application separately.

For direct use of `regex-pad314.spec`, run PyInstaller with Python 3.14 and a
separate `--distpath` such as `dist/py314`. Complete the security checks and
runtime preparation first. The spec shares collection rules with `regex-pad.spec`;
it is not a standalone copy and requires the existing project files.

The build places `readme.txt`, `readme_jp.txt`, and the supplied `LICENSE.txt`
at the same level as `regex-pad.exe`. It also copies both Markdown READMEs,
public files in `docs/` (including images) and `docs_jp/`, preserving relative
links. Missing required release documents fail the copy step. Existing license
text is copied from the maintained notice without changing upstream terms.
`LICENSE`, `SOURCE_CODE.md`, `THIRD_PARTY_NOTICES.md`, and `LICENSES/` are also copied; missing required
Qt/PySide license texts fail the copy step. ZIP creation is separate from the
build, and document inclusion alone does not close the listed licensing items.

For direct spec builds, first run `-m preview.package_runtime` with the same
interpreter. A direct lightweight spec build can set
`REGEXPAD_SKIP_WORDPRESS_RUNTIME=1`. Runtime preparation stays under the
project's `runtime/wordpress-preview/`; it does not install globally.
The engine currently uses Playground 3.1.72/PHP 8.3 and compatible Node 26.15.1+.

Optional real-engine checks are `-m preview.verify_wordpress_preview` and
`-m preview.verify_preview_modes` using that interpreter. They can prepare the
environment and are distinct from ordinary offline pytest. The first verifier
also accepts `--theme twentytwentyfive`. Node's built-in runner covers theme
and startup cache contracts:

```powershell
node --test tests/wordpress_preview_theme.test.mjs tests/wordpress_preview_boot_cache.test.mjs
```

Keep detailed release validation records locally, with
automated, packaged, physical GUI, and real-site checks distinguished. Existing
behavior reports and broken/fixed test materials are useful regression baselines;
recovery output is observation data, not automatically a correct-source fixture.

## Moving portable settings to a newer version

`config.json` beside `regex-pad.exe` stores the options selected in the app,
including editor background/text, HTML-tag, WordPress-block, search-marker,
space/TAB/newline-marker, and frame colors. `color_presets.json` separately
stores editable insertion-menu color choices, display names, and shortcuts.

To reproduce an older Regex Pad environment, close both versions and copy the
old `config.json` over the file beside the new `regex-pad.exe`. If insertion
color presets were customized, copy `color_presets.json` as well. For versions
that used `settings.json`, place it beside the new EXE while no `config.json`
exists; the first startup migrates it to `config.json`. Settings introduced by
a newer version use their defaults when they are absent from the older file.


## Editing and background checks

Find/Replace updates its markers when you change the search text or options. A simple literal search follows nearby manual edits; editing under complex search options clears stale markers. A completed Find or Replace clears result markers and preview rows until search conditions change or you request a new Preview.

Use **Grammar Check** to check the entire document and mark issues. Saving also runs the configured full check. Editing clears the previous diagnostic markers. WordPress preview starts on a Preview command. Unsaved recovery data is saved on edits, and the configured timer creates history snapshots.

### Diagnostic hints on hover

With **Show hover hints** on and **Low-load mode** off in Options, pause the
pointer over a WordPress opening block comment or an HTML opening tag. A hint
can suggest quotes around a JSON string, show a numeric or boolean example,
compare verified block comment and HTML values, or point out an extra quote
after a `style` attribute. The hint checks nearby text and leaves the document
as entered. Use **Grammar Check** for the full document.


## JSONL spacing and conversion

In JSONL mode, **Options → Run Auto Indent** keeps one record per line and
spaces nested values like `{ "key": { "child": { "value": 1 } } }`.
Strings, escapes and number spellings are preserved. JSON and JSONL brackets
use six distinct colors by depth, with the same color for matching/sibling
brackets. Choose Standard or Vivid under Options → Syntax Colors → JSON.

In JSON or JSONL mode, use **Options → Convert JSON / expanded JSON to JSONL…**
(or the context menu) to review the whole document as one record per complete
root JSON value. A root array stays one record. Apply switches to JSONL mode;
use **Save As** with `.jsonl` or `.ndjson` to keep the original file separately.
Conversion does not save automatically. Ordinary Save still uses the current
file path. Cancel and invalid input leave the text unchanged; one Undo restores
the previous text, while the selected edit mode remains JSONL.
See the [detailed formatting guide](../docs_jp/AUTO_INDENT.md) for limits and safeguards.


## Worked Find / Replace examples

Open Regex Help for 71 worked examples per language. Filter sections, select a row for details, and copy raw replacement/exclusion values. Check Required settings; double-click still inserts only the search pattern. Whole-word, ASCII OR, document-wide AND, exclusion and bullet-prefix conversion are explained in the [practical guide](REGEX_SEARCH_REPLACE.md).


Generated frames use an outer article container and an inner visual frame. Configurable frames and list conversion no longer add a third layout div. Outer spacing is applied once; inner width/display, colors, borders, padding and left-aligned content remain. Existing articles/settings and user dictionaries are not rewritten. See [frame layout](../docs_jp/CENTERED_FRAMES.md); verify theme rendering and the rebuilt EXE separately.

## Initial folder for Open (config.json)

Close the app, then add or update `"default_open_folder": "D:/oka-lab"` in `config.json` beside the EXE. Preserve all other settings. Use `/` or escaped backslashes in JSON. Restart the app to apply the setting. This affects Open dialogs, including wp-conv's built-in editor; Save As and startup document restoration retain their existing behavior.

An omitted or empty value, a missing directory, or a file path keeps the dialog's normal default. Relative paths are resolved against the config file's folder. Source runs read the project-root config; frozen apps read beside the executable. `config.example.json` documents the key. wp-conv does not create or overwrite this file. After building, check the config beside the EXE you actually start: release builds may regenerate standard settings. Merge the key into an existing Regex-Pad config rather than replacing its other settings.
