# Blue Origin Sr. Software Engineer — Full Interview Study Guide

**Role R58232 | Enterprise Technology | Agentic AI**
**Date created: 2026-04-30**

## Topics

- Agent orchestration patterns (supervisor/worker, swarm, plan-and-execute, ReAct, hierarchical)
- Agent frameworks deep dive (e.g., LangGraph, Anthropic native tool use, CrewAI / AutoGen awareness)
- RAG (baseline failure modes → hybrid retrieval, rerank, HyDE, compression, GraphRAG; vector DB tradeoffs)
- Human-in-the-loop (approval gates, escalation, confidence routing, auditing)
- LLM observability & evals (metrics, Langfuse / Phoenix–style tooling)
- Prompt engineering (CoT, few-shot, structured output, caching, budgets)
- System design tied to ERP / supply chain (agentic SCM, realtime inventory/event models, planner + LLM advisor pattern)
- Domain: inventory formulas (EOQ, ROP, safety stock), MRP/BOM concepts, ERP platform touchpoints
- Algorithms without AI assistance (patterns + target problem set; Python idioms)
- AWS for agent pipelines (Lambda, queues, Kafka/MSK, DynamoDB checkpoints, Bedrock, Step Functions)
- Behavioral stories (STAR) and AI proficiency demo prep
- Company alignment: narrative on human access to space, questions for them

## Projects

- **Hands-on builds (Part 8):** supply chain agent; inventory anomaly detector; multi-agent RAG; HITL approval workflow; LangGraph-style state-machine agent.
- **Whiteboard scenarios:** end-to-end agentic supply-chain system (CDC, specialists, validation, HITL, write-back); realtime inventory with events/CQRS; production planning where the LLM advises but MRP stays authoritative.

---

## Study Plan Overview

| Week | Focus | Daily Time |
|------|-------|------------|
| Week 1 | Agentic AI systems deep dive + Algo warm-up | 2–3 hrs |
| Week 2 | System design practice + ERP domain | 2–3 hrs |
| Week 3 | Behavioral stories + AI proficiency demo | 1–2 hrs |
| Final 2 days | Mock interviews + written summary | Full run-throughs |

---

## Part 1: Agentic AI Systems (Highest Priority)

This is the core of the role. The goal is to sharpen vocabulary, learn tradeoffs cold, and be able to design production systems on a whiteboard.

### 1.1 Agent Orchestration Patterns

Know these five patterns well enough to compare them in conversation.

#### Supervisor / Worker

- Central orchestrator receives every message, classifies intent, routes to specialist sub-agent, gets result back
- **Accuracy:** ~94% routing accuracy
- **Latency:** ~9s (multi-domain), ~4s (single domain)
- **Use when:** Accuracy is more important than speed; domain boundaries are fuzzy; you need a centralized audit trail (financial, compliance, aerospace)
- **Failure mode:** Single point of failure is the supervisor; bottleneck under load

#### Swarm

- Agents hand off directly to each other via `Command` objects; no central coordinator
- **Accuracy:** ~91%
- **Latency:** ~5s (multi-domain) — 33% faster than supervisor
- **Use when:** Latency is the binding constraint and domain boundaries are well-defined
- **Failure mode:** Harder to audit; requires each agent to know exactly when to hand off

#### Plan-and-Execute

- Agent creates a full action plan upfront, then executes step by step
- **Use when:** Task structure is predictable (structured ETL, multi-step data processing)
- **Failure mode:** Brittle when something unexpected happens mid-execution; plan can't adapt

#### ReAct (Reasoning + Acting)

- Iterates: Thought → Action → Observation → Thought → ... → Final Answer
- **Use when:** Task structure is unknown, edge cases are likely, robustness matters
- **Failure mode:** Token costs scale fast; can loop indefinitely without a step-count guard

#### Hierarchical

- Multi-level delegation: Manager agent → Supervisor agents → Worker agents
- **Use when:** Problem space naturally decomposes into a management hierarchy
- **Failure mode:** Latency accumulates at each level; token explosion risk

**Interview answer pattern:** Always lead with requirements, not framework names. "For a compliance-sensitive procurement workflow, I'd use supervisor because the 3% accuracy tradeoff between supervisor and swarm isn't worth the audit risk. For a customer-facing chat agent where sub-10s response is the SLA, I'd instrument swarm after I have data showing supervisor latency is the bottleneck."

---

### 1.2 Agent Frameworks — Pick Two to Know Deeply

| Framework | Core abstraction | Strengths | Best for |
|-----------|-----------------|-----------|----------|
| **LangGraph** | Graph state machine (nodes + edges) | Explicit control flow, debuggable, LangChain ecosystem | Complex branching, multi-step reasoning |
| **CrewAI** | Roles + tasks (team metaphor) | Intuitive, role-based coordination | Multi-agent teams with specialized roles |
| **AutoGen** | Conversation patterns | Agent negotiation, built-in HITL | Iterative reasoning, scientific pipelines |
| **LlamaIndex Workflows** | Router + retrieval-first | Factuality, citations, RAG pipelines | Contract analysis, document search |
| **Anthropic SDK (native tool use)** | Direct tool calling | Full control, no framework overhead | Custom orchestration, compliance systems |

**Recommendation:** Know Anthropic SDK natively (you already use it) + LangGraph conceptually. Be able to say: "I've built production agents using Anthropic's tool use API directly, and I'd evaluate LangGraph for more complex state machine requirements."

---

### 1.3 RAG Architecture

Likely to come up given the document-heavy nature of ERP/supply chain.

#### Naive RAG (baseline)

Query → embed → vector similarity search → LLM generates answer

**Failure modes:**
- Query phrasing doesn't match document phrasing (paraphrase mismatch)
- Semantic search misses exact identifiers (part numbers, PO IDs, SKUs)
- Stale embeddings after document updates
- 20–30% retrieval failure rate on real corpora

#### Advanced RAG — layers to add in order of ROI

**1. Hybrid Retrieval (semantic + lexical BM25)**
- Combines vector search with keyword/full-text search via Reciprocal Rank Fusion
- Critical for aerospace/ERP: part numbers, drawing numbers, work order IDs won't match semantically
- Add this first — highest ROI, lowest complexity

**2. Cross-Encoder Re-ranking**
- Post-retrieval: retrieve top-50, re-rank to top-5 using a cross-encoder (scores query-doc pairs jointly)
- Reduces retrieval failure by up to 67%
- Cost: one model call per retrieved doc

**3. HyDE (Hypothetical Document Embeddings)**
- Generate a hypothetical answer to the query → embed that → use it to retrieve
- Bridges gap between user phrasing and document language
- Boosts recall 15–25%; costs one extra LLM call

**4. Contextual Compression**
- Post-retrieval: strip irrelevant passages, keep only the relevant excerpt
- Reduces context noise → fewer hallucinations
- Use when documents are long (specs, procurement contracts)

**5. GraphRAG**
- Model documents as entity relationship graphs
- Enables multi-hop reasoning: "Which supplier provides a component used in both Vehicle A and B?"
- High setup cost; use only when cross-document reasoning is required

#### Vector DB selection

| Need | Pick |
|------|------|
| Turnkey managed, enterprise SLA | Pinecone |
| OSS + knowledge graph queries | Weaviate |
| GPU acceleration, billions of vectors | Milvus |
| Complex metadata filtering | Qdrant |
| Fast prototype, small scale | Chroma |
| Already on Postgres, add vector search | pgvector |

---

### 1.4 Human-in-the-Loop (HITL) Patterns

In aerospace, autonomous AI writing purchase orders or modifying production schedules needs safeguards.

**Pattern 1: Approval Gate**
- Agent proposes action → checkpoint state to durable storage → pause → route to human queue → resume on approval
- Infrastructure: Redis or DB for checkpoints, Kafka/SQS for approval queue, WebSocket for real-time notification
- Use for: PO creation over threshold, inventory write-offs, supplier deactivation

**Pattern 2: Escalation Ladder**
- Agent handles routine autonomously → escalates edge cases based on confidence score + risk score
- Result: 90%+ of requests need no human; humans focus on high-stakes decisions

**Pattern 3: Confidence-Based Routing**
- Calculate aggregated confidence (retrieval quality + model probability + tool success)
- If confidence < threshold → human review queue
- Requires calibration: find threshold where false-positive escalations don't swamp humans

**Pattern 4: Collaborative Drafting**
- Agent drafts → human edits → edits feed back as training signal
- Active learning: each human correction improves the model; escalation volume decreases over time

**Pattern 5: Audit Trail with Lazy Review**
- Agent operates fully autonomously → every decision logged with reasoning trace
- Humans review samples or anomalies asynchronously
- Use for low-blast-radius decisions; required for compliance regardless of pattern

**Interview insight:** "HITL is a design requirement, not a feature. The question isn't whether to include it — it's which decisions pause and which continue, and how you manage durable state for resumption."

---

### 1.5 LLM Observability

**Metrics to track:**
- Operational: latency (p50/p95/p99), tokens per request, cost per request, error rate
- Quality: retrieval accuracy, answer correctness (via evals), hallucination rate, tool call success rate
- Safety: escalation rate, confidence score distribution, audit coverage
- Business: task completion rate, user satisfaction, agent vs human cost comparison

**Tools:**

| Tool | Best for | Lock-in |
|------|----------|---------|
| LangSmith | LangChain teams, quick setup | High (LangChain-only) |
| Arize Phoenix | OSS, RAG-heavy, OpenTelemetry | Low |
| Weights & Biases (Weave) | Teams already on W&B for ML | Medium |
| Langfuse | Open-source, self-hosted option | None |

---

### 1.6 Prompt Engineering — Techniques to Demonstrate

- **Chain of Thought (CoT):** "Think step by step" — improves reasoning accuracy on complex tasks
- **Few-shot prompting:** Include 2–3 examples in the prompt; dramatically improves format consistency
- **Structured output:** Use JSON schema or tool definitions to get reliable structured responses
- **System prompt design:** Persona + constraints + output format + examples → reliable behavior
- **Context management:** Summarize long conversation history before hitting context limits
- **Temperature tuning:** Low (0.0–0.3) for factual/structured tasks; higher (0.7+) for creative/varied outputs
- **Token budgeting:** Prompt caching for shared system prompts; truncation strategies for history

---

## Part 2: System Design

### 2.1 Agentic Supply Chain System (Most Likely Scenario)

```
[ERP / Data Sources]
SAP/Oracle/Dynamics → CDC events → Kafka/SQS
                                         |
                    ┌────────────────────┼────────────────────┐
                    ↓                    ↓                     ↓
             [Structured DB]     [Vector DB]           [Feature Store]
             (inventory,         (specs, SOPs,          (demand signals,
              orders, BOMs)       supplier history)      rolling metrics)
                    |                    |                     |
                    └────────────────────┼─────────────────────┘
                                         ↓
                          [Supervisor Agent (LLM)]
                          - Classifies intent
                          - Routes to specialist
                                         |
              ┌──────────────────────────┼──────────────────────────┐
              ↓                          ↓                           ↓
    [Inventory Agent]        [Procurement Agent]        [Planning Agent]
    - query_inventory()      - evaluate_suppliers()     - check_capacity()
    - reserve_stock()        - create_draft_po()        - reschedule_order()
    - flag_shortage()        - check_lead_times()       - run_mrp_explosion()
              |                          |                           |
              └──────────────────────────┼──────────────────────────┘
                                         ↓
                          [Tool Validation Layer]
                          - Schema validation
                          - Business rule checks
                          - Authorization checks
                                         ↓
                    ┌─────────────────────────────────┐
                    ↓                                  ↓
         [Autonomous execution]            [HITL approval queue]
         (routine, high confidence)        (novel, low confidence,
                    ↓                       high-value actions)
                    ↓                                  ↓
                    └──────────────────────────────────┘
                                         ↓
                          [ERP Write-back API]
                          [Audit Log + Trace Store]
```

**Design decisions to discuss:**
- Why CDC instead of batch ETL: real-time inventory accuracy matters for launch schedules
- Why supervisor pattern: procurement decisions have compliance requirements, audit trail is non-negotiable
- How you handle the cold start problem: new supplier → use industry benchmarks; new part → transfer learning from similar category
- What "appropriate human-in-the-loop safeguards" means: confidence thresholds, dollar thresholds, blast-radius classification

### 2.2 Real-Time Inventory Tracking System

Key design choices:

- **Event sourcing:** Every inventory mutation is an immutable event (received, consumed, damaged, transferred). Current state = projection of all events. Enables auditability, point-in-time queries, and replay.
- **CQRS:** Separate write model (events) from read model (materialized views optimized for queries). Inventory dashboard queries read model; mutations go through the event store.
- **Sharding strategy:** Shard by facility. Facility-level isolation reduces cross-region contention.
- **Eventual consistency handling:** Use optimistic locking on reservations; compensating transactions when reservations fail.
- **Real-time visibility:** Kafka → stream processor (Flink/Spark Streaming) → materialized view → WebSocket push to UI

### 2.3 Production Planning with LLM Reasoning

Key point: **LLM is the advisor, not the decision engine.** The deterministic MRP solver is the source of truth.

```
[MPS changes / demand signals]
         ↓
[MRP Engine] ← source of truth, deterministic
         ↓
[Planned orders, exceptions]
         ↓
[LLM Analysis Layer]
- "Explain why these 12 parts are on the critical path"
- "What's the risk if Supplier X delivers 2 weeks late?"
- "Summarize the top 5 scheduling conflicts this week"
         ↓
[Planner UI with AI-generated recommendations]
         ↓
[Human decision → back to MRP Engine]
```

This framing shows mature judgment: AI augments human planners, it doesn't replace the planning engine.

---

## Part 3: ERP / Supply Chain Domain Knowledge

You don't need to be an ERP consultant. You need enough vocabulary to design systems that sit on top of these domains.

### 3.1 Must-Know Formulas

**EOQ (Economic Order Quantity):**

```
EOQ = √(2 × D × S / H)

D = annual demand units
S = cost per order (admin, shipping, setup)
H = annual holding cost per unit (storage, capital, obsolescence)
```

**Reorder Point:**

```
ROP = (Average Daily Demand × Lead Time Days) + Safety Stock
```

**Safety Stock:**

```
SS = Z × σ_d × √LT

Z = service level factor (1.65 = 95%, 2.33 = 99%)
σ_d = std dev of daily demand
LT = lead time in days

Full formula (demand + lead time variability):
SS = Z × √(LT × σ_d² + D_avg² × σ_LT²)
```

**Net Requirements (MRP core):**

```
Net Requirement = Gross Requirement - On-Hand Inventory - Scheduled Receipts + Safety Stock
```

### 3.2 Key Concepts

**Bill of Materials (BOM):** Hierarchical breakdown of what a finished good requires. Multi-level BOM explosion is the core algorithm of MRP — depth-first traversal computing aggregate material requirements at each level.

**Lead Time Offsetting:** If a component has a 3-week lead time and assembly starts week 5, the purchase order must be placed in week 2. MRP backward-schedules from the MPS due date through all levels.

**MPS (Master Production Schedule):** Time-phased plan specifying what to produce and when. Everything downstream (MRP, capacity planning, purchasing) is driven by the MPS.

**Bullwhip Effect:** Small demand variation at the customer end causes increasingly larger swings upstream. Caused by information asymmetry, order batching, and safety stock stacking. Mitigation: share point-of-sale data upstream, implement VMI, shorten lead times.

**DDMRP vs Classic MRP:** Classic MRP is push-based (forecast pushes materials through the chain). DDMRP is pull-based — hold inventory buffers at strategic "decoupling points," replenish only when actual demand signals occur. More resilient to forecast errors.

**ABC Analysis:** A-items (70-80% of value, 10-15% of items) get tight controls and frequent counting. C-items (5-10% of value, 50-70% of items) get minimal controls. In aerospace, criticality (no substitutes = must-have) often overrides pure value classification.

### 3.3 How This Maps to AI Systems

- Inventory data is messy. ERP records have gaps, duplicate suppliers, inconsistent units. You need a validation and normalization layer before any ML model sees it.
- Real-time matters. A stockout discovered at weekly batch processing isn't good enough on a rocket production line. Design for CDC + streaming.
- Explainability is mandatory. When an AI agent recommends a purchase order, planners need to see the reasoning: forecast used, safety stock formula, supplier score. SHAP values or structured rationale output, not a black box.
- The cold start problem is real. New SKU = no demand history. Transfer learning from similar categories or rule-based fallback.

### 3.4 ERP Platforms Overview

| Platform | Extension approach | AI integration |
|----------|-------------------|----------------|
| **SAP** | ABAP, Z-tables, SAP Cloud Platform REST APIs | SAP Analytics Cloud, Python via SAP Data Intelligence |
| **Oracle ERP** | PL/SQL, Oracle Integration Cloud, REST/SOAP | Oracle ML (OML), custom Python via APIs |
| **Microsoft Dynamics 365** | C#/.NET SDK, Power Apps, Power Automate | Copilot Studio, Azure OpenAI, Synapse ML |

Common integration pattern:
```
ERP System → Middleware (MuleSoft/Boomi) → Data Lake (Snowflake/Synapse) → ML Platform → ERP Write-back
```

---

## Part 4: Algorithms & Data Structures

Blue Origin explicitly tests coding **without AI**. Practice these until you can write correct solutions in 20 minutes.

### 4.1 Core Patterns

**Sliding Window:**

```python
def max_subarray_sum(nums, k):
    window_sum = sum(nums[:k])
    max_sum = window_sum
    for i in range(k, len(nums)):
        window_sum += nums[i] - nums[i - k]
        max_sum = max(max_sum, window_sum)
    return max_sum
```

**Two Pointers:**

```python
def two_sum_sorted(nums, target):
    l, r = 0, len(nums) - 1
    while l < r:
        s = nums[l] + nums[r]
        if s == target: return [l, r]
        elif s < target: l += 1
        else: r -= 1
```

**BFS:**

```python
from collections import deque

def bfs(graph, start):
    visited, queue = {start}, deque([start])
    while queue:
        node = queue.popleft()
        for neighbor in graph[node]:
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append(neighbor)
```

**DFS:**

```python
def dfs(graph, node, visited=None):
    if visited is None:
        visited = set()
    visited.add(node)
    for neighbor in graph[node]:
        if neighbor not in visited:
            dfs(graph, neighbor, visited)
    return visited
```

**Heap:**

```python
import heapq
# Min-heap by default. For max-heap, negate values.
heap = []
heapq.heappush(heap, (priority, value))
priority, value = heapq.heappop(heap)
```

**Dynamic Programming:**

```python
def coin_change(coins, amount):
    dp = [float('inf')] * (amount + 1)
    dp[0] = 0
    for i in range(1, amount + 1):
        for coin in coins:
            if coin <= i:
                dp[i] = min(dp[i], dp[i - coin] + 1)
    return dp[amount] if dp[amount] != float('inf') else -1
```

### 4.2 Target LeetCode Problem List

Work these in order. Time yourself to 25 minutes max. If you can't solve it, read the pattern — then resolve from scratch 24 hours later.

| # | Problem | Pattern | Priority |
|---|---------|---------|----------|
| 1 | Two Sum | HashMap | Must-know |
| 15 | 3Sum | Two pointers | Must-know |
| 3 | Longest Substring Without Repeating Chars | Sliding window | Must-know |
| 76 | Minimum Window Substring | Sliding window | High |
| 200 | Number of Islands | BFS/DFS | Must-know |
| 102 | Binary Tree Level Order Traversal | BFS | Must-know |
| 207 | Course Schedule | Topological sort / DFS cycle detection | High |
| 322 | Coin Change | DP | Must-know |
| 1143 | Longest Common Subsequence | DP | High |
| 23 | Merge K Sorted Lists | Heap | High |
| 347 | Top K Frequent Elements | Heap / bucket sort | High |
| 146 | LRU Cache | HashMap + doubly linked list | High |
| 42 | Trapping Rain Water | Two pointers | Medium |
| 139 | Word Break | DP / BFS | Medium |
| 127 | Word Ladder | BFS | Medium |

### 4.3 Python Vocabulary to Know Cold

```python
from collections import defaultdict, Counter, deque, OrderedDict
import heapq
import bisect          # bisect_left, bisect_right for binary search
from functools import lru_cache  # memoization decorator

# Patterns to have automatic:
# - sorted() with key=lambda
# - min/max with key=
# - zip(), enumerate()
# - list comprehensions, generator expressions
# - itertools.combinations, itertools.permutations
```

---

## Part 5: AWS / Cloud Architecture

### 5.1 Core Services for This Role

| Service | Use case |
|---------|---------|
| **Lambda** | Serverless agent invocations, event-driven processing |
| **ECS / EKS** | Containerized agent workers, model serving |
| **SQS / SNS** | Async messaging, decoupling agents, HITL notification queues |
| **MSK (Managed Kafka)** | Event streaming from ERP systems, CDC pipelines |
| **RDS / Aurora** | Relational data (inventory, orders, BOMs) |
| **DynamoDB** | Agent state checkpoints (key-value, fast reads) |
| **S3** | Document storage for RAG source docs |
| **OpenSearch** | Full-text + vector search (hybrid retrieval) |
| **Bedrock** | Managed foundation models (LLMs, embeddings) |
| **SageMaker** | Custom ML model training and inference |
| **CloudWatch** | Metrics, logs, alarms for agent observability |
| **Step Functions** | Long-running agentic workflows with durable state |
| **EventBridge** | Event routing between services |

### 5.2 Key Architecture Patterns

**Event-driven agent pipeline:**

```
ERP Change Event → EventBridge → SQS → Lambda (agent invocation)
                                              ↓
                                       DynamoDB (checkpoint)
                                              ↓
                                       Bedrock / API (LLM)
                                              ↓
                              SNS (approval notification) or direct ERP write
```

**Durable agent state with Step Functions:**
- Use when agent workflows span minutes to days (procurement approval cycles)
- Step Functions handles wait states, retries, and parallel branches natively
- Each task in the state machine = one agent action; state serialized between steps

**Cost controls for agentic systems:**
- Token budget per agent invocation (fail-safe if LLM loop gets stuck)
- SQS dead-letter queue for failed agent invocations
- CloudWatch alarms on token usage spikes
- Lambda reserved concurrency to prevent runaway cost

---

## Part 6: Behavioral Question Bank

Use STAR format: **Situation** → **Task** → **Action** → **Result**

Aim for 2–3 minutes per answer. Write your stories out before the interview; practice them out loud.

---

### "Describe a time you took the lead on a project."

*Probing: Do you self-direct? Can you own a technical direction end-to-end?*

**Story angle:** Designing and building `dann-of-thursday` from scratch — you saw the problem (fragmented AI tooling), chose the architecture (FastAPI + async PTY + MCP + Claude), made the key design calls (session persistence across reconnects, async executor pattern for PTY reads, fallback from CLI to SDK for prompt builder).

- **S:** [Your specific context — project, pain point, stakes]
- **T:** No one assigned this. You identified it, scoped it, and took ownership.
- **A:** Specific decisions and why. The WebSocket session persistence decision (keep sessions alive across React StrictMode double-mount) is a good detail — shows you thought about production behavior, not just the happy path.
- **R:** What it enables. Metrics if you have them. What you'd do differently.

---

### "What did you do to motivate a group or encourage collaboration?"

*Probing: Do you lift the people around you? Leadership without authority.*

Think of a time you:
- Introduced an AI tool or workflow your team adopted
- Ran a tech talk or demo that changed how people worked
- Unblocked another engineer who was stuck
- Wrote documentation that reduced onboarding friction
- Advocated for a design approach that consensus initially resisted

Key structure: show you understood what was blocking motivation (ambiguity? lack of ownership? skill gap?) and addressed the root cause specifically.

---

### "How have you leveraged data to develop a strategy?"

*Probing: You don't make decisions based on gut. You measure, form a hypothesis, act.*

Strong structure:
1. What question were you trying to answer?
2. What data did you collect and how?
3. What did the data show — be specific, use numbers?
4. What strategy did you pursue as a result?
5. Did it work? What did the outcome data look like?

Avoid vague claims like "we looked at the metrics and decided to improve performance." Concrete is everything here.

---

### "When have you taken a risk, made a mistake, or failed? How did you respond?"

*Probing: Self-awareness, intellectual honesty, growth mindset.*

Rules for a great answer:
- Pick an actual failure, not a thinly veiled success story ("I worked too hard")
- Don't blame others or circumstances
- Spend 40% on what happened, 60% on what you changed
- Show the lesson durably changed your behavior — not just "I was more careful after that"

Good failure categories: a technical architecture decision you had to roll back, a deploy that broke production, a design you shipped that needed significant rework, a deadline you missed.

---

### "Why Blue Origin? Why this team?"

*This is not a formality. They mean it.*

Strong elements to include:
1. The specific technical problem (AI systems for rocket manufacturing supply chain — not generic AI)
2. The stakes (a missing part doesn't just delay a project; it can affect a launch)
3. Your personal connection to space exploration as an engineering challenge
4. Why now is the right time — the company is at an inflection point; New Glenn flying, lunar ambitions

Avoid: "I've always been interested in space" as the whole answer. Connect your technical background to the specific work they're doing.

---

### Additional Practice Questions

- Describe a time you had to make a decision with incomplete information.
- Tell me about a time you disagreed with a technical decision and how you handled it.
- Describe a time you had to learn a new technology quickly under pressure.
- Tell me about a system you built that you're most proud of and why.
- Describe a time you had to balance technical debt against delivering features.
- Tell me about a time you received feedback that changed how you work.
- Describe a complex system you debugged. Walk me through your process.
- How do you decide when a solution is "good enough" vs needs more work?

---

## Part 7: AI Proficiency Demo Prep

### 7.1 Setup Before the Interview

- VS Code with Claude Code extension OR Cursor — use what you know best
- Python environment: `pip install anthropic langchain` ready to go
- A blank project directory you can code in live
- At least one prior agentic project you can explain and walk through in depth

### 7.2 Live Demo Flow (10 min)

Practice this until it's natural:

1. **Open VS Code.** Have a blank Python file ready.
2. **Explain your default workflow:** "I typically start by letting Claude help me understand the shape of the problem — I'll ask it to enumerate the key design decisions and failure modes before writing any code."
3. **Show iterative prompting:** Don't accept the first output. Refine it. "I noticed the first version didn't handle the case where the tool returns an error — let me add that constraint to the prompt."
4. **Show validation mindset:** "Before accepting this code, I'd verify the tool schema matches the actual API contract and add a test for the error path."
5. **Show limits awareness:** "I would NOT let AI generate authentication logic — that's security-critical code that needs human review and explicit test coverage."

### 7.3 Tool-Calling Agent Skeleton

Memorize this pattern. Practice building variations in under 15 minutes.

```python
import anthropic
import json
from typing import Any

client = anthropic.Anthropic()

tools = [
    {
        "name": "query_inventory",
        "description": "Query current stock level for a part at a facility. Returns quantity on-hand and reserved.",
        "input_schema": {
            "type": "object",
            "properties": {
                "part_id": {"type": "string", "description": "Part number (e.g. P-00123)"},
                "facility_id": {"type": "string", "description": "Facility code (e.g. KSC, VAB)"}
            },
            "required": ["part_id"]
        }
    },
    {
        "name": "create_purchase_order",
        "description": "Draft a purchase order for a part. Returns PO draft ID for human approval.",
        "input_schema": {
            "type": "object",
            "properties": {
                "part_id": {"type": "string"},
                "supplier_id": {"type": "string"},
                "quantity": {"type": "number"},
                "required_by_date": {"type": "string", "description": "ISO 8601 date"}
            },
            "required": ["part_id", "supplier_id", "quantity", "required_by_date"]
        }
    }
]


def handle_tool_call(name: str, inputs: dict) -> Any:
    if name == "query_inventory":
        return {"part_id": inputs["part_id"], "on_hand": 47, "reserved": 12, "available": 35}
    elif name == "create_purchase_order":
        return {"po_draft_id": "PO-DRAFT-9821", "status": "pending_approval"}
    raise ValueError(f"Unknown tool: {name}")


def run_agent(user_message: str, max_steps: int = 10) -> str:
    messages = [{"role": "user", "content": user_message}]

    for step in range(max_steps):
        response = client.messages.create(
            model="claude-opus-4-7",
            max_tokens=1024,
            tools=tools,
            messages=messages,
            system=(
                "You are a supply chain agent. Always check inventory before creating purchase orders. "
                "Draft POs for human approval — never claim an order is placed."
            )
        )

        if response.stop_reason == "end_turn":
            return response.content[0].text

        tool_results = []
        for block in response.content:
            if block.type == "tool_use":
                result = handle_tool_call(block.name, block.input)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(result)
                })

        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content": tool_results})

    return "Max steps reached — escalating to human review."


if __name__ == "__main__":
    result = run_agent(
        "We need 50 units of part P-00123 for the New Glenn fairing assembly by 2026-05-15."
    )
    print(result)
```

**Key points to verbalize when demoing:**
- `max_steps` guard prevents runaway loops
- System prompt explicitly constrains the agent (check before ordering; draft only)
- Tool descriptions are precise and include edge cases
- Tool results include enough context for the LLM to reason about next steps
- Human approval is built into the tool contract itself

### 7.4 System Design with AI (30 min)

Practice using AI as a thinking partner, not just a code writer:

1. Paste the problem statement into Claude: "What are the 5 most important architectural decisions for this system, and what are the tradeoffs for each?"
2. Critique the output out loud: "It didn't mention the consistency model for inventory — that's actually the hardest part here."
3. Ask Claude to generate a data model: refine it publicly, explaining what you'd change and why
4. Ask Claude to identify failure modes: use its list as a starting point, add what it missed

This shows you can use AI as a collaborator, not just a code generator — and you're doing the real engineering thinking.

### 7.5 Reflection Questions — Prepare Answers

- "What are the limitations of using AI in this design?"
  - Hallucination in tool selection: agents can invoke the wrong tool with plausible-sounding arguments
  - Latency: multi-step loops add 2–10 seconds per hop
  - Cost unpredictability: unbounded loops can run up token costs — implement max-steps guardrails
  - Auditability: LLM reasoning is probabilistic — every production agent needs a full trace log for compliance
  - Context window limits: long-running agents can lose early context — use summarization or structured memory

- "When would you NOT use an LLM agent?"
  - Real-time control systems (deterministic behavior required)
  - Security-critical paths (authentication, cryptography)
  - Tasks with sub-100ms latency requirements
  - Anywhere the cost of a wrong answer is catastrophic and unrecoverable

---

## Part 8: Projects to Build for Prep

Ordered by impact-to-effort ratio. Each exercises something you'll be evaluated on.

### Project 1: Supply Chain Agent ⭐ Highest impact (1–2 days)

Build a minimal but working supply chain agent:
- Tools: `check_inventory`, `get_demand_forecast`, `evaluate_suppliers`, `draft_purchase_order`
- Confidence-based routing: if forecast confidence < threshold, flag for human review
- Structured logging of every agent step with reasoning trace
- CLI interface to interact with it

**Extension:** Add a vector store (Chroma or pgvector) containing fake supplier specs and part documentation. Have the agent do RAG lookup before making procurement recommendations. Now you have a RAG + tool-use agent.

---

### Project 2: Inventory Anomaly Detector (1 day)

- Generate fake time-series inventory data (`faker` + sinusoidal demand + random shocks)
- Build a simple statistical model (or LSTM) that detects demand anomalies
- API endpoint: accepts current inventory state, returns `normal / anomaly + confidence + explanation`
- LLM integration: when anomaly detected, generate a natural language explanation of what's unusual

---

### Project 3: Multi-Agent RAG System (2–3 days)

Two-agent pipeline:
- **Researcher agent:** Takes a question, does RAG over a document store (use any technical domain docs)
- **Analyst agent:** Takes researcher's findings, synthesizes an answer, cites sources

Add:
- LangSmith or Langfuse tracing
- Hybrid retrieval (semantic + BM25 keyword)
- Source attribution in responses

---

### Project 4: HITL Approval Workflow (1 day)

FastAPI service that:
- Accepts an "agent action proposal" (JSON: action type, parameters, confidence score)
- If confidence > 0.85 and action is not high-risk → auto-approve and execute
- Otherwise → create a pending approval record, return a review URL
- `POST /approvals/{id}/approve` or `/reject` → resume or abort
- Audit log of all decisions with timestamp, approver (or "auto"), confidence at time of decision

---

### Project 5: LangGraph State Machine Agent (1 day)

LangGraph graph with:
- Three specialist nodes: inventory check, supplier lookup, order creation
- Conditional edges: low-confidence inventory data → human review node
- Final summary node that writes a structured output

---

## Part 9: Written Summary — Human Access to Space

**Draft this week. Email to Recruiting Coordinator 24 hours before the interview.**

### Outline

**Paragraph 1 — The framing**
Blue Origin's mission is "millions of people living and working in space for the benefit of Earth." The key phrase is "for the benefit of Earth" — this is about Earth's long-term sustainability, not abandonment. The premise is that moving heavy industry and energy production off-planet allows Earth to recover. That framing matters because the engineering problem is tractable: it's a cost curve problem, not a physics impossibility.

**Paragraph 2 — Reusability as the economic unlock**
The cost-per-kilogram-to-orbit problem kept space access locked to governments for 60 years. Reusable vehicles change the unit economics the same way containerization changed global shipping. New Shepard demonstrated vertical propulsive landing at scale. New Glenn is operating. The curve is bending.

**Paragraph 3 — The O'Neill vision (Blue's actual north star)**
Jeff Bezos's specific vision traces to Gerard O'Neill's 1970s concept: large rotating habitats at Lagrange points, high-quality-of-life environments with solar energy, heavy industry moved off-planet. "Access to space" is the bootstrap step; the habitat vision is where it leads.

**Paragraph 4 — Your angle: AI as the enabling layer**
The work of building a spacefaring civilization isn't just propulsion — it's logistics, manufacturing, supply chain, resource planning, and operations at a scale no human team can manage manually. The same AI systems that Blue Origin's Enterprise Technology team is building to manage rocket part inventory and production planning are the direct predecessors of systems needed to operate off-planet industrial facilities. That connection between the work and the ultimate mission is genuine, not rhetorical.

**Paragraph 5 (optional) — Near-term milestones**
New Glenn's orbital cadence, Blue Ring in-space propulsion stage, lunar lander program. Shows current engagement beyond the website.

---

## Part 10: Questions to Ask

Pick 1–2 per interviewer based on their role.

**For the hiring manager:**
- "What does success look like at 6 months for this role? What would tell you the hire was the right one?"
- "What's the biggest technical risk on the roadmap right now?"
- "How do you balance the 'AI-first' mandate with the reliability requirements of a production planning system that feeds into launch schedules?"

**For tech leads:**
- "What does your agent orchestration stack look like today — are you using a specific framework or building bespoke?"
- "How do you handle the human-in-the-loop decisions for agents acting on ERP data? What's the escalation model?"
- "What's your evaluation strategy for agent quality — how do you know when a new model or prompt change is a regression?"

**For engineers:**
- "What does the day-to-day development cycle look like? How much time is exploration vs. building production systems?"
- "What's the hardest technical problem you've worked on here that didn't have an obvious solution?"

**For anyone:**
- "What do you wish you'd known before joining the team?"

---

## Pre-Interview Day Checklist

```
Written Summary
[ ] Draft written, reviewed, proofread
[ ] Emailed to Recruiting Coordinator 24 hours before

Technical Setup
[ ] VS Code / Cursor configured and tested
[ ] Python env with anthropic, langchain, fastapi installed
[ ] LeetCode warm-up: 2-3 mediums the morning of
[ ] Agent skeleton code reviewed and ready to reference

Behavioral Prep
[ ] 4 STAR stories written and rehearsed out loud
[ ] "Why Blue Origin?" answer timed at 90 seconds
[ ] Blue Origin Leadership Principles reviewed
[ ] 8-10 questions for interviewers ready

Mental Prep
[ ] Know your most impressive technical project cold — be ready to go deep on any part
[ ] Know the difference between what you've shipped in production vs. what you've explored
[ ] Know where your experience gaps are; have honest, prepared answers for those areas
```

---

## Key Differentiators Going In

Your strongest cards: hands-on Python + FastAPI, real agentic tooling (Anthropic SDK, MCP protocol, Claude CLI integration), async system design, and active production experience with exactly the stack this team is building on. Lean into specifics — depth on one real system you've shipped is more compelling than shallow coverage of everything. The AI proficiency section is your most differentiated interview segment; treat it as a showcase, not a test.
