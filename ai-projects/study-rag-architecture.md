# Chapter 2: Retrieval-Augmented Generation (RAG) Architecture

---

## Learning Objectives

By the end of this chapter, you should be able to:

1. Explain what RAG is and why it is necessary when deploying LLMs on domain-specific corpora.
2. Describe the failure modes of naive RAG and quantify their production impact.
3. Implement each layer of an advanced RAG pipeline — hybrid retrieval, re-ranking, HyDE, contextual compression, and GraphRAG — in Python.
4. Select the appropriate vector database for a given production context.
5. Diagnose retrieval failures from observed symptoms and prescribe targeted fixes.

---

## 2.1 Introduction

Large language models have broad world knowledge from pretraining but lack access to documents created or updated after their training cutoff. In enterprise settings — parts specifications, supplier contracts, SOPs, procurement history, engineering change orders — almost all actionable information exists in domain documents, not in model weights.

**Retrieval-Augmented Generation (RAG)** solves this by fetching relevant documents at query time and injecting them into the LLM's context window. The model reasons over retrieved evidence rather than relying on memorized facts.

This chapter builds from naive RAG (the baseline most systems start with) through five progressive enhancements. Each layer addresses a specific, measurable failure mode. Understanding which failure mode each layer solves is more important than knowing the layer exists.

*Background: Lewis et al. (2020) established the RAG framework; Gao et al. (2023) provide a comprehensive survey of its variants.*

---

## 2.2 Naive RAG — The Baseline

### 2.2.1 Architecture

```
  Query
    │
    ▼
Embed query (dense vector)
    │
    ▼
Cosine similarity search over document vectors
    │
    ▼
Top-K documents retrieved
    │
    ▼
LLM generates answer from [Query + Top-K docs]
    │
    ▼
Response
```

The pipeline is simple: embed, search, generate. It works well on clean, general-language corpora. It fails frequently in production.

### 2.2.2 Failure Modes of Naive RAG

**Table 2.1 — Naive RAG Production Failure Modes**

| Failure Mode | Root Cause | Frequency in Enterprise Corpora |
|-------------|-----------|-------------------------------|
| Query phrasing mismatch | User says "motor assembly issue"; document says "rotary actuator malfunction" | Very common |
| Identifier misses | Part numbers, PO IDs, CVE IDs do not embed meaningfully as semantic vectors | Very common in ERP/security |
| Stale embeddings | Documents updated but vectors not regenerated | Common in production |
| Irrelevant context | Top-K includes marginally similar documents that confuse the LLM | Common |
| Multi-hop failures | Answer requires combining facts from two or more documents | Common for complex queries |

> **Empirical benchmark:** Naive RAG retrieval failure rates in production enterprise corpora range from 20–30% (Gao et al., 2023). Each advanced layer reduces a specific subset of these failures.

---

## 2.3 Advanced RAG — Five Enhancement Layers

The layers below are ordered by return on investment. Implement them in this sequence.

### 2.3.1 Layer 1 — Hybrid Retrieval (Semantic + BM25 Lexical)

**Failure addressed:** Identifier misses and phrasing mismatches.

**Motivation.** Neural embedding models learn semantic similarity from natural language training corpora. They are poor at distinguishing exact identifiers: `CVE-2024-12345` and `CVE-2024-12346` are nearly identical in embedding space but refer to entirely different vulnerabilities. BM25, a classical term-frequency algorithm, is exact-match strong and complementary to semantic search.

**Figure 2.1 — Hybrid Retrieval with Reciprocal Rank Fusion**

```
Query
  │
  ├─────────────────────────────────┐
  │                                 │
  ▼                                 ▼
Semantic search               BM25 lexical search
(ChromaDB / pgvector)         (rank_bm25)
  │                                 │
  │  ranked list (semantic)         │  ranked list (lexical)
  └─────────────────┬───────────────┘
                    │
                    ▼
          Reciprocal Rank Fusion (RRF)
          score(doc) = Σ 1 / (k + rank_i)
                    │
                    ▼
           Unified ranked results
```

**Implementation:**

```python
def reciprocal_rank_fusion(
    semantic_results: list[str],
    lexical_results: list[str],
    k: int = 60
) -> list[str]:
    scores: dict[str, float] = {}
    for rank, doc_id in enumerate(semantic_results):
        scores[doc_id] = scores.get(doc_id, 0) + 1 / (k + rank + 1)
    for rank, doc_id in enumerate(lexical_results):
        scores[doc_id] = scores.get(doc_id, 0) + 1 / (k + rank + 1)
    return sorted(scores, key=scores.get, reverse=True)
```

*Note: The constant `k=60` was found empirically by Cormack et al. (2009) to produce near-optimal fusion across a range of retrieval tasks.*

---

### 2.3.2 Layer 2 — Cross-Encoder Re-ranking

**Failure addressed:** Irrelevant context slipping through initial retrieval.

**Motivation.** Bi-encoder models (the default in vector search) embed the query and document independently, then compare vectors. Cross-encoders take the query and document *together* as input, enabling full attention between them — this is more accurate but slower.

**Figure 2.2 — Two-Stage Retrieval with Re-ranking**

```
Query
  │
  ▼
Stage 1: Hybrid retrieval (fast, approximate)
  → Top-50 candidates
  │
  ▼
Stage 2: Cross-encoder re-ranking (slow, precise)
  For each (query, candidate) pair:
    score = cross_encoder.predict(query + candidate)
  → Top-5 by cross-encoder score
  │
  ▼
LLM generation with high-precision context
```

**Implementation:**

```python
from sentence_transformers import CrossEncoder

reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")

def rerank(query: str, candidates: list[str], top_k: int = 5) -> list[str]:
    pairs = [(query, doc) for doc in candidates]
    scores = reranker.predict(pairs)
    ranked = sorted(zip(candidates, scores), key=lambda x: x[1], reverse=True)
    return [doc for doc, _ in ranked[:top_k]]
```

**Impact:** Combined with hybrid retrieval, cross-encoder re-ranking reduces retrieval failure rates by up to 67% compared to naive RAG. Cost: one model inference per candidate — batch to amortize.

---

### 2.3.3 Layer 3 — HyDE (Hypothetical Document Embeddings)

**Failure addressed:** Phrasing gap between short user queries and long technical documents.

**Motivation.** A user query such as "motor running hot" is a conversational fragment. The document that answers it may use formal terminology ("thermal runaway in brushless DC motor armature windings"). The embedding distance between these two phrasings is large. HyDE bridges this gap by having the LLM generate a hypothetical answer and embedding *that* instead of the raw query (Gao et al., 2022).

**Figure 2.3 — HyDE Query Expansion**

```
User Query: "motor running hot"
     │
     ▼
LLM generates hypothetical answer
(cheap, fast model — Haiku)
     │
     ▼
Hypothetical answer: "Thermal runaway in brushless motors
  can be caused by excessive current draw, inadequate
  cooling, or bearing failure..."
     │
     ▼
Embed the hypothetical answer (not the query)
     │
     ▼
Vector search over document corpus
  → Higher semantic alignment to technical documents
```

**Implementation:**

```python
async def hyde_retrieve(query: str, collection, llm_client) -> list[str]:
    response = llm_client.messages.create(
        model="claude-haiku-4-5-20251001",   # fast and cheap for this step
        max_tokens=256,
        messages=[{
            "role": "user",
            "content": f"Write a technical paragraph that would directly answer: {query}"
        }]
    )
    hypothetical = response.content[0].text
    results = collection.query(query_texts=[hypothetical], n_results=10)
    return results["documents"][0]
```

**Impact:** 15–25% recall improvement on technical corpora. Use a fast, inexpensive model (Haiku) for this step to minimize latency and cost overhead.

**Newer alternative:** HyPE (Hypothetical Prompt Embeddings) generates hypothetical queries at *index time*, eliminating the per-query LLM call. Appropriate when the query distribution is predictable.

---

### 2.3.4 Layer 4 — Contextual Compression

**Failure addressed:** Hallucination caused by noise in long retrieved documents.

**Motivation.** A retrieved document may be three pages long. The relevant passage is one paragraph. Injecting the full document adds noise, burns context tokens, and increases the probability that the LLM attends to irrelevant content and produces hallucinated or confabulated answers.

**Implementation:**

```python
async def compress_documents(query: str, documents: list[str], llm_client) -> list[str]:
    compressed = []
    for doc in documents:
        response = llm_client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=512,
            messages=[{
                "role": "user",
                "content": (
                    f"Extract only the passages directly relevant to this question:\n"
                    f"Question: {query}\n\nDocument:\n{doc}\n\n"
                    f"If nothing is relevant, respond with exactly: NOT RELEVANT"
                )
            }]
        )
        result = response.content[0].text
        if result.strip() != "NOT RELEVANT":
            compressed.append(result)
    return compressed
```

**Impact:** Up to 40% reduction in hallucination rate when combined with re-ranking. This layer also reduces token consumption per generation call, directly reducing cost.

---

### 2.3.5 Layer 5 — GraphRAG

**Failure addressed:** Multi-hop queries that require combining facts across documents.

**Motivation.** Single-step vector retrieval retrieves documents similar to the query. It cannot traverse relationships. A question such as "Which suppliers have both a quality incident on record AND a lead time above four weeks for Category A parts?" requires joining data from at least two document types. GraphRAG indexes entities and relationships at ingest time (Edge et al., 2024).

**Figure 2.4 — GraphRAG Knowledge Graph Structure**

```
Parts ──[supplied_by]──► Suppliers ──[has_incident]──► Incident Records
  │                          │
  └──[classified_as]──► Categories
                             │
                        [lead_time_days]
```

**Query flow:**
1. At index time: extract entities and relationships from documents → build knowledge graph
2. At query time: traverse graph to find multi-hop answers; combine with vector retrieval for synthesis

**Tools:** Microsoft GraphRAG library, Neo4j with LLM-assisted extraction, LlamaIndex KnowledgeGraph index.

**Cost:** Significant upfront investment to build and maintain the graph. Justified only when:
- Cross-document relationship queries are frequent and cannot be reformulated
- Compliance checks require relationship traversal ("which materials touch multiple safety classifications?")
- Supplier/part relationship analysis is a core use case

---

## 2.4 Full Advanced RAG Pipeline

**Figure 2.5 — Complete Advanced RAG Pipeline**

```
User Query
     │
     ▼
[Optional] HyDE: generate hypothetical answer, embed it
     │
     ▼
Hybrid Retrieval: semantic + BM25 → fuse with RRF → Top-50 candidates
     │
     ▼
Cross-Encoder Re-ranking: score (query, candidate) pairs → Top-10
     │
     ▼
Contextual Compression: extract relevant passages → lean context
     │
     ▼
LLM Generation: answer with citations
     │
     ▼
Confidence Check: if retrieval score < threshold → escalate or flag
     │
     ▼
Response
```

Each layer adds latency and cost. In practice, apply only the layers that measurably address failure modes present in your specific corpus and query distribution. Measure before adding; measure after.

---

## 2.5 Vector Database Selection

**Table 2.2 — Vector Database Comparison**

| Database | Deployment Model | Scale | Best For | Key Tradeoff |
|----------|-----------------|-------|----------|-------------|
| **Pinecone** | Fully managed SaaS | Billions of vectors | Turnkey enterprise, no ops burden | Vendor lock-in; cost at scale |
| **Weaviate** | OSS + managed | Large | Knowledge graphs, GraphQL queries | Operational complexity if self-hosted |
| **Milvus** | OSS, cloud-native | Billions, GPU | Massive scale on Kubernetes | High ops overhead |
| **Qdrant** | OSS + cloud | Large | Complex metadata filtering | Smaller ecosystem |
| **ChromaDB** | OSS, in-process | < 10M vectors | Local dev, rapid prototyping | Not production-scale |
| **pgvector** | Postgres extension | Medium | Teams already on Postgres | Slower than purpose-built at large scale |

**Selection heuristic:**
- For demos and prototypes: ChromaDB — zero setup, in-process.
- For teams already on Postgres: pgvector first — no new service to operate. Migrate when performance requires it.
- For production requiring managed SLAs: Pinecone.
- For complex metadata filtering on part attributes or payloads: Qdrant.

---

## 2.6 Embedding Model Selection

**Table 2.3 — Embedding Model Reference**

| Model | Dimensions | Speed | Appropriate Context |
|-------|-----------|-------|---------------------|
| `all-MiniLM-L6-v2` | 384 | Very fast | Local dev, latency-sensitive prototype |
| `all-mpnet-base-v2` | 768 | Fast | Higher quality, still local |
| `text-embedding-3-small` (OpenAI) | 1536 | API call | Production, high-quality retrieval |
| `amazon.titan-embed-text-v2` | 1024 | API call | AWS Bedrock integrations |

For local development: `all-MiniLM-L6-v2` via `sentence-transformers`. Fast, no API key required.

---

## 2.7 Failure Diagnosis Reference

**Table 2.4 — RAG Failure Symptom Diagnosis**

| Observed Symptom | Likely Cause | Targeted Fix |
|-----------------|-------------|-------------|
| Correct document not retrieved | Phrasing mismatch | Add HyDE or multi-query expansion |
| Part numbers / IDs missed | Semantic-only retrieval | Add BM25 hybrid retrieval |
| Wrong documents at top of results | Noisy corpus, bi-encoder limitations | Add cross-encoder re-ranking |
| LLM confused by retrieved context | Too many irrelevant passages | Add contextual compression |
| Outdated answers | Stale embeddings | Implement incremental re-embedding on document update |
| Multi-hop query fails | Single-step retrieval cannot traverse relationships | GraphRAG or agentic multi-step retrieval |

---

## 2.8 Key Terms

| Term | Definition |
|------|-----------|
| **RAG** | Retrieval-Augmented Generation: a pattern that retrieves relevant documents at inference time and injects them into the LLM context |
| **Dense retrieval** | Semantic search using vector embeddings and cosine similarity |
| **BM25** | Best Match 25: a classical lexical ranking function based on term frequency and document length normalization |
| **Hybrid retrieval** | Combining dense and lexical search, typically fused with Reciprocal Rank Fusion |
| **Reciprocal Rank Fusion (RRF)** | A rank fusion algorithm that combines ranked lists by summing inverse rank scores |
| **Bi-encoder** | An embedding architecture that encodes query and document independently |
| **Cross-encoder** | A model that jointly encodes query and document, enabling full attention between them |
| **Re-ranking** | A second-stage scoring pass that reorders an initial candidate set for precision |
| **HyDE** | Hypothetical Document Embeddings: a technique that embeds a generated hypothetical answer rather than the raw query |
| **Contextual compression** | Post-retrieval extraction of only the relevant passages from a retrieved document |
| **GraphRAG** | A RAG variant that indexes entities and relationships for multi-hop query answering |
| **Vector database** | A database optimized for storing and querying high-dimensional embedding vectors |
| **Top-K retrieval** | Returning the K most similar documents by vector distance |
| **Hallucination** | An LLM generating factually incorrect content not grounded in retrieved evidence |

---

## 2.9 Summary

RAG is the standard architecture for grounding LLM responses in domain-specific documents. Naive RAG — embed, search, generate — provides a useful baseline but fails on identifier lookups, phrasing mismatches, multi-hop queries, and noisy retrieval in 20–30% of production queries.

The advanced RAG pipeline adds five targeted layers: hybrid retrieval (highest ROI, lowest complexity), cross-encoder re-ranking (highest precision improvement), HyDE (best for phrasing gaps), contextual compression (reduces hallucination and token cost), and GraphRAG (for multi-hop relationship queries). These layers should be applied in ROI order against measured failures in a specific corpus, not added preemptively.

---

## 2.10 References

1. Lewis, P., Perez, E., Piktus, A., et al. (2020). **Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks**. *NeurIPS 2020*. https://arxiv.org/abs/2005.11401

2. Gao, Y., Xiong, Y., Gao, X., et al. (2023). **Retrieval-Augmented Generation for Large Language Models: A Survey**. https://arxiv.org/abs/2312.10997

3. Gao, L., Ma, X., Lin, J., & Callan, J. (2022). **Precise Zero-Shot Dense Retrieval without Relevance Labels (HyDE)**. *ACL 2023*. https://arxiv.org/abs/2212.10496

4. Edge, D., Trinh, H., Cheng, N., et al. (2024). **From Local to Global: A Graph RAG Approach to Query-Focused Summarization** (Microsoft). https://arxiv.org/abs/2404.16130

5. Cormack, G. V., Clarke, C. L. A., & Buettcher, S. (2009). **Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods**. *SIGIR 2009*.

6. Robertson, S., & Zaragoza, H. (2009). **The Probabilistic Relevance Framework: BM25 and Beyond**. *Foundations and Trends in Information Retrieval*.

---

## 2.11 Review Questions

1. A procurement analyst searches for "P-00123-B shortage" and the system returns documents about general inventory policy rather than the specific part. Which failure mode is this? Which RAG layer should be added first, and why?

2. Explain in your own words why BM25 is complementary to semantic (dense) retrieval rather than redundant with it. Give a concrete example of a query where each method succeeds and the other fails.

3. A system returns the correct document but the LLM still hallucinates details about the part specification. The retrieved document is 15 pages long. Which layer addresses this failure? Describe how it works.

4. Your team must choose between ChromaDB and pgvector for a production system that will serve ~2M document vectors. You already operate a PostgreSQL database. Which would you select and why?

5. A query asks: "Which of our tier-1 suppliers have both an on-time delivery rate below 90% AND supply a part used in the final assembly stage?" Explain why this query would fail in a standard RAG pipeline and what architecture change is required.
