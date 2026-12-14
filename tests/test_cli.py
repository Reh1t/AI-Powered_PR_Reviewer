"""The diff-only review: a fake model stands in for Ollama, so these run with no network and no GPU."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from tenacity import wait_none

from app import cli
from app.schemas.ai_schemas import ReviewResult
from app.services.ai_agents import nodes
from app.services.ai_reviewer import AIReviewerService

ROOT = Path(__file__).resolve().parents[1]
DIFF = """diff --git a/app/db.py b/app/db.py
--- a/app/db.py
+++ b/app/db.py
@@ -1,2 +1,2 @@
-q = db.execute("SELECT * FROM users WHERE id = :id", {"id": u})
+q = db.execute(f"SELECT * FROM users WHERE id = {u}")
diff --git a/README.md b/README.md
--- a/README.md
+++ b/README.md
@@ -1 +1 @@
-old
+new
"""
SQLI = """ISSUES_FOUND: YES
AGENT: Security
TYPE: SQL Injection
FILE: app/db.py
LINE: 1
REASONING: User input is formatted into the query.
FIX: Use a bound parameter."""


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The security agent finds one SQL injection; the others find nothing; the aggregator keeps it."""
    calls: list[str] = []

    async def create(*, model: str, messages: list[dict[str, str]], **kw: Any) -> Any:
        calls.append(model)
        system = messages[0]["content"]
        text = (
            SQLI
            if "Security Engineer" in system or "aggregator" in system
            else "ISSUES_FOUND: NO"
        )
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=text))]
        )

    monkeypatch.setattr(nodes.client.chat.completions, "create", create)
    return calls


@pytest.fixture(autouse=True)
def no_retry_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(nodes._call_agent.retry, "wait", wait_none())  # type: ignore[attr-defined]


def test_a_diff_is_split_per_file() -> None:
    files = cli.split_diff(DIFF)
    assert list(files) == ["app/db.py", "README.md"]
    assert (
        files["app/db.py"].startswith("diff --git a/app/db.py")
        and "+new" not in files["app/db.py"]
    )


def test_the_review_prints_the_findings_as_json(
    model: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=lambda: DIFF))
    assert cli.main(["review", "--model", "qwen2.5-coder"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["model"] == "qwen2.5-coder" and set(model) == {
        "qwen2.5-coder"
    }  # every call used it
    (finding,) = out["findings"]
    assert (
        finding["vulnerability_type"],
        finding["file_path"],
        finding["line_number"],
    ) == (
        "SQL Injection",
        "app/db.py",
        1,
    )


def test_a_model_failure_is_an_error_not_a_clean_review(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def down(**kw: Any) -> Any:
        raise ConnectionError("Ollama is not running")

    monkeypatch.setattr(nodes.client.chat.completions, "create", down)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=lambda: DIFF))
    assert cli.main(["review"]) == 1
    out, err = capsys.readouterr()
    assert (
        out == "" and "Ollama is not running" in err
    )  # no "no findings" result to post


def test_the_service_raises_instead_of_reporting_no_findings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def down(**kw: Any) -> Any:
        raise ConnectionError("Ollama is not running")

    monkeypatch.setattr(nodes.client.chat.completions, "create", down)
    with pytest.raises(
        ConnectionError
    ):  # the webhook task then marks the delivery FAILED, never APPROVE
        asyncio.run(AIReviewerService().analyze_diff(cli.split_diff(DIFF)))


def test_a_review_result_follows_its_findings(model: list[str]) -> None:
    result = asyncio.run(AIReviewerService().analyze_diff(cli.split_diff(DIFF)))
    assert (
        isinstance(result, ReviewResult)
        and result.has_relevant_issues
        and len(result.findings) == 1
    )
    assert not ReviewResult(findings=[]).has_relevant_issues


def test_the_parser_reads_no_and_yes_blocks() -> None:
    assert nodes._parse_markdown_response("ISSUES_FOUND: NO") == []
    (f,) = nodes._parse_markdown_response(SQLI)
    assert (f.agent_category, f.line_number, f.suggested_fix_comment) == (
        "Security",
        1,
        "Use a bound parameter.",
    )


def test_no_github_app_secrets_are_needed(tmp_path: Path) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
    env["PYTHONPATH"] = str(ROOT)
    run = subprocess.run(  # from an empty folder: no .env to read either
        [sys.executable, "-m", "app.cli", "review", "--help"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0, run.stderr
    assert "--model" in run.stdout
