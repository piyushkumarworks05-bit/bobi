"""Offline headless browser checks against the real local API with a scripted FAKE provider."""

import importlib.util
import json
import sys
import tempfile
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
import uvicorn
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("module6_helpers", ROOT / "tests/test_module6.py")
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)
from analyst_engine.api import create_app  # noqa: E402
from analyst_engine.analysis import FakeProvider  # noqa: E402
from analyst_engine.analysis.broad_contracts import BroadDefinition  # noqa: E402
from analyst_engine.analysis.broad_compute import prepare  # noqa: E402


def main():
    outcome = {}
    errors = []
    with tempfile.TemporaryDirectory(prefix="module6-browser-") as state:
        app = create_app(state)
        old = app.router.lifespan_context
        seed = {}

        @asynccontextmanager
        async def life(app):
            async with old(app):
                e = app.state.engine
                c = next(c for c in h.CASES if c["name"] == "partial_month")
                project, ds, plan = h.setup(e, c)
                seed.update(project=project, ds=ds, plan=plan)
                # Scripted answers are assembled from the confirmed synthetic fixture only.
                _, tables, _, _, definitions, *_ = e._snapshot(project)
                _, _, queries = prepare(
                    BroadDefinition.model_validate(plan["broad_spec"]), tables, definitions
                )
                fake = FakeProvider(
                    [
                        plan,
                        {"queries": [{"key": q["key"], "code": q["sql"]} for q in queries]},
                        h.claims("comparison"),
                    ]
                )
                app.state.analysis_provider_factory = lambda: fake
                yield

        app.router.lifespan_context = life
        config = uvicorn.Config(app, host="127.0.0.1", port=8766, log_level="error")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 15
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        if not server.started:
            raise RuntimeError("Local test server did not start.")
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    executable_path="/usr/bin/chromium", headless=True, args=["--no-sandbox"]
                )
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto("http://127.0.0.1:8766")
                page.locator("#analysisSelect").wait_for()
                page.locator("#actor").fill("Browser reviewer")
                page.locator("#analysisProjects").select_option(seed["project"])
                page.locator("#analysisSelect").click()
                page.wait_for_function(
                    "document.querySelector('#broaderMetricFirst').options.length > 1"
                )
                page.locator("#analysisQuestion").fill(
                    "Compare these approved periods.\nShow the exact ranges, please."
                )
                page.locator("#analysisQuestion").press("End")
                page.locator("#analysisQuestion").press("Enter")
                page.locator("#analysisQuestion").type("Keep incomplete periods labelled.")
                typed = page.locator("#analysisQuestion").input_value()
                assert "\n" in typed
                assert page.locator("#analysisRun").is_disabled()
                outcome["natural_multiline_typing"] = True
                page.locator("#analysisAsk").click()
                page.wait_for_function("!document.querySelector('#analysisRun').disabled")
                assert page.locator("#analysisQuestion").input_value() == typed
                assert page.locator("#analysisResults").inner_text() == ""
                outcome["plan_shown_before_execution"] = True
                assert "INCOMPLETE" in page.locator("#broaderResultContext").inner_text()
                page.locator("#analysisQuestion").fill(typed + " changed")
                assert page.locator("#analysisRun").is_disabled()
                outcome["edited_question_invalidates_run"] = True
                # Reopen the saved plan via the actual history API/UI event, preserving its question.
                history = page.request.get(
                    f"http://127.0.0.1:8766/api/analysis/projects/{seed['project']}/questions"
                ).json()
                q = page.request.get(
                    "http://127.0.0.1:8766/api/analysis/questions/" + history[0]["id"]
                ).json()
                page.evaluate(
                    "q=>document.dispatchEvent(new CustomEvent('analysis-open-record',{detail:q}))",
                    q,
                )
                page.locator("#analysisRun").click()
                page.wait_for_function(
                    "document.querySelector('#analysisResults').innerText.includes('absolute_change')"
                )
                assert "PRELIMINARY" in page.locator("#broaderResultContext").inner_text()
                assert "INCOMPLETE" in page.locator("#broaderResultContext").inner_text()
                assert "number_match" in page.locator("#analysisChecks").inner_text()
                assert page.locator("#analysisChart a").count() == 1
                outcome["comparison_result_and_checks"] = True
                page.locator("#analysisRerun").click()
                page.wait_for_function(
                    "document.querySelector('#analysisStatus').innerText.includes('Replay matched')"
                )
                outcome["rerun"] = True
                # Exercise guided definition preview/confirmation with explicit reviewer inputs.
                page.locator("#broaderSetup > summary").click()
                page.locator("#broaderName").fill("Browser ranking")
                page.locator("#broaderOperation").select_option("ranking")
                page.locator("#broaderMetricFirst").select_option(
                    seed["plan"]["broad_spec"]["metric_ids"][0]
                )
                page.locator("#broaderGroup").select_option("t0.c0002")
                page.locator("#broaderUnits").fill("Amount is INR. No conversion.")
                page.locator("#broaderDirection").select_option("top")
                page.locator("#broaderTies").select_option("include")
                page.get_by_role("button", name="Preview this definition", exact=True).click()
                page.get_by_role(
                    "button", name="Confirm shown definition", exact=True
                ).last.wait_for(state="visible")
                page.wait_for_function(
                    "Array.from(document.querySelectorAll('button')).some(b=>b.textContent==='Confirm shown definition'&&!b.disabled)"
                )
                # The new guided button follows the old advanced-definition button in DOM order.
                page.locator("#broaderSetup").get_by_role(
                    "button", name="Confirm shown definition", exact=True
                ).click()
                page.wait_for_function(
                    "document.querySelector('#analysisDefinitions').innerText.includes('Browser ranking')"
                )
                outcome["guided_definition_preview_confirm"] = True
                page.locator("#broaderSetup > summary").click()
                page.locator("#broaderResultContext").scroll_into_view_if_needed()
                page.screenshot(path=str(ROOT / "docs/module6-browser-desktop.png"))
                page.set_viewport_size({"width": 390, "height": 844})
                page.screenshot(path=str(ROOT / "docs/module6-browser-mobile.png"))
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth+1")
                outcome["mobile_no_horizontal_overflow"] = True
                assert not errors, errors
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)
    report = {
        "status": "PASS",
        "checks": outcome,
        "page_errors": errors,
        "provider": "FAKE",
        "network": "Local application only; no live model calls.",
    }
    (ROOT / "docs/module6-browser-validation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
