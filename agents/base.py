import anthropic
import time
import logging
from abc import ABC, abstractmethod
from typing import List

from core.config import settings
from schemas.models import AgentResult, Finding
from metrics.prometheus import agent_latency, tokens_used_total

logger = logging.getLogger(__name__)

client = anthropic.Anthropic(api_key=settings.anthropic_api_key)


class BaseReviewAgent(ABC):
    name: str
    system_prompt: str

    def run(self, code: str, filename: str, rag_context: str = "") -> AgentResult:
        start = time.time()

        prompt = self._build_prompt(code, filename, rag_context)

        try:
            response = client.messages.create(
                model=settings.claude_model,
                max_tokens=2048,
                system=self.system_prompt,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = response.content[0].text
            tokens = response.usage.input_tokens + response.usage.output_tokens
        except Exception as e:
            logger.error("Agent %s failed: %s", self.name, e)
            raise

        elapsed_ms = (time.time() - start) * 1000
        agent_latency.labels(agent_name=self.name).observe(elapsed_ms / 1000)
        tokens_used_total.labels(agent_name=self.name).inc(tokens)

        findings, summary = self._parse_response(raw)

        return AgentResult(
            agent_name=self.name,
            findings=findings,
            summary=summary,
            latency_ms=round(elapsed_ms, 2),
            tokens_used=tokens,
        )

    def _build_prompt(self, code: str, filename: str, rag_context: str) -> str:
        context_block = ""
        if rag_context:
            context_block = f"""
Project-specific conventions and past findings (use these to calibrate your review):
{rag_context}

---
"""
        return f"""{context_block}Review the following Python file: `{filename}`

```python
{code}
```

Return your response in this exact format:

FINDINGS:
[SEVERITY] [CATEGORY] Line <N>-<M>: <concise description>
Suggestion: <actionable fix>
---
(repeat for each finding, or write NONE if no findings)

SUMMARY:
<2-3 sentence summary of the overall code quality and the most important issues>
"""

    @abstractmethod
    def _parse_response(self, raw: str) -> tuple[List[Finding], str]:
        pass
