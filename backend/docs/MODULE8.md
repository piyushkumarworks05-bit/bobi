# Module 8 · Share a saved investigation

Open your saved investigation and select **Open dashboard and exports**. Check the status and review the hypotheses and data-quality findings. Choose **International** or **Lakh / crore** digit grouping, then select **Update view and export options**. Download the PDF report or the PowerPoint deck from the same view. The audit view includes the exact stored amounts and field references for those figures.

**Include contributing row IDs** is off by default. Turn it on only when the person receiving the report needs to trace rows in the approved dataset. The appendix contains engine-assigned row IDs. Exports contain no raw row or sample collections. Recognizably identifying dimensions have their labels withheld. Common email addresses, phone numbers, and row references in text are redacted. Review free-text annotations and group labels before sending an export to someone else. Identifiers in arbitrary free text or under unrecognizable column names may require reviewer redaction.

## Present in Gamma

1. Select **Download for Gamma** on the dashboard. The engine builds an editable `.pptx` locally with a simpler slide layout and the same figures, status, and audit references as the PowerPoint deck. The Gamma file omits the row-ID appendix even if it is enabled for the other formats.
2. In your Gamma dashboard, choose **Import**, then **Add a file**, and upload the downloaded presentation. Use the import-as-is workflow to keep the saved wording. Uploading shares the exported content with Gamma, so review it before uploading. [Gamma import instructions](https://help.gamma.app/en/articles/11047840-how-can-i-import-slides-or-content-into-gamma)
3. Review the imported slides before presenting. The local export remains the reference for figures, evidence, and verification status if you edit the deck in Gamma.

## Verification status

| Banner | Meaning |
| --- | --- |
| VERIFIED | A completed investigation with all applicable saved checks passed, a current verified comparison, and a completed source review with no open findings or recorded overrides. |
| PRELIMINARY | Review is incomplete, source findings are open, a gate was overridden, or an expected verification check is missing. |
| BLOCKED | The checklist lists the failed source or investigation gate. |
| STALE | The approved data, definitions, saved comparison, or reviewer reconciliation has changed. Only the stamped draft is available. |

The dashboard uses one versioned presentation adapter for all outputs. The adapter supports the stored Module 7 contract, which predates export schema version tags, and the explicit version `1`. It rejects unrecognized versions and reports incompatible required fields. Section availability is explicit. Figures keep their stored decimal or rational representation in the exact-values appendix and audit. Display amounts round to two decimal places, with values below the display resolution labelled. All amounts remain in the units of the record. In lakh/crore mode the grouping changes, while the amount and units stay the same.

Percentage changes show the stored baseline and any very-small-base warning. Shares state their denominator. The gross absolute movement used for segment concentration is identified as a denominator whose exact amount is unavailable when the older record did not store it. Positive and negative values are printed as stored. The magnitude used for overlap credit is described with the stored signed comparison displayed. Optional sections display an availability line. An uncomputed or undefined figure displays **not defined**.

The adapter reads saved comparison and investigation payloads, review and audit records, and version schema metadata. It does not rerun a comparison, reprofile a table, run SQL against source rows, change the source, or use Gemini. Current review findings with no stored scenario tests show **Answer effects · not available** until a new investigation records those tests. If a newer reviewer reconciliation lacks a stored verification, export requires a draft. Prior evidence remains pinned to the saved query and data version.

Notes, segment names, and other record text are rendered as length-limited quoted data. Labels and sentences come from fixed templates with a causal-language lint. Hypotheses include both evidence directions, their separate overlap credit, and the recorded robustness checks. The report and deck open offline. PDF embeds glyphs used for display. PowerPoint uses installed text fonts and can render them differently across viewers.

## Local API

| Request | Output |
| --- | --- |
| `GET /investigations/{id}/dashboard` | Dashboard with downloads and audit link |
| `GET /api/analysis/investigations/{id}/presentation` | Redacted normalized view, including exact values |
| `GET /api/analysis/investigations/{id}/presentation/pdf` | Downloadable PDF |
| `GET /api/analysis/investigations/{id}/presentation/pptx` | Downloadable PowerPoint |
| `GET /api/analysis/investigations/{id}/presentation/gamma` | Editable `.pptx` formatted for manual Gamma import |

Use `?numbering=indian` for lakh/crore grouping. Use `row_ids=true` to add the optional appendix to the dashboard, audit, PDF, or PowerPoint. A final export on a stale or blocked record returns HTTP 409. Set `draft=true` to download the stamped draft. Download responses include the `X-Investigation-Status` header.

To use the module without Docker, install the dependencies from the updated ZIP and run `analyst-engine serve` in the project folder. To open your existing saved investigations, point the engine at its current private data folder using `analyst-engine --data-dir /path/to/existing/data serve`. Opening and exporting a stored investigation requires no API key. Creating new analyses or investigations uses the existing analysis workflow and its provider and sandbox requirements.


## Module 8b charts and accessibility

The chart specification in the audit view is the source for the dashboard SVG,
PDF vector figure and editable PowerPoint chart. It references stored amounts
by exact-value ID. The waterfall keeps the residual visible and validates that
its stored steps reconcile before plotting. Before/after bars show the stored
percentage base. Data issues remain ahead of possible explanations, and notes
include evidence, method, query references, data versions, status and open
findings. Every PDF page and slide carries its status and provenance.

The default chart category limit is eight. The dashboard and the presentation
endpoints accept `chart_limit` from four through twelve. Timelines and hypothesis
shares continue across charts when necessary. The segment chart uses the saved
top set and saved All others amount. If the selected limit needs another
aggregate or the saved All others amount includes new or lost segments, the
chart displays **not available** and the detailed segment table stays visible.
Waterfalls also display **not available** rather than dropping drivers. An
investigation paused at the noise gate displays why its charts are unavailable.

Keyboard users can focus each chart and expand **Show data table**. Long category
labels shorten visibly on charts. Their full shareable form remains in the
chart's description and data table. Printable figures use marks, signed labels,
and hatching as well as color. Slivers identify tiny nonzero values. The common
zero line gives positive and negative contributions the same reference. The
waterfall uses offset bars to connect the stored drivers to the endpoints.

PowerPoint plots use the spreadsheet chart format's floating-point numbers.
Each chart includes the original decimal or rational values as text in its
**Exact values** worksheet and chart metadata. Use those values for exact
reconciliation. Editable slides use title and content placeholders. Gamma
continues to use the local deck download for manual import.

The PDF renderer uses ReportLab under BSD terms. PyMuPDF was removed. Fonts
are packaged locally. The PDF renderer reports a missing glyph explicitly.
Devanagari shaping requires an installed HarfBuzz shared library, included by
the Dockerfile on Debian. Coverage includes the bundled Latin, Devanagari,
symbol and single-codepoint emoji glyphs. Complex emoji sequences can display
as individual supported glyphs. See the [dependency inventory](../THIRD_PARTY_LICENSES)
for licences and notices.

A new Docker build needs access to the base image, Debian apt and Python package
repositories. The offline exports work after the dependencies are installed.
