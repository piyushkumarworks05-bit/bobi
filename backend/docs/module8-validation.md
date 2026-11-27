# Module 8 validation

The full offline test suite passed with **352 passed and 12 skipped**. The skips are existing external grading tests that require `ANALYST_GRADING_BANK`. The **10 Module 8 cases** passed after the final layout and text changes. All fixtures came from the synthetic development bank or were built in the tests. This module did not open the external grading bank or use Gemini.

| Check | Result |
| --- | --- |
| Consistency | The dashboard, PDF, and PPTX use the same view model. The tests matched displayed amounts, the percentage base, exact values and source references against a stored investigation. |
| Verification status | Verified, preliminary, blocked and stale cases passed. The tests exercised an override, a missing check, new open findings, and changes to saved data, a definition and a comparison. |
| Stale PDFs and decks | Both file endpoints reject a stale final export. The requested draft carries a stale banner, a visible draft stamp and a draft filename. |
| Read-only operation | The test denies calls to source-table loading, analysis execution and provider methods, and checks that the export creates no audit entries and leaves the current data version intact. |
| Untrusted data | The tests cover instruction-like strings, HTML and XML metacharacters, a long string, Devanagari, emoji and accented text. The dashboard escapes record strings, and the PPTX opens as valid XML and editable slide text. |
| Privacy | Default outputs contain no row-ID appendix, raw or sample row collection, or recognizable customer dimension label. Opt-in appends stored engine row IDs. Arbitrary identifiers in free text still require reviewer judgment. |
| Numeric display | Indian and international grouping, rounding, exact rationals, small values and undefined values passed. No new percentages or bases were computed. |
| Offline files | PDF inspection checked page bounds and absence of links. PPTX archive inspection checked XML and absence of external relationships. The PDF was rendered and inspected visually, including the multilingual annotation. |
| Compatibility | Unsupported export versions and missing required fields fail clearly. Available sections still appear when an optional step was never saved. |

Headless Chromium could not launch in this environment. Dashboard routes, links and escaped HTML were checked through the API tests. Browser layout and a visual check in Microsoft PowerPoint on Windows remain unverified. Complex-script and emoji extraction from a PDF may differ by reader even when the rendered glyphs are correct. The PPTX uses the viewer's installed fonts.

The original Module 7 runtime files and computation were preserved. The integration adds the API routes, a dashboard link, and adjusts the review button to record an override only when the investigator continues with the stored data-quality warning. Older recorded overrides remain part of the verification trail.

## Gamma import option

All 10 Module 8 tests passed after adding Gamma export. Tests verified that the local Gamma-ready file contains the same slide text and stored figures as the regular deck, carries the verification status, omits the row-ID appendix even when requested, and enforces the same stale-draft rules. The file is an editable PowerPoint archive with no external relationships. Live import and rendering in Gamma were not tested.
