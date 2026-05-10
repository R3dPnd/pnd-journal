# Chapter 1: Agent Orchestration Patterns

---

## Learning Objectives

By the end of this chapter, you should be able to:

1. Define the five core agent orchestration patterns and explain how each coordinates work.
2. Select the appropriate pattern given specific constraints on latency, accuracy, and auditability.
3. Identify the failure modes unique to each pattern and describe mitigations.
4. Apply a structured decision framework to orchestration architecture questions.
5. Implement a bounded execution loop with a hard step limit using Python.

---

## 1.1 Introduction

Multi-agent AI systems must answer a fundamental architectural question before any code is written: **how do agents coordinate?** The answer determines latency, reliability, cost, and auditability — properties that interact in ways that make no single pattern universally optimal.

This chapter presents five orchestration patterns that cover the design space for production agentic systems. Each pattern represents a distinct topology for routing work, aggregating results, and managing failures. Understanding them at this level — with concrete tradeoff numbers — enables principled architecture decisions rather than cargo-culted choices.

> **Key Distinction:** An orchestration pattern is not a framework (LangChain, LangGraph, CrewAI). It is the structural arrangement of coordination responsibilities. Any of these patterns can be implemented in any framework, or without one.

---

## 1.2 The Five Patterns

### 1.2.1 Supervisor / Worker

**Topology:**

```
User Message
     │
     ▼
┌─────────────────────────────────┐
│         Supervisor Agent        │
│  (classifies intent, routes,    │
│   aggregates results, audits)   │
└───────┬──────────┬──────────────┘
        │          │          │
        ▼          ▼          ▼
  ┌──────────┐ ┌──────────┐ ┌──────────┐
  │ Worker A │ │ Worker B │ │ Worker C │
  │inventory │ │procure-  │ │planning  │
  └──────────┘ └──────────┘ └──────────┘
        │          │          │
        └──────────┴──────────┘
                   │
                   ▼
            Aggregated Result
```

**Mechanism.** A central orchestrator receives every message, classifies intent, routes to the appropriate specialist, and synthesizes the result. The supervisor does not perform domain work — it only coordinates.

**Performance characteristics:**

| Metric | Value |
|--------|-------|
| Routing accuracy | ~94% |
| Latency (single-domain) | ~4 s |
| Latency (multi-domain) | ~9 s |
| LLM calls per request | 2–4 |

**Appropriate contexts:**
- Accuracy is more important than latency
- Domain boundaries are fuzzy or overlapping
- A centralized audit trail is required (financial, regulatory, safety-critical)
- First system implementation — easiest to debug

**Failure modes:**

| Failure | Cause | Mitigation |
|---------|-------|-----------|
| Single point of failure | Supervisor crash halts the system | Replicas with health checks |
| Bottleneck under load | All requests serialize through one agent | Horizontal scaling with queue |
| Context window exhaustion | Supervisor accumulates too much state | State summarization or externalizing state |
| Silent routing errors | Supervisor routes to wrong worker | Confidence threshold + audit logging |

---

### 1.2.2 Swarm

**Topology:**

```
User Message
     │
     ▼
┌──────────┐  Command  ┌──────────┐  Command  ┌──────────┐
│ Agent A  │ ────────► │ Agent B  │ ────────► │ Agent C  │
│          │ ◄──────── │          │ ◄──────── │          │
└──────────┘           └──────────┘           └──────────┘
     (no central coordinator — direct peer handoffs)
```

**Mechanism.** Agents pass control directly to each other via `Command` objects. Each agent decides when it is out of its domain and triggers a handoff. There is no supervisor.

**Performance characteristics:**

| Metric | Swarm | Supervisor | Delta |
|--------|-------|-----------|-------|
| Routing accuracy | ~91% | ~94% | –3% |
| Single-domain latency | ~2.8 s | ~4 s | –30% |
| Multi-domain latency | ~5.4 s | ~9 s | –40% |
| LLM calls per request | 1–2 | 2–4 | –50% |

**Appropriate contexts:**
- Latency is the binding constraint and data supports it
- Domain boundaries are well-defined and tested
- System has outgrown supervisor bottleneck under measured load

**Failure modes:**
- Routing errors are harder to catch — no central audit point
- Agents can loop if handoff conditions are poorly defined
- Debugging requires distributed trace correlation across agents
- Cold-start is harder: each agent must know all its routing neighbors

**Migration rule:** Start with supervisor. Migrate to swarm only after: (1) measured latency data shows supervisor is the bottleneck, (2) domain boundaries are codified and tested, and (3) swarm-specific distributed tracing is instrumented.

---

### 1.2.3 Plan-and-Execute

**Topology:**

```
User Request
     │
     ▼
┌─────────────────┐
│  Planning LLM   │  ── produces explicit step-by-step plan
└────────┬────────┘
         │
         ▼  Step 1: call tool_A(params)
         ▼  Step 2: call tool_B(params)
         ▼  Step 3: call tool_C(params)
         ▼  Step 4: synthesize → return
┌─────────────────┐
│    Executor     │  ── follows plan linearly
└─────────────────┘
```

**Mechanism.** A dedicated planning step produces a complete action sequence before any execution begins. The executor follows the plan linearly, typically without replanning if a step fails.

**Appropriate contexts:**
- Task structure is predictable before execution starts
- Steps have independent or clearly ordered dependencies
- Full execution plan must be visible for audit before it runs
- Reproducibility is required (same input → same plan → same output)

**Failure modes:**
- Brittle: plan cannot adapt if step *n* fails unexpectedly
- Planning LLM can generate infeasible steps referencing tools that do not exist
- No feedback loop: early steps cannot inform later step parameters
- Over-planning: tokens spent on steps that become irrelevant mid-execution

**Best fit:** Structured ETL pipelines, multi-step report generation, data transformation with known schema.

---

### 1.2.4 ReAct (Reasoning + Acting)

**Mechanism.** The LLM interleaves explicit reasoning traces with tool calls. Each observation informs the next thought. The loop runs until the LLM produces a final answer or the step limit is reached.

**Annotated execution trace:**

```
Thought: I need to check inventory before ordering.
Action:  query_inventory(part_id="P-001")
Obs:     {"available": 12, "reserved": 5, "safety_stock": 20}

Thought: Available is 7. Below safety stock threshold of 20. Need to order.
Action:  evaluate_suppliers(part_id="P-001")
Obs:     [{"supplier": "A", "lead_time": 14, "reliability": 0.92}]

Thought: Supplier A is highest rated. Draft a PO.
Action:  draft_purchase_order(supplier="A", qty=50, part_id="P-001")
Obs:     {"po_draft_id": "PO-9821", "status": "pending_approval"}

Final Answer: Draft PO-9821 created for Supplier A. Awaiting human approval.
```

*Source: Pattern adapted from Yao et al. (2022).*

**Appropriate contexts:**
- Task structure is unknown or highly variable
- Agent must handle unexpected tool results gracefully
- Transparency of reasoning trace is required
- Robustness to edge cases is more important than token cost

**Failure modes:**
- Token costs scale linearly with step count — expensive for long chains
- Without a step limit, can loop indefinitely
- Reasoning traces can lead the LLM to commit to a wrong conclusion
- Verbose output can saturate context window over many turns

**Critical safeguard — always set `max_steps`.** A **bounded execution loop** is an outer iteration with a hard cap on how many times the model is invoked (`for step in range(max_steps)`). That cap is independent of framework “agent” objects: even if every step is wrapped in retries or streaming, **the orchestration loop must not be unbounded.**

**What counts as one step (for budgeting).** Convention used here: **one step = one complete model inference** where the orchestrator submits the full message list and receives structured output (text and/or requested tool calls). Executing tools to produce the next observations does not increment the counter; the risk you are bounding is repeated “think → act” cycles against the LLM. If one model turn can spawn many parallel tool calls, optionally add a second cap (e.g. `max_tools_per_turn`) to bound side effects separately.

**Why not `while True` plus a conditional break?** Easier mistakes: the break tied to `"final_answer"` parsing can silently never fire while the trace looks busy. **`range(max_steps)` guarantees termination** regardless of parsing bugs or tool errors that trick the model into continuing.

### Bounded ReAct loop — Python skeleton

Below is a language-agnostic pattern (replace `invoke_model` / `run_tool` with your SDK): accumulate `messages`; each iteration completes when the model either returns usable final text **without** tool calls or when you exhaust the budget.

```python
from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class ModelTurn:
    text: str | None
    tool_calls: list[dict[str, Any]]  # name, arguments, stable id — shape depends on SDK


MAX_STEPS = 12  # tune per latency/cost SLA; Learning objective: never unbounded iteration


def run_bounded_react(
    *,
    invoke_model: Callable[[list[dict[str, Any]]], ModelTurn],
    run_tool: Callable[[dict[str, Any]], Any],
    messages: list[dict[str, Any]],
    append_assistant_turn: Callable[[list[dict[str, Any]], ModelTurn], None],
    append_tool_results: Callable[[list[dict[str, Any]], list[dict[str, Any]], list[Any]], None],
    max_steps: int = MAX_STEPS,
) -> tuple[str | None, int]:
    """Returns (final_text_or_none_if_aborted, steps_used)."""

    for step_idx in range(max_steps):
        turn = invoke_model(messages)
        append_assistant_turn(messages, turn)

        # Terminal: model produced user-facing completion without invoking tools.
        if not turn.tool_calls and turn.text is not None and turn.text.strip():
            return turn.text, step_idx + 1

        if not turn.tool_calls:
            # Non-terminal empty turn — avoid spinning; treat as model error / bad stop.
            break

        tool_inputs = []
        observations: list[Any] = []
        for call in turn.tool_calls:
            tool_inputs.append(call)
            observations.append(run_tool(call))
        append_tool_results(messages, tool_inputs, observations)
        # Optional: duplicate (name, canonical_args) detector here — see §1.5.

    raise RuntimeError(
        f"Max steps exceeded (limit={max_steps}) — escalate to human review "
        "or return last partial state safely."
    )
```

**Glue you must adapt to your API.** `invoke_model(messages)` wraps one provider call returning text + normalized tool requests. `append_assistant_turn` / `append_tool_results` serialize assistant content and tool results into ChatML / Anthropic / OpenAI-compatible message rows your SDK expects. Many libraries expose this already (e.g. “agent run” helpers); ensure they **expose `max_iterations`/`max_turns`** or wrap them in the loop above so the cap stays visible in application code.

**Behavior on exhaustion.** Prefer a **controlled failure**: persist the last transcript, increment a metric (`react_max_steps_hit`), trigger `human_review` workflow or degrade to a canned response — never recurse into another unbounded “retry agent.”

**Multi-agent setups.** Grant **each** coordinator/worker tier its **own** `max_steps`; a supervisor loop enclosing five ReAct workers can otherwise multiply cost unboundedly at the outer layer.

---

### 1.2.5 Hierarchical

**Topology:**

```
┌──────────────────────────────┐
│        Manager Agent         │  ← high-level goal decomposition
└──────────┬────────┬──────────┘
           │        │
           ▼        ▼
┌──────────────┐ ┌────────────────┐
│ Supervisor A │ │  Supervisor B  │
│(supply chain)│ │  (finance)     │
└──┬────────┬──┘ └────┬─────────┬┘
   │        │         │         │
   ▼        ▼         ▼         ▼
[Worker 1][Worker 2][Worker 3][Worker 4]
```

**Mechanism.** Multi-level delegation. Each level adds abstraction, decomposing goals into sub-goals, with each sub-goal managed by its own coordinator.

**Appropriate contexts:**
- Problem space naturally decomposes into organizational layers
- Some sub-problems need their own coordination logic
- System is large enough that a flat supervisor becomes a god object

**Failure modes:**
- Latency compounds at each delegation level
- Token explosion: each level's context window fills independently
- Errors at upper levels cascade to all workers below
- Hardest pattern to debug of the five — avoid unless scale demands it

**Design constraint:** Most production systems need at most two levels (supervisor + workers). Reach for hierarchical only after supervisor + workers has become demonstrably insufficient.

---

## 1.3 Pattern Comparison

**Table 1.1 — Orchestration Pattern Decision Matrix**

| Pattern | Latency | Accuracy | Audit Trail | Token Efficiency | Start Here? |
|---------|---------|----------|-------------|-----------------|-------------|
| Supervisor / Worker | ~9 s | 94% | Excellent | Lower | Yes |
| Swarm | ~5 s | 91% | Moderate | Higher | After supervisor |
| Plan-and-Execute | Medium | ~85% | Good | Excellent | Structured tasks only |
| ReAct | High | ~90% | Excellent | Poor | Robustness > cost |
| Hierarchical | High | ~90% | Good | Medium | Complex systems only |

*Accuracy values are representative estimates for multi-domain routing tasks; exact values depend on model, domain boundary clarity, and prompt design.*

---

## 1.4 Decision Framework

**Figure 1.1 — Orchestration Pattern Selection Flowchart**

```
Start: new agentic system
         │
         ▼
What are the failure costs?
├── Financial / safety-critical  ─────────────► Supervisor or Hierarchical
└── Low blast radius             ─────┐
                                      │
                                      ▼
                        What are the latency SLAs?
                        ├── Sub-5 s required  ────► Consider Swarm (after supervisor)
                        └── Latency flexible  ─┐
                                               │
                                               ▼
                               Is task structure known in advance?
                               ├── Yes, predictable  ──► Plan-and-Execute
                               └── No, variable      ──► ReAct
```

**Five diagnostic questions:**
1. What are the failure costs? → Financial/safety → supervisor or hierarchical
2. What are the latency SLAs? → Sub-5 s → consider swarm with caveats
3. How predictable is task structure? → Known → plan-execute; unknown → ReAct
4. How important is auditability? → Compliance required → supervisor or ReAct
5. What is the team's framework maturity? → First system → supervisor, always

---

## 1.5 Common Failure Scenarios and Responses

**Scenario: An agent enters an execution loop.**

Diagnosis procedure:
1. Verify `max_steps` is set. If missing, add it immediately.
2. Inspect the trace — is the same tool being called repeatedly with the same arguments?
3. Root cause: usually the tool is returning an error the agent interprets as "retry." Fix: make tool error responses semantically explicit (`"part not found"` not a generic 500).
4. Add deduplication: if the same tool is called with the same arguments twice in one run, abort and escalate.

**Scenario: Testing a multi-agent system.**

Testing pyramid:
1. **Unit:** Test each tool implementation in isolation against its schema contract.
2. **Integration:** Test each agent against a mock tool layer with known responses.
3. **End-to-end:** Test full orchestration against a golden input/output dataset.
4. **Regression:** Run LLM-as-judge eval on every deployment to catch quality drift.

---

## 1.6 Key Terms

| Term | Definition |
|------|-----------|
| **Orchestration pattern** | The structural arrangement of coordination responsibilities among agents |
| **Supervisor agent** | A central coordinator that routes work to specialist agents and aggregates results |
| **Worker agent** | A specialist agent that performs domain-specific work on behalf of a supervisor |
| **Swarm** | A topology in which agents hand off directly to peers without a central coordinator |
| **Command object** | A structured message used by one agent to transfer control to another |
| **ReAct loop** | An execution pattern that interleaves reasoning traces and tool calls |
| **Plan-and-execute** | A two-phase pattern that separates planning from execution |
| **Hierarchical orchestration** | Multi-level delegation in which supervisors coordinate other supervisors |
| **Step limit (`max_steps`)** | A hard cap on ReAct iterations that prevents infinite loops |
| **Routing accuracy** | The percentage of requests correctly directed to the appropriate agent or worker |
| **Blast radius** | The scope of harm caused by an incorrect agent action |

---

## 1.7 Summary

Agent orchestration is the structural backbone of any multi-agent system. The five patterns introduced in this chapter — Supervisor/Worker, Swarm, Plan-and-Execute, ReAct, and Hierarchical — each represent a different answer to the question of where coordination responsibility lives. No pattern is universally optimal. Selection requires reasoning about the cost of errors, latency requirements, task predictability, and auditability constraints.

The practical starting point for most systems is the Supervisor/Worker pattern: it provides a centralized audit trail, is easiest to debug, and provides acceptable performance across most domains. Migration to Swarm is justified only after latency is confirmed as the bottleneck, domain boundaries are well-tested, and swarm-specific observability is in place.

---

## 1.8 References

1. Yao, S., Zhao, J., Yu, D., Du, N., Shafran, I., Narasimhan, K., & Cao, Y. (2022). **ReAct: Synergizing Reasoning and Acting in Language Models**. *ICLR 2023*. https://arxiv.org/abs/2210.03629

2. Park, J. S., O'Brien, J. C., Cai, C. J., Morris, M. R., Liang, P., & Bernstein, M. S. (2023). **Generative Agents: Interactive Simulacra of Human Behavior**. *UIST 2023*. https://arxiv.org/abs/2304.03442

3. Wei, J., Wang, X., Schuurmans, D., et al. (2022). **Chain-of-Thought Prompting Elicits Reasoning in Large Language Models**. *NeurIPS 2022*. https://arxiv.org/abs/2201.11903

4. Anthropic. (2024). **Claude API Documentation: Tool Use**. https://docs.anthropic.com/en/docs/tool-use

5. Wu, Q., Bansal, G., Zhang, J., et al. (2023). **AutoGen: Enabling Next-Gen LLM Applications via Multi-Agent Conversation**. https://arxiv.org/abs/2308.08155

---

## 1.9 Review Questions

1. A procurement system processes $200k purchase orders. A routing error could cause a duplicate order. Which orchestration pattern would you select, and why would you *not* select Swarm even if it offers lower latency?

2. An agent has called `query_inventory("P-001")` three times in a row within a single ReAct loop without reaching a final answer. Describe two likely root causes and one concrete fix for each.

3. Your supervisor-pattern system has a measured p99 latency of 14 seconds. An executive requests that you drop this to under 6 seconds. Walk through the analysis you would perform before recommending a migration to Swarm.

4. Compare the token efficiency of Plan-and-Execute vs. ReAct. Under what conditions does the overhead of ReAct's reasoning traces become worth the additional cost?

5. Explain why hierarchical orchestration compounds both latency and token costs. At what organizational scale would you accept these costs?
