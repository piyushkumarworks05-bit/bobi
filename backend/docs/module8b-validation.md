# Module 8b validation

The release keeps the Module 1–7 computation and persisted record format. Chart
building and export use the normalized Module 8 view. Validation used existing
development fixtures and synthetic data only. The external grading bank stayed
outside this work. No model or external service was called for export.

## File verification

| Synthetic record | PDF pages | PPTX slides | View-model amounts matched in each PDF and PPTX | Native charts and chart facts matched in each format | Slides with notes | Shape alt descriptions |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| Verified | 15 | 48 | 60 | 6 charts, 30 chart facts | 48 | 164 |
| Preliminary | 15 | 48 | 60 | 6 charts, 30 chart facts | 48 | 164 |
| Large residual | 12 | 41 | 42 | 6 charts, 25 chart facts | 41 | 143 |

The counts above came from opening the finished files. The file tests compared
banner and provenance text on every page or slide. Each chart fact was matched
by reference and exact value. That check read the dashboard SVG attributes, the
PDF data table, the native PowerPoint chart XML and the chart's embedded Excel
workbook. The waterfall steps, including the nonzero residual, reconciled
to their endpoints using exact fractions.

Numeric extraction checked headline values, every reported amount, exact
values in the appendices and numbers in the notes. It treated the axes' zero
reference as chart geometry. PowerPoint series values were checked against
their floating-point plotting values. The lossless decimal or rational form
was checked separately in each chart's Exact values sheet and XML metadata.

Normalised PDF text and PPTX text, chart values, notes and alt descriptions
matched on repeat export. Dashboard HTML repeated identically for the same
saved record and options. Causal-language lint passed. The file inspection also
checked title placeholders and shape ordering, notes and alt coverage, bounds
and paragraph budgets, well-formed XML, no external PPTX relationships, and no
PDF links or document actions.

Edge tests covered missing sections, the noise pause, missing glyphs, long
and injection-like labels, XML metacharacters, Devanagari, emoji, new/lost and
single segments, tiny and negative values, a zero-crossing waterfall and a
large residual. Stale and blocked records require an explicit draft request.
A lower limit yields an unavailable chart when another stored aggregate is
needed. The detailed tables remain available.

## Test and rendering evidence

The full regression suite passed with **358 passed and 12 skipped**. The skips
were the existing external grading tests. The 16 export tests also passed when rerun
after the chart formatting correction. Results and the three exports are
in `validation/module8b/`.

LibreOffice Impress 26.8 development build opened and exported the three
PPTX decks. Poppler rendered all **137 slides** and all **42 report pages**.
Contact sheets and detailed PNGs were produced during validation but are no longer stored in the repository; regenerate them by exporting the synthetic records in `tests/test_module8b.py`. The machine-readable results (`file-checks.json`, `rendering-checks.json`, `test-results.xml`) remain in `validation/module8b/`. Text
bounding-box checks found zero words outside page or slide bounds. Visual spot
checks included negative segment bars, a waterfall crossing zero, labelled
timeline points, chart captions, and report data and provenance. The first
render revealed a signed-bar display issue. After setting native chart
negative-value formatting explicitly, the corresponding slides were rendered
again with the bars on the correct sides of zero.

Microsoft PowerPoint, Google Slides and live Gamma import were not tested.
Browser printing and assistive-technology operation were checked in markup,
not with a live screen reader or print session. Office viewers may substitute
locally unavailable fonts. Unsupported PDF glyphs fail explicitly. Complex
emoji sequences are not guaranteed to compose as one glyph.

## Dependencies and licences

PyMuPDF's AGPL/commercial dependency was removed. The PDF exporter uses
BSD-licensed ReportLab and pypdf. The embedded fonts ship with notices.
The preexisting sandbox library and certificate bundle carry LGPL and MPL
terms respectively. Neither generates PDF output. The dependency list records
the direct pins and the transitive versions present during validation.
The source wheel built successfully without package-network access when its
build tools were already installed. A fresh Docker image build needs base
image, apt and Python package access. Docker itself was not available for
a build test. Exporting on an installed engine is offline.

See [THIRD_PARTY_LICENSES](../THIRD_PARTY_LICENSES) and the
[Module 8 guide](MODULE8.md).
