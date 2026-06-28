from prometheus_client import Counter, Histogram, Gauge, Summary

# Review counters
reviews_total = Counter(
    "cerberus_reviews_total",
    "Total number of code reviews processed",
    ["trigger", "status"],
)

findings_total = Counter(
    "cerberus_findings_total",
    "Total findings emitted across all reviews",
    ["category", "severity"],
)

# Latency histograms
review_latency = Histogram(
    "cerberus_review_latency_seconds",
    "End-to-end review latency in seconds",
    ["trigger"],
    buckets=[0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0],
)

agent_latency = Histogram(
    "cerberus_agent_latency_seconds",
    "Per-agent latency in seconds",
    ["agent_name"],
    buckets=[0.2, 0.5, 1.0, 2.0, 5.0, 15.0],
)

# Token usage
tokens_used_total = Counter(
    "cerberus_tokens_used_total",
    "Total LLM tokens consumed",
    ["agent_name"],
)

# Cache
cache_hits_total = Counter(
    "cerberus_cache_hits_total",
    "Redis cache hits for duplicate review requests",
)

cache_misses_total = Counter(
    "cerberus_cache_misses_total",
    "Redis cache misses",
)

# Active reviews
active_reviews = Gauge(
    "cerberus_active_reviews",
    "Number of reviews currently in progress",
)

# GitHub webhook
webhook_events_total = Counter(
    "cerberus_webhook_events_total",
    "Total GitHub webhook events received",
    ["action", "status"],
)

# RAG
rag_retrievals_total = Counter(
    "cerberus_rag_retrievals_total",
    "Total RAG context retrievals",
)

rag_retrieval_latency = Histogram(
    "cerberus_rag_retrieval_latency_seconds",
    "RAG retrieval latency in seconds",
    buckets=[0.05, 0.1, 0.25, 0.5, 1.0],
)
