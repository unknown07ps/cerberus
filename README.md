# Cerberus

AI-powered code review agent for Python. Runs a security agent and logic agent in parallel, injects RAG context from your codebase conventions, and delivers structured findings via API, GitHub webhooks, or CLI.

---

## Architecture

```
GitHub PR / CLI / API
        |
   FastAPI (api/main.py)
        |
   ReviewOrchestrator
   - Redis cache check
   - RAG context retrieval (ChromaDB)
        |
   ┌────┴────┐
   |         |
Security   Logic
Agent      Agent      (parallel, ThreadPoolExecutor)
   |         |
   └────┬────┘
        |
   Aggregate findings
   Post to GitHub / return JSON
   Index findings back into RAG
        |
   Prometheus metrics --> Grafana dashboard
```

**Agents**

| Agent | Focus |
|---|---|
| SecurityAgent | SQL injection, hardcoded secrets, command injection, unsafe deserialization, weak crypto |
| LogicAgent | Division by zero, off-by-one, missing None checks, resource leaks, incorrect conditionals |

**RAG**

ChromaDB + `all-MiniLM-L6-v2` embeddings. Seeded with Python conventions on startup. Every finding is indexed back so the system improves with usage.

---

## Quickstart

```bash
# 1. Clone and install
git clone https://github.com/unknown07ps/cerberus
cd cerberus
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# 2. Configure
cp .env.example .env
# Add your ANTHROPIC_API_KEY

# 3. Start full stack
docker compose up --build

# 4. Review a file via CLI
python -m cli.review path/to/yourfile.py

# 5. Review via API
curl -X POST http://localhost:8000/review \
  -H "Content-Type: application/json" \
  -d '{"code": "import os\nAPI_KEY=\"hardcoded\"\n", "filename": "config.py"}'
```

**Grafana:** http://localhost:3001 (admin / cerberus)
**Prometheus:** http://localhost:9090
**API docs:** http://localhost:8000/docs

---

## GitHub Webhook Setup

1. Go to your repo settings → Webhooks → Add webhook
2. Set payload URL to `https://your-domain.com/webhook/github`
3. Content type: `application/json`
4. Secret: set `GITHUB_WEBHOOK_SECRET` in `.env` to the same value
5. Events: select "Pull requests"
6. Add `GITHUB_TOKEN` to `.env` — Cerberus will post review comments directly to PRs

---

## CLI Usage

```bash
# Review a file
python -m cli.review app/services/auth.py

# With context
python -m cli.review views.py --context "Django REST Framework view"

# Pipe from stdin
cat myfile.py | python -m cli.review --stdin

# JSON output (useful in CI scripts)
python -m cli.review main.py --json

# Exit code 2 if critical findings — use in pre-commit hooks or CI
python -m cli.review main.py && echo "clean"
```

---

## Metrics (Prometheus)

| Metric | Description |
|---|---|
| `cerberus_reviews_total` | Total reviews by trigger and status |
| `cerberus_findings_total` | Findings by category and severity |
| `cerberus_review_latency_seconds` | End-to-end latency histogram |
| `cerberus_agent_latency_seconds` | Per-agent latency |
| `cerberus_tokens_used_total` | LLM token consumption per agent |
| `cerberus_cache_hits_total` | Redis cache hits |
| `cerberus_webhook_events_total` | GitHub events received |
| `cerberus_rag_retrieval_latency_seconds` | ChromaDB query latency |

---

## Tests

```bash
pytest
```

9 tests covering agent parsing, orchestrator cache keys, summary generation, and an async end-to-end review flow with mocked LLM calls.

---

## Project Structure

```
cerberus/
├── agents/
│   ├── base.py             # BaseReviewAgent — prompt builder, Anthropic call, metrics
│   ├── security_agent.py   # Security findings parser
│   └── logic_agent.py      # Logic bug findings parser
├── api/
│   └── main.py             # FastAPI app, /review, /webhook/github, /metrics
├── cli/
│   └── review.py           # CLI entrypoint
├── core/
│   ├── config.py           # Pydantic settings
│   └── orchestrator.py     # Parallel execution, Redis cache, RAG injection
├── metrics/
│   └── prometheus.py       # All counter/histogram/gauge definitions
├── rag/
│   └── indexer.py          # ChromaDB wrapper, convention seeding, retrieval
├── schemas/
│   └── models.py           # Pydantic models: Finding, ReviewResponse, etc.
├── tests/
│   └── test_review.py      # pytest suite
├── docker/
│   ├── Dockerfile
│   ├── prometheus.yml
│   └── grafana/
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

---

## Adding a New Agent

1. Create `agents/your_agent.py`, subclass `BaseReviewAgent`
2. Set `name` and `system_prompt`
3. Implement `_parse_response(raw) -> (findings, summary)`
4. Add it to the `self.agents` list in `core/orchestrator.py`

The orchestrator picks it up automatically — no other changes needed.

---

## Tech Stack

Python · FastAPI · Anthropic Claude · LangChain (RAG) · ChromaDB · Redis · Prometheus · Grafana · Docker Compose · pytest
