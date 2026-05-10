# Chapter 7: ERP and Inventory Management — Domain Foundations

---

## Learning Objectives

By the end of this chapter, you should be able to:

1. Apply the EOQ, ROP, and safety stock formulas to real inventory scenarios.
2. Explain the MRP net requirements calculation and lead time offsetting.
3. Describe how BOM explosion produces total material requirements for a finished product.
4. Distinguish DDMRP from classical MRP and explain when each is appropriate.
5. Explain the Bullwhip Effect and its causes and mitigations.
6. Describe the integration architecture for AI/ML layers on top of SAP, Oracle, and Microsoft Dynamics ERPs.

---

## 7.1 Introduction

Building AI systems on top of ERP data requires fluency in the domain that ERP systems model. Without this, an engineer cannot recognize when an AI recommendation is domain-nonsense — syntactically valid JSON that proposes ordering 10,000 units of a part with a six-month shelf life, or a safety stock calculation that ignores lead time variability.

This chapter develops the domain vocabulary and quantitative foundations needed to build credible AI-augmented ERP systems. The formulas and concepts here are the vocabulary in which business stakeholders and domain experts communicate — and the vocabulary in which AI agents must operate if they are to be trusted.

---

## 7.2 Core Inventory Formulas

### 7.2.1 Economic Order Quantity (EOQ)

**Question answered:** How much should be ordered at once to minimize total inventory cost?

**Formula:**

$$EOQ = \sqrt{\frac{2 \times D \times S}{H}}$$

Where:
- $D$ = annual demand (units/year)
- $S$ = ordering cost per order ($) — administration, shipping, setup
- $H$ = holding cost per unit per year ($) — storage, insurance, capital cost, obsolescence

**Example:**

$$D = 10{,}000 \text{ units/year}, \quad S = \$50/\text{order}, \quad H = \$5/\text{unit/year}$$

$$EOQ = \sqrt{\frac{2 \times 10{,}000 \times 50}{5}} = \sqrt{100{,}000} \approx 316 \text{ units}$$

Ordering 316 units at a time minimizes the sum of ordering costs and holding costs.

**Figure 7.1 — EOQ Cost Curve**

```
Total cost
   │
   │          \           /
   │           \         /
   │            \       /
   │      holding\     /ordering
   │       cost   \   /  cost
   │                \ /
   │                 * ← EOQ (minimum total cost)
   └──────────────────────────────► Order quantity
```

**Real-world complications:**
- Supplier minimum order quantities override the theoretical EOQ
- Volume discounts change the effective holding cost $H$
- Shelf life limits (adhesives, chemicals, propellants) impose maximum order sizes
- AI opportunity: recalculate EOQ continuously as demand patterns shift rather than updating annually

---

### 7.2.2 Reorder Point (ROP)

**Question answered:** At what inventory level should a new order be triggered?

**Formula:**

$$ROP = (D_{avg} \times LT) + SS$$

Where:
- $D_{avg}$ = average daily demand (units/day)
- $LT$ = lead time in days
- $SS$ = safety stock (units)

**Example:**

$$D_{avg} = 40 \text{ units/day}, \quad LT = 14 \text{ days}, \quad SS = 80 \text{ units}$$

$$ROP = (40 \times 14) + 80 = 560 + 80 = 640 \text{ units}$$

When inventory drops to 640 units, place a replenishment order. At that level, you have enough to cover average demand during the lead time, plus 80 units of buffer against variability.

---

### 7.2.3 Safety Stock

**Question answered:** How large should the buffer against variability be?

**Simple formula (demand variability only):**

$$SS = Z \times \sigma_d \times \sqrt{LT}$$

**Full formula (demand + lead time variability):**

$$SS = Z \times \sqrt{LT \times \sigma_d^2 + D_{avg}^2 \times \sigma_{LT}^2}$$

**Service level Z values:**

| Service Level | Z Factor |
|-------------|---------|
| 90% | 1.28 |
| 95% | 1.65 |
| 99% | 2.33 |
| 99.9% | 3.09 |

**Example (full formula):**

$$Z = 1.65, \quad LT = 14, \quad \sigma_d = 8 \text{ units/day}, \quad D_{avg} = 40, \quad \sigma_{LT} = 2 \text{ days}$$

$$SS = 1.65 \times \sqrt{14 \times 8^2 + 40^2 \times 2^2}$$
$$= 1.65 \times \sqrt{896 + 6400}$$
$$= 1.65 \times \sqrt{7296}$$
$$= 1.65 \times 85.4 \approx 141 \text{ units}$$

**AI opportunity:** Safety stock is a formula with real-time inputs. If an AI agent can access current $\sigma_d$ and $\sigma_{LT}$ from live transaction data (rather than annual snapshots), safety stock becomes dynamic — adjusting automatically as supplier reliability changes or demand volatility spikes.

---

### 7.2.4 Net Requirements (MRP Core Calculation)

**Formula:**

$$Net\ Requirement = Gross\ Requirement - On\text{-}Hand + Safety\ Stock - Scheduled\ Receipts$$

Where:
- **Gross Requirement** = demand from MPS or parent assembly BOM explosion
- **Scheduled Receipts** = material already ordered and in transit
- **Safety Stock** = minimum buffer to maintain

**Example:**

$$Gross = 500, \quad On\text{-}Hand = 80, \quad Receipts = 100, \quad SS = 50$$

$$Net = 500 - 80 - 100 + 50 = 370 \text{ units}$$

Place an order for 370 units (or the next EOQ increment above 370).

---

## 7.3 Material Requirements Planning (MRP)

### 7.3.1 Bill of Materials (BOM) Structure

The BOM is the central data structure of MRP — a hierarchical tree that defines every component required to produce one unit of a finished good.

**Figure 7.2 — BOM Hierarchy Example**

```
Widget Assembly (1 unit)
├── Subassembly A (2 units per Widget)
│   ├── Component X (3 per Subassembly A → 6 total per Widget)
│   └── Component Y (1 per Subassembly A → 2 total per Widget)
├── Subassembly B (1 unit per Widget)
│   ├── Component X (2 per Subassembly B → 2 total per Widget)  ← shared component
│   └── Component Z (4 per Subassembly B → 4 total per Widget)
└── Raw Material M (5 units per Widget)

Total Component X per Widget = 6 (via A) + 2 (via B) = 8 units
```

**BOM explosion** is a depth-first traversal of this tree. MRP must traverse the entire tree and aggregate across all paths to compute true gross requirements. This is why a single BOM error can propagate incorrect demand signals to every component in the tree.

### 7.3.2 Lead Time Offsetting (Time-Phasing)

MRP works backward from the due date through each component's lead time:

**Figure 7.3 — Lead Time Offsetting Timeline**

```
Week:      0        1        2        3        4        5
           │        │        │        │        │        │
           │◄──────── Component X lead time: 3 weeks ──────►│
                                               │◄────────────►│
                                          Subassembly A
                                          lead time: 2 weeks
                                                         │◄──►│
                                                    Widget assembly
                                                    (Week 5 due)
           │
           ▼
     Order Component X
     (Week 0)
```

If the Widget is needed at Week 5:
- Subassembly A has a 2-week lead time → must start Week 3
- Component X (feeds A) has a 3-week lead time → must be ordered by Week 0

MRP computes this backward pass automatically for all parts simultaneously.

### 7.3.3 MRP II — Manufacturing Resource Planning

MRP II extends material-focused MRP to include:

| Extension | What it adds |
|-----------|-------------|
| **Capacity planning** | Are machines/workers available for planned operations? |
| **Labor planning** | Headcount requirements by work center and period |
| **Financial integration** | Cash flow impact of planned orders |
| **Feedback loop** | Actual vs. planned usage from the production floor updates future plans |

---

## 7.4 Inventory Classification

### 7.4.1 ABC Analysis

ABC analysis classifies inventory by cumulative value contribution — the Pareto principle applied to inventory management.

**Table 7.1 — ABC Classification**

| Class | Value Contribution | % of SKUs | Control Approach |
|-------|--------------------|-----------|-----------------|
| A | 70–80% | 10–15% | Tight: frequent cycle counts, tight safety stock, senior buyer attention |
| B | 15–20% | 20–30% | Moderate: quarterly review, standard safety stock |
| C | 5–10% | 50–70% | Minimal: bulk orders, infrequent physical counts |

**Safety-critical exception:** In aerospace and defense manufacturing, criticality (no substitutes, no alternative sourcing) overrides ABC classification. A $5 O-ring that is single-sourced with no substitutes receives A-level control treatment regardless of its dollar value contribution. A production line stoppage caused by a $5 part is as costly as one caused by a $5,000 part.

### 7.4.2 Cycle Counting

Physical inventory verification without a full facility shutdown:
- Count a rotating subset of inventory items on a continuous rolling basis
- Frequency scales with ABC class: A items weekly or monthly, B quarterly, C annually
- **AI opportunity:** Predict which cycle counts are most likely to reveal discrepancies by flagging items with high transaction velocity, recent supplier changes, anomalous consumption patterns, or long intervals since last count

---

## 7.5 Supply Chain Dynamics

### 7.5.1 The Bullwhip Effect

Small demand variation at the customer produces exponentially larger demand swings upstream in the supply chain — an amplification phenomenon first formalized by Lee et al. (1997).

**Figure 7.4 — Bullwhip Effect Amplification**

```
Tier:           Demand Variation

Customer        ±10 units/week
Retailer        ±20 units/week    (adds safety buffer)
Wholesaler      ±40 units/week    (adds more buffer)
Manufacturer    ±80 units/week    (adds more buffer)
Raw material    ±160 units/week   (adds more buffer)
supplier
```

**Primary causes:**
1. Forecast error accumulation at each tier
2. Order batching (ordering weekly instead of daily amplifies variability)
3. Safety stock stacking (each tier adds its own buffer on top of the tier below)
4. Price speculation (forward buying during promotions)

**Mitigations:**
- Share actual point-of-sale data upstream (eliminates tier-by-tier forecast divergence)
- Vendor-Managed Inventory (VMI) — supplier owns and replenishes stock at the customer site
- Reduce lead times (shorter lead times require smaller safety buffers)
- Align order frequencies across tiers

### 7.5.2 DDMRP vs. Classical MRP

**Table 7.2 — MRP vs. DDMRP Comparison**

| Dimension | Classical MRP | DDMRP |
|-----------|--------------|-------|
| Philosophy | Push: forecast drives orders | Pull: actual demand signals replenishment |
| Buffer placement | Safety stock at every stocking point | Strategic decoupling points only |
| Sensitivity to forecast error | High — bad forecast = wrong orders | Lower — responds to actual demand |
| Lead time dependency | High | Lower (decoupled at buffer points) |
| Best for | Stable, predictable demand | Variable, complex supply chains |

**Decoupling point:** A BOM level at which a DDMRP buffer is placed. Below this point, the system responds to actual demand. Above it, forecast-driven planning continues. Strategic placement of decoupling points reduces the Bullwhip Effect by inserting a demand signal reset at each point.

---

## 7.6 ERP Platforms — Engineering Integration View

### 7.6.1 SAP

**Architecture:** Client-server, ABAP language for customization, SAP HANA in-memory database for S/4HANA.

**Integration paths:**

| Method | Purpose |
|--------|---------|
| **BAPIs** (Business Application Programming Interfaces) | SAP-provided function modules for external systems to read/write ERP data |
| **IDocs** (Intermediate Documents) | Structured XML/EDI format for asynchronous data exchange |
| **REST APIs** (S/4HANA) | Modern RESTful interface via SAP Business Technology Platform |
| **ABAP** | Procedural language for internal customization; avoid for AI integration |

**AI integration pattern:** Extract data via SAP REST APIs → process in Python agent → write results back via BAPI or REST. Keep Python outside SAP.

### 7.6.2 Oracle ERP (Fusion / EBS)

**Architecture:** Java-based, Oracle Database back-end, web services for integration.

**Integration paths:**

| Method | Purpose |
|--------|---------|
| **Oracle Integration Cloud (OIC)** | Managed middleware for connecting Oracle ERP to external services |
| **SOAP/REST APIs** | Standard web service interfaces for reading and writing ERP data |
| **Business Events** | Subscribe to ERP domain events (order created, inventory adjusted) for event-driven processing |

**AI integration pattern:** Subscribe to Oracle business events → process in Python agent → call back via REST API.

### 7.6.3 Microsoft Dynamics 365

**Architecture:** Cloud-native, .NET/Azure stack, Dataverse as the underlying data platform.

**Integration paths:**

| Method | Purpose |
|--------|---------|
| **Power Platform** | Power Apps (low-code UI), Power Automate (workflow), Power BI (analytics) |
| **C# / .NET SDK** | Full-code customizations and custom API endpoints |
| **Dataverse REST API** | Direct data access for all Dynamics entities |
| **Azure OpenAI / Copilot Studio** | First-class AI integration path for Dynamics data |

**AI integration pattern:** Most AI-native of the three. Azure OpenAI integration is first-class. Copilot Studio builds custom AI assistants on top of Dynamics data without complex middleware.

### 7.6.4 Common Integration Architecture

**Figure 7.5 — Cross-ERP AI Integration Pattern**

```
ERP System (SAP / Oracle / Dynamics)
      │ events via API, webhook, or CDC
      ▼
Middleware (MuleSoft, Azure Integration Services, custom Python)
      │
      ▼
Message Bus (Kafka, Azure Service Bus, SQS)
      │
      ▼
Data Platform (Snowflake, Synapse, BigQuery)
      │
      ▼
AI/ML Layer (custom agents, LLMs, forecasting models)
      │ recommendations and decisions
      ▼
ERP Write-back API
```

---

## 7.7 Terminology Reference

**Table 7.3 — ERP and Supply Chain Term Glossary**

| Term | Definition |
|------|-----------|
| **MPS** | Master Production Schedule — time-phased plan of what to produce and when |
| **MRP** | Material Requirements Planning — calculates what materials to order and when |
| **BOM** | Bill of Materials — hierarchical parts list for a product |
| **Routing** | Step-by-step manufacturing operations sequence with times and work centers |
| **Work center** | A machine, machine group, or set of workers with defined capacity |
| **Pegging** | Tracing a material requirement backward to its originating order or demand |
| **Lead time offsetting** | Backward-scheduling from a due date through component lead times |
| **ROP** | Reorder Point — inventory level that triggers a new replenishment order |
| **EOQ** | Economic Order Quantity — order size that minimizes total ordering + holding cost |
| **Safety stock** | Buffer inventory held against demand and lead time variability |
| **Cycle counting** | Rolling physical inventory verification (subset counted continuously) |
| **ABC analysis** | Value-based classification of inventory items by cumulative revenue contribution |
| **VMI** | Vendor-Managed Inventory — supplier owns and replenishes inventory at customer site |
| **DDMRP** | Demand-Driven MRP — pull-based planning using strategic buffer decoupling points |
| **Decoupling point** | BOM level at which a DDMRP buffer is placed to absorb demand variability |
| **Bullwhip Effect** | Amplification of demand variability as signals travel upstream through a supply chain |
| **COGS** | Cost of Goods Sold |
| **SKU** | Stock Keeping Unit — a unique identifier for a specific inventory item |

---

## 7.8 AI/ML in Supply Chain — Current State

**Demand forecasting:** ML models (XGBoost, LSTMs, Transformers) outperform classical time series methods (ARIMA, exponential smoothing) when rich feature sets are available: promotions, macroeconomic signals, competitor data, seasonal effects.

**Anomaly detection:** Isolation forests and LSTM autoencoders flag unusual demand spikes or consumption patterns before they cause stockouts or overstock accumulation.

**Supplier risk scoring:** Classification models trained on supplier history (on-time delivery rate, quality incident frequency, financial health signals) predict future reliability.

**LLM agents for procurement:** Process unstructured data (supplier emails, commodity price feeds, news about supply disruptions) to generate procurement recommendations with reasoning.

**Key framing:** LLM agents augment deterministic planning systems; they do not replace them. The MRP engine remains the source of truth. LLMs help planners understand, navigate, and respond to MRP output faster than manual analysis allows.

---

## 7.9 Summary

ERP domain knowledge provides the vocabulary and quantitative foundations needed to build trustworthy AI-augmented supply chain systems. The formulas — EOQ, ROP, safety stock, net requirements — are not academic exercises. They are the calculations that AI agents must either compute correctly or refuse to compute. An agent that proposes ordering 10 units when the net requirement is 370 is producing a wrong answer that domain knowledge makes immediately apparent.

The MRP framework (BOM explosion, lead time offsetting, net requirements) provides the context in which AI agents operate. The ERP integration patterns (CDC, REST APIs, Kafka) provide the technical path for agents to read from and write to these systems at production quality.

---

## 7.10 References

1. Silver, E. A., Pyke, D. F., & Thomas, D. J. (2017). **Inventory and Production Management in Supply Chains** (4th ed.). CRC Press.

2. Chopra, S., & Meindl, P. (2021). **Supply Chain Management: Strategy, Planning, and Operation** (7th ed.). Pearson.

3. Lee, H. L., Padmanabhan, V., & Whang, S. (1997). **The Bullwhip Effect in Supply Chains**. *Harvard Business Review*. https://hbr.org/1997/03/the-bullwhip-effect-in-supply-chains

4. Orlicky, J. (1975). **Material Requirements Planning**. McGraw-Hill.

5. Ptak, C., & Smith, C. (2016). **Demand Driven Material Requirements Planning (DDMRP)** (2nd ed.). Industrial Press.

---

## 7.11 Review Questions

1. A part has annual demand $D = 5{,}000$ units, ordering cost $S = \$80$, and holding cost $H = \$4$/unit/year. Calculate the EOQ and state what it means operationally.

2. For the same part, average daily demand is 14 units, lead time is 10 days, and safety stock is 60 units. Calculate the ROP and explain at what inventory level an order should be triggered.

3. A finished assembly requires two units of Part X via Subassembly A (3 per A) and one unit of Subassembly B (2 Part X per B). The forecast calls for 100 finished assemblies. What is the gross requirement for Part X? Show your BOM explosion.

4. An AI agent proposes reducing safety stock for a critical aerospace fastener by 60% to improve working capital. The fastener is single-sourced with a lead time standard deviation of 8 days. Evaluate this recommendation using the full safety stock formula at a 99% service level.

5. Your ERP team uses SAP S/4HANA. A data scientist wants to pull live inventory data into a Python forecasting model every 5 minutes. Describe two integration approaches and their tradeoffs.
