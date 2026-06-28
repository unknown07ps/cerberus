import hashlib
import hmac
import logging
import os
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app

from core.config import settings
from core.orchestrator import ReviewOrchestrator
from metrics.prometheus import webhook_events_total
from rag.indexer import CodeRAG
from schemas.models import GitHubPREvent, ReviewRequest, ReviewResponse

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

orchestrator: ReviewOrchestrator = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global orchestrator
    orchestrator = ReviewOrchestrator()
    rag = CodeRAG()
    rag.seed_python_conventions()
    logger.info("Cerberus started — agents ready")
    yield
    logger.info("Cerberus shutting down")


app = FastAPI(
    title="Cerberus Code Review API",
    description="AI-powered code review agent with security and logic analysis",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

metrics_app = make_asgi_app()
app.mount("/metrics", metrics_app)


@app.get("/health")
async def health():
    return {"status": "ok", "version": "1.0.0"}


@app.post("/review", response_model=ReviewResponse)
async def review_code(req: ReviewRequest):
    """
    Submit a Python code snippet or file content for review.
    Returns structured findings from all agents.
    """
    if not req.code.strip():
        raise HTTPException(status_code=400, detail="code must not be empty")

    result = await orchestrator.review(req, trigger="api")
    return result


@app.post("/webhook/github")
async def github_webhook(
    request: Request,
    x_hub_signature_256: str = Header(None),
    x_github_event: str = Header(None),
):
    """
    GitHub webhook endpoint. Configure this URL in your repo's webhook settings.
    Triggers on pull_request events (opened, synchronize).
    """
    body = await request.body()

    if settings.github_webhook_secret and x_hub_signature_256:
        expected = (
            "sha256="
            + hmac.new(
                settings.github_webhook_secret.encode(),
                body,
                hashlib.sha256,
            ).hexdigest()
        )
        if not hmac.compare_digest(expected, x_hub_signature_256):
            webhook_events_total.labels(action="unknown", status="rejected").inc()
            raise HTTPException(status_code=401, detail="Invalid webhook signature")

    if x_github_event != "pull_request":
        return {"ignored": True, "event": x_github_event}

    import json
    payload = json.loads(body)
    action = payload.get("action", "")

    if action not in ("opened", "synchronize", "reopened"):
        webhook_events_total.labels(action=action, status="skipped").inc()
        return {"ignored": True, "action": action}

    webhook_events_total.labels(action=action, status="processing").inc()

    pr = payload.get("pull_request", {})
    repo = payload.get("repository", {})
    pr_number = payload.get("number")
    diff_url = pr.get("diff_url", "")
    repo_full = repo.get("full_name", "")

    diff_content = await _fetch_pr_diff(diff_url)
    if not diff_content:
        return {"status": "no diff content"}

    python_files = _extract_python_from_diff(diff_content)
    if not python_files:
        return {"status": "no Python files in PR"}

    results = []
    for filename, code in python_files.items():
        req = ReviewRequest(
            code=code,
            filename=filename,
            pr_title=pr.get("title", ""),
            pr_description=pr.get("body", ""),
        )
        result = await orchestrator.review(req, trigger="webhook")
        results.append(result)

        if settings.github_token:
            await _post_pr_comment(repo_full, pr_number, result)

    return {"status": "reviewed", "files": len(results)}


async def _fetch_pr_diff(diff_url: str) -> str:
    if not diff_url or not settings.github_token:
        return ""
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                diff_url,
                headers={
                    "Authorization": f"token {settings.github_token}",
                    "Accept": "application/vnd.github.v3.diff",
                },
                timeout=15,
            )
            resp.raise_for_status()
            return resp.text
    except Exception as e:
        logger.error("Failed to fetch PR diff: %s", e)
        return ""


def _extract_python_from_diff(diff: str) -> dict[str, str]:
    """Parse unified diff and extract added lines from .py files."""
    files = {}
    current_file = None
    lines = []

    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            if current_file and lines:
                files[current_file] = "\n".join(lines)
            path = line[6:]
            if path.endswith(".py"):
                current_file = path
                lines = []
            else:
                current_file = None
        elif current_file and line.startswith("+") and not line.startswith("+++"):
            lines.append(line[1:])

    if current_file and lines:
        files[current_file] = "\n".join(lines)

    return files


async def _post_pr_comment(repo: str, pr_number: int, result: ReviewResponse):
    if not settings.github_token:
        return

    body = _format_github_comment(result)
    url = f"https://api.github.com/repos/{repo}/issues/{pr_number}/comments"

    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                url,
                json={"body": body},
                headers={
                    "Authorization": f"token {settings.github_token}",
                    "Accept": "application/vnd.github.v3+json",
                },
                timeout=10,
            )
            resp.raise_for_status()
            logger.info("Posted review comment to PR #%d", pr_number)
    except Exception as e:
        logger.error("Failed to post PR comment: %s", e)


def _format_github_comment(result: ReviewResponse) -> str:
    lines = [
        f"## Cerberus Code Review: `{result.filename}`",
        "",
        f"**{result.total_findings} finding(s)** — "
        f"{result.critical_count} critical, {result.high_count} high",
        "",
    ]

    for agent_result in result.agent_results:
        if not agent_result.findings:
            continue
        lines.append(f"### {agent_result.agent_name.title()} Analysis")
        for f in agent_result.findings:
            loc = f" (line {f.line_start})" if f.line_start else ""
            lines.append(f"- **[{f.severity.value.upper()}]**{loc} {f.message}")
            if f.suggestion:
                lines.append(f"  - Suggestion: {f.suggestion}")
        lines.append("")

    lines.append(f"**Summary:** {result.overall_summary}")
    lines.append(f"\n*Review ID: `{result.review_id}` | Latency: {result.total_latency_ms:.0f}ms*")
    return "\n".join(lines)
