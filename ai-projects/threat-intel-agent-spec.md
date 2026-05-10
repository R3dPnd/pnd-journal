# Threat Intelligence Aggregator Agent — Dev Spec

**Project:** `threat-intel-agent`
**Stack:** Python 3.11+ · FastAPI · Anthropic SDK · ChromaDB · feedparser · httpx
**Date:** 2026-04-30

---

## 1. Overview

An agentic threat intelligence pipeline that scrapes public security data sources, enriches each finding with historical context via RAG, and produces structured threat briefs via an LLM orchestration loop. Designed to be demo-able in a terminal in under 60 seconds.

**Core user flow:**

```
POST /run-intel-brief?days=7&min_severity=HIGH
  → agent fetches recent CVEs from NVD
  → checks each against CISA's Known Exploited Vulnerabilities catalog
  → searches ChromaDB for similar historical CVEs
  → scrapes RSS feeds for news context
  → LLM synthesizes a structured ThreatBrief
  → stored and retrievable at GET /reports/{id}
```

---

## 2. Repository Layout

```
threat-intel-agent/
├── main.py              # FastAPI app, route definitions
├── agent.py             # Anthropic tool-calling loop
├── models.py            # Pydantic data models (single source of truth)
├── tools/
│   ├── __init__.py
│   ├── nvd.py           # NVD CVE API client
│   ├── cisa.py          # CISA KEV feed client (cached)
│   ├── news.py          # RSS feed scraper via feedparser
│   └── rag.py           # ChromaDB ingest + semantic search
├── ingest.py            # One-time seed script: pulls 90 days NVD → ChromaDB
├── trace.py             # Rich-formatted step logger
├── config.py            # Settings via pydantic-settings / env vars
└── requirements.txt
```

---

## 3. Data Models (`models.py`)

All inter-component data flows through these. Define them first — they shape every tool signature.

```python
from __future__ import annotations
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class CVERecord(BaseModel):
    cve_id: str                          # e.g. "CVE-2024-12345"
    description: str
    cvss_score: float                    # 0.0 – 10.0
    severity: str                        # CRITICAL / HIGH / MEDIUM / LOW
    affected_products: list[str]
    attack_vector: str                   # NETWORK / ADJACENT / LOCAL / PHYSICAL
    exploited_in_wild: bool              # from CISA KEV
    published_date: str                  # ISO 8601
    references: list[str] = Field(default_factory=list)


class NewsItem(BaseModel):
    title: str
    url: str
    source: str
    published: str
    snippet: str


class SimilarCVE(BaseModel):
    cve_id: str
    similarity_score: float              # 0.0 – 1.0 cosine similarity
    summary: str
    resolution: Optional[str] = None    # how it was patched/mitigated


class ThreatBrief(BaseModel):
    report_id: str
    generated_at: datetime
    period_days: int
    min_severity: str
    executive_summary: str
    critical_count: int
    high_count: int
    actively_exploited_count: int
    top_cves: list[CVERecord]
    historical_context: list[SimilarCVE]
    news_items: list[NewsItem]
    recommended_actions: list[str]


class BriefRequest(BaseModel):
    days: int = 7
    min_severity: str = "HIGH"           # HIGH or CRITICAL
    max_cves: int = 10                   # cap to keep demo fast
```

---

## 4. Configuration (`config.py`)

```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    anthropic_api_key: str
    nvd_api_key: str = ""                # optional; increases rate limit from 5/30s to 50/30s
    chroma_persist_dir: str = "./.chroma"
    log_level: str = "INFO"

    class Config:
        env_file = ".env"

settings = Settings()
```

`.env` (not committed):
```
ANTHROPIC_API_KEY=sk-ant-...
NVD_API_KEY=                  # get free at nvd.nist.gov/developers/request-an-api-key
```

---

## 5. Tool Implementations

### 5.1 NVD CVE Client (`tools/nvd.py`)

**Endpoint:** `https://services.nvd.nist.gov/rest/json/cves/2.0`

Rate limits:
- No key: 5 requests per 30 seconds
- With free API key: 50 requests per 30 seconds

```python
import httpx
from datetime import datetime, timedelta, timezone
from models import CVERecord
from config import settings

NVD_BASE = "https://services.nvd.nist.gov/rest/json/cves/2.0"

SEVERITY_RANK = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1, "NONE": 0}


async def fetch_recent_cves(days: int = 7, min_severity: str = "HIGH", max_results: int = 10) -> list[CVERecord]:
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)

    params = {
        "pubStartDate": start.strftime("%Y-%m-%dT%H:%M:%S.000"),
        "pubEndDate": end.strftime("%Y-%m-%dT%H:%M:%S.000"),
        "cvssV3Severity": min_severity,
        "resultsPerPage": max_results,
    }

    headers = {}
    if settings.nvd_api_key:
        headers["apiKey"] = settings.nvd_api_key

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(NVD_BASE, params=params, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    records = []
    for item in data.get("vulnerabilities", []):
        cve = item["cve"]
        metrics = cve.get("metrics", {})

        # prefer cvssMetricV31, fall back to v30, then v2
        cvss_data = (
            metrics.get("cvssMetricV31", [{}])[0].get("cvssData", {})
            or metrics.get("cvssMetricV30", [{}])[0].get("cvssData", {})
            or {}
        )

        records.append(CVERecord(
            cve_id=cve["id"],
            description=next(
                (d["value"] for d in cve.get("descriptions", []) if d["lang"] == "en"),
                "No description available"
            ),
            cvss_score=cvss_data.get("baseScore", 0.0),
            severity=cvss_data.get("baseSeverity", "UNKNOWN"),
            affected_products=[
                f"{c['criteria']}"
                for c in cve.get("configurations", [{}])[0].get("nodes", [{}])[0].get("cpeMatch", [])[:5]
            ],
            attack_vector=cvss_data.get("attackVector", "UNKNOWN"),
            exploited_in_wild=False,   # populated by cisa.py in a second pass
            published_date=cve.get("published", ""),
            references=[r["url"] for r in cve.get("references", [])[:3]],
        ))

    # sort by CVSS descending
    return sorted(records, key=lambda r: r.cvss_score, reverse=True)
```

---

### 5.2 CISA KEV Client (`tools/cisa.py`)

CISA publishes a daily JSON catalog of CVEs known to be actively exploited.

**Feed:** `https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json`

```python
import httpx
from functools import lru_cache

CISA_KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"

# Cache for the session — re-fetch by calling _fetch_kev.cache_clear()
_kev_cache: set[str] = set()


async def load_kev_catalog() -> set[str]:
    global _kev_cache
    if _kev_cache:
        return _kev_cache
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(CISA_KEV_URL)
        resp.raise_for_status()
        data = resp.json()
    _kev_cache = {entry["cveID"] for entry in data.get("vulnerabilities", [])}
    return _kev_cache


async def check_exploited_in_wild(cve_ids: list[str]) -> dict[str, bool]:
    kev = await load_kev_catalog()
    return {cve_id: (cve_id in kev) for cve_id in cve_ids}
```

---

### 5.3 RSS News Scraper (`tools/news.py`)

```python
import feedparser
import httpx
from models import NewsItem
from datetime import datetime

RSS_FEEDS = {
    "Krebs on Security":   "https://krebsonsecurity.com/feed/",
    "Bleeping Computer":   "https://www.bleepingcomputer.com/feed/",
    "The Hacker News":     "https://feeds.feedburner.com/TheHackersNews",
    "SANS Internet Storm": "https://isc.sans.edu/rssfeed_full.xml",
}


def scrape_news_context(query: str, max_items: int = 5) -> list[NewsItem]:
    """
    Search RSS feeds for entries matching query (case-insensitive substring match
    on title + summary). Returns up to max_items most recent matches.
    """
    query_lower = query.lower()
    matches: list[NewsItem] = []

    for source, url in RSS_FEEDS.items():
        try:
            feed = feedparser.parse(url)
        except Exception:
            continue

        for entry in feed.entries:
            title = entry.get("title", "")
            summary = entry.get("summary", "")
            combined = (title + " " + summary).lower()

            if query_lower in combined or any(
                token in combined for token in query_lower.split() if len(token) > 4
            ):
                matches.append(NewsItem(
                    title=title,
                    url=entry.get("link", ""),
                    source=source,
                    published=entry.get("published", ""),
                    snippet=summary[:300].strip(),
                ))

    # sort by published date descending, best effort
    matches.sort(key=lambda x: x.published, reverse=True)
    return matches[:max_items]
```

---

### 5.4 RAG — ChromaDB (`tools/rag.py`)

```python
import chromadb
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
from models import CVERecord, SimilarCVE
from config import settings

_client: chromadb.PersistentClient | None = None
_collection = None

EMBED_FN = SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")


def _get_collection():
    global _client, _collection
    if _collection is None:
        _client = chromadb.PersistentClient(path=settings.chroma_persist_dir)
        _collection = _client.get_or_create_collection(
            name="cve_history",
            embedding_function=EMBED_FN,
            metadata={"hnsw:space": "cosine"},
        )
    return _collection


def ingest_cves(cves: list[CVERecord]) -> int:
    col = _get_collection()
    ids, docs, metas = [], [], []

    for cve in cves:
        ids.append(cve.cve_id)
        docs.append(f"{cve.cve_id}: {cve.description}")
        metas.append({
            "cvss_score": cve.cvss_score,
            "severity": cve.severity,
            "attack_vector": cve.attack_vector,
            "published_date": cve.published_date,
        })

    col.upsert(ids=ids, documents=docs, metadatas=metas)
    return len(ids)


def search_similar_historical(description: str, top_k: int = 3) -> list[SimilarCVE]:
    col = _get_collection()

    if col.count() == 0:
        return []

    results = col.query(
        query_texts=[description],
        n_results=min(top_k, col.count()),
        include=["documents", "distances", "metadatas"],
    )

    similar = []
    for doc, dist, meta in zip(
        results["documents"][0],
        results["distances"][0],
        results["metadatas"][0],
    ):
        # ChromaDB cosine distance → similarity
        similarity = 1.0 - dist
        cve_id = doc.split(":")[0].strip()
        similar.append(SimilarCVE(
            cve_id=cve_id,
            similarity_score=round(similarity, 3),
            summary=doc,
            resolution=None,   # enrich in a future pass with patch notes
        ))

    return similar
```

---

### 5.5 Seed Script (`ingest.py`)

Run once before the first demo. Pulls 90 days of HIGH/CRITICAL CVEs and loads into ChromaDB.

```python
import asyncio
from tools.nvd import fetch_recent_cves
from tools.rag import ingest_cves


async def seed():
    print("Fetching 90 days of HIGH/CRITICAL CVEs from NVD...")
    cves = await fetch_recent_cves(days=90, min_severity="HIGH", max_results=200)
    count = ingest_cves(cves)
    print(f"Ingested {count} CVEs into ChromaDB.")


if __name__ == "__main__":
    asyncio.run(seed())
```

---

## 6. Agent Loop (`agent.py`)

The Anthropic tool-calling loop. Tools are defined as JSON schemas that Claude can invoke; `dispatch_tool` routes each call to the matching Python function.

```python
import json
import asyncio
from anthropic import Anthropic
from models import CVERecord, ThreatBrief
from tools.nvd import fetch_recent_cves
from tools.cisa import check_exploited_in_wild
from tools.news import scrape_news_context
from tools.rag import search_similar_historical
from trace import log_step
import uuid
from datetime import datetime

client = Anthropic()

TOOLS = [
    {
        "name": "fetch_recent_cves",
        "description": (
            "Fetch CVEs published in the last N days from the NVD. "
            "Returns a list of CVE records sorted by CVSS score descending."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "days":         {"type": "integer", "description": "Lookback window in days"},
                "min_severity": {"type": "string",  "description": "Minimum severity: HIGH or CRITICAL"},
                "max_results":  {"type": "integer", "description": "Max CVEs to return (cap at 20)"},
            },
            "required": ["days", "min_severity"],
        },
    },
    {
        "name": "check_exploited_in_wild",
        "description": (
            "Cross-reference a list of CVE IDs against the CISA Known Exploited Vulnerabilities catalog. "
            "Returns a dict mapping each CVE ID to True/False."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "cve_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of CVE ID strings",
                }
            },
            "required": ["cve_ids"],
        },
    },
    {
        "name": "search_similar_historical",
        "description": (
            "Search ChromaDB for historical CVEs semantically similar to the given description. "
            "Useful for finding how analogous vulnerabilities were mitigated."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "description": {"type": "string", "description": "CVE description or attack pattern to search"},
                "top_k":       {"type": "integer", "description": "Number of similar CVEs to return (default 3)"},
            },
            "required": ["description"],
        },
    },
    {
        "name": "scrape_news_context",
        "description": (
            "Search public security RSS feeds (Krebs, Bleeping Computer, The Hacker News, SANS ISC) "
            "for news matching a CVE ID or keyword."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query":     {"type": "string",  "description": "CVE ID or keyword to search"},
                "max_items": {"type": "integer", "description": "Max news items to return"},
            },
            "required": ["query"],
        },
    },
]

SYSTEM_PROMPT = """\
You are a threat intelligence analyst agent. Your job is to:

1. Fetch recent high-severity CVEs using fetch_recent_cves.
2. Check each CVE against the CISA Known Exploited Vulnerabilities catalog using check_exploited_in_wild.
3. For the top 3 CVEs by CVSS score, search for similar historical CVEs using search_similar_historical.
4. Search for relevant news coverage using scrape_news_context.
5. Synthesize all findings into a structured JSON ThreatBrief.

Always prioritize CVEs that are both high CVSS AND actively exploited in the wild (CISA KEV).
Return the final ThreatBrief as valid JSON matching the schema exactly — no markdown fences, no preamble.
"""


async def dispatch_tool(name: str, inputs: dict) -> str:
    if name == "fetch_recent_cves":
        cves = await fetch_recent_cves(**inputs)
        return json.dumps([c.model_dump() for c in cves])

    if name == "check_exploited_in_wild":
        result = await check_exploited_in_wild(inputs["cve_ids"])
        return json.dumps(result)

    if name == "search_similar_historical":
        similar = search_similar_historical(
            inputs["description"], inputs.get("top_k", 3)
        )
        return json.dumps([s.model_dump() for s in similar])

    if name == "scrape_news_context":
        news = scrape_news_context(inputs["query"], inputs.get("max_items", 5))
        return json.dumps([n.model_dump() for n in news])

    raise ValueError(f"Unknown tool: {name}")


async def run_intel_agent(days: int = 7, min_severity: str = "HIGH", max_cves: int = 10) -> ThreatBrief:
    messages = [{
        "role": "user",
        "content": (
            f"Generate a threat intelligence brief for the past {days} days. "
            f"Focus on {min_severity} and above. Limit to top {max_cves} CVEs. "
            f"Return only valid JSON matching the ThreatBrief schema."
        ),
    }]

    MAX_STEPS = 12
    for step in range(MAX_STEPS):
        response = client.messages.create(
            model="claude-opus-4-7",
            max_tokens=4096,
            tools=TOOLS,
            messages=messages,
            system=SYSTEM_PROMPT,
        )

        log_step(step, response)

        if response.stop_reason == "end_turn":
            # extract JSON from the final text block
            raw = next(
                (b.text for b in response.content if hasattr(b, "text")), "{}"
            )
            data = json.loads(raw)
            data.setdefault("report_id", str(uuid.uuid4()))
            data.setdefault("generated_at", datetime.utcnow().isoformat())
            data.setdefault("period_days", days)
            data.setdefault("min_severity", min_severity)
            return ThreatBrief(**data)

        # handle tool calls
        tool_results = []
        for block in response.content:
            if block.type == "tool_use":
                result = await dispatch_tool(block.name, block.input)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result,
                })

        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content": tool_results})

    raise RuntimeError("Agent exceeded max steps without producing a brief.")
```

---

## 7. Trace Logger (`trace.py`)

```python
from rich.console import Console
from rich.table import Table
from rich import box
from anthropic.types import Message

console = Console()


def log_step(step: int, response: Message) -> None:
    table = Table(
        title=f"Step {step + 1}  |  stop_reason={response.stop_reason}",
        box=box.SIMPLE_HEAVY,
        show_header=True,
    )
    table.add_column("Block type", style="cyan", width=18)
    table.add_column("Detail", style="white")

    for block in response.content:
        if block.type == "tool_use":
            table.add_row(
                f"[bold yellow]tool_use[/]",
                f"[yellow]{block.name}[/]  inputs={_truncate(block.input)}",
            )
        elif block.type == "text":
            table.add_row("text", _truncate(block.text, 120))

    usage = response.usage
    table.add_row(
        "[dim]tokens[/dim]",
        f"in={usage.input_tokens}  out={usage.output_tokens}",
    )

    console.print(table)


def _truncate(val, max_len: int = 80) -> str:
    s = str(val)
    return s if len(s) <= max_len else s[:max_len] + "…"
```

---

## 8. API Layer (`main.py`)

```python
import uuid
from fastapi import FastAPI, HTTPException, Query
from models import ThreatBrief, BriefRequest
from agent import run_intel_agent

app = FastAPI(title="Threat Intel Agent", version="0.1.0")

# In-memory store — swap for Redis or a DB in production
_reports: dict[str, ThreatBrief] = {}


@app.post("/run-intel-brief", response_model=ThreatBrief, status_code=201)
async def run_brief(
    days: int = Query(default=7, ge=1, le=30),
    min_severity: str = Query(default="HIGH", pattern="^(HIGH|CRITICAL)$"),
    max_cves: int = Query(default=10, ge=1, le=20),
) -> ThreatBrief:
    brief = await run_intel_agent(days=days, min_severity=min_severity, max_cves=max_cves)
    _reports[brief.report_id] = brief
    return brief


@app.get("/reports", response_model=list[dict])
async def list_reports():
    return [
        {
            "report_id": b.report_id,
            "generated_at": str(b.generated_at),
            "period_days": b.period_days,
            "critical_count": b.critical_count,
            "actively_exploited_count": b.actively_exploited_count,
        }
        for b in _reports.values()
    ]


@app.get("/reports/{report_id}", response_model=ThreatBrief)
async def get_report(report_id: str):
    brief = _reports.get(report_id)
    if not brief:
        raise HTTPException(status_code=404, detail="Report not found")
    return brief


@app.get("/health")
async def health():
    return {"status": "ok"}
```

---

## 9. Build Order (Compressed — 4 hrs)

### Hour 1: Foundation
- [ ] `models.py` — write all Pydantic models first
- [ ] `config.py` + `.env`
- [ ] `tools/nvd.py` — test manually: `asyncio.run(fetch_recent_cves(days=3))`
- [ ] `tools/cisa.py` — test: `asyncio.run(load_kev_catalog())` should return a set of ~1000 CVE IDs

### Hour 2: RAG + Ingest
- [ ] `tools/rag.py` — `ingest_cves` + `search_similar_historical`
- [ ] `ingest.py` — run it: `python ingest.py`
- [ ] Validate RAG: manually call `search_similar_historical("remote code execution via buffer overflow")` and inspect results

### Hour 3: Agent + News
- [ ] `tools/news.py` — test with `scrape_news_context("CVE-2024")`, verify at least one RSS feed returns results
- [ ] `trace.py` — the Rich table logger
- [ ] `agent.py` — full tool-calling loop; test with `asyncio.run(run_intel_agent(days=3))`
- [ ] Debug tool dispatch until agent completes a full run

### Hour 4: API + Demo Polish
- [ ] `main.py` — FastAPI routes
- [ ] `uvicorn main:app --reload` — verify endpoints in browser
- [ ] Write `demo.sh`:

```bash
#!/usr/bin/env bash
set -e
echo "=== Seeding ChromaDB (skip if already done) ==="
python ingest.py

echo "=== Running 7-day HIGH+ brief ==="
curl -s -X POST "http://localhost:8000/run-intel-brief?days=7&min_severity=HIGH" \
  | python -m json.tool

echo "=== Listing all reports ==="
curl -s http://localhost:8000/reports | python -m json.tool
```

---

## 10. Requirements (`requirements.txt`)

```
anthropic>=0.30.0
fastapi>=0.111.0
uvicorn[standard]>=0.29.0
httpx>=0.27.0
feedparser>=6.0.11
chromadb>=0.5.0
sentence-transformers>=3.0.0
pydantic>=2.7.0
pydantic-settings>=2.3.0
rich>=13.7.0
```

Install:
```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

---

## 11. NVD Rate Limiting

| State | Limit |
|-------|-------|
| No API key | 5 requests / 30 seconds |
| Free API key | 50 requests / 30 seconds |

Get a free key at `nvd.nist.gov/developers/request-an-api-key`. Set `NVD_API_KEY` in `.env`. The client in `nvd.py` sends the key header automatically when set.

If you hit a 403 or 503, add a `Retry-After` handler:

```python
import time

async def fetch_with_retry(client, url, **kwargs):
    for attempt in range(3):
        resp = await client.get(url, **kwargs)
        if resp.status_code == 429:
            wait = int(resp.headers.get("Retry-After", 30))
            time.sleep(wait)
            continue
        resp.raise_for_status()
        return resp
    raise RuntimeError("NVD rate limit exceeded after retries")
```

---

## 12. Key Interview Talking Points

**"Why ChromaDB here instead of Pinecone or pgvector?"**
> "For a local demo with no external infrastructure, ChromaDB runs in-process with zero setup. In production I'd evaluate pgvector if we're already on Postgres — no new service to operate — or Pinecone if we need managed SLAs at scale. The embedding logic and query interface are identical; swapping the backend is a one-line config change."

**"How does your RAG improve the brief?"**
> "Historical CVE data is dense and pattern-rich. When a new RCE vulnerability comes in, a semantic search over past CVEs surfaces how analogous attack vectors were mitigated — buffer overflow mitigations, patch cadences, affected vendor response times. That context goes into the brief alongside the raw CVSS score and makes the recommended actions more actionable than generic advice."

**"What's the biggest failure mode in this pipeline?"**
> "NVD data completeness. CVSS scores and CPE product mappings can lag behind publication by days. The brief could understate severity for brand-new CVEs. The CISA KEV check is the real signal for immediate action — a CVE doesn't need a perfect CVSS score to be dangerous if it's already being exploited. That's why I prioritize the KEV flag over score alone in the agent's system prompt."

**"How would you take this to production?"**
> "Replace the in-memory report store with Postgres. Add a scheduled Lambda or cron job that runs the brief daily and pushes results to a Slack channel or SIEM. Add LLM eval scoring — run a judge prompt on each brief to measure completeness and accuracy, track that score over time in Langfuse. Add hybrid retrieval to the ChromaDB search so part numbers and CVE IDs get exact-match treatment alongside semantic search."
