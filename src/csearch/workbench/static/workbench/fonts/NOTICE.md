# Fonts bundled with the workbench

These files are **redistributed** with Anvi, so their licence travels with them.

| File | Family | Licence |
|---|---|---|
| `dm-sans.woff2` | DM Sans | SIL Open Font License 1.1 |
| `dm-mono-400.woff2`, `dm-mono-500.woff2` | DM Mono | SIL Open Font License 1.1 |
| `instrument-serif-400.woff2` | Instrument Serif | SIL Open Font License 1.1 |

OFL 1.1 permits bundling and redistribution, including inside a commercial
product, provided the fonts are not sold on their own and this notice is kept.
Full text: <https://openfontlicense.org/>

## Why they are here and not on a CDN

Anvi runs inside the customer's infrastructure and its positioning is that no
data leaves it. A Google Fonts `<link>` is an outbound request on every admin
page load — a security-review finding, and a hard failure in an air-gapped
install. `tests/workbench/test_design_system.py` fails the build on any
outbound URL in the stylesheet, so this cannot regress quietly.

Subset to `latin` + `latin-ext`. Re-subsetting needs `pyftsubset`; the four
files together are 80 KB, which is smaller than a single unsubset weight.
