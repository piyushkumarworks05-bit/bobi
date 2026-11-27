# Guided pilot validation

The pilot adds guided controls for file selection, measures, conditions, currency conversion
and reviewed joins; human-readable definition previews; saved-question history; persisted
sample settings; a secret-free setup status; and a local Docker Compose launch configuration.

**Offline result: 223 passed, 12 external-bank tests skipped, zero failures.**

The existing version, finding, approval, query and lineage engine is reused. Backend regression
results are in pilot-test-results.xml. Static JavaScript syntax and Python lint pass.

Live Gemini: not run; GEMINI_API_KEY is absent.
External bank: not opened or rerun.
Browser interaction/visual tests: not performed in this revision; the preceding local-preview
URL-policy denial remains unresolved. No browser-ready claim is made.
Docker build/run: not performed; Docker is unavailable in this environment. The supplied
configuration needs an actual Docker Desktop/Linux smoke test.

This is a local pilot build, not public-release approval. Public authentication, user isolation,
job orchestration, production storage operations, independent security review and broader
analysis capabilities remain on the release roadmap.
