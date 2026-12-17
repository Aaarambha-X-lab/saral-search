"""TDD Regression & Engineering Fundamentals Gate Tests for ANVI Search (`DEF-ANVI-001..005`)."""

import pathlib
import re
import subprocess

from fastapi.testclient import TestClient

from csearch.api.app import create_app
from csearch.api.config import Settings
from csearch.model.context import QueryContext
from csearch.model.plan import Hit, ResultSet
from csearch.query.stages.present import PresentStage

REPO_ROOT = pathlib.Path(__file__).parent.parent.parent
CONSOLE_HTML = REPO_ROOT / "src" / "csearch" / "api" / "static" / "console.html"
CONSOLE_BAK = REPO_ROOT / "src" / "csearch" / "api" / "static" / "console.html.bak"


def test_given_console_html_script_when_syntax_checked_then_parses_with_zero_errors() -> None:
    # Given
    html = CONSOLE_HTML.read_text(encoding="utf-8")
    match = re.search(r"<script>(.*)</script>", html, re.S)
    assert match is not None, "console.html must contain a <script> block"
    script_body = match.group(1)

    # When
    proc = subprocess.run(
        ["node", "--check", "-"],
        input=script_body,
        text=True,
        capture_output=True,
        check=False,
    )

    # Then
    assert proc.returncode == 0, f"JS syntax error in console.html: {proc.stderr}"
    assert "updatePipelineStrip(" not in script_body, (
        "Undefined updatePipelineStrip() must not be called"
    )
    assert "SolrCloud 9" not in html, "Factual drift: ANVI runs on Solr 10, never SolrCloud 9"
    assert not CONSOLE_BAK.exists(), "Leftover console.html.bak must be removed"


def test_given_environment_capabilities_when_settings_loaded_then_centralizes_capabilities(
    monkeypatch,
) -> None:
    # Given
    monkeypatch.setenv("CSEARCH_CAPABILITIES", "cms,rules,semantic")

    # When
    cfg = Settings()

    # Then
    assert cfg.capabilities == "cms,rules,semantic"


def test_given_running_api_when_health_live_probed_then_returns_200_healthy() -> None:
    # Given
    client = TestClient(create_app())

    # When
    resp = client.get("/health/live")

    # Then
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "HEALTHY"
    assert body["service"] == "anvi-search"


def test_given_bad_display_json_when_present_stage_runs_then_degrades_cleanly() -> None:
    # Given
    ctx = QueryContext.new(
        raw="how quiet is this fan?",
        tenant_id="acme",
        site_id="US",
        locale="en-US",
    )
    ctx.output.results = ResultSet(
        total=1,
        hits=[
            Hit(
                doc_id="acme!US!SKU1",
                score=1.0,
                fields={"display_min_s": "{not-valid-json"},
            )
        ],
    )
    stage = PresentStage()

    # When
    out = stage.run(ctx)

    # Then
    assert out.output.layout[0]["slot"] == "main"
    assert out.output.layout[0]["results"] == [{"doc_id": "acme!US!SKU1", "score": 1.0}]


def test_given_src_csearch_when_code_review_gate_executed_then_reports_zero_findings() -> None:
    # Given
    gate_script = pathlib.Path(
        "/Users/ajayagrawal/.gemini/config/skills/"
        "universal-engineering-standard/scripts/run_code_review_gate.py"
    )
    if not gate_script.exists():
        return

    # When
    proc = subprocess.run(
        ["python3", str(gate_script), str(REPO_ROOT / "src")],
        capture_output=True,
        text=True,
        check=False,
    )

    # Then
    assert proc.returncode == 0, f"Code review gate failed:\n{proc.stdout}\n{proc.stderr}"
