# Link creation, management and checks (1.9.0 development source)

This guide describes source features, not a rebuilt EXE or a published release.
Editing, link creation, attribute changes and grammar checks work offline.

## Configure your own sites

Open **Links > Own-site domains**. Enter one host per line, such as `example.com`,
without a scheme, port, path or wildcard. Matching is exact by default: add `www`
explicitly or enable subdomains. HTTP/HTTPS and port differences do not affect
own-site matching. Without domains, HTTP(S) links classify as external; bulk
changes require configured domains.

The missing external `target` warning is an optional authoring recommendation,
not a syntax requirement to open every external link in another tab.

## Create and edit links

In HTML or WordPress HTML mode, select plain text or place the caret, then choose
**Links > Create link**. Enter the destination and label, review the code and
apply it. External HTTP(S) links receive `target="_blank"` and
`rel="noopener noreferrer"`. Internal, fragment and relative links do not.
Insertion inside tags, comments, raw-text elements or existing links, selections
across tags/newlines, and insertion inside character references are refused.
Creating special-scheme links is outside this version's scope.

**Links > Review external link attributes** displays the proposed opening-tag
changes and counts. Existing targets, including empty or named targets, remain.
Only absent targets receive `_blank`; existing rel tokens remain and missing
noopener/noreferrer tokens are appended. Duplicate attributes, nested or unclosed
anchors and other ambiguous anchors are excluded.

**Links > Manage links** lists line, label, classification, destination, target,
rel and edit status. Columns scroll horizontally and can be resized. Select a
row, edit href/target/rel, then **Preview edit > Apply**. Identical URLs remain
separate occurrences. Children such as strong/em and WordPress comments are
preserved. One Undo/Redo reverses/restores one application. A changed source or
document requires refresh before an old preview can be applied.

Target is an editable dropdown with explanations for unspecified, `_self`,
`_blank`, `_parent` and `_top`. You can also type a custom window/frame name.
The explanation is never inserted into the HTML attribute; the selected meaning
is also displayed below the dropdown.

Rel uses independent checkboxes for noopener, noreferrer, nofollow, ugc, sponsored
and external. Short descriptions are visible and detailed explanations appear on
hover. Existing custom tokens also appear as checked options and remain unless
unchecked. Viewing or selecting options does not edit the document. The manager
shows the operation sequence and button help; domain settings, creation and bulk
review also provide explanations or tooltips.

**Jump to source** scrolls the source editor to the anchor. **Open in browser**
opens only HTTP(S) on an explicit click; protocol-relative URLs use HTTPS.
Relative, fragment, special and invalid URLs are not opened. **Refresh** cancels
checks and discards prior previews/results before rereading the current source.

## Explicit asynchronous HTTP checks

Press **Check link destinations** in the manager to send HTTP(S) requests for its
current anchors. No requests are sent on opening, typing or grammar checking.
Valid internal and local HTTP(S) URLs are also eligible. Requests contain the
destination URL, not the article text.

- Canonical duplicates, including fragment-only differences, share one initial
  check and display the result on every matching row. Different queries remain
  distinct; different redirects converging on one destination may still make
  separate requests.
- One asynchronous request runs at a time. Progress is displayed; cancellation
  aborts the current request and prevents queued requests. Closing or refreshing
  also cancels. Source revisions are checked before accepting results.
- The absolute per-request deadline defaults to 10 seconds and is adjustable
  from 1 to 60 seconds. Each redirect request has its own deadline; at most five
  redirects are followed. Final URL and redirect history are available.
- HEAD is used first. Only 405/501 trigger a GET fallback with `Range: bytes=0-0`;
  GET is aborted after response headers, rather than downloading the article.
- Cookies and HTTP authentication are not automatically reused. TLS validation
  stays enabled. Credential-bearing URLs, non-HTTP(S) redirects and HTTPS-to-HTTP
  downgrades are not followed.
- Relative, fragment, special and invalid URLs, and ambiguous anchors, are
  excluded. No article URL or HTML base is guessed for relative resolution.

| Result | Interpretation |
| --- | --- |
| Responded | HTTP 2xx; does not validate article content or fragment IDs |
| HTTP error | Review 404/500 etc.; transient or HEAD-specific behavior is possible |
| Authentication/access limit | 401/403/429; does not establish a broken link |
| Network/TLS/DNS error | Connection failure, distinct from HTTP status |
| Timeout/cancelled | No conclusive response |
| Redirect loop/limit/blocked | Explains why redirect traversal stopped |

Results are a snapshot, are not persisted across sessions, and do not change
document text, dirty state or undo history.

## Offline grammar diagnostics

The existing manual grammar check and enabled pre-save check include link rules.
Duplicate target/rel attributes are **syntax errors**. Optional missing external
target warnings, missing external noopener information, and `_blank` fragment
warnings are **recommendations**. Missing in-document id/legacy anchor name is a
**reference warning**, since some destinations may be generated dynamically.
Empty `#`, encoded fragments and text fragments are handled separately.

External recommendations require valid configured own-site domains. Existing
WordPress boundary failures take priority and suppress the new link diagnostics
until the boundary is fixed. No network request or automatic repair occurs.

## Register a separately installed wp-conv

1. Keep wp-conv in its own complete distribution folder, with its dependencies.
2. In **Options > Settings > General**, select its actual EXE in **wp-conv
   executable**. The basename is not fixed; empty disables the connection.
3. Choose **Options > Launch wp-conv**. The registered EXE starts independently
   with `--gui`; saving the setting or opening Regex-Pad does not launch it.
4. Select the saved input draft and output in wp-conv's own interface.

Absolute paths and paths relative to the Regex-Pad application folder are
supported. No registry or administrator permissions are required. Updating
wp-conv at the same path/name keeps the reference; moving/renaming it requires
registration again. Future versions must retain `--gui` compatibility. Separating
the EXEs does not by itself guarantee compatibility with future interface
changes. Unsaved text is not automatically sent or converted.

See [the compatibility assessment](LINK_COMPATIBILITY.md) for classification
sharing and the separate responsibilities of the converter security filter.

## Verification limits

Automated network tests use fakes and a local HTTP server, not article URLs on
external sites. Real Windows interaction, IME/DPI, large-article performance,
packaged EXEs, actual wp-conv launching and live WordPress acceptance remain
separate checks. Building and publishing remain user-managed.
