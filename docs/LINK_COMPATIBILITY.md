# Link classification and independent wp-conv integration

Assessment date: 2026-12-08. Stage 8 means assessing a common classification
contract; it does not authorize changing converter sanitization semantics.

## Current owning sources

Regex-Pad owns classification in `links/classifier.py`. The module uses only the
Python standard library; Qt, settings I/O, networking, insertion and sanitization
are outside it. `SiteDomainPolicy` is constructed from each application's local
settings. `tests/data/link_classification_contract.json` specifies version 1
classification examples and is executed by `tests/test_link_lint.py`.

The following wp-conv sources in `[wp-conv — WordPress Block Converter](https://github.com/Flopbrane/wordpress-block-converter)` were inspected
read-only; no converter file, setting, build or dependency was changed:

- `main.py`: supports `--gui` for its independent conversion interface.
- `converters/hi_security_filter.py`: `_filter_attributes`, `_is_allowed_url`
  and `_ensure_noopener` implement a security transformation, not own-site
  classification. They may remove attributes and regenerate HTML.
- `dictionaries/hi_security_dict.py`: high-security href prefixes include HTTPS,
  mailto, tel, slash and fragment; HTTP/javascript/data/vbscript are blocked.
- `lint.py`: anchor checks include missing href and `_blank` without noopener.

| Concern | Regex-Pad link layer | Current wp-conv policy |
| --- | --- | --- |
| HTTP | Classifies as internal/external | High-security filter deliberately blocks it |
| mailto/tel | Special; excluded from external bulk changes | Allowed by high-security prefix policy |
| javascript/data | Special classification is not approval | High-security filter blocks them |
| Relative/fragment | Separate categories; no base URL guessed | Preserved only according to converter policy |
| target/rel | Existing values preserved during optional bulk changes | High-security mode can restrict target and add noopener |
| HTML text | Only selected source spans are edited on Apply | Conversion/filtering may serialize different HTML |

Replacing the security filter with a classifier would change behavior and is not
part of this work. Classifying an address and deciding whether to emit/open it
must remain distinct operations.

## Agreed executable boundary

Following the user's proposal, Regex-Pad stores `wp_converter_executable` in its
local settings. Options > Settings > General supplies a browse field; Options >
Launch wp-conv uses the configured file with an argument list `['--gui']`, an
explicit executable-directory working folder and no command shell. Empty paths
disable the connection; missing/non-EXE files or failed starts are reported.
Relative paths are resolved from the Regex-Pad application folder, not the
process's incidental working directory.

Each application keeps its own runtime and settings and can be updated
independently. The EXE basename is not enforced. Keeping the same path/name
preserves registration, but the new version must continue accepting `--gui`.
Changing its location requires updating the reference. Regex-Pad does not import
the other application's Python files or depend on its installation at startup.
It does not send unsaved text, choose an output filename, or perform conversion
as a side effect of saving settings. The launch is detached so closing Regex-Pad
does not deliberately terminate the independent converter.

The current source interface was verified; an installed/packaged wp-conv EXE was
not launched. Version negotiation or a structured file handoff would need an
explicit, versioned CLI/JSON contract and tests in both owning repositories.

## Future common classification implementation

Use the standard-library classifier plus the versioned fixture as the proposed
shared contract. If actual adoption is requested, package/pin the same classifier
version into each EXE at build time. Keep the runtime deployments independent;
do not add a live import from the other installation or download code at runtime.

Both projects must run the golden cases before adoption. Converter-specific
sanitization, HTML serialization, local settings and error policies stay in
their owning projects. IDNA limitations, exact versus subdomain matching, ports,
empty values and unsupported schemes must match the contract. A future contract
change requires coordinated tests and a version change, not an assumed guarantee
from the executable path alone.

Status: executable registration/launch and Regex-Pad-side contract tests are
implemented. Sharing the classifier inside wp-conv is assessed and deferred;
wp-conv's behavior remains unchanged.
