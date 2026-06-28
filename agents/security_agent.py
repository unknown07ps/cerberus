import re
import logging
from typing import List, Tuple

from agents.base import BaseReviewAgent
from schemas.models import Finding, Severity, FindingCategory

logger = logging.getLogger(__name__)


class SecurityAgent(BaseReviewAgent):
    name = "security"
    system_prompt = """You are an expert Python security reviewer. Your sole focus is
identifying security vulnerabilities: SQL injection, command injection, hardcoded secrets,
unsafe deserialization, path traversal, XSS, SSRF, insecure random usage, weak
cryptography, and improper input validation.

Be precise. Only flag real issues. Do not comment on style or logic unless it has a
direct security implication. Rate severity honestly: critical for RCE/auth bypass,
high for data exposure, medium for hardening issues, low for defense-in-depth items."""

    def _parse_response(self, raw: str) -> Tuple[List[Finding], str]:
        findings = []
        summary = ""

        findings_block = ""
        summary_block = ""

        if "FINDINGS:" in raw and "SUMMARY:" in raw:
            parts = raw.split("SUMMARY:")
            findings_block = parts[0].replace("FINDINGS:", "").strip()
            summary_block = parts[1].strip() if len(parts) > 1 else ""
        else:
            summary_block = raw.strip()

        summary = summary_block

        if findings_block and findings_block.upper() != "NONE":
            for block in findings_block.split("---"):
                block = block.strip()
                if not block:
                    continue
                finding = self._parse_finding_block(block)
                if finding:
                    findings.append(finding)

        return findings, summary

    def _parse_finding_block(self, block: str) -> Finding | None:
        lines = [l.strip() for l in block.splitlines() if l.strip()]
        if not lines:
            return None

        header = lines[0]
        suggestion = ""
        for line in lines[1:]:
            if line.lower().startswith("suggestion:"):
                suggestion = line.split(":", 1)[1].strip()

        severity = Severity.medium
        for s in Severity:
            if f"[{s.value.upper()}]" in header.upper():
                severity = s
                break

        line_start = None
        line_end = None
        line_match = re.search(r"[Ll]ine[s]?\s+(\d+)[-–]?(\d+)?", header)
        if line_match:
            line_start = int(line_match.group(1))
            line_end = int(line_match.group(2)) if line_match.group(2) else line_start

        message = re.sub(r"\[.*?\]", "", header).strip()
        message = re.sub(r"[Ll]ine[s]?\s+\d+[-–]?\d*:", "", message).strip()
        message = message.lstrip(":").strip()

        if not message:
            return None

        return Finding(
            category=FindingCategory.security,
            severity=severity,
            line_start=line_start,
            line_end=line_end,
            message=message,
            suggestion=suggestion or None,
        )
