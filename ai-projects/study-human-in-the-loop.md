# Chapter 3: Human-in-the-Loop System Design

---

## Learning Objectives

By the end of this chapter, you should be able to:

1. Distinguish between human-in-the-loop, human-on-the-loop, and human-out-of-the-loop configurations, and explain when each is appropriate.
2. Implement the five core HITL patterns using Python and FastAPI.
3. Design a durable checkpoint system that preserves full agent state across an asynchronous human review pause.
4. Classify agent actions by blast radius and apply the appropriate oversight pattern to each class.
5. Calibrate escalation thresholds using historical decision data rather than intuition.

---

## 3.1 Introduction

Human-in-the-loop (HITL) is not a feature appended at the end of system development. It is a design constraint imposed by the blast radius of automated decisions — the scope of harm that an incorrect or unauthorized agent action can cause. In systems where agents write purchase orders, modify production schedules, or interact with external parties, a wrong autonomous decision is not a UX degradation. It is a financial, operational, or safety event.

The central design question for HITL is not "should we include it?" It is:
- At which specific decision points?
- With what maximum tolerable latency for the human review step?
- How is agent state preserved across the pause?
- How do we prevent human review from becoming a rubber-stamp bottleneck?

This chapter addresses each of these questions through five implementable patterns.

---

## 3.2 Oversight Configuration Taxonomy

Before selecting a pattern, establish the oversight level for each agent action class.

**Figure 3.1 — Human Oversight Configurations**

```
┌────────────────────────────────────────────────────────────────┐
│  Human-in-the-Loop (HITL)                                      │
│  Human makes the decision; AI provides the recommendation.     │
│  Execution pauses until approval is received.                  │
├────────────────────────────────────────────────────────────────┤
│  Human-on-the-Loop (HOTL)                                      │
│  AI executes autonomously; human monitors and can intervene.   │
│  No pause — intervention is reactive, not proactive.           │
├────────────────────────────────────────────────────────────────┤
│  Human-out-of-the-Loop                                         │
│  Fully autonomous. Acceptable only within pre-defined,         │
│  low-blast-radius guardrails with complete audit trail.        │
└────────────────────────────────────────────────────────────────┘
```

---

## 3.3 Blast Radius Classification

Use this classification to determine which oversight configuration and HITL pattern applies to each action.

**Figure 3.2 — Blast Radius Decision Tree**

```
Action category:
  │
  ├── Internal read-only (queries, reports)
  │     └── HITL requirement: None. Audit trail only.
  │
  ├── Internal write, easily reversible (draft documents, flags)
  │     └── HITL requirement: Confidence routing.
  │
  ├── Internal write, hard to reverse (inventory adjustments, schedule changes)
  │     └── HITL requirement: Escalation ladder.
  │
  ├── External communication (emails, supplier APIs, customer notifications)
  │     └── HITL requirement: Approval gate.
  │
  └── Financial / compliance / safety-critical
        └── HITL requirement: Approval gate + dual approval.
```

---

## 3.4 Pattern 1 — Approval Gate

The approval gate is the most important HITL pattern. Learn it completely.

### 3.4.1 Flow

**Figure 3.3 — Approval Gate State Diagram**

```
Agent completes analysis
         │
         ▼
Agent proposes action (e.g., "Draft PO for $45,000")
         │
         ▼
┌─────────────────────────────────────┐
│  Checkpoint: serialize full agent   │
│  state to durable storage           │
└──────────────────┬──────────────────┘
                   │
                   ▼
           [Execution paused]
                   │
                   ▼
     Notify human: queue + real-time channel
     (email, Slack webhook, WebSocket)
                   │
                   ▼
         Human reviews: APPROVE or REJECT
                   │
          ┌────────┴────────┐
          │                 │
          ▼                 ▼
       APPROVE           REJECT
          │                 │
          ▼                 ▼
  Load checkpoint     Mark record rejected
  Agent resumes       Agent terminates or
  from saved state    re-plans with rejection
  Executes action     reason
```

### 3.4.2 Durable State — What Must Be Checkpointed

The checkpoint is the critical infrastructure. Everything that follows depends on it. If the checkpoint is incomplete, the agent must re-run earlier steps on resume — an expensive and potentially inconsistent operation.

```python
from pydantic import BaseModel, Field
from typing import Any
from datetime import datetime
import uuid

class AgentCheckpoint(BaseModel):
    checkpoint_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = Field(default_factory=datetime.utcnow)
    status: str = "pending"               # pending | approved | rejected
    original_request: dict
    conversation_history: list            # full messages list to the pause point
    tool_results_so_far: list             # intermediate results already fetched
    proposed_action: dict                 # what the agent wants to execute
    confidence_score: float
    approver_id: str | None = None
    decision_at: datetime | None = None
    decision_notes: str | None = None
```

### 3.4.3 FastAPI Approval Endpoints

```python
from fastapi import FastAPI, HTTPException
from datetime import datetime

app = FastAPI()
approvals: dict[str, AgentCheckpoint] = {}   # replace with durable store in production

@app.post("/approvals", status_code=201)
async def create_approval(checkpoint: AgentCheckpoint):
    approvals[checkpoint.checkpoint_id] = checkpoint
    # trigger notifications here (SNS, Slack, email)
    return {
        "checkpoint_id": checkpoint.checkpoint_id,
        "review_url": f"/approvals/{checkpoint.checkpoint_id}"
    }

@app.get("/approvals/{checkpoint_id}")
async def get_approval(checkpoint_id: str):
    cp = approvals.get(checkpoint_id)
    if not cp:
        raise HTTPException(404, "Checkpoint not found")
    return cp

@app.post("/approvals/{checkpoint_id}/approve")
async def approve(checkpoint_id: str, approver_id: str, notes: str = ""):
    cp = approvals.get(checkpoint_id)
    if not cp:
        raise HTTPException(404, "Checkpoint not found")
    cp.status = "approved"
    cp.approver_id = approver_id
    cp.decision_at = datetime.utcnow()
    cp.decision_notes = notes
    # trigger agent resume: enqueue to task queue or Step Functions SendTaskSuccess
    return {"status": "approved", "checkpoint_id": checkpoint_id}

@app.post("/approvals/{checkpoint_id}/reject")
async def reject(checkpoint_id: str, approver_id: str, notes: str = ""):
    cp = approvals.get(checkpoint_id)
    if not cp:
        raise HTTPException(404, "Checkpoint not found")
    cp.status = "rejected"
    cp.approver_id = approver_id
    cp.decision_at = datetime.utcnow()
    cp.decision_notes = notes
    return {"status": "rejected", "checkpoint_id": checkpoint_id}
```

**When to use:** Any action with material blast radius — financial transactions, data deletion, configuration changes, external communications.

---

## 3.5 Pattern 2 — Escalation Ladder

Route only difficult cases to humans. The objective is for 90% or more of requests to be handled autonomously.

**Figure 3.4 — Escalation Ladder**

```
              Confidence / Dollar Value
              ─────────────────────────►
Low confidence         Medium              High confidence
or high value          confidence          and low value
     │                    │                     │
     ▼                    ▼                     ▼
Manager Review     Supervisor Review       Auto-approve
```

**Implementation:**

```python
def route_decision(confidence: float, dollar_value: float) -> str:
    """
    Returns: "auto_approve" | "supervisor_review" | "manager_review" | "reject"
    """
    if confidence < 0.30:
        return "reject"
    if confidence >= 0.85 and dollar_value < 5_000:
        return "auto_approve"
    if confidence >= 0.65 and dollar_value < 25_000:
        return "supervisor_review"
    return "manager_review"
```

**Threshold calibration:** The thresholds above are not universal. Calibrate against historical data using two metrics:
- **False-positive escalation rate:** How often do humans approve without modification? High rate → raise the autonomous threshold.
- **False-negative rate:** How often do auto-approved decisions produce errors? Non-zero rate → lower the threshold.

Never calibrate based on cost reduction alone. Calibrate based on outcome quality.

---

## 3.6 Pattern 3 — Confidence-Based Routing

A generalization of the escalation ladder using an aggregated, multi-factor confidence score.

```python
def compute_confidence(
    retrieval_score: float,       # 0–1: quality of RAG retrieval
    tool_success_rate: float,     # 0–1: fraction of tool calls that returned clean results
    llm_uncertainty: float,       # 0–1: model's self-reported uncertainty (from logprobs)
    data_freshness: float,        # 0–1: how recent is the underlying data?
) -> float:
    weights = [0.35, 0.30, 0.25, 0.10]
    scores  = [retrieval_score, tool_success_rate, 1 - llm_uncertainty, data_freshness]
    return sum(w * s for w, s in zip(weights, scores))
```

**Calibration requirement.** A confidence score of 0.75 should correspond to approximately 75% empirical accuracy on similar decisions. Uncalibrated scores are more dangerous than no confidence score, because they provide false assurance to both the system and the human reviewer.

Calibration procedure: collect a sample of decisions with their confidence scores and their eventual outcomes. Use isotonic regression or Platt scaling to map raw scores to calibrated probabilities.

---

## 3.7 Pattern 4 — Collaborative Drafting

**Purpose:** Human and agent work iteratively. Human edits become a training signal for improving future drafts.

**Figure 3.5 — Collaborative Drafting Feedback Loop**

```
Agent generates draft output
         │
         ▼
Human reviews and edits
         │
         ▼
Compute diff: what did the human change?
         │
         ▼
Log (draft, correction) pair as a training example
         │
         ▼
After 50+ examples: analyze correction patterns
  → Consistent pattern: update system prompt
  → After hundreds: consider fine-tuning
         │
         ▼
Future drafts require fewer corrections
```

**Implementation note:** Every (draft, correction) pair should be stored in a structured format that captures: the agent's original output, the human's edit, the reason for the edit if provided, and the task context. After 50+ examples, cluster corrections by type — are humans consistently adding the same caveat? Is there a format requirement the agent consistently misses? The answer drives prompt improvement.

**When to use:** Content generation where the agent handles most of the work but human expertise validates quality — threat briefings, procurement recommendations, planning summaries.

---

## 3.8 Pattern 5 — Audit Trail with Lazy Review

**Purpose:** Agent operates autonomously with full logging. Humans review a statistical sample and all anomalies, asynchronously.

```python
from pydantic import BaseModel, Field
import uuid
from datetime import datetime

class DecisionRecord(BaseModel):
    decision_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    agent_id: str
    input_context: dict
    reasoning_trace: list[dict]    # full tool call sequence with inputs and outputs
    proposed_action: dict
    action_taken: dict
    confidence_score: float
    outcome: str | None = None     # filled in later when outcome is known

def log_decision(record: DecisionRecord):
    with open("decisions.jsonl", "a") as f:
        f.write(record.model_dump_json() + "\n")
```

**When to use:** Low-blast-radius, reversible decisions (internal reports, read-only recommendations, UI suggestions). Required as a baseline for all production agents regardless of which other patterns are applied — every agent must produce an audit trail.

---

## 3.9 Infrastructure Requirements

**Table 3.1 — HITL Infrastructure Components**

| Component | Purpose | Concrete Technologies |
|-----------|---------|----------------------|
| **State store** | Checkpoint agent state before pausing; resume without re-running | Redis (hot), PostgreSQL (durable) |
| **Task queue** | Route approvals to humans; track status and timeouts | SQS, Celery, BullMQ |
| **Notification** | Alert approvers in real time | SNS, Slack webhook, WebSocket |
| **Audit log** | Immutable decision record for compliance | Append-only JSONL, S3, CloudWatch Logs |
| **Review UI** | Let humans inspect full context and make a decision | FastAPI + HTML, Slack slash commands |

---

## 3.10 Key Terms

| Term | Definition |
|------|-----------|
| **Human-in-the-loop (HITL)** | An oversight configuration in which a human decision is required before the agent takes action |
| **Human-on-the-loop (HOTL)** | An oversight configuration in which the agent acts autonomously and humans monitor with intervention capability |
| **Blast radius** | The scope of harm caused by an incorrect or unauthorized agent decision |
| **Approval gate** | A HITL pattern in which agent execution pauses pending explicit human approval |
| **Agent checkpoint** | A serialized snapshot of full agent state (messages, tool results, proposed action) stored durably before a pause |
| **Escalation ladder** | A routing function that directs decisions to different oversight tiers based on confidence and impact |
| **Confidence score** | An aggregated numerical estimate of the agent's decision reliability |
| **Calibrated confidence** | A confidence score that accurately reflects empirical accuracy (0.75 score ≈ 75% accuracy) |
| **Collaborative drafting** | An iterative human-agent workflow where human edits become a training signal |
| **Audit trail** | An append-only log of all agent decisions with full reasoning traces |
| **False-positive escalation** | Escalating to a human a decision the agent could have handled correctly autonomously |
| **False-negative rate** | Allowing to auto-execute a decision that should have been escalated |

---

## 3.11 Summary

HITL is a fundamental design constraint for systems where agent decisions have material consequences. It is most effective when planned before implementation, not bolted on afterward. The five patterns — Approval Gate, Escalation Ladder, Confidence-Based Routing, Collaborative Drafting, and Audit Trail with Lazy Review — each address a different point in the tradeoff between oversight cost (latency, human time) and risk reduction.

The approval gate and audit trail are the two non-negotiable patterns: approval gates for high-blast-radius actions, and audit trails for all production agent actions without exception. The escalation ladder and confidence routing minimize human review load by ensuring only genuinely uncertain or high-value decisions reach human reviewers.

The checkpoint is the technical foundation everything else depends on. A failed or incomplete checkpoint means an agent cannot resume correctly, which forces either re-execution (expensive and inconsistent) or manual intervention.

---

## 3.12 References

1. Amershi, S., Begel, A., Bird, C., et al. (2019). **Software Engineering for Machine Learning: A Case Study**. *ICSE 2019 SEIP*. https://dl.acm.org/doi/10.1109/ICSE-SEIP.2019.00042

2. Anthropic. (2024). **Building Effective Agents: Human-in-the-Loop Patterns**. https://docs.anthropic.com/en/docs/build-with-claude/agents

3. Wu, Q., Bansal, G., Zhang, J., et al. (2023). **AutoGen: Enabling Next-Gen LLM Applications via Multi-Agent Conversation**. https://arxiv.org/abs/2308.08155

4. Cai, C. J., Winter, S., Steiner, D., Wilcox, L., & Terry, M. (2019). **"Hello AI": Uncovering the Onboarding Needs of Medical Practitioners for Human-AI Collaborative Decision-Making**. *CSCW 2019*.

5. Shneiderman, B. (2020). **Human-Centered Artificial Intelligence: Reliable, Safe & Trustworthy**. *International Journal of Human–Computer Interaction*.

---

## 3.13 Review Questions

1. An inventory agent can query stock levels, create internal draft documents, send emails to suppliers, and submit purchase orders to the ERP. Apply the blast radius classification from Section 3.3 to each action class and specify which HITL pattern applies to each.

2. A checkpoint is saved before pausing for human review, but the engineer who implemented it stored only `proposed_action` and `confidence_score`. What is missing? What failure occurs at resume time if the conversation history and tool results are not persisted?

3. Your escalation ladder has a false-positive escalation rate of 80% — meaning humans approve without modification 80% of the time. What does this tell you about the current threshold setting? How should the threshold be adjusted, and what data would you collect to validate the adjustment?

4. Explain the difference between human-in-the-loop and human-on-the-loop. Give an example of an agent action appropriate for each configuration in a supply chain context.

5. Design the audit trail record for an agent that evaluates supplier bids. What fields must it contain to support a compliance audit six months after the decision was made?
