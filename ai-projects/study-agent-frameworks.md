# Chapter 12: Agent Frameworks for Production AI Systems

---

## Learning Objectives

By the end of this chapter, you should be able to:

1. Explain what an agent framework is and identify the orchestration responsibilities it must fulfill.
2. Compare the Anthropic SDK, LangGraph, CrewAI, and AutoGen across control granularity, observability, and operational complexity.
3. Implement a production-style tool-calling agent using the Anthropic SDK with strict schema validation.
4. Apply the framework selection decision tree to a given use case with stated justification.
5. Identify the safeguards required to make multi-agent systems safe to operate in production.

---

## 12.1 Introduction

An **agent framework** is a software layer that coordinates model calls, tool invocations, shared state, control flow, and human handoffs. Choosing a framework — or choosing not to use one — is one of the first architectural decisions in any agentic system.

Most production failures in agentic systems are not model failures. They arise from weak orchestration (control flow that does not handle errors), unclear tool contracts (schemas that allow invalid inputs), insufficient validation (tool outputs accepted without checking), and poor observability (no trace of what happened). The framework choice influences all of these — but does not substitute for disciplined engineering in any of them.

This chapter presents four frameworks that span the primary design axes: control granularity, built-in abstraction level, and operational complexity. The selection decision tree in Section 12.7 provides a principled basis for choosing among them.

---

## 12.2 Conceptual Foundations

### 12.2.1 What a Framework Must Coordinate

**Figure 12.1 — Agent Stack (System View)**

```
User / Upstream System
          │
          ▼
    ┌─────────────────┐
    │   Orchestrator  │ ◄─── Framework's primary responsibility
    └─────┬───────────┘
          │
    ┌─────┴────────────────────────────────────────┐
    │              │             │          │       │
    ▼              ▼             ▼          ▼       ▼
 LLM           Tools /       State      Human    Tracing +
 (model)       APIs          Store    Escalation  Metrics
    │              │             │          │       │
    └─────────────►└─────────────►└──────────►──────┘
                        (results flow back to orchestrator)
```

The orchestrator controls: which model to call, with what context; which tool to invoke, with what arguments; when to pause for human review; how to handle errors and retries; and how to terminate the loop. Every framework provides a different programming model for expressing these decisions.

### 12.2.2 Key Terms

| Term | Definition |
|------|-----------|
| **Orchestrator** | The component that controls execution steps and routing decisions |
| **Tool schema** | A JSON Schema contract defining valid arguments and constraints for a tool invocation |
| **State** | Data persisted across steps: message history, confidence scores, intermediate results |
| **Human-in-the-loop (HITL)** | A checkpoint at which a person approves or corrects a decision before execution continues |
| **Stop reason** | The signal from the LLM indicating whether to continue the loop (`tool_use`) or terminate (`end_turn`) |

---

## 12.3 Framework Landscape

### 12.3.1 Framework Positioning

**Figure 12.2 — Framework Trade-off: Control vs. Built-in Abstraction**

```
High control
(explicit, auditable)
     │
     │  Anthropic SDK ●
     │
     │                        ● LangGraph
     │
     │              ● AutoGen
     │
     │                                 ● CrewAI
     │
     └─────────────────────────────────────────►
     Low abstraction                  High abstraction
     (more code, more control)        (less code, less visibility)
```

### 12.3.2 Comparative Summary

**Table 12.1 — Framework Comparison**

| Framework | Primary Abstraction | Best Use Case | Primary Risk |
|-----------|-------------------|--------------|-------------|
| **Anthropic SDK** | Explicit tool loop | Compliance-heavy; custom control logic; audit requirements | More engineering effort per feature |
| **LangGraph** | State graph + conditional edges | Complex branching, long-running workflows, multi-path state machines | Steeper learning curve; graph debugging |
| **CrewAI** | Roles, tasks, and team | Rapid prototyping; role-based multi-agent workflows | Token cost growth; less visibility into routing |
| **AutoGen** | Agent conversations | Debate, negotiation, iterative refinement workflows | Runaway loops without strict termination criteria |

---

## 12.4 Anthropic SDK — Explicit Tool Loop

### 12.4.1 Why Teams Choose the Explicit Loop

- Full visibility into every step — no hidden orchestration layer
- Straightforward insertion of custom validation, retries, and policy checks
- No framework dependency; behavior is deterministic from the code
- Easiest to instrument for observability and audit compliance

### 12.4.2 Tool Schema Quality — The Critical Discipline

Poor tool schemas are one of the most common causes of hallucinated tool arguments. The schema enforces validity at the API level: enum constraints, minimum/maximum bounds, and required field lists.

```python
# Minimal schema — permits too many invalid inputs
BAD_SCHEMA = {
    "name": "create_purchase_order",
    "input_schema": {
        "type": "object",
        "properties": {
            "part_id": {"type": "string"},
            "quantity": {"type": "number"},
        }
    }
}

# Strict schema — enforces business rules at the schema level
STRICT_SCHEMA = {
    "name": "create_draft_po",
    "description": (
        "Create a DRAFT purchase order for human approval. "
        "Do not state that the order has been placed."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "part_id":            {"type": "string"},
            "supplier_id":        {"type": "string"},
            "quantity":           {"type": "number", "minimum": 1},
            "required_by_date":   {"type": "string", "description": "ISO-8601 date"},
            "priority":           {"type": "string", "enum": ["STANDARD", "EXPEDITE", "CRITICAL"]},
        },
        "required": ["part_id", "supplier_id", "quantity", "required_by_date"],
    }
}
```

The `minimum: 1` constraint on quantity prevents the model from drafting a zero-unit PO. The `enum` on priority ensures only valid values are ever produced. The `description` on the tool itself constrains the model's understanding of what the tool does.

### 12.4.3 Production-Style Agent Loop

```python
import anthropic
import json
from typing import Any

client = anthropic.Anthropic()

TOOLS = [
    {
        "name": "check_inventory",
        "description": "Return current stock for a part before any order action.",
        "input_schema": {
            "type": "object",
            "properties": {
                "part_id":     {"type": "string", "description": "e.g. P-00123"},
                "facility_id": {"type": "string"}
            },
            "required": ["part_id"]
        }
    }
]

def dispatch(name: str, payload: dict[str, Any]) -> dict[str, Any]:
    if name == "check_inventory":
        return {"part_id": payload["part_id"], "qty_on_hand": 7, "confidence": 0.94}
    raise ValueError(f"Unsupported tool: {name}")

def run_agent(user_message: str, max_steps: int = 10) -> str:
    messages = [{"role": "user", "content": user_message}]

    for step in range(max_steps):
        response = client.messages.create(
            model="claude-opus-4-7",
            max_tokens=1024,
            tools=TOOLS,
            messages=messages,
            system="You are a supply-chain assistant. Validate inventory before drafting orders."
        )

        if response.stop_reason == "end_turn":
            return next(
                block.text for block in response.content if hasattr(block, "text")
            )

        tool_results = []
        for block in response.content:
            if block.type == "tool_use":
                result = dispatch(block.name, block.input)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(result),
                })

        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content": tool_results})

    return f"Agent stopped after {max_steps} steps — escalating to human review."
```

**Critical design pattern:** The loop is bounded by `max_steps`. An unbounded `while True` loop is a production incident waiting to happen. The termination message is written to the audit log and escalated to human review.

---

## 12.5 LangGraph — State Graph Orchestration

### 12.5.1 When to Choose LangGraph

LangGraph is strongest when workflow logic contains multiple branches, conditional routing, retry loops, and escalation paths that become hard to reason about with plain `if/else` control flow. It models orchestration as a directed graph: nodes perform work; edges define transitions; shared state moves through the graph.

### 12.5.2 Routing Architecture

**Figure 12.3 — LangGraph Conditional Routing**

```
[Start]
   │
   ▼
[check_inventory]
   │
   ├── confidence ≥ 0.75 AND no anomaly ──► [draft_order] ──► [End]
   │
   └── confidence < 0.75 OR anomaly ──────► [human_review] ──► [End]
```

### 12.5.3 Implementation

```python
from typing import Annotated, TypedDict
import operator
from langgraph.graph import END, StateGraph

class AgentState(TypedDict):
    messages: Annotated[list, operator.add]
    inventory_result: dict
    confidence: float
    needs_human_review: bool

def check_inventory_node(state: AgentState) -> dict:
    result = call_inventory_api(state["messages"][-1]["content"])
    return {
        "inventory_result": result,
        "confidence": result.get("confidence", 0.0)
    }

def route_based_on_confidence(state: AgentState) -> str:
    if state["confidence"] < 0.75 or state["inventory_result"].get("anomaly"):
        return "human_review"
    return "draft_order"

def build_graph() -> StateGraph:
    workflow = StateGraph(AgentState)
    workflow.add_node("check_inventory", check_inventory_node)
    workflow.add_node("draft_order", draft_order_node)
    workflow.add_node("human_review", human_review_node)

    workflow.set_entry_point("check_inventory")
    workflow.add_conditional_edges(
        "check_inventory",
        route_based_on_confidence,
        {"draft_order": "draft_order", "human_review": "human_review"}
    )
    workflow.add_edge("draft_order", END)
    workflow.add_edge("human_review", END)

    return workflow.compile()
```

The explicit `AgentState` TypedDict documents exactly what data flows through the graph — a significant debuggability advantage over implicit state in a plain loop.

---

## 12.6 CrewAI — Role-Based Teams

### 12.6.1 When to Choose CrewAI

CrewAI uses a team metaphor: agents have roles, goals, and tasks. This maps naturally to workflows that already have an organizational structure — an inventory analyst, a procurement specialist, and a planning advisor each have defined responsibilities.

The primary risk is token cost growth and reduced visibility into routing decisions. Add budget controls and tracing early in the prototype phase.

### 12.6.2 Implementation

```python
from crewai import Agent, Task, Crew

inventory_agent = Agent(
    role="Inventory Analyst",
    goal="Identify parts below safety stock threshold",
    tools=[inventory_query_tool, forecasting_tool],
    verbose=True,
)

procurement_agent = Agent(
    role="Procurement Specialist",
    goal="Draft purchase orders for flagged items",
    tools=[supplier_lookup_tool, po_draft_tool],
    verbose=True,
)

analysis_task = Task(
    description="Find critical parts below 2-week safety stock.",
    agent=inventory_agent,
)

procurement_task = Task(
    description="Draft supplier-aware POs for parts flagged by the analysis task.",
    agent=procurement_agent,
    context=[analysis_task],
)

crew = Crew(
    agents=[inventory_agent, procurement_agent],
    tasks=[analysis_task, procurement_task]
)
result = crew.kickoff()
```

**Production additions required before deployment:**
- Hard token budget per agent per run
- Tracing integration (LangSmith or Arize Phoenix)
- Human review checkpoint before any PO is submitted

---

## 12.7 AutoGen — Conversational Agents

### 12.7.1 When to Choose AutoGen

AutoGen centers on structured conversation between agents and proxy agents (Wu et al., 2023). It is best suited when the workflow itself is a dialogue — iterative critique and improvement, debate between opposing positions, or negotiated consensus.

```python
from autogen import AssistantAgent, UserProxyAgent

analyst = AssistantAgent(
    name="InventoryAnalyst",
    llm_config={"config_list": [{"model": "claude-opus-4-7", "api_key": "..."}]},
    system_message="Analyze inventory and propose actions. Stop when you have a clear recommendation.",
)

human_proxy = UserProxyAgent(
    name="HumanApprover",
    human_input_mode="TERMINATE",
    is_termination_msg=lambda x: "APPROVED" in x.get("content", ""),
    max_consecutive_auto_reply=5,   # hard limit to prevent runaway
)

human_proxy.initiate_chat(
    analyst,
    message="Analyze shortfall for part P-001 and propose next action."
)
```

**Critical safeguard:** The `is_termination_msg` function and `max_consecutive_auto_reply` limit are both required. Without clear stopping criteria, AutoGen conversations can run until context limits are exhausted.

---

## 12.8 Framework Selection Decision Tree

**Figure 12.4 — Framework Selection Flowchart**

```
Start: new agent system to build
              │
              ▼
  Does the system require strict auditability,
  compliance logging, or custom validation at
  each step?
              │
      ┌───────┴───────┐
      YES             NO
      │               │
      ▼               ▼
Anthropic SDK    Does the workflow have complex
(explicit loop)  branching, multi-path state
                 transitions, or retries?
                        │
                ┌───────┴───────┐
                YES             NO
                │               │
                ▼               ▼
           LangGraph    Does the workflow map
                        naturally to organizational
                        roles/tasks?
                               │
                       ┌───────┴───────┐
                       YES             NO
                       │               │
                       ▼               ▼
                    CrewAI          AutoGen
                  (role-based)   (conversational)
```

---

## 12.9 Operational Complexity and Capability Summary

**Table 12.2 — Relative Framework Characteristics (Illustrative)**

| Framework | Ops Complexity | Branching Capability | Audit Clarity | Prototype Speed |
|-----------|---------------|---------------------|--------------|----------------|
| Anthropic SDK | Medium | Good | Excellent | Slower |
| LangGraph | High | Excellent | Good | Medium |
| CrewAI | Medium | Good | Moderate | Fast |
| AutoGen | Medium | Good | Moderate | Medium |

*These ratings are relative and illustrative; specific projects may shift rankings based on team familiarity and use case fit.*

---

## 12.10 Production Safeguards — Applicable to All Frameworks

Regardless of framework, the following safeguards are non-negotiable for production operation:

**Table 12.3 — Required Production Safeguards**

| Safeguard | Purpose | Implementation |
|-----------|---------|---------------|
| Hard step limit (`max_steps`) | Prevent infinite loops | See Section 12.4.3 |
| Strict tool schemas | Prevent hallucinated arguments | Enum, minimum/maximum, required fields |
| Input validation before tool dispatch | Catch schema-valid but domain-invalid inputs | Pre-dispatch assertion layer |
| Per-run token budget | Prevent runaway costs | Count tokens at each step; abort if over limit |
| Audit trail | Comply with access and decision logging requirements | Append-only trace per run |
| HITL checkpoint | Gate high-blast-radius actions on human review | See Chapter 3 |
| Graceful degradation | Handle tool failures without crashing the agent | `try/except` with explicit fallback |

---

## 12.11 Interview-Ready Talking Points

- "For production systems with audit requirements, I default to the Anthropic SDK's explicit loop. Every step is visible in the code; there's no hidden orchestration layer to debug."
- "When branching logic grows beyond manageable `if/else`, LangGraph's state-and-edge model makes the control flow explicit and testable."
- "CrewAI accelerates role-based prototyping, but I add token budget controls and tracing before any production deployment."
- "In any framework, tool schema quality and observability are more important determinants of reliability than model choice."
- "The hardest failure mode across all frameworks is a silent loop — the agent keeps running but produces no new progress. The fix is always the same: hard step limit plus a deduplication check."

---

## 12.12 Key Terms

| Term | Definition |
|------|-----------|
| **Agent framework** | A software layer for coordinating model calls, tools, state, control flow, and human handoffs |
| **Explicit loop** | An agent implementation that directly controls the cycle of model call → tool dispatch → result append |
| **State graph** | A directed graph model where nodes perform work and edges express conditional transitions |
| **Role-based orchestration** | An orchestration model in which agents are assigned organizational roles, goals, and tasks |
| **Conversational orchestration** | An orchestration model in which agents exchange messages to iteratively produce an output |
| **Tool schema** | A JSON Schema contract defining valid argument types, constraints, and required fields for a tool |
| **Stop reason** | The signal (`end_turn` or `tool_use`) from the LLM indicating how the loop should proceed |
| **Termination condition** | A predicate that determines when an agent loop should halt, preventing infinite execution |
| **Token budget** | A per-step or per-run token limit that caps LLM call costs |
| **Deduplication check** | A safeguard that aborts the loop if the same tool is called with the same arguments twice |

---

## 12.13 Summary

Framework selection is a consequential architectural decision that should be made on the basis of control requirements, workflow structure, team maturity, and compliance constraints — not novelty or popularity. The Anthropic SDK's explicit loop provides the highest control and auditability. LangGraph adds structural support for complex branching. CrewAI and AutoGen trade some control for faster prototyping of role-based and conversational workflows.

Regardless of framework, the same production safeguards apply: hard step limits, strict tool schemas, input validation, per-run token budgets, audit trails, and HITL checkpoints. A framework choice does not substitute for disciplined engineering of these safeguards.

---

## 12.14 References

1. Wu, Q., Bansal, G., Zhang, J., Wu, Y., Zhang, S., Zhu, E., Li, B., Jiang, L., Zhang, X., & Wang, C. (2023). **AutoGen: Enabling Next-Gen LLM Applications via Multi-Agent Conversation Framework**. https://arxiv.org/abs/2308.08155

2. LangChain. (2024). **LangGraph Documentation**. https://langchain-ai.github.io/langgraph/

3. CrewAI. (2024). **CrewAI Documentation**. https://docs.crewai.com/

4. Anthropic. (2024). **Tool Use Documentation**. https://docs.anthropic.com/en/docs/tool-use

5. Yao, S., Zhao, J., Yu, D., Du, N., Shafran, I., Narasimhan, K., & Cao, Y. (2022). **ReAct: Synergizing Reasoning and Acting in Language Models**. *ICLR 2023*. https://arxiv.org/abs/2210.03629

---

## 12.15 Review Questions

1. Why does strict tool schema design reduce hallucinated tool calls? Explain the mechanism using the difference between schema-level enforcement and prose instruction.

2. A workflow requires the following: check inventory → if below threshold, evaluate three suppliers in parallel → pick the best → draft a PO → pause for human approval → on approval, submit to ERP. Which framework would you choose, and at which step would you insert the HITL checkpoint?

3. An agent implemented with CrewAI is producing unexpected results and consuming far more tokens than expected. Describe three specific diagnostics you would perform and three safeguards you would add.

4. Explain the convergence between LangGraph's state graph model and the explicit tool loop of the Anthropic SDK. Under what conditions could you refactor from one to the other without changing the observable behavior of the system?

5. An AutoGen agent conversation is running 30 turns before terminating. The termination condition is set to `"APPROVED" in content`. Describe two reasons this might fail to terminate early and how you would fix each.
