# Fonts bundled with the search console

Same licence position as the workbench's copies — see
`src/csearch/workbench/static/workbench/fonts/NOTICE.md`.

| File | Family | Licence |
|---|---|---|
| `dm-mono-400.woff2`, `dm-mono-500.woff2` | DM Mono | SIL Open Font License 1.1 |
| `instrument-serif-400.woff2` | Instrument Serif | SIL Open Font License 1.1 |
| `instrument-serif-400-italic.woff2` | Instrument Serif Italic | SIL Open Font License 1.1 |

## Why there are two copies

The console is served by FastAPI from `/static`, the workbench by Django's
staticfiles from `/workbench/static`. They are separate mounts with separate
roots, and the workbench mount is allowed to FAIL so that search keeps serving —
so the console cannot depend on it for its typography. The three shared files
are byte-identical copies of the workbench's, and `dm-sans` is absent here
because the console uses none of it.

The italic is the one file the workbench does not carry. The console's wordmark
sets `font-style: italic` on a display serif, and without a real italic the
browser synthesises an oblique by shearing the upright — obvious on a serif.
