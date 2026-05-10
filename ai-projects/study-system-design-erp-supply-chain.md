# Chapter 6: System Design — ERP and AI-Augmented Supply Chain

---

## Learning Objectives

By the end of this chapter, you should be able to:

1. Architect a complete AI-augmented supply chain management system from data sources to write-back.
2. Explain the design decisions that justify CDC over batch ETL, Kafka over SQS, and the supervisor orchestration pattern for procurement use cases.
3. Design a real-time inventory tracking system using event sourcing and CQRS.
4. Describe the role of an LLM advisory layer in a production planning system without conflating the LLM with the MRP engine.
5. Answer system design interview questions with specific tradeoff numbers and concrete technology choices.

---

## 6.1 Introduction

AI-augmented ERP systems occupy a distinctive position in software architecture: they must satisfy the accuracy and auditability requirements of financial and operational systems while incorporating the probabilistic, non-deterministic reasoning of language models. The design challenge is not "how do we add AI?" but "where does AI judgment add value that deterministic systems cannot provide, and how do we prevent it from corrupting the deterministic systems that need to stay as the source of truth?"

This chapter develops three complete system designs that span the most common interview scenarios for AI platform engineering roles in manufacturing and operations contexts.

---

## 6.2 Scenario 1 — Agentic Supply Chain Management System

**Problem statement:** Design an AI system that autonomously monitors inventory, evaluates suppliers, and creates purchase orders — with appropriate human oversight.

### 6.2.1 Full Architecture

**Figure 6.1 — Agentic Supply Chain System**

```
┌─────────────────────────────────────────────────────────────┐
│                       DATA SOURCES                          │
│  ERP (SAP/Oracle/Dynamics) ──CDC──► Kafka/MSK               │
│  Demand Forecasting Service ───────────────►                │
│  External Supplier APIs ───────────────────►                │
└──────────────────────────────┬──────────────────────────────┘
                               │ Event Stream
                               ▼
                    ┌──────────────────────┐
                    │    Kafka Topics       │
                    │  inventory.changes   │
                    │  demand.updates      │
                    │  supplier.alerts     │
                    └───────┬──────────────┘
                            │
          ┌─────────────────┼───────────────────┐
          ▼                 ▼                   ▼
  ┌──────────────┐ ┌──────────────┐ ┌──────────────────┐
  │  Structured  │ │  Vector DB   │ │  Feature Store   │
  │  PostgreSQL  │ │  ChromaDB /  │ │  Redis           │
  │  - parts     │ │  pgvector    │ │  - demand signals│
  │  - inventory │ │  - supplier  │ │  - rolling stats │
  │  - orders    │ │    docs      │ │  - confidence    │
  │  - BOM       │ │  - SOPs      │ └──────────────────┘
  └──────┬───────┘ └──────┬───────┘          │
         └────────────────┼──────────────────┘
                          │
                          ▼
               ┌──────────────────────┐
               │   Supervisor Agent   │
               │  - Classify events   │
               │  - Route to workers  │
               │  - Aggregate results │
               │  - Apply HITL rules  │
               └──────────┬───────────┘
                          │
        ┌─────────────────┼─────────────────┐
        ▼                 ▼                  ▼
┌──────────────┐ ┌──────────────────┐ ┌─────────────────┐
│  Inventory   │ │  Procurement     │ │  Planning       │
│  Agent       │ │  Agent           │ │  Agent          │
│  Tools:      │ │  Tools:          │ │  Tools:         │
│  query_stock │ │  eval_suppliers  │ │  check_capacity │
│  reserve     │ │  get_lead_times  │ │  get_mps        │
│  flag_short  │ │  draft_po        │ │  run_mrp_check  │
│  check_rop   │ │  check_budget    │ │  reschedule     │
└──────┬───────┘ └────────┬─────────┘ └────────┬────────┘
       └─────────────────┬┘───────────────────┘
                         │
                         ▼
              ┌──────────────────────┐
              │  Tool Validation     │
              │  - Schema validation │
              │  - Business rules    │
              │    (no PO without    │
              │    budget check)     │
              │  - Authorization     │
              └──────────┬───────────┘
                         │
              ┌──────────┴────────────┐
              ▼                       ▼
        Auto-Execute           HITL Queue
        (confidence ≥ 0.85,    (confidence < 0.85,
         value < $10k,          value ≥ $10k,
         routine action)        novel action)
              │                       │
              └──────────┬────────────┘
                         │
                         ▼
              ┌──────────────────────┐
              │  ERP Write-back API  │
              │  Audit Log           │
              │  Observability       │
              └──────────────────────┘
```

### 6.2.2 Key Design Decisions

**Why CDC instead of batch ETL?**

A stockout discovered at the next batch window — potentially hours after the inventory event — can halt a production line. Change Data Capture propagates inventory changes in sub-second latency. In a schedule-driven manufacturing environment, hours-old inventory data is operationally dangerous.

**Why Kafka between the ERP and the agents?**

Kafka decouples the ERP event rate from the agent processing rate. If the ERP fires 1,000 inventory change events during a shift transition, Kafka buffers them — agents work at their own pace without dropping events or hammering the ERP API. It also enables replay: if an agent fails mid-processing, it can restart from its last committed offset without data loss.

**Why supervisor pattern instead of swarm?**

Procurement decisions carry compliance requirements — every action must have a centralized audit trail. The supervisor is that central point. The three percent accuracy tradeoff versus swarm is acceptable given the compliance requirement and the financial blast radius of routing errors.

**How to handle the cold-start problem for new parts or suppliers?**

New part with no demand history: fall back to category-level safety stock averages. New supplier: use industry benchmark lead times until three or more completed orders establish a track record. Both cases escalate to human review until sufficient data is available.

**What does "appropriate human oversight" mean operationally?**

Confidence threshold plus blast radius classification:
- Auto-approve: confidence ≥ 0.85, value < $10k, routine action type
- Supervisor review: confidence ≥ 0.65 or value < $25k
- Manager review: confidence < 0.65, value ≥ $25k, or novel action type
- Every decision — auto or human — is written to the audit log

---

## 6.3 Scenario 2 — Real-Time Inventory Tracking

**Problem statement:** Design a system that provides real-time inventory visibility across multiple facilities.

### 6.3.1 Event Sourcing Architecture

**Figure 6.2 — Event Sourcing vs. Mutable State**

```
Traditional (mutable):              Event Sourcing (immutable):
─────────────────────               ───────────────────────────
UPDATE inventory                    INSERT event {
SET qty = qty - 5                     type: "consumption",
WHERE part_id = 'P-001'               part_id: "P-001",
                                      qty: 5,
→ Previous state is lost              facility: "KSC",
→ No audit trail                      timestamp: ...,
→ No replay capability                work_order: "WO-4821"
                                    }

                                    Current state = projection of all events
                                    Previous states are queryable by replay
```

**Why event sourcing for inventory?**

- **Complete audit trail:** Every inventory change is immutable and traceable to a specific work order, user, or system action.
- **Point-in-time queries:** "What was inventory at 2pm last Tuesday?" is a replay operation, not a backup restore.
- **Replay on failure:** A downstream consumer that crashes can restart from its last committed event offset.
- **Root cause analysis:** "How did we end up with negative inventory?" becomes a trace of the event sequence.

### 6.3.2 CQRS Pattern for Read/Write Separation

**Figure 6.3 — CQRS Applied to Inventory**

```
Write Side                          Read Side
──────────────                      ──────────────────────────
Inventory events (immutable)        Materialized views (denormalized)
Event store (append-only)           facility_inventory_view
Fast writes, no complex queries     part_shortage_view
                                    reorder_needed_view
                                    Fast reads for dashboards
                                    Optimized for query patterns
```

**Sharding strategy:** Shard the event store by `facility_id`. Facilities have independent operations and rarely require cross-facility atomic transactions — they are natural sharding boundaries.

### 6.3.3 Real-Time Dashboard Flow

**Figure 6.4 — Inventory Dashboard Data Flow**

```
Inventory Event
      │
      ▼
Kafka: inventory.events
      │
      ▼
Flink / Spark Streaming processor
  - Aggregates running totals per facility
  - Detects threshold breaches
  - Triggers shortage alerts
      │
      ▼
Redis (hot cache) ◄── dashboard queries
      │
      ▼
WebSocket push → browser UI updates in real time
```

### 6.3.4 Concurrency Handling

Optimistic locking for reservations:
```sql
UPDATE inventory
SET qty = qty - :reservation,
    version = version + 1
WHERE part_id = :part_id
  AND facility_id = :facility_id
  AND qty >= :reservation
  AND version = :expected_version
```

If `version` has changed (concurrent reservation), retry with a fresh read. If it cannot be satisfied after N retries, fail explicitly — do not silently reserve more than is available.

Compensating transactions: if a downstream step fails after a reservation is made, emit a `reservation_cancelled` event to restore the available quantity.

---

## 6.4 Scenario 3 — Production Planning with LLM Advisory Layer

**Problem statement:** How would you integrate LLM capabilities into a production planning system?

### 6.4.1 The Foundational Principle

**The LLM is the advisor. The MRP engine is the source of truth.**

Never permit an LLM to modify the production plan directly. Its role is to explain, surface insights, flag anomalies, and recommend. A human planner makes the final call. The MRP engine's deterministic output is what gets written back.

**Why?**

MRP output is deterministic and auditable — the same inputs always produce the same plan. LLM reasoning is probabilistic. For a production schedule where a misplaced order can delay a vehicle build, determinism in the planning engine is non-negotiable. The LLM adds value in navigating and interpreting that output, not in replacing it.

### 6.4.2 Architecture

**Figure 6.5 — LLM Advisory Layer for Production Planning**

```
[Demand Forecast] ────► [MPS — Master Production Schedule]
[Actual Orders]   ────►            │
[Capacity Data]   ────►       [MRP Engine]  ← source of truth, deterministic
                                   │
                        [Planned Orders, Exceptions, Alerts]
                                   │
                          [LLM Analysis Layer]
                          ├── Explain: "Why are these parts critical?"
                          ├── Analyze: "Risk if Supplier X is 2 weeks late?"
                          ├── Summarize: "Top 5 conflicts this week"
                          ├── Forecast: "Which parts look risky?"
                          └── Recommend: "Consider dual-sourcing P-001"
                                   │
                        [Planner Dashboard]
                         - AI summary sidebar
                         - Flagged exceptions with explanations
                         - One-click drill-down to MRP detail
                                   │
                        [Human Planner Decision]
                                   │
                        [MRP Engine Update] ← planner confirms/modifies
```

### 6.4.3 LLM Tool Set for Planning Assistance

```python
planning_tools = [
    {
        "name": "explain_critical_path",
        "description": (
            "Given a list of part IDs on the MRP critical path, explain in plain language "
            "why each is critical and what would happen if it is delayed."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "part_ids":     {"type": "array", "items": {"type": "string"}},
                "horizon_days": {"type": "integer"}
            },
            "required": ["part_ids"]
        }
    },
    {
        "name": "analyze_supplier_risk",
        "description": "Assess the risk to the production schedule if a supplier misses their window.",
        "input_schema": {
            "type": "object",
            "properties": {
                "supplier_id":    {"type": "string"},
                "delay_days":     {"type": "integer"},
                "affected_parts": {"type": "array", "items": {"type": "string"}}
            },
            "required": ["supplier_id", "delay_days"]
        }
    },
    {
        "name": "summarize_weekly_exceptions",
        "description": "Summarize the top scheduling exceptions for the current week, ranked by impact.",
        "input_schema": {
            "type": "object",
            "properties": {
                "week_start": {"type": "string"},
                "limit":      {"type": "integer", "default": 5}
            },
            "required": ["week_start"]
        }
    }
]
```

---

## 6.5 Core Data Models

```python
from pydantic import BaseModel
from typing import Optional

class Part(BaseModel):
    part_id: str                           # e.g., "P-00123-B"
    description: str
    unit_of_measure: str                   # "EA", "KG", "M"
    category: str                          # "A", "B", "C" (ABC classification)
    is_critical: bool                      # true if no substitutes exist
    lead_time_days: int                    # from primary supplier
    lead_time_std_dev_days: float          # variability measure

class BOMLine(BaseModel):
    parent_part_id: str
    child_part_id: str
    quantity_per: float                    # units of child per parent assembly
    effective_date: str
    obsolete_date: Optional[str] = None

class InventoryRecord(BaseModel):
    part_id: str
    facility_id: str
    on_hand: float
    reserved: float                        # committed to open work orders
    in_transit: float                      # ordered but not yet received
    damaged: float                         # on hand but not usable

    @property
    def available(self) -> float:
        return self.on_hand - self.reserved

    @property
    def net_available(self) -> float:
        return self.on_hand - self.reserved + self.in_transit
```

---

## 6.6 Interview Talking Points

**"How does the system scale to thousands of parts?"**

The MRP explosion algorithm (BOM traversal) is inherently parallelizable — different BOM branches are independent. Partition the work by top-level assembly and process branches in parallel. For the LLM advisory layer, exception-driven triggering ensures only flagged parts (below threshold or with supplier alerts) receive LLM analysis — not all parts.

**"What's the hardest data quality problem?"**

BOM data quality. Bills of materials become stale: engineering changes occur mid-build, alternate parts are substituted without updating the BOM, phantom assemblies are left active. The LLM can flag anomalies ("this assembly was last updated three years ago but is marked active and has active work orders"). The BOM correction itself must go through a human — LLMs should not auto-correct BOMs.

**"How do you handle a supplier going offline suddenly?"**

The event stream receives a supplier status change. The agent immediately re-runs MRP with that supplier's lead time set to infinity — effectively removing them from the plan. `analyze_supplier_risk` identifies all impacted parts and open orders. Results go to the HITL queue for planner review of dual-sourcing options. This is where agentic analysis velocity provides real value: the planner receives a fully analyzed impact report in seconds rather than hours.

---

## 6.7 Key Terms

| Term | Definition |
|------|-----------|
| **CDC (Change Data Capture)** | A technique that captures row-level changes from a database log and streams them to downstream consumers in near-real time |
| **Event sourcing** | An architecture in which state is represented as an immutable, append-only log of events rather than mutable records |
| **CQRS** | Command Query Responsibility Segregation: separating the write model (events) from the read model (materialized views) |
| **Materialized view** | A precomputed, denormalized read projection derived from the event stream, optimized for dashboard queries |
| **Supervisor pattern** | An orchestration pattern in which a central agent routes work to specialized workers and aggregates results |
| **HITL gate** | A checkpoint at which agent execution pauses for human review before a high-impact action is taken |
| **MRP engine** | Material Requirements Planning engine: a deterministic system that computes what materials to order and when, based on the BOM and demand forecast |
| **BOM (Bill of Materials)** | A hierarchical tree listing all parts and subassemblies required to produce a finished product |
| **Optimistic locking** | A concurrency control mechanism that detects conflicting updates using a version column and retries rather than holding a lock |
| **Compensating transaction** | An event that reverses the effect of a prior action when a downstream step fails |

---

## 6.8 Summary

Three system designs cover the core scenarios for AI-augmented ERP roles: the full agentic supply chain system, real-time inventory tracking, and the LLM advisory layer for production planning. Across all three, two principles are consistent: deterministic systems (MRP engines, inventory ledgers) remain the source of truth, and AI agents operate as analyzers and advisors that augment — not replace — deterministic computation.

The technical decisions that distinguish principled designs from naive ones are: CDC over batch (for data freshness), event sourcing over mutable state (for auditability and replay), and supervisor orchestration (for audit trail and centralized routing) in the face of compliance requirements.

---

## 6.9 References

1. Fowler, M. (2005). **Event Sourcing**. https://martinfowler.com/eaaDev/EventSourcing.html

2. Fowler, M. (2011). **CQRS**. https://martinfowler.com/bliki/CQRS.html

3. Kleppmann, M. (2017). **Designing Data-Intensive Applications**. O'Reilly Media. (Chapters 11–12 on stream processing and event sourcing.)

4. Chopra, S., & Meindl, P. (2021). **Supply Chain Management: Strategy, Planning, and Operation** (7th ed.). Pearson.

5. Anthropic. (2024). **Building Effective Agents**. https://docs.anthropic.com/en/docs/build-with-claude/agents

---

## 6.10 Review Questions

1. An inventory system uses nightly batch ETL from the ERP. A shortage event occurs at 2pm and is not detected until the next morning's batch. Redesign the data ingestion architecture to provide sub-minute inventory visibility, and explain each component's role.

2. A junior engineer suggests storing current inventory as a simple SQL row (`UPDATE qty = qty - consumed`). Explain two operational scenarios where event sourcing provides a materially better outcome than mutable state, and two scenarios where mutable state is sufficient.

3. You are designing the HITL routing rules for the procurement agent. The current rules are: confidence ≥ 0.85 and value < $10k → auto-approve. A business analyst argues the threshold should be confidence ≥ 0.95 regardless of value. What data would you collect to evaluate this proposal, and what metrics would you use to decide?

4. The LLM advisory layer for production planning occasionally suggests modifying the MRP plan directly when it identifies an anomaly. Explain why this is dangerous, and redesign the interaction so the LLM provides analysis without bypassing the MRP engine.

5. Your system processes 800 inventory change events per minute during peak shift-change. Explain how Kafka's consumer group model distributes this load across multiple agent instances without duplicate processing.
