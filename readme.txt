RegexPad
========
Prepared for Ver.1.14.2 (distribution build and EXE acceptance pending)
Documentation updated: 2026-12-27

VER.1.14.2 CHANGES
- Pending document markers survive moves to another window and failed JSON saves.
- Same-folder external renames follow verified filesystem identity and source
  content. Old JSON is retained; copies and ambiguous/legacy data require review.
- Recovery checkpoints include text, marker ranges/colors/deletions, and conflict
  evidence. Per-window journals prevent one window clearing another's recovery.
- Startup restore reads abandoned journals into tabs without writing original
  files. If the original text or JSON changed, use Save As or marker repair.
- Options > View offers half-width (0), full-width (あ), or logical-pixel ruler
  units shared with fixed wrapping. Ruler numbers remain 9 pt.
- Existing frame-preview redraw control, quote diagnostics, static-preview
  restrictions, and marker-repair behavior have been regression tested.
Quick instructions: howtouse.txt / howtouse_jp.txt. Full guides: docs/ and docs_jp/.
This documentation prepares the next build; it does not certify an existing EXE.

The Links menu includes own-site domains, link creation/editing, reviewed
external attributes, explicit asynchronous HTTP checks and offline diagnostics.
Register a separately installed wp-conv EXE in Options > Options > General,
then choose Options > Launch wp-conv. Link guide: docs/LINKS.md.
Compatibility assessment: docs/LINK_COMPATIBILITY.md.
This update does not itself rebuild or publish the packaged executable.

Portable text editing and regular expression search/replace for Windows 11,
with HTML/CSS/WordPress article preparation tools and local WordPress Preview.

START
1. Extract the entire ZIP into a writable folder.
2. Keep regex-pad.exe, module_cleaner.exe, and _internal together.
3. Run regex-pad.exe. Use Language to select English or Japanese.
4. Open a document with Ctrl+O and save with Ctrl+S.

The complete bundle needs no separate Python, WordPress, PHP, MySQL, or Node
installation. Ordinary editing works offline. A lightweight build prepares
missing preview components on the first explicit Preview action and needs
internet access for that preparation. External article assets need their URLs.

MAIN OPERATIONS
- Ctrl+F: Find/Replace, regex, exclusions, replacement preview.
- F7: HTML/CSS/WordPress Grammar Check for the active tab.
- Ctrl+Shift+T: Tag/snippet insertion.
- Right-click the document: CSS, text colors, and Markdown table/list tools.
- Ctrl+Alt+P: Simple WordPress Preview with the neutral theme and HTML export.
- Ctrl+Alt+Shift+P: Live Twenty Twenty-Five theme preview.
- View > Markdown Viewer: read the current Markdown tab; press Refresh current
  tab to render unsaved changes. Typing does not trigger a refresh.
- Ctrl+,: Options, including display and backup settings.
- F1: Built-in help.

EDITING AND DIAGNOSTICS
- Choose an edit mode for each tab from the status bar. JavaScript mode
  supports basic syntax coloring and insertion snippets.
- In Save As, select a file type to append its extension to a base name.
- In normal mode with Show hover hints enabled, pause the pointer over a
  WordPress opening block comment or HTML opening tag. Hints cover JSON
  quotes and value types, mismatched JSON and HTML values, and issues such
  as an extra quote in a style attribute. Low-load mode skips these checks.
- Diagnostic red bands appear during manual F7 checks and configured
  pre-save checks. Editing clears marks from the previous check.

Grammar Check and Preview do not automatically repair the source. Replace,
Regex Rewrite, insertion, and conversions are explicit text-changing actions.
JSON checking in Grammar Check concerns WordPress block-comment attributes.
Keep the source copy when transferring content to a real WordPress site.

ARTICLE MARKERS AND WP-CONV
- In Markdown mode, right-click and choose Insert Tag > Markdown > @@@ markers.
- Open the saved Markdown in a marker-aware version of wp-conv. A standalone
  @@@ inserts a 25 px spacer. Use Regex-Pad's table of contents builder.
  Close a role marker such as @@@INFO or @@@WARNING with @@@END to make a
  styled frame. Code blocks keep their literal marker text.
- Enter the post title in WordPress's title field. Use ## for body sections.
- Turn on article policy checks in the draft to see advisory notes in F7.
  In WordPress HTML mode, Article style in Find / Replace fills the
  replacement field with a color or frame template.
- Paragraph Split actions default to Ctrl+Shift+F1 through Ctrl+Shift+F7.
  Change them under Options > Shortcut Key Settings.
- In WordPress HTML mode, select an entire Markdown table or wp:table block.
  Right-click > Paragraph Split > Markdown table / existing table to Custom HTML
  (styled) to make an editable table in a wp:html block. The old Table block
  conversion is still available. Framed paragraph splitting keeps <br><br>.

HEADING OUTLINE, TOC, AND RENDERING TRACE
- In an HTML or WordPress HTML tab, put the caret on a blank line outside a
  WordPress block, then click Create table of contents... in Heading Outline.
  Select headings and automatic or per-heading depth (1-6), sequential or
  heading-derived new IDs, and optional background/text/link colors. Review
  the HTML and ID mapping before inserting. Existing IDs are reused; the
  TOC and heading IDs/WordPress anchors can be undone in one step.
- Generated WordPress TOCs use a framed Custom HTML block. Each link is on
  its own span line; padding-left shows its hierarchy without list tags.
- Open rendering trace... from the same panel to select a heading and edit the
  original source. The full quick rendering follows the top visible HTML element
  as the source scrolls and updates immediately after edits. The source pane has
  the main editor's right-click insertion menu and inline color swatches.
  The footer shows its ID, matching href count, and WordPress anchor mismatch.
  Qt quick rendering is not the WordPress theme or saved Gutenberg output.
  Check the full WordPress preview and site before publishing.

PREVIEW
Run Preview again after editing: each request uses current unsaved text.
Refreshing a browser page does not submit changes from the editor.
Simple mode stops its WordPress process after export; live mode stays running
until Exit WordPress or its editor window closes. Simple export does not stop
a separate live preview. Preview preparation starts when you request a
preview. Watch the WP status at right.
Both preview modes block scripts, active embeds and form submission. External
assets and HTTP(S) navigation are restricted by default. View > Preview external
access permits assets and links separately for this window. Changing permission
stops current work; close and regenerate existing static pages.

DOCUMENTATION
The following files are beside this EXE:
- readme_jp.txt: Japanese quick start.
- LICENSE.txt: Project license notice.
- README.md / README_jp.md: English/Japanese feature and setup overview.
- docs/HOW_TO_USE.md: English user guide.
- docs_jp/HOW_TO_USE_jp.md: Japanese user guide.
- docs/images/: Screenshots used by the guides.
- docs/PREVIEW_GUIDE.md: Preview and release guidance.
Detailed development and audit records are kept locally and excluded from releases.

The built-in Markdown Viewer displays headings, tables, and relative images
from saved files. It is read-only and does not reproduce WordPress rendering.
The complete distribution keeps relative documentation paths intact.

SETTINGS AND RECOVERY
Settings: config.json beside the EXE.
Editable colors: color_presets.json beside the EXE.
Default saved-file backups: _internal/backup/.
Unsaved recovery data: _internal/autosave/.
Use File > Restore from Backup to load a recovery copy, inspect it, then save.
Automatic recovery copies do not update the original document. Save explicitly
before closing a modified tab.

CLEANUP
Close RegexPad and its previews. In this folder, inspect candidates first:
    .\module_cleaner.exe --dry-run
Then, if appropriate:
    .\module_cleaner.exe --clean

Clean asks for DELETE and includes WordPress runtime folders and exported
pages under Temp/WordPressPreview/. Keep needed documents, exports, and
backups elsewhere before removing them.

The EXE generates actual paths in _internal/DELET_ITEMS_LIST.md and
install_records/DELET_ITEMS_LIST.md. Save a copy before removing the folder.
Potentially shared references are grouped in the final warning section and
are not automatic cleanup targets. No persistent app-created system
environment variables or registry keys need removal.

LICENSE
RegexPad original application code: GNU GPL version 3 only (GPL-3.0-only).
Read the complete LICENSE and explanatory LICENSE.txt beside this file.
Use, modification and redistribution, including distribution for a fee,
are permitted under GPL terms. Separate third-party notices remain applicable.

Public source: https://github.com/Flopbrane/regex-pad
SOURCE_CODE.md explains how a binary release identifies its actual source
revision or tag. Qt and library corresponding source is recorded separately.
THIRD_PARTY_NOTICES.md and LICENSES/ preserve upstream terms, including
Qt Virtual Keyboard's GPLv3 route and its third-party notices.

I got help from Chat-GPT and Codex.


TOC and frame layout policy (2026-12-14)
--------------------------------------
Continue using two div layers: the outer container controls frame positioning and outer spacing; the inner frame controls decoration and content alignment.
The outer text-align positions the frame left/center/right, while the inner text-align: left aligns the text inside it. The repeated property name serves different purposes.
Apply vertical outer spacing once on the outer container. Keep colors, borders, corner radius, padding, display mode and width settings on the inner frame.
Retain this two-layer design rather than collapsing it into one div using fit-content/max-width/border-box/auto margins, or switching to Flexbox in this update.
This policy confirmation requires no additional code changes. Existing articles, settings and user dictionaries are not rewritten. Verify rendering in the actual WordPress theme and rebuilt executable separately.
Details: docs_jp/CENTERED_FRAMES.md
