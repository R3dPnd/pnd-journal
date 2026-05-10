# Chapter 4: LLM Observability and Evaluation

---

## Learning Objectives

By the end of this chapter, you should be able to:

1. Explain why LLM observability is fundamentally different from traditional software observability.
2. Implement distributed traces for agentic workloads that capture every step, tool call, and token count.
3. Define and instrument the operational, quality, and safety metrics relevant to production LLM systems.
4. Build automated evaluation pipelines using LLM-as-judge, golden datasets, and faithfulness checks.
5. Select an observability tool appropriate to a given stack, team size, and compliance context.

---

## 4.1 Introduction

Traditional software observability asks: did the system behave correctly? The answer is typically binary — a function either returns the right value or it doesn't. LLM systems replace this determinism with probabilistic outputs. A correct-looking response can be factually wrong. A fast response can be semantically empty. A system with zero errors can produce persistent hallucinations that no error metric captures.

This asymmetry requires a three-layer observability approach:

1. **Traces** — what did the agent do, step by step?
2. **Metrics** — how is the system behaving in aggregate over time?
3. **Evals** — are the outputs correct, useful, and safe?

These three layers are complementary, not redundant. A system can have clean metrics (low latency, zero errors) and still fail evals (outputs are wrong). A system can pass evals on a golden dataset and still exhibit anomalous behavior in production traces. All three are required.

---

## 4.2 Layer 1 — Distributed Traces

A trace captures the complete execution of a single agent run: every LLM call, every tool invocation, every input and output, and every latency measurement. Traces are the primary debugging artifact for agentic systems.

### 4.2.1 Anatomy of a Good Trace

```
Trace ID:       abc-123
Request:        "Check inventory for part P-001 and recommend action"
Total latency:  4.2 s
Total tokens:   1,847  (input: 1,203 / output: 644)
Total cost:     $0.0034

  ┌─ Step 1 [tool_use]: check_inventory
  │   Input:    {"part_id": "P-001"}
  │   Output:   {"available": 12, "safety_stock": 20, "below_threshold": true}
  │   Latency:  180 ms
  │
  ├─ Step 2 [tool_use]: evaluate_suppliers
  │   Input:    {"part_id": "P-001", "required_qty": 50}
  │   Output:   [{"supplier": "A", "lead_time": 14, "score": 0.91}]
  │   Latency:  240 ms
  │
  └─ Step 3 [llm]: generate_recommendation
      Input tokens:  1,203
      Output tokens: 644
      Latency:       3.78 s
      Output:        "Recommend drafting PO from Supplier A..."

Confidence:  0.87
Escalated:   false
Outcome:     auto_approved
```

### 4.2.2 Trace Implementation (Anthropic SDK)

```python
import time
from dataclasses import dataclass, field
from typing import Any

@dataclass
class TraceStep:
    step_type: str          # "tool_use" | "llm" | "routing"
    name: str
    inputs: dict
    output: Any
    latency_ms: float
    tokens_in: int = 0
    tokens_out: int = 0
    error: str | None = None

@dataclass
class AgentTrace:
    trace_id: str
    request: str
    steps: list[TraceStep] = field(default_factory=list)
    total_latency_ms: float = 0
    total_tokens_in: int = 0
    total_tokens_out: int = 0
    confidence: float = 0.0
    escalated: bool = False
    outcome: str = ""

    def add_step(self, step: TraceStep):
        self.steps.append(step)
        self.total_latency_ms += step.latency_ms
        self.total_tokens_in += step.tokens_in
        self.total_tokens_out += step.tokens_out

    def _estimate_cost(self) -> float:
        # claude-opus-4-7 approximate pricing
        return (self.total_tokens_in * 15 + self.total_tokens_out * 75) / 1_000_000

    def to_dict(self) -> dict:
        return {
            "trace_id": self.trace_id,
            "request": self.request,
            "steps": [s.__dict__ for s in self.steps],
            "total_latency_ms": self.total_latency_ms,
            "total_cost_usd": self._estimate_cost(),
        }
```

---

## 4.3 Layer 2 — Metrics

### 4.3.1 Operational Metrics

Instrument these on every agent run. Alert on the thresholds below.

**Table 4.1 — Operational Metrics**

| Metric | What It Measures | Alert Threshold |
|--------|-----------------|----------------|
| `agent.latency.p50/p95/p99` | Normal vs. tail latency | p99 > 30 s |
| `agent.tokens.per_request` | Cost trajectory | > 3× baseline |
| `agent.cost.per_request` | Direct cost per request | > $0.50 |
| `agent.error_rate` | Tool failures and timeouts | > 5% |
| `agent.steps.per_request` | Loop complexity | Average > 12 steps |
| `agent.tool_failure_rate` | Upstream API reliability | > 2% |

### 4.3.2 Quality Metrics

These require ground truth or LLM-as-judge — they cannot be inferred from operational data alone.

**Table 4.2 — Quality Metrics**

| Metric | How to Measure |
|--------|---------------|
| `retrieval.accuracy` | % of RAG retrievals that contain the correct answer (requires labeled ground truth) |
| `answer.correctness` | LLM-as-judge scoring on a statistical sample |
| `tool_call.validity` | % of tool calls with schema-valid inputs |
| `hallucination.rate` | LLM-as-judge checking answers against retrieved context |
| `citation.accuracy` | % of cited sources that actually support the stated claim |

### 4.3.3 Safety Metrics

**Table 4.3 — Safety Metrics**

| Metric | What to Monitor |
|--------|----------------|
| `escalation.rate` | % of requests sent to human review; sudden drop may mean threshold miscalibration |
| `confidence.distribution` | Histogram of confidence scores; distribution drift signals prompt or data change |
| `audit.coverage` | % of actions with complete trace logs; must be 100% |

---

## 4.4 Layer 3 — Evals

Evals are automated correctness tests for LLM outputs. They answer the question monitoring cannot: "Is this output correct?"

### 4.4.1 Eval Pattern 1 — LLM-as-Judge

**Principle:** Use a separate LLM call — ideally a different model or provider — to score outputs against explicit criteria. Using the same model as judge introduces self-grading bias.

**Figure 4.1 — LLM-as-Judge Architecture**

```
Agent output (to be evaluated)
           │
           ▼
  Judge LLM (different model)
  │  Receives: [criteria] + [output]
  │  Returns:  {score_1: N, score_2: N, notes: "..."}
           │
           ▼
  Aggregate scores over eval dataset
           │
           ▼
  Pass/fail by threshold; alert on regression
```

**Implementation:**

```python
import anthropic
import json

judge_client = anthropic.Anthropic()

JUDGE_PROMPT = """\
Evaluate the quality of this AI-generated procurement recommendation.

Score on each criterion (0–10):
1. Accuracy: Are the inventory and supplier details factually correct?
2. Completeness: Are all relevant constraints addressed?
3. Actionability: Are the recommended next steps specific and executable?
4. Clarity: Is the recommendation clear and well-organized?

Recommendation to evaluate:
{output}

Respond with valid JSON only:
{{"accuracy": N, "completeness": N, "actionability": N, "clarity": N, "notes": "..."}}
"""

def eval_procurement_recommendation(output: str) -> dict:
    response = judge_client.messages.create(
        model="claude-sonnet-4-6",   # different from the generating model
        max_tokens=256,
        messages=[{"role": "user", "content": JUDGE_PROMPT.format(output=output)}]
    )
    return json.loads(response.content[0].text)
```

### 4.4.2 Eval Pattern 2 — Golden Dataset

Maintain a curated set of (input, expected output) pairs. Run every deployment against this dataset before promoting to production.

```python
GOLDEN_DATASET = [
    {
        "input": "How many P-001 units are available at KSC?",
        "expected_contains": ["P-001", "KSC"],
        "ground_truth": "12 available",
        "expected_answer_type": "inventory_query"
    },
    # ... additional examples covering edge cases
]

def run_regression_evals(agent_fn, dataset: list[dict]) -> dict:
    results = {"passed": 0, "failed": 0, "errors": []}

    for example in dataset:
        output = agent_fn(example["input"])
        for required_field in example["expected_contains"]:
            if required_field.lower() not in output.lower():
                results["failed"] += 1
                results["errors"].append({
                    "input": example["input"],
                    "missing": required_field,
                    "output_preview": output[:200]
                })
                break
        else:
            results["passed"] += 1

    results["pass_rate"] = results["passed"] / len(dataset)
    return results
```

**Regression gate:** If the aggregate eval score drops more than 5% between deployments, block the release. For distribution-level regressions (average holds but tail cases degrade), compare score histograms, not just means.

### 4.4.3 Eval Pattern 3 — Faithfulness Check

For RAG systems: verify that every factual claim in the generated answer is grounded in the retrieved documents.

```python
FAITHFULNESS_PROMPT = """\
Given these source documents:
{documents}

And this generated answer:
{answer}

Is every factual claim in the answer supported by the source documents?

Respond with valid JSON:
{{"faithful": true | false, "unsupported_claims": ["list any unsupported claims"]}}
"""

def check_faithfulness(answer: str, source_docs: list[str]) -> dict:
    response = judge_client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=256,
        messages=[{
            "role": "user",
            "content": FAITHFULNESS_PROMPT.format(
                documents="\n\n".join(source_docs),
                answer=answer
            )
        }]
    )
    return json.loads(response.content[0].text)
```

---

## 4.5 Observability Tooling

### 4.5.1 LangSmith

**Best for:** Teams using LangChain.

Zero-configuration instrumentation via environment variable:

```python
import os
os.environ["LANGCHAIN_API_KEY"] = "..."
os.environ["LANGCHAIN_TRACING_V2"] = "true"
os.environ["LANGCHAIN_PROJECT"] = "procurement-agent"
# All LangChain calls are now traced automatically
```

**Strengths:** Zero-configuration for LangChain; rich UI; built-in eval runner.
**Limitations:** LangChain-only; vendor lock-in.

---

### 4.5.2 Arize Phoenix

**Best for:** Framework-agnostic stacks; OpenTelemetry native; RAG-heavy workloads.

```python
import phoenix as px
from phoenix.otel import register
from openinference.instrumentation.anthropic import AnthropicInstrumentor

px.launch_app()
tracer_provider = register(project_name="supply-chain-agent")
AnthropicInstrumentor().instrument(tracer_provider=tracer_provider)

import anthropic
client = anthropic.Anthropic()
# All Anthropic SDK calls are now automatically traced
```

**Strengths:** Framework-agnostic; OpenTelemetry standard (no lock-in); excellent RAG-specific eval metrics; runs locally or in cloud.
**Limitations:** More setup than LangSmith; smaller community.

---

### 4.5.3 Langfuse (Self-Hosted)

**Best for:** Teams requiring data ownership and no vendor dependency.

```python
from langfuse.decorators import observe, langfuse_context

@observe()
async def run_agent(user_message: str) -> str:
    langfuse_context.update_current_observation(
        name="supply-chain-agent",
        input=user_message,
        metadata={"environment": "production"}
    )
    result = "..."
    langfuse_context.update_current_observation(output=result)
    return result
```

Self-hosted via Docker:
```yaml
services:
  langfuse:
    image: langfuse/langfuse:latest
    ports: ["3000:3000"]
    environment:
      DATABASE_URL: postgresql://...
```

**Strengths:** Self-hosted (full data ownership); no vendor lock-in; open source.
**Limitations:** Requires infrastructure to operate.

---

### 4.5.4 Minimum Viable Observability (No External Tool)

When no external observability tool is available, instrument with a decorator:

```python
import json, time, uuid
from pathlib import Path

LOG_FILE = Path("agent_traces.jsonl")

def log_agent_run(fn):
    async def wrapper(*args, **kwargs):
        trace_id = str(uuid.uuid4())
        start = time.time()
        error = None
        result = None
        try:
            result = await fn(*args, **kwargs)
        except Exception as e:
            error = str(e)
            raise
        finally:
            record = {
                "trace_id": trace_id,
                "function": fn.__name__,
                "args": str(args)[:200],
                "latency_ms": round((time.time() - start) * 1000, 2),
                "error": error,
                "result_preview": str(result)[:200] if result else None,
            }
            with open(LOG_FILE, "a") as f:
                f.write(json.dumps(record) + "\n")
    return wrapper
```

This provides a searchable, append-only trace log that supports basic debugging and audit compliance.

---

## 4.6 Observability Tool Selection

**Table 4.4 — Observability Tool Decision Matrix**

| Situation | Recommended Tool | Rationale |
|-----------|-----------------|-----------|
| Using LangChain, fast time-to-value | LangSmith | Zero-config |
| Framework-agnostic, RAG-heavy | Arize Phoenix | Best RAG metrics; OTel standard |
| Existing W&B investment | W&B Weave | Unified ML + LLM observability |
| Open source, data ownership required | Langfuse | Full control, self-hosted |
| Enterprise compliance with audit ownership | Arize Phoenix or Langfuse | Trace data stays internal |

---

## 4.7 Key Terms

| Term | Definition |
|------|-----------|
| **Trace** | A record of the full execution of a single agent run, including all steps, inputs, outputs, and latencies |
| **Span** | A single unit of work within a trace (one LLM call, one tool invocation) |
| **Metric** | An aggregated numerical measurement of system behavior over time |
| **Eval** | An automated assessment of output correctness or quality against defined criteria |
| **LLM-as-judge** | Using a separate LLM call to score the output of another LLM call |
| **Golden dataset** | A curated set of (input, expected output) pairs used for regression testing |
| **Faithfulness check** | Verification that all factual claims in a generated answer are grounded in retrieved documents |
| **Hallucination** | A generated claim that is not supported by the retrieved context or factual record |
| **Regression gate** | A deployment policy that blocks a release if eval scores drop beyond a threshold |
| **OpenTelemetry (OTel)** | A vendor-neutral observability standard for distributed systems |
| **p99 latency** | The latency value below which 99% of requests complete; a measure of tail latency |
| **Token budget** | A hard limit on the number of tokens allowed per agent step or per run |

---

## 4.8 Summary

LLM observability requires three complementary layers because probabilistic systems can fail silently along dimensions that traditional monitoring does not capture. Traces reveal what the agent actually did on each request. Metrics aggregate behavior across requests to expose trends, cost trajectories, and anomalies. Evals directly measure output quality through LLM-as-judge scoring, golden dataset regression, and faithfulness checks.

The minimum viable observability setup for any production agent is: a per-request trace written to an append-only log, latency and error rate metrics, and a golden dataset eval run before each deployment. Dedicated tooling (Arize Phoenix, Langfuse, LangSmith) adds significant value but is not a prerequisite for safe production operation.

---

## 4.9 References

1. Ribeiro, M. T., Wu, T., Guestrin, C., & Singh, S. (2020). **Beyond Accuracy: Behavioral Testing of NLP Models with CheckList**. *ACL 2020*. https://arxiv.org/abs/2005.04118

2. Chang, Y., Wang, X., Wang, J., et al. (2023). **A Survey on Evaluation of Large Language Models**. *ACM Transactions on Intelligent Systems and Technology*. https://arxiv.org/abs/2307.03109

3. Zheng, L., Chiang, W.-L., Sheng, Y., et al. (2023). **Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena**. *NeurIPS 2023*. https://arxiv.org/abs/2306.05685

4. OpenTelemetry Project. (2024). **OpenTelemetry Specification**. https://opentelemetry.io/docs/specs/

5. Arize AI. (2024). **Phoenix: Open-Source Observability for LLMs**. https://docs.arize.com/phoenix

---

## 4.10 Review Questions

1. A production agent has p99 latency of 8 seconds and a 0% error rate, but users are complaining that answers are frequently wrong. Which observability layer would reveal the problem? What specific metric or eval type would you look at first?

2. You discover that a cross-encoder re-ranker change improved your golden dataset eval pass rate from 74% to 89%. Before promoting to production, what additional checks should you run to verify this isn't a distribution artifact?

3. Explain the self-grading bias problem with LLM-as-judge when using the same model as generator and evaluator. How should the judge model be selected to minimize this bias?

4. Your `agent.steps.per_request` metric has drifted from an average of 4.2 steps to 11.8 steps over three weeks with no change in request volume. List three possible causes and describe how you would diagnose each using trace data.

5. Design the minimum viable observability configuration for a new agent that drafts supplier communications. Specify: which trace fields to capture, which metrics to alert on, and which eval types to run before each deployment.
