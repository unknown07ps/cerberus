import pytest
from unittest.mock import patch
from schemas.models import (
    ReviewRequest,
    ReviewResponse,
    AgentResult,
    Finding,
    Severity,
    FindingCategory,
)
from agents.security_agent import SecurityAgent
from agents.logic_agent import LogicAgent


INSECURE_CODE = '''
import os
import subprocess

API_KEY = "sk-hardcoded-secret-123"

def run_command(user_input):
    result = subprocess.run(f"ls {user_input}", shell=True, capture_output=True)
    return result.stdout

def get_user(db, user_id):
    query = f"SELECT * FROM users WHERE id = {user_id}"
    return db.execute(query)
'''

LOGIC_BUG_CODE = '''
def divide(a, b):
    return a / b

def get_first(items):
    return items[0]

def process(data):
    if data != None:
        for item in data:
            print(item)
'''

CLEAN_CODE = '''
from pathlib import Path
import logging

logger = logging.getLogger(__name__)

def read_file(filepath: str) -> str:
    """Read a file safely and return its contents."""
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {filepath}")
    return path.read_text(encoding="utf-8")
'''


class TestSecurityAgent:
    def test_parses_none_findings(self):
        agent = SecurityAgent()
        raw = "FINDINGS:\nNONE\n\nSUMMARY:\nNo security issues found."
        findings, summary = agent._parse_response(raw)
        assert findings == []
        assert "No security issues" in summary

    def test_detects_severity_labels(self):
        agent = SecurityAgent()
        raw = """FINDINGS:
[CRITICAL] [SECURITY] Line 5: Hardcoded API key exposed in source
Suggestion: Move to environment variable
---
[HIGH] [SECURITY] Line 9: SQL query uses string formatting -- SQL injection risk
Suggestion: Use parameterized queries

SUMMARY:
Two critical security issues found."""
        findings, summary = agent._parse_response(raw)
        assert len(findings) == 2
        assert findings[0].severity == Severity.critical
        assert findings[1].severity == Severity.high
        assert findings[0].line_start == 5

    def test_parses_suggestion_text(self):
        agent = SecurityAgent()
        raw = """FINDINGS:
[HIGH] [SECURITY] Line 3: Hardcoded secret in source
Suggestion: Use os.environ.get instead

SUMMARY:
One high severity issue."""
        findings, _ = agent._parse_response(raw)
        assert findings[0].suggestion == "Use os.environ.get instead"

    def test_missing_summary_block_does_not_crash(self):
        agent = SecurityAgent()
        raw = "No issues here."
        findings, summary = agent._parse_response(raw)
        assert isinstance(findings, list)
        assert isinstance(summary, str)


class TestLogicAgent:
    def test_parses_logic_findings(self):
        agent = LogicAgent()
        raw = """FINDINGS:
[HIGH] [LOGIC] Line 2: Division by zero not handled when b=0
Suggestion: Add a guard: if b == 0: raise ValueError
---

SUMMARY:
Missing edge case handling for zero division."""
        findings, summary = agent._parse_response(raw)
        assert len(findings) == 1
        assert findings[0].category == FindingCategory.logic
        assert "zero" in findings[0].message.lower()

    def test_parses_none_findings(self):
        agent = LogicAgent()
        raw = "FINDINGS:\nNONE\n\nSUMMARY:\nLogic looks correct."
        findings, summary = agent._parse_response(raw)
        assert findings == []
        assert "correct" in summary

    def test_line_range_parsed(self):
        agent = LogicAgent()
        raw = """FINDINGS:
[MEDIUM] [LOGIC] Line 10-14: Loop does not handle empty list
Suggestion: Check if list is empty before iterating

SUMMARY:
Minor edge case."""
        findings, _ = agent._parse_response(raw)
        assert findings[0].line_start == 10
        assert findings[0].line_end == 14


class TestOrchestratorUnit:
    def test_cache_key_deterministic(self):
        from core.orchestrator import ReviewOrchestrator
        with patch("core.orchestrator.CodeRAG"), patch("redis.from_url") as mock_redis:
            mock_redis.return_value.ping.return_value = True
            orch = ReviewOrchestrator()
            req = ReviewRequest(code="x = 1", filename="test.py")
            k1 = orch._cache_key(req)
            k2 = orch._cache_key(req)
            assert k1 == k2
            assert k1.startswith("cerberus:review:")

    def test_cache_key_differs_for_different_code(self):
        from core.orchestrator import ReviewOrchestrator
        with patch("core.orchestrator.CodeRAG"), patch("redis.from_url") as mock_redis:
            mock_redis.return_value.ping.return_value = True
            orch = ReviewOrchestrator()
            k1 = orch._cache_key(ReviewRequest(code="x = 1", filename="a.py"))
            k2 = orch._cache_key(ReviewRequest(code="x = 2", filename="a.py"))
            assert k1 != k2

    def test_build_summary_concatenates_agents(self):
        from core.orchestrator import ReviewOrchestrator
        with patch("core.orchestrator.CodeRAG"), patch("redis.from_url") as mock_redis:
            mock_redis.return_value.ping.return_value = True
            orch = ReviewOrchestrator()
            results = [
                AgentResult(
                    agent_name="security",
                    findings=[],
                    summary="No issues.",
                    latency_ms=100,
                    tokens_used=50,
                ),
                AgentResult(
                    agent_name="logic",
                    findings=[],
                    summary="Clean logic.",
                    latency_ms=80,
                    tokens_used=40,
                ),
            ]
            summary = orch._build_summary(results)
            assert "Security" in summary
            assert "Logic" in summary

    def test_build_summary_empty_agents(self):
        from core.orchestrator import ReviewOrchestrator
        with patch("core.orchestrator.CodeRAG"), patch("redis.from_url") as mock_redis:
            mock_redis.return_value.ping.return_value = True
            orch = ReviewOrchestrator()
            summary = orch._build_summary([])
            assert summary == "Review complete."


@pytest.mark.asyncio
async def test_review_returns_response():
    from core.orchestrator import ReviewOrchestrator

    mock_security_result = AgentResult(
        agent_name="security",
        findings=[
            Finding(
                category=FindingCategory.security,
                severity=Severity.critical,
                message="Hardcoded secret",
                line_start=4,
            )
        ],
        summary="Critical secret exposure.",
        latency_ms=500,
        tokens_used=100,
    )
    mock_logic_result = AgentResult(
        agent_name="logic",
        findings=[],
        summary="No logic issues.",
        latency_ms=300,
        tokens_used=80,
    )

    with (
        patch("core.orchestrator.CodeRAG") as MockRAG,
        patch("redis.from_url") as mock_redis,
        patch("core.orchestrator.SecurityAgent") as MockSec,
        patch("core.orchestrator.LogicAgent") as MockLog,
    ):
        mock_redis.return_value.ping.return_value = True
        mock_redis.return_value.get.return_value = None

        MockSec.return_value.run.return_value = mock_security_result
        MockLog.return_value.run.return_value = mock_logic_result
        MockRAG.return_value.retrieve_context.return_value = ""

        orch = ReviewOrchestrator()
        req = ReviewRequest(code=INSECURE_CODE, filename="insecure.py")
        result = await orch.review(req, trigger="test")

        assert isinstance(result, ReviewResponse)
        assert result.filename == "insecure.py"
        assert result.total_findings == 1
        assert result.critical_count == 1
        assert result.high_count == 0
        assert result.review_id != ""
        assert result.total_latency_ms > 0
        assert result.total_tokens == 180


@pytest.mark.asyncio
async def test_review_cache_hit_returns_early():
    from core.orchestrator import ReviewOrchestrator
    import json

    cached_response = ReviewResponse(
        review_id="cached-id-123",
        filename="cached.py",
        total_findings=0,
        critical_count=0,
        high_count=0,
        agent_results=[],
        overall_summary="Cached result.",
        total_latency_ms=10.0,
        total_tokens=0,
    )

    with (
        patch("core.orchestrator.CodeRAG"),
        patch("redis.from_url") as mock_redis,
    ):
        mock_redis.return_value.ping.return_value = True
        mock_redis.return_value.get.return_value = cached_response.model_dump_json()

        orch = ReviewOrchestrator()
        req = ReviewRequest(code="x = 1", filename="cached.py")
        result = await orch.review(req, trigger="test")

        assert result.review_id == "cached-id-123"
        assert result.filename == "cached.py"
