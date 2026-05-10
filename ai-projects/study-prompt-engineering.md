# Chapter 5: Prompt Engineering for Production Systems

---

## Learning Objectives

By the end of this chapter, you should be able to:

1. Apply Chain-of-Thought, Few-Shot, and Structured Output techniques to improve LLM response quality and consistency.
2. Design system prompts that precisely constrain agent behavior through explicit role, constraint, and format specifications.
3. Implement context management strategies — sliding window and summarization — to handle long conversations without degrading model performance.
4. Apply prompt caching to reduce cost by up to 90% on repeated system prompt tokens.
5. Select the appropriate model and temperature setting for each task type in an agentic pipeline.
6. Describe and demonstrate an iterative prompt refinement process.

---

## 5.1 Introduction

Prompt engineering is the practice of designing inputs to language models that reliably produce correct, consistent, and safe outputs. In production agentic systems, prompts are not documentation — they are executable specifications. A poorly specified prompt is a bug.

The distinction between "typing things into Claude" and "collaborating with AI to build systems" is largely a prompt engineering distinction. The former accepts the first output. The latter treats prompts as code: written with explicit inputs, tested against expected outputs, iterated against failure cases, and deployed with version control.

This chapter covers nine prompt engineering techniques in depth, with production-ready Python implementations and the reasoning behind each design choice.

---

## 5.2 Technique 1 — Chain-of-Thought (CoT) Prompting

### 5.2.1 What It Is

Chain-of-Thought prompting asks the model to produce a reasoning trace before the final answer. This forces the model to commit reasoning tokens before the answer token, which substantially reduces jumping to incorrect conclusions (Wei et al., 2022).

### 5.2.2 When to Apply

- Multi-step logical reasoning
- Arithmetic and quantitative analysis
- Decision-making with multiple interacting factors
- Any case where you need the reasoning to be auditable

### 5.2.3 Implementation

**Zero-shot CoT (simplest form):**
```python
prompt = "Analyze this inventory situation and recommend action. Think step by step."
```

**Explicit CoT with structured analysis:**
```python
prompt = """
You are a supply chain analyst. Determine whether to escalate this purchase order.

Part:                   P-00123
Current inventory:      8 units
Safety stock threshold: 20 units
Demand forecast:        45 units over next 30 days
Supplier lead time:     21 days
Order value:            $67,000
Supplier reliability:   on-time, on-time, 5 days late (last 3 orders)

Think through this step by step before giving your recommendation.
"""
```

**Why it works:** The intermediate reasoning steps externalize the model's computation. Errors that would otherwise be invisible are now visible in the reasoning trace and can be caught — either by a downstream validation step or by a human reviewer inspecting the output.

---

## 5.3 Technique 2 — Few-Shot Prompting

### 5.3.1 What It Is

Few-shot prompting embeds two to three worked examples of (input → output) directly in the prompt. The model infers the expected format, tone, and domain framing from examples rather than from abstract description.

### 5.3.2 When to Apply

- Consistent output format is required
- Specific domain vocabulary or classification scheme must be used
- Abstract instructions are insufficient to specify the exact format

### 5.3.3 Implementation

```python
SYSTEM = """\
You triage CVEs for a security operations team.
For each CVE, output a triage record in exactly this format.

Example 1:
CVE: CVE-2024-1234
CVSS: 9.8
Exploited in wild: Yes
Product: Apache HTTP Server 2.4.x
---
PRIORITY: CRITICAL
ACTION: Patch immediately. Actively exploited. Affects web infrastructure.
TIMELINE: 24 hours

Example 2:
CVE: CVE-2024-5678
CVSS: 7.2
Exploited in wild: No
Product: Internal monitoring tool v3.1
---
PRIORITY: HIGH
ACTION: Schedule patch in next sprint. Not actively exploited, limited exposure.
TIMELINE: 2 weeks

Now triage the following:
"""
```

**Rules for effective few-shot examples:**
1. Cover the range of real cases — not all easy or ideal ones.
2. Be internally consistent — the model will mimic your format exactly.
3. Use 2–3 examples; more can saturate context without adding value.
4. Represent the hardest real cases, not trivial ones.

---

## 5.4 Technique 3 — Structured Output

### 5.4.1 What It Is

Structured output forces the model to return machine-readable data (JSON, XML, or a typed schema) rather than free-form prose. Downstream code can process structured output programmatically; it cannot reliably process prose.

### 5.4.2 Method 1 — JSON Schema in Prompt

```python
prompt = """\
Analyze this CVE and return ONLY valid JSON. No markdown fences, no preamble.

CVE description: {description}

Required schema:
{{
  "severity_tier": "CRITICAL | HIGH | MEDIUM | LOW",
  "affected_component_type": "network | application | os | firmware",
  "patch_urgency_days": <integer>,
  "confidence": <float 0.0-1.0>,
  "rationale": "<one sentence>"
}}
"""
```

### 5.4.3 Method 2 — Tool Use for Schema Enforcement (Preferred)

Define a tool with the target schema. The model fills the schema when it "calls" the tool. Schema validation occurs at the API level, not just in prose instructions.

```python
import anthropic

client = anthropic.Anthropic()

tools = [{
    "name": "record_triage",
    "description": "Record the triage decision for this CVE",
    "input_schema": {
        "type": "object",
        "properties": {
            "severity_tier":           {"type": "string", "enum": ["CRITICAL", "HIGH", "MEDIUM", "LOW"]},
            "affected_component_type": {"type": "string"},
            "patch_urgency_days":      {"type": "integer", "minimum": 0},
            "confidence":              {"type": "number", "minimum": 0, "maximum": 1},
            "rationale":               {"type": "string"}
        },
        "required": ["severity_tier", "patch_urgency_days", "confidence", "rationale"]
    }
}]

response = client.messages.create(
    model="claude-opus-4-7",
    max_tokens=512,
    tools=tools,
    tool_choice={"type": "any"},    # force at least one tool call
    messages=[{"role": "user", "content": f"Triage this CVE: {description}"}]
)
# response.content contains a tool_use block with validated JSON
```

**Method 2 is more reliable.** Schema constraints (enum values, minimum bounds) are enforced by the API, not by prose instructions that the model might ignore.

---

## 5.5 Technique 4 — System Prompt Design

### 5.5.1 Structure

A well-designed system prompt follows a consistent internal structure:

```
[ROLE + PERSONA]
[BEHAVIORAL CONSTRAINTS]
[OUTPUT FORMAT]
[DOMAIN CONTEXT]
[EXAMPLES — optional]
```

### 5.5.2 Example — Supply Chain Agent System Prompt

```
You are a supply chain intelligence agent for a manufacturing company.

Your responsibilities:
- Analyze inventory levels against safety stock thresholds
- Evaluate supplier options based on lead time, reliability score, and cost
- Draft purchase orders for human approval — never execute orders directly

Behavioral constraints:
- Always check inventory before recommending any order action
- If confidence in a recommendation is below 0.75, flag for human review
- Never expose raw supplier pricing data in your responses
- If a part has zero substitutes, treat it as CRITICAL regardless of stock level

Output format:
- Recommendations must include: action, rationale, confidence score, and urgency
- Always cite the specific data points that drove the recommendation

Domain terms:
- Safety stock: minimum inventory buffer before a shortage risk
- Lead time: supplier's delivery window in days from PO to receipt
- ROP: reorder point — inventory level that triggers a new order
```

### 5.5.3 Design Principles

- **Explicit "do nots" are often more important than "do" instructions.** The failure mode of unspecified behavior is the agent making a reasonable-seeming but incorrect inference.
- **Add specific formatting requirements.** The model will not guess your preferred format accurately across all cases.
- **Include domain vocabulary.** Terms with specific technical meaning in your domain may be used loosely or incorrectly by a general-purpose model without explicit definition.
- **Keep it under ~2,000 tokens.** Beyond this, few-shot examples are often more effective at conveying behavior.

---

## 5.6 Technique 5 — Context Management

### 5.6.1 The Problem

Long conversations fill the context window. As the context fills, the model's effective attention on the earliest content decreases. In agentic multi-turn interactions, this can cause the model to "forget" the original task constraints or earlier tool results.

### 5.6.2 Strategy 1 — Sliding Window

```python
MAX_HISTORY = 20

def trim_history(messages: list[dict]) -> list[dict]:
    if len(messages) <= MAX_HISTORY:
        return messages
    # always keep the first message (the original request/task)
    return [messages[0]] + messages[-(MAX_HISTORY - 1):]
```

**Limitation:** The model loses access to intermediate tool results that may still be relevant. Best for conversational agents, not for deep tool-calling chains.

### 5.6.3 Strategy 2 — Summarization

Replace old messages with a compact summary that preserves the decision-relevant content.

```python
import json

async def compress_messages(messages: list[dict], client) -> list[dict]:
    if len(messages) <= 8:
        return messages

    to_summarize = messages[:-4]  # keep the last 4 verbatim
    summary_response = client.messages.create(
        model="claude-haiku-4-5-20251001",   # fast, cheap for this step
        max_tokens=512,
        messages=[{
            "role": "user",
            "content": (
                "Summarize this conversation, preserving all key decisions, "
                "data points, and tool results. Be concise.\n\n"
                + json.dumps(to_summarize)
            )
        }]
    )
    summary = summary_response.content[0].text

    return [
        {"role": "user",      "content": f"[Conversation summary: {summary}]"},
        {"role": "assistant", "content": "Understood. Continuing from summary."},
        *messages[-4:]
    ]
```

---

## 5.7 Technique 6 — Prompt Caching

### 5.7.1 What It Is

Prompt caching marks stable prompt sections (system prompts, large domain context blocks) for server-side caching. Subsequent requests that share the same cached prefix skip reprocessing those tokens.

**Impact:** Up to 90% cost reduction on cached tokens; lower latency on subsequent requests within the cache TTL (five minutes for ephemeral caching).

### 5.7.2 Implementation

```python
response = client.messages.create(
    model="claude-opus-4-7",
    max_tokens=1024,
    system=[
        {
            "type": "text",
            "text": LARGE_SYSTEM_PROMPT,           # 2,000+ tokens
            "cache_control": {"type": "ephemeral"}  # cache TTL: 5 minutes
        }
    ],
    messages=messages
)
```

**When caching provides the most benefit:**
- Long, stable system prompts (tool definitions, domain vocabulary)
- RAG: retrieved documents cached across follow-up questions on the same topic
- Batch processing: many requests sharing the same prompt template

**When caching does not help:**
- Every request has a unique system prompt
- Requests are spaced more than five minutes apart (cache TTL expires)

---

## 5.8 Technique 7 — Temperature and Sampling

**Table 5.1 — Temperature Selection Reference**

| Temperature | Behavior | Appropriate Use Cases |
|------------|----------|----------------------|
| 0.0 | Fully deterministic | Structured extraction, code generation, tool use, classification |
| 0.3 | Mostly deterministic, small variance | Analysis, recommendations, factual Q&A |
| 0.7 | Balanced creativity and coherence | Writing, summarization, explanation |
| 1.0+ | High creativity, lower coherence | Brainstorming, creative writing |

**Decision rule:** Use temperature 0.0 for any step where reproducibility or output correctness is graded. In agentic loops, use low temperature (0.0–0.3) for tool-calling steps and slightly higher (0.3–0.5) for final prose synthesis steps.

---

## 5.9 Technique 8 — Token Budget Management

In agentic loops, token costs compound across steps. A five-step chain with 2,000 tokens per step costs 10,000 tokens. An eight-step chain costs 16,000. Cost optimization at the prompt level has high leverage.

```python
def estimate_cost(input_tokens: int, output_tokens: int, model: str) -> float:
    prices = {
        "claude-opus-4-7":           (15.00, 75.00),  # per million tokens
        "claude-sonnet-4-6":         (3.00,  15.00),
        "claude-haiku-4-5-20251001": (0.25,  1.25),
    }
    in_price, out_price = prices.get(model, (15.00, 75.00))
    return (input_tokens * in_price + output_tokens * out_price) / 1_000_000
```

**Model selection by task type:**

| Task | Recommended Model | Rationale |
|------|------------------|-----------|
| Summarization, simple extraction, classification | Haiku | Lowest cost; capability sufficient |
| Context compression, format conversion | Haiku | Speed and cost |
| General analysis, code generation, agents | Sonnet | Balanced capability and cost |
| Complex multi-step reasoning, high-stakes decisions | Opus | Maximum capability; cost justified |

---

## 5.10 Technique 9 — Iterative Prompt Refinement

The defining characteristic of effective prompt engineering in production is treating prompts as code — written, tested against specific inputs and expected outputs, iterated against failure cases, and version controlled.

**Figure 5.1 — Iterative Prompt Refinement Loop**

```
Write first prompt
       │
       ▼
Run against representative inputs
       │
       ▼
Identify failure: missing case? wrong format?
too verbose? hallucination?
       │
       ▼
Add a specific constraint addressing that exact failure
       │
       ▼
Run again → verify constraint fixed the failure
without breaking other cases
       │
       ▼
Repeat until outputs are consistently correct
```

**Anti-patterns to avoid:**

| Anti-pattern | Consequence |
|-------------|-------------|
| Vague instructions ("be helpful and thorough") | Model interprets freely; inconsistency follows |
| No output format specification | Model guesses; format varies across runs |
| Over-long prompts full of caveats | Use few-shot examples instead |
| Using the same model for every task | Cost and quality mismatch |
| Accepting the first output | All production prompts require iteration |

---

## 5.11 Quick Reference

```
CoT         → "Think step by step" or structured reasoning scaffold
Few-shot    → 2–3 examples covering the range of real inputs
Structured  → tool_choice={"type": "any"} forces schema-compliant JSON
System      → [role] + [constraints] + [format] + [domain vocab] + [don'ts]
Caching     → cache_control on long stable system prompts
Temperature → 0.0 for tools/extraction, 0.3 for analysis, 0.7 for prose
Budget      → Haiku for cheap steps, Sonnet for general, Opus for critical
```

---

## 5.12 Key Terms

| Term | Definition |
|------|-----------|
| **Chain-of-Thought (CoT)** | A prompting technique that elicits a reasoning trace before the final answer |
| **Few-shot prompting** | Including examples of input-output pairs in the prompt to demonstrate expected behavior |
| **Zero-shot CoT** | Eliciting reasoning without examples, using a simple instruction such as "think step by step" |
| **Structured output** | Forcing the model to return machine-readable data conforming to a defined schema |
| **Tool use** | The Anthropic API mechanism for having the model produce typed, schema-validated JSON by "calling" a defined tool |
| **System prompt** | A set of instructions provided before the conversation that define the model's role, constraints, and output format |
| **Context window** | The maximum number of tokens the model can process in a single call |
| **Sliding window** | A context management strategy that retains only the most recent N messages |
| **Prompt caching** | Server-side caching of stable prompt prefixes to reduce cost and latency on repeated requests |
| **Temperature** | A sampling parameter that controls the randomness of model outputs (0 = deterministic, higher = more random) |
| **Token budget** | A hard limit on tokens per step or per run to control cost |
| **Prompt iteration** | The process of refining a prompt by testing against inputs, identifying failures, and adding targeted constraints |

---

## 5.13 Summary

Effective prompt engineering in production systems requires treating prompts as executable specifications: precisely defined, tested against real inputs including edge cases, and iteratively refined. The nine techniques in this chapter address different dimensions of this challenge — improving reasoning (CoT), improving consistency (Few-Shot, Structured Output), constraining behavior (System Prompt Design), managing cost (Token Budget, Caching), and reducing context degradation over long interactions (Context Management).

The most common production failure modes — inconsistent format, ignored constraints, wrong model for the task, and runaway token costs — all have direct prompt engineering mitigations. Addressing them requires the discipline of iteration: measure the failure, add the constraint, verify the fix.

---

## 5.14 References

1. Wei, J., Wang, X., Schuurmans, D., et al. (2022). **Chain-of-Thought Prompting Elicits Reasoning in Large Language Models**. *NeurIPS 2022*. https://arxiv.org/abs/2201.11903

2. Brown, T. B., Mann, B., Ryder, N., et al. (2020). **Language Models are Few-Shot Learners**. *NeurIPS 2020*. https://arxiv.org/abs/2005.14165

3. White, J., Fu, Q., Hays, S., et al. (2023). **A Prompt Pattern Catalog to Enhance Prompt Engineering with ChatGPT**. https://arxiv.org/abs/2302.11382

4. Anthropic. (2024). **Prompt Engineering Overview**. https://docs.anthropic.com/en/docs/build-with-claude/prompt-engineering/overview

5. Anthropic. (2024). **Prompt Caching**. https://docs.anthropic.com/en/docs/build-with-claude/prompt-caching

---

## 5.15 Review Questions

1. A system prompt instructs the agent to "be thorough and consider all relevant factors." Rewrite this instruction as a specific, testable behavioral constraint for a procurement agent.

2. An agent consistently returns its analysis as prose paragraphs, but the downstream service expects JSON. You have tried adding `"Return only JSON"` to the prompt without success. Describe two techniques to enforce structured output, and explain why Method 2 (tool use) is more reliable than Method 1 (schema in prompt).

3. A 20-step ReAct chain is consuming 40,000 input tokens per run. Identify three prompt engineering changes that could reduce this cost, explaining the tradeoff each introduces.

4. Temperature is set to 0.8 for a tool-calling step in an agent loop that creates purchase orders. Explain why this is problematic and what value you would use instead.

5. You add few-shot examples to a prompt and the output quality improves on the examples but not on edge cases. What does this suggest about the examples you chose, and how would you fix it?
