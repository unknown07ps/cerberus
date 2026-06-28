import asyncio
import hashlib
import json
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Optional

import redis

from agents.logic_agent import LogicAgent
from agents.security_agent import SecurityAgent
from core.config import settings
from metrics.prometheus import (
    active_reviews,
    cache_hits_total,
    cache_misses_total,
    findings_total,
    review_latency,
    reviews_total,
)
from rag.indexer import CodeRAG
from schemas.models import ReviewRequest, ReviewResponse

logger = logging.getLogger(__name__)

CACHE_TTL = 3600


class ReviewOrchestrator:
    """
    Runs SecurityAgent and LogicAgent in parallel threads.
    Uses Redis to cache results for identical code+filename combos.
    Injects RAG context into each agent prompt before execution.
    """

    def __init__(self):
        self.agents = [SecurityAgent(), LogicAgent()]
        self.rag = CodeRAG()
        self.executor = ThreadPoolExecutor(max_workers=4)
        try:
            self.redis = redis.from_url(settings.redis_url, decode_responses=True)
            self.redis.ping()
            logger.info("Redis connected")
        except Exception:
            logger.warning("Redis unavailable — caching disabled")
            self.redis = None

    def _cache_key(self, req: ReviewRequest) -> str:
        raw = f"{req.filename}:{req.code}"
        return "cerberus:review:" + hashlib.sha256(raw.encode()).hexdigest()

    def _get_cached(self, key: str) -> Optional[ReviewResponse]:
        if not self.redis:
            return None
        try:
            val = self.redis.get(key)
            if val:
                cache_hits_total.inc()
                data = json.loads(val)
                return ReviewResponse(**data)
        except Exception as e:
            logger.warning("Cache read error: %s", e)
        cache_misses_total.inc()
        return None

    def _set_cached(self, key: str, response: ReviewResponse):
        if not self.redis:
            return
        try:
            self.redis.setex(key, CACHE_TTL, response.model_dump_json())
        except Exception as e:
            logger.warning("Cache write error: %s", e)

    async def review(self, req: ReviewRequest, trigger: str = "api") -> ReviewResponse:
        cache_key = self._cache_key(req)
        cached = self._get_cached(cache_key)
        if cached:
            logger.info("Cache hit for %s", req.filename)
            return cached

        active_reviews.inc()
        start = time.time()

        try:
            rag_context = await asyncio.get_event_loop().run_in_executor(
                self.executor, self.rag.retrieve_context, req.code
            )

            loop = asyncio.get_event_loop()
            futures = [
                loop.run_in_executor(
                    self.executor, agent.run, req.code, req.filename, rag_context
                )
                for agent in self.agents
            ]
            agent_results = await asyncio.gather(*futures)

            all_findings = []
            total_tokens = 0
            for result in agent_results:
                all_findings.extend(result.findings)
                total_tokens += result.tokens_used
                for f in result.findings:
                    findings_total.labels(
                        category=f.category.value, severity=f.severity.value
                    ).inc()

            elapsed_ms = (time.time() - start) * 1000
            review_latency.labels(trigger=trigger).observe(elapsed_ms / 1000)
            reviews_total.labels(trigger=trigger, status="success").inc()

            response = ReviewResponse(
                review_id=str(uuid.uuid4()),
                filename=req.filename,
                total_findings=len(all_findings),
                critical_count=sum(
                    1 for f in all_findings if f.severity.value == "critical"
                ),
                high_count=sum(
                    1 for f in all_findings if f.severity.value == "high"
                ),
                agent_results=list(agent_results),
                overall_summary=self._build_summary(agent_results),
                created_at=datetime.utcnow(),
                total_latency_ms=round(elapsed_ms, 2),
                total_tokens=total_tokens,
            )

            self._set_cached(cache_key, response)

            # Index findings back into RAG for future context
            for f in all_findings:
                self.rag.index_past_finding(
                    f"{f.category.value}: {f.message}",
                    metadata={"severity": f.severity.value, "file": req.filename},
                )

            return response

        except Exception as e:
            reviews_total.labels(trigger=trigger, status="error").inc()
            raise
        finally:
            active_reviews.dec()

    def _build_summary(self, agent_results) -> str:
        parts = []
        for r in agent_results:
            if r.summary:
                parts.append(f"[{r.agent_name.title()}] {r.summary}")
        return " | ".join(parts) if parts else "Review complete."
