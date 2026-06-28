from pydantic import BaseModel, Field
from typing import Optional, List
from enum import Enum
from datetime import datetime


class Severity(str, Enum):
    critical = "critical"
    high = "high"
    medium = "medium"
    low = "low"
    info = "info"


class FindingCategory(str, Enum):
    security = "security"
    logic = "logic"
    style = "style"
    performance = "performance"
    test_coverage = "test_coverage"


class Finding(BaseModel):
    category: FindingCategory
    severity: Severity
    line_start: Optional[int] = None
    line_end: Optional[int] = None
    message: str
    suggestion: Optional[str] = None
    rule_ref: Optional[str] = None


class AgentResult(BaseModel):
    agent_name: str
    findings: List[Finding]
    summary: str
    latency_ms: float
    tokens_used: int


class ReviewRequest(BaseModel):
    code: str
    filename: str = "snippet.py"
    context: Optional[str] = None
    pr_title: Optional[str] = None
    pr_description: Optional[str] = None


class ReviewResponse(BaseModel):
    review_id: str
    filename: str
    total_findings: int
    critical_count: int
    high_count: int
    agent_results: List[AgentResult]
    overall_summary: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    total_latency_ms: float
    total_tokens: int


class GitHubPREvent(BaseModel):
    action: str
    number: int
    pull_request: dict
    repository: dict
    sender: dict


class CLIReviewRequest(BaseModel):
    filepath: Optional[str] = None
    code: Optional[str] = None
    context: Optional[str] = None
