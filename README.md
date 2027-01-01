# RegexPad

Read-only partial viewing (source version): at 2 MiB and above, choose Open partial view, Open entire file for editing, or Cancel (the default). Full loading still asks for additional confirmation at 10 MiB and refuses files over 64 MiB. Partial viewing also supports files over 64 MiB. Size alone does not determine whether a file is malicious.

The separate read-only window shows up to 32,768 characters per page, including files consisting of one very long line. Use Previous/Next or a page number; the status shows original line/column and character positions. Wrap display adds visual line breaks only. Copy original page text copies decoded text without adding display line breaks (file metadata such as the BOM is excluded). This window does not save over the source, run syntax checks, replace the entire document, or execute HTML.

Input is read in 4 KiB chunks with decoding state preserved. Distant pages may require rescanning; progress and Cancel read are available. At most 128 navigation checkpoints are kept. A change in file identity, size or modification time stops viewing; use Reload from start explicitly. Closing during a read cancels the task before disposal. This is not a proof of whole-file safety. Physical GUI, 8GB hardware and packaged EXE acceptance remain separate.

Large-document protection (source version): opening, reloading and restoring saved-document text backups asks for confirmation at 10 MiB and above, and refuses files over 64 MiB (1 MiB = 1,048,576 bytes). No is the default. Cancellation or refusal preserves the current text and edit history. Size is checked again after approval, and files that grow past the unapproved threshold are refused. Small ordinary documents get no extra prompt. Unsaved-session JSON restoration retains its separate existing protections.

A Python MemoryError during input cancels the read with a warning. Direct inputs with font extensions (ttf/otf/ttc/otc/woff/woff2/fon/fnt) are refused as text documents. This is not font validation or a guarantee against native Qt crashes or OS vulnerabilities. Font-family text in manuscripts and normal font settings remain unchanged.

In Save As, choose All files (*) to save with an arbitrary extension or no extension. This filter adds no automatic suffix; the content remains text in the selected encoding. Existing overwrite confirmation remains enabled. The EXE has not been rebuilt for these source checks and changes.

The December 27 source changes add private-network restrictions for link checks, bounded configuration JSON, staged runtime preparation, and pre-build security checks.
`build312.ps1` and `build314.ps1` hold packaging when required security checks fail. The normal `build.ps1` packages a local build without those source checks or dependency audits. These changes are not in the released EXE. [Preview and release guidance](docs/PREVIEW_GUIDE.md).

The two validation scripts are currently maintained locally and are not part of
the public checkout. Public `build.ps1` does not depend on them. Include the
maintained `regex-pad.spec` and `build_metadata.py` with the project sources.

Custom HTML tables now use content width, bold text, vertically centered cells
and 5px vertical padding. Ruler labels stay at 9pt, and fixed-width wrapping
accounts for document margins. See [details](docs_jp/TABLE_RULER.md).
These changes have not been built into the distributed EXE.

The bottom-left Restore defaults button resets the options shown in Settings;
OK applies them and Cancel discards them. `build.ps1` generates the distribution
`config.json` from standard settings and verifies it before completing, leaving
development settings untouched.

Help > 実践リファレンス（日本語） opens 25 Japanese HTML, CSS and WordPress
lessons in the default browser, including offline spacing, font, color and table
tools. Content and menus live in external HTML/JSON; see the
[content maintenance guide](resources/help/README.md). This addition has not yet
been built into the distributed EXE.

**Prepared for Ver.1.14.2 (distribution build and EXE acceptance pending)**

The Links menu now provides own-site domains, link creation and editing,
reviewed external attributes, explicit asynchronous HTTP checks and offline link
diagnostics. Register a separate wp-conv EXE in Options > Settings > General and
launch it from Options. See the [link guide](docs/LINKS.md) and
[compatibility assessment](docs/LINK_COMPATIBILITY.md). The application/packaged
EXE version has not been changed or released by this documentation update.

[日本語](README_jp.md) · [User guide](docs/HOW_TO_USE.md) · [日本語の使い方](docs_jp/HOW_TO_USE_jp.md)

RegexPad is a portable text editor for Windows 11, with regular expression search
and replacement and tools for preparing HTML, CSS, and WordPress article source.
It combines tabbed editing, insertion helpers, structural checks, and local
WordPress previews in an English/Japanese interface.

![RegexPad editing WordPress article source in English](docs/images/editor-en.png)

## Start using RegexPad

1. Extract the **entire distribution ZIP** into a folder you can write to.
2. Keep `regex-pad.exe`, `module_cleaner.exe`, and `_internal` together.
3. Run `regex-pad.exe`, then open a file with **File > Open** (`Ctrl+O`).
4. Edit and save with `Ctrl+S`. Use **Language** to choose English or Japanese.

The complete EXE distribution includes Python/Qt and the WordPress preview
environment. Recipients do not need to install Python, WordPress, PHP, MySQL, or
Node separately. Do not run from inside the ZIP or copy only the EXE.
Administrator privileges and registry changes are unnecessary.

Ordinary editing works offline. A lightweight build without the preview
environment needs internet access when Preview is first requested. A complete
bundle uses its local environment. Simple preview blocks automatic loading of
external images and styles; the live theme preview may still access external URLs.

## Licensing and Qt

RegexPad's original application code is licensed under **GNU GPL version 3 only
(`GPL-3.0-only`)**. Use, modification and redistribution, including distribution
for a fee, are permitted under its terms. Read the full [LICENSE](LICENSE),
[license notice](LICENSE.txt), and [third-party notices](THIRD_PARTY_NOTICES.md).
Separate third-party terms and copyright notices remain applicable.

[Public source](https://github.com/Flopbrane/regex-pad) and
[release/source correspondence](SOURCE_CODE.md) explain how to identify the
source for a distributed EXE. Qt Virtual Keyboard is
handled under the GPLv3 open-source route when included; its upstream and
third-party notices are in [LICENSES/](LICENSES/qt-virtual-keyboard/SOURCES.md).
No commercial Qt entitlement or completed dependency-source delivery is assumed.

## Main features

| Area | Available tools |
|---|---|
| Editing | Multiple tabs/windows, per-tab edit mode, Undo/Redo, encoding selection, rectangular copy |
| Search and replace | Python `re`, exclusions, selection/visible scopes, highlights, replacement preview |
| Regex assistance | Insertion menu, recipes, English/Japanese reference, syntax feedback |
| HTML and CSS | Tag/CSS insertion, text/background color palettes, multiline tag highlighting |
| WordPress preparation | Gutenberg block checks, Markdown table/list conversion, styled Custom HTML tables, paragraph frames |
| Headings and TOC | Heading outline, configurable TOC and anchor insertion, source-linked quick rendering trace |
| Preview | Manual-refresh Markdown viewer, simple WordPress pages and live Twenty Twenty-Five pages |
| Recovery and appearance | Automatic session backups, saved-file generations, restore, ruler, wrapping, visible whitespace, colors |

In Options → View, ruler and fixed wrap widths can use the advance of `0`
(half width, the existing default), `あ` (full width), or logical pixels.
Ruler ticks, the wrap guide, and text wrapping use the same unit. Proportional
fonts still wrap by rendered width; the setting is not a literal character count.
Ruler labels remain 9 pt when the editor font changes. Logical pixels follow Qt
display scaling and are distinct from physical screen pixels.

Document markers are stored beside the text as `<filename>.marker.json`.
Moving a tab to another window retains pending markers. A failed marker save
returns failure and prevents closing that tab until saving succeeds; a new
document needs a save destination. Reload and backup restoration require pending
markers to be saved first. Same-folder external renames are followed when filesystem
identity and saved source content can be verified. Orphaned old-name JSON is retained
when a new adjacent sidecar is written. Ambiguous candidates, copies, and legacy
JSON without identity require review or explicit marker repair.

Recovery checkpoints include unsaved marker ranges, colors, deletions, and the
source/sidecar evidence needed to detect later conflicts. Each window writes its
own journal under `_internal/autosave/sessions/`. At startup, abandoned journals
can be restored together; live windows are excluded. Restoration changes editor
tabs only. If the original text or JSON changed meanwhile, save to a new filename
or review the marker repair screen. Previous recovery evidence is retained in
`sessions/recovered/`. Only the last successful checkpoint is recoverable; failed
disk writes, power loss, and packaged EXE behavior require separate acceptance.

Regular expression search and replacement use Python's standard-library `re` module.
The main title bar shows the active file's full path by default. Turn it off under
**Options > View > Show full file path in title bar**. When saving an untitled tab,
the first line appears as an editable filename suggestion. For a name without
an extension, the save dialog adds the extension selected under **Files of type**.
Selected-text search keeps the editor's actual selection when the scope option is
switched off. Closing Find / Replace clears its markers but retains its input fields
and checkboxes when reopened. Find brings the current match near the center of
the editor and marks it. Successful Find or Replace discards old markers, preview
rows, and the previous selection scope. Select a fresh scope for the next
selected-only operation.
Click a row in the replacement preview to jump to its line in the source tab.
Clearing the search text also clears the replacement preview immediately.
Find / Replace displays the file it was opened from. Its actions stay bound to that tab;
switching tabs does not change the target. Closing that tab closes Find / Replace.

See the [user guide](docs/HOW_TO_USE.md) for step-by-step instructions and shortcuts.
`Ctrl+U` wraps selected text in `<u style="">...</u>` so the style can be filled in later.
**Options > Shortcut key settings** lists application and Windows/standard keys.
Fixed rows are shown with purple text on a gray background. `Ctrl+N`, `Ctrl+O`,
`Ctrl+S`, `Ctrl+Shift+S`, and `Ctrl+F` cannot be changed. Other editable
application keys and custom text shortcuts are saved in `shortcutkey_ref.json`
beside `config.json`.

## Inline color swatches (current source build)

Enable **Show inline color swatches** in Options. Click a swatch after a
`#RRGGBB` CSS value, choose a color, and press **Apply** to replace that
occurrence. Undo restores the previous code. Swatches are editor decorations.

## Unicode character information (current source build)

Select a character, then choose **View > Unicode Character Information**. The
window shows its code point, Unicode name, category, and NFKC result. For a
longer selection it shows the first character. Without a selection it shows the
character at the cursor, or the previous code point at the end of the document.
Each inspection covers one code point. A combining mark can have its own entry.
This inspection does not change the text.

## Unicode normalization replacement

Open **Search > Find / Replace** (`Ctrl+F`) to normalize only the text matched by
the Find pattern. For example, enable **Regular expression**, enter `[①-⑳]`,
enable **Unicode normalization replacement**, select **NFKC**, and optionally
enable **Append "." after converted circled numbers**. **Replace** or
**Replace All** then converts `① ② ⑩ ⑳` to `1. 2. 10. 20.`. The ordinary
Replace text field is not used in this mode.

| Form | Simple meaning | Typical effect |
|---|---|---|
| NFC | Compose canonically equivalent characters | Combines a base character and combining mark where a composed character exists |
| NFD | Decompose canonically equivalent characters | Splits a composed character into its canonical components |
| NFKC | Compose compatibility characters | Converts forms such as `①` to `1` and full-width letters/digits to ordinary forms |
| NFKD | Decompose compatibility characters | Applies compatibility conversion and leaves the result decomposed |

Normalization is applied to each actual match, not to the whole document.
Text outside the matches remains unchanged. The period option applies only when
the original match is one circled number from `①` through `⑳`, and only with
NFKC or NFKD. Compatibility normalization can change visual distinctions, so
preview the matches and use Undo if the selected form is not appropriate.

## Edit modes

Use the status-bar mode button to switch the active tab. Automatic mode uses
the file extension. JavaScript files use a dedicated insertion dictionary and
basic syntax highlighting for keywords, literals, strings, and comments.

## Tables and paragraph frames (1.8.0)

In WordPress HTML mode, select a complete Markdown table or a complete `<!-- wp:table -->` block and choose **Paragraph Split > Markdown table / existing table → Custom HTML (styled)** from the editor's right-click menu. The new action inserts a styled `<table>` inside `<!-- wp:html -->`, so table cells and the heading row can be edited without synchronizing a core Table block's JSON with its saved HTML. The existing core Table conversion remains available. Review the result in WordPress before publishing.

When splitting a paragraph and inserting a frame, the selected text and remaining text keep their original `<br>` and `<br><br>` line breaks.

## Heading Outline, TOC, and rendering trace

In an HTML or WordPress HTML tab, put the caret on a blank line outside WordPress blocks, then choose **Create table of contents...** in the heading dock. Select included headings and an automatic hierarchy, or set a depth of 1–6 for each heading. Choose sequential (`toc-1`) or heading-derived IDs and optional background, text, and link colors. Existing IDs take precedence. Review the generated HTML and link-to-ID mapping before **Insert TOC and IDs**. Gutenberg heading blocks receive matching `id` and JSON `anchor` values. One Undo restores the original document. Existing Regex-Pad TOCs are not duplicated or regenerated.

In WordPress mode the generated TOC uses a framed Custom HTML block. Links appear on separate `span` lines, with `padding-left` indicating hierarchy. The manual **Table of contents frame** snippet also omits list tags.

In the same dock, **Open rendering trace...** opens a separate window for HTML and WordPress HTML. Selecting a heading moves the source pane; scrolling it moves the full quick rendering to the corresponding top visible HTML element. The source pane offers the main editor's right-click insertion menu and inline color swatches. It shares the original document: typing and Undo/Redo immediately affect the original and refresh the rendering. The footer reports the selected heading's `id`, matching `href` count, and WordPress `anchor` mismatch. Changing tabs closes the trace window. The Qt quick rendering is not a full WordPress or Gutenberg preview; verify the saved article with the existing WordPress preview and site.

An unnumbered `## Notes` appears at the same parent level as `## 1. Overview`, even after `## 1-1. Details`. In Auto hierarchy, an unnumbered `###` can be a child of the preceding `##`; in Chapter numbers, unnumbered headings appear at the parent level.

Use **View > Heading Outline** to show or hide the dock. It lists Markdown ATX headings and HTML/WordPress HTML `h1`–`h6` headings. Click a heading to jump to its source line. Select automatic, heading-level, or chapter-number hierarchy; numbered `## 2-1.` headings can form a tree even when their Markdown levels are identical. The dock follows the active tab; viewing and navigating it do not change document content. Synchronization with the external WordPress browser remains future work.

## Search/Replace Presets (current source build)

The preset editor also has **Edit insertion dictionaries** for HTML, Markdown,
WordPress, CSS, and paragraph/shortcut templates. Edit `css_insert_dict.json`
to add items under **Insert CSS > User additions**, or `css_reference_extension.json` to teach the
checker additional CSS properties. The editor validates and saves both under
`user_dictionaries/` or the configured user dictionary folder. Bundled
standards stay read-only.

Use **Search > Search/Replace Presets** to create, open and run, edit, or delete
saved presets. In **Search > Find / Replace**, **Save Current Search/Replace
Conditions as Preset** copies the current text fields and options into one new
step. Name it in the preset editor and choose **Save** to create a JSON file.
The default location is `macro/preset_json_files/` beside the application.
If the preset editor is already open, captured conditions fill its blank first
step or append a step to its existing definition instead of starting a new preset.
Add or reorder steps there for a sequence. Opening a saved preset displays it
for inspection; **Run Preview** shows the combined result, and **Apply to
document** makes one undoable change. Selected/visible scopes use the target
editor's selection and viewport when Run Preview is pressed. Deleted presets
are retained in a `.deleted_presets` folder beside their JSON files.

For Markdown chapter numbering, add a step and check **Number items under
numbered Markdown headings**. It scans the whole document from
the top. Under `## 3.`, `1. Item` becomes `## 3-1. Item`; after `## 4.`, it
becomes `## 4-1. Item`. It uses the existing item number, keeps the heading
level, and leaves fenced code and lines outside numbered headings unchanged.
This step saves in preset format 3; older presets remain readable.

This feature has been verified in the Python source build. The packaged EXE
has not yet been rebuilt or checked for this change.

## Check article source before pasting

The current source build offers **Search > Core Block Check / Repair**. Review
the before and after previews, check individual candidates, and apply your
selection. One Undo restores the document. Candidates include selected heading
attributes, Group and Paragraph attributes derived from inline CSS, and
verified classes and attributes on Button links and Accordion toggles.
Leave the repair window open while editing and use **Recheck** to refresh
stale results. Applying repairs refreshes the remaining candidates automatically.
For supported conflicts, choose whether to match JSON to HTML or HTML to JSON.
Reference rows display the evidence and stay read-only. Switching the app
language updates the open repair window and keeps the selection.

Choose **Search > Grammar Check** (`F7`) to see **Error**, **Warning**, and **Info**
findings for the active tab. Click a result to visit its line, edit the source,
then refresh the check. A pre-save check is available in Options.
Use **Help > HTML / CSS / WordPress Reference Tables** to look up syntax by category.

The checker covers common HTML/CSS mistakes, WordPress block boundaries and
parent/child relationships, and JSON syntax and selected attributes inside block
comments. It is a paste-safety aid with a bundled dictionary, rather than a full
browser validator or the Gutenberg editor's `save()` validation.

For verified block rules, the checker looks for HTML tags, classes, or styles
required by the block type or by its explicit JSON attributes. Additional HTML
formatting, including styled underlines and article-specific colors, is allowed.
Empty `color:` or `background-color:`, malformed hex colors, and missing
units in values such as `font-size:20` are reported as warnings.

Grammar Check and Preview do not automatically repair or rewrite the article.
Search and replacement preview also leave it unchanged. Text-changing actions
such as Replace, Regex Rewrite, snippet insertion, and Markdown conversion are
performed explicitly by the user. File saving applies the selected encoding and
line-ending setting.

## Markdown viewer and WordPress previews

Choose **View > Markdown Viewer** for a `.md` tab or a tab set to Markdown mode. It opens a separate read-only Qt window. **Refresh current tab** renders the latest unsaved text on demand; typing does not cause repeated rendering. Markdown tables are supported, and relative image paths use the saved Markdown file's folder. Links do not navigate from this viewer. The viewer is not a WordPress or browser rendering check.

| Mode | Menu / shortcut | What happens |
|---|---|---|
| Simple | **View > WordPress Preview (simple / auto stop)** · `Ctrl+Alt+P` | Renders current editor text with the neutral theme, exports HTML, stops that preview's WordPress process, then opens the page |
| Live theme | **View > WordPress Preview (Twenty Twenty-Five / live)** · `Ctrl+Alt+Shift+P` | Renders the standard theme page and keeps WordPress running for further previews and frontend interaction |

Simple mode shows article content with WordPress core block CSS and inline
styles, with about two full-width characters of padding at each side. Its
exported pages remain viewable after WordPress stops. JavaScript and event
handlers are omitted in both modes. Live mode uses
the bundled theme and demo environment, without your production site's plugins.

Both modes restrict external assets and HTTP(S) navigation by default. **View >
Preview external access** permits resources and links separately for this window.
Changing permission stops current preview work; close and recreate existing static
pages. Scripts, active embeds and form submission remain blocked. See
[preview guidance](docs/PREVIEW_GUIDE.md). These source changes require a new EXE build.

**After editing, run Preview again.** Each invocation renders the current unsaved
text. Refreshing an old browser page does not submit changes from the editor.

About ten seconds after startup, RegexPad quietly starts an **already-prepared**
simple-preview environment. This timer is a start delay, not a readiness promise,
and automatic prestart does not download missing components. Watch the permanent
**WP** status at the right of the status bar. Live WordPress normally stops when
its RegexPad window closes; **View > Exit WordPress** lets you stop it earlier.
A simple export does not stop a separate live-theme preview.

## Portable settings, backups, and cleanup

Settings are stored in `config.json` beside the application. Editable color
presets use `color_presets.json`. Default backups are under `_internal`;
the automatic snapshot interval and saved-file backup location are configurable.
Each saved file keeps its latest pre-overwrite copy, and up to 10 unsaved-session
history snapshots are retained.

The EXE creates an actual path inventory at
`_internal/DELET_ITEMS_LIST.md` and `install_records/DELET_ITEMS_LIST.md`,
with a JSON record alongside. Potentially shared references are grouped in its
final warning section. The inventory records paths/package metadata, not
configuration contents.

For cleanup instructions, retained exports, and the cleaner's confirmation step,
read [Backups and recovery](docs/HOW_TO_USE.md#backups-and-recovery) and
[Storage and cleanup](docs/HOW_TO_USE.md#storage-and-cleanup). Keep documents and
backups you need before removing the portable folder or preview data.

## For developers

Source runs use Python 3.12 and PySide6. This project's configured interpreter is:

```powershell
& "D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe" main.py
```

Run checks with the same environment:

```powershell
& "D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe" -m pytest
& "D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe" -m ruff check .
& "D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe" -m pyright --pythonpath "D:\Dev\venvs\venv_txt_edit312\Scripts\python.exe"
```

`./build.ps1` prepares and bundles the WordPress environment by default.
It creates a local `1.14.2-rc` under `dist/v1_14_2-rc312/regex-pad/`, keeping the
old distribution separate. It does not run pytest, linting or dependency audits.
Use `./build312.ps1 -DistSubdirectory verified312` for the full validation path;
that path retains the Qt advisory HOLD. Both paths verify packaging resources,
licenses, portable data and frozen Qt imports. The local RC retains the known Qt
issue and is not a security-cleared release.
`./build.ps1 -SkipWordPressRuntime` produces a smaller build that prepares it
on demand. First preparation requires internet access. See
[Development and packaging](docs/HOW_TO_USE.md#development-and-packaging)
for direct-spec builds and optional real-engine checks.

For the separate Python 3.14 environment, run `./build314.ps1`. It defaults to
`D:\Dev\venvs\venv_txt_edit314\Scripts\python.exe`, verifies Python 3.14,
audits `requirements_314.txt`, and writes to `dist/py314/regex-pad/`.
Use `-DistSubdirectory py314-rc1` for another isolated output. The shared
`regex-pad314.spec` entry retains the existing resource, privacy and security
checks; a HOLD still prevents packaging. The application version is unchanged.

The build also copies `readme.txt`, `readme_jp.txt`, and the existing
`LICENSE.txt` beside `regex-pad.exe`. Markdown READMEs, `docs/`, `docs_jp/`,
`THIRD_PARTY_NOTICES.md`, and `LICENSES/` are included there
to keep guides and licensing information together.
The build does not create a ZIP; archive the complete output folder after
checking it.

The source is split across `editor/`, `dialogs/`, `search/`, `fileio/`,
`settings/`, and `preview/`. Dictionaries and UI resources live in
`dictionaries/` and `resources/`.

[Preview and release guidance](docs/PREVIEW_GUIDE.md) describes the public operating policy.
Detailed validation and diagnostic records are kept locally.

## Event-driven editing updates

Find/Replace markers refresh when search conditions change. While a simple
literal search is active, typing updates matches near the edit. More complex
search modes clear stale markers on editing; run the search again to refresh.
Replacement clears all markers until the next explicit search.

**Grammar Check** and the configured pre-save check mark issues in the full
document. Editing clears the previous diagnostic markers. Preview starts when
requested, and the configured periodic
backup timer keeps the 10 most recent unsaved-session history snapshots.

In normal mode, hover over a WordPress block comment or an HTML opening tag
to see local diagnostic hints. They can show a JSON spelling example, values
that disagree, or a problem in a `style` attribute. Low-load mode skips this
check.

## Article editing policy

The Markdown insertion menu includes article outlines, a dedicated **@@@ markers** submenu, the
publication checklist, and six role-based color pairs and frame templates.
The opt-in policy adds informational notes to Grammar Check in Markdown and
WordPress HTML. A WordPress HTML tab also offers these colors and frames in
the replacement field. [Article editing policy in the user guide](docs/HOW_TO_USE.md#article-editing-policy)

The seven Paragraph Split menu actions use `Ctrl+Shift+F1` through
`Ctrl+Shift+F7` by default and can be changed in Shortcut Key Settings.

For conversion, open the Markdown in a marker-aware version of **wp-conv**.
It expands `@@@` into a 25 px spacer, six paired role markers into styled
frames. Use Regex-Pad's table of contents builder. Use `@@@END` to
close a role block. Put the post title into WordPress's title field and use
`##` for section headings in the converted body.

## Release history

This history includes local builds and versions recorded during development.
For actual binary/source correspondence, consult the release information and SOURCE_CODE.md.

| Version | Main additions and changes |
| --- | --- |
| Ver.1.14.2 (build pending) | Verified same-folder rename tracking; per-window recovery of pending document markers; ruler width units; updated distribution guides. EXE acceptance is pending. |
| Ver.1.0.0 | First Release. |
| Ver.1.1.0 | Added Unicode normalization to search and replacement, including NFKC conversion of matched text. |
| Ver.1.2.0 | Added multi-step search/replace presets with a JSON editor and execution preview, an editor for user insertion dictionaries, and configurable shortcuts and text snippets. |
| Ver.1.2.1 | Improved typing and scrolling responsiveness. Search markers and WordPress diagnostics for the edited block update in response to edits. |
| Ver.1.2.2 | Bound Find / Replace to the file from which it was opened, centered the active marked search match, and added an option to show the full file path in the title bar. |
| Ver.1.3.0 | Added Unicode character information, clickable inline color swatches with a color picker, and the Core Block Check / Repair dialog. Reduced unsaved-session backup history to 10 snapshots while retaining 50 undo/redo steps. |
| Ver.1.4.0 | Expanded Core Block Check / Repair candidates and added rechecking and candidate refresh after applying repairs. Refined WordPress JSON-to-HTML checks and added CSS warnings for missing values or units and malformed hex colors. |
| Ver.1.5.0 | Added per-tab edit modes, basic JavaScript syntax coloring and insertion snippets, and automatic extension completion from the selected file type. Expanded CSS dictionaries, grouped insertion menus and reference tables by category, and added repair direction selection and evidence labels for core blocks. |
| Ver.1.6.0 | Added hover hints for WordPress block JSON, JSON-to-HTML consistency, and inline CSS. Low-load mode skips hover diagnostics. Diagnostic red bands appear during manual grammar checks and configured pre-save checks. |
| Ver.1.6.1 | Added editorial policy checks, article templates, the Markdown marker menu for wp-conv, WordPress HTML replacement templates, and configurable Paragraph Split shortcuts. Fixed regex replacement preview and context, and hardened file saving and recovery. |
| Ver.1.7.0 (source; build pending) | Added a heading outline and configurable TOC with blank-line insertion, ID/anchor synchronization, colors, and per-heading depth. Added a separate source-linked quick rendering trace with live edits and ID/href/anchor reference information. Packaged EXE and WordPress site acceptance remain unverified. |
| Ver.1.8.0 (source; build pending) | Added styled Markdown table conversion to a WordPress Custom HTML block and a manual-refresh Markdown viewer. Preserved `<br><br>` when inserting paragraph frames. Generated TOCs and the manual TOC frame use framed HTML link lines with `span` indentation. EXE and WordPress site acceptance remain unverified. |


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
See the [detailed formatting guide](docs_jp/AUTO_INDENT.md) for limits and safeguards.


Regex Help now includes 71 worked examples per language, section filtering, raw replacement/exclusion copy buttons, whole-word behavior, ASCII OR versus full-width bars, document-wide AND and practical bullet conversion (`- ` → `・`). See the [Find / Replace guide](docs/REGEX_SEARCH_REPLACE.md).


New TOCs and frames keep the article container. Configurable frames and list-to-frame output now use two layers: outer alignment/spacing, inner appearance/content. Vertical spacing is emitted once. See [frame layout](docs_jp/CENTERED_FRAMES.md).


TOC and frame layout policy (2026-12-14)
--------------------------------------
Continue using two div layers: the outer container controls frame positioning and outer spacing; the inner frame controls decoration and content alignment.
The outer text-align positions the frame left/center/right, while the inner text-align: left aligns the text inside it. The repeated property name serves different purposes.
Apply vertical outer spacing once on the outer container. Keep colors, borders, corner radius, padding, display mode and width settings on the inner frame.
Retain this two-layer design rather than collapsing it into one div using fit-content/max-width/border-box/auto margins, or switching to Flexbox in this update.
This policy confirmation requires no additional code changes. Existing articles, settings and user dictionaries are not rewritten. Verify rendering in the actual WordPress theme and rebuilt executable separately.
Details: docs_jp/CENTERED_FRAMES.md

## Initial folder for Open (config.json)

Close the app, then add or update `"default_open_folder": "D:/oka-lab"` in `config.json` beside the EXE. Preserve all other settings. Use `/` or escaped backslashes in JSON. Restart the app to apply the setting. This affects Open dialogs, including wp-conv's built-in editor; Save As and startup document restoration retain their existing behavior.

An omitted or empty value, a missing directory, or a file path keeps the dialog's normal default. Relative paths are resolved against the config file's folder. Source runs read the project-root config; frozen apps read beside the executable. `config.example.json` documents the key. wp-conv does not create or overwrite this file. After building, check the config beside the EXE you actually start: release builds may regenerate standard settings. Merge the key into an existing Regex-Pad config rather than replacing its other settings.
