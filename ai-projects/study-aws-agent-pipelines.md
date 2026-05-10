# Chapter 9: AWS Infrastructure for Agent Pipelines

---

## Learning Objectives

By the end of this chapter, you should be able to:

1. Explain the role of Lambda, SQS, SNS, MSK, DynamoDB, Bedrock, and Step Functions in a production agent pipeline.
2. Select the appropriate AWS service for a given agent infrastructure requirement (async messaging, state persistence, HITL pause-resume).
3. Implement Lambda handlers, SQS producers and consumers, SNS publishers, and DynamoDB checkpoint operations in Python.
4. Design a complete reference architecture for an agentic supply chain system on AWS.
5. Apply cost controls and failure safeguards appropriate to production LLM workloads.

---

## 9.1 Introduction

Deploying agentic AI systems to production requires cloud infrastructure that can handle asynchronous, long-running, stateful workloads. Traditional web application patterns — synchronous request/response, stateless compute — are insufficient for agents that may run for minutes, pause for human review, retry failed steps, and produce append-only audit logs.

AWS provides a set of managed services that map directly onto the requirements of agent pipelines. This chapter covers seven core services in depth, with the implementation detail needed to use them confidently in both production code and technical interviews.

The objective is not AWS certification breadth. It is operational fluency with the services that directly enable agentic AI at scale.

---

## 9.2 Lambda — Serverless Agent Invocations

### 9.2.1 What It Is

AWS Lambda is an event-driven serverless compute service. Code runs in response to triggers (SQS messages, API Gateway calls, EventBridge rules) without server provisioning. Lambda scales from zero to thousands of concurrent executions automatically.

### 9.2.2 Agent Pipeline Integration Points

**Figure 9.1 — Lambda Trigger Sources in an Agent Pipeline**

```
ERP Change Event
      │
      ▼
EventBridge (schedule or pattern-match)
      │
      ▼
SQS Queue ──► Lambda: agent-orchestrator ──► Bedrock / Anthropic API
                      │
                      ├──► Tool Lambda: query-rds
                      ├──► Tool Lambda: query-opensearch
                      └──► Tool Lambda: call-supplier-api
```

### 9.2.3 Key Limits

| Limit | Value | Implication |
|-------|-------|-------------|
| Max execution time | 15 minutes | Agents exceeding this must use ECS tasks or Step Functions |
| Max memory | 10 GB | Sufficient for most Python agents; not sufficient for local model inference |
| Package size | 250 MB unzipped | Use Lambda Layers or container images for large ML dependencies |
| Cold start | 100 ms – 3 s | Use provisioned concurrency for latency-sensitive orchestrators |

### 9.2.4 Lambda Handler Pattern

```python
import json
import asyncio
from agent import run_supply_chain_agent

def handler(event: dict, context) -> dict:
    """
    Triggered by SQS message or API Gateway POST.
    event['body'] contains the JSON payload.
    """
    body = json.loads(event.get('body', '{}'))
    task = body.get('task', 'check_inventory')
    params = body.get('params', {})

    result = asyncio.run(run_supply_chain_agent(task=task, params=params))

    return {
        'statusCode': 200,
        'body': result.model_dump_json(),
        'headers': {'Content-Type': 'application/json'}
    }
```

**When Lambda is wrong:**
- Agent execution exceeds 15 minutes → use ECS Fargate task or Step Functions
- GPU inference required → use SageMaker or ECS with GPU instance type
- Persistent in-memory state needed across invocations → use ECS (stateful container)

---

## 9.3 SQS — Asynchronous Task Queuing

### 9.3.1 What It Is

Amazon SQS is a fully managed message queue. Producers enqueue messages; consumers receive, process, and delete them. SQS decouples producer and consumer throughput.

### 9.3.2 Agent Pipeline Integration Points

- Decouple ERP event bursts from agent processing: events arrive at peak rate; agents consume at their capacity
- HITL approval queue: checkpoint IDs wait for human decision
- Dead-letter queue (DLQ): after N processing failures, messages route here for analysis

### 9.3.3 Queue Types

| Type | Delivery | Ordering | Use Case |
|------|----------|----------|----------|
| **Standard** | At-least-once | Best-effort | Agent invocations, event processing |
| **FIFO** | Exactly-once | Strict | Financial transactions, ordered state machine transitions |

### 9.3.4 Critical Configuration Parameters

| Parameter | Purpose | Recommended Setting |
|-----------|---------|-------------------|
| `VisibilityTimeout` | How long a message is hidden after a consumer reads it. If processing fails, message reappears. | Set > max agent runtime + 30 s buffer |
| `MessageRetentionPeriod` | How long unprocessed messages are retained | 14 days (max) for resilience |
| `MaxReceiveCount` + DLQ | After N failures, route to DLQ | MaxReceiveCount = 3 |

### 9.3.5 Implementation

```python
import boto3
import json

sqs = boto3.client('sqs', region_name='us-east-1')

QUEUE_URL = 'https://sqs.us-east-1.amazonaws.com/123456789/agent-tasks'

# Enqueue a task
def enqueue_agent_task(task: str, params: dict) -> None:
    sqs.send_message(
        QueueUrl=QUEUE_URL,
        MessageBody=json.dumps({'task': task, 'params': params})
    )

# Consume and process (manual poll — in Lambda, SQS triggers automatically)
def poll_and_process() -> None:
    response = sqs.receive_message(
        QueueUrl=QUEUE_URL,
        MaxNumberOfMessages=1,
        WaitTimeSeconds=20   # long polling: reduce empty responses
    )
    for msg in response.get('Messages', []):
        try:
            process(json.loads(msg['Body']))
            sqs.delete_message(
                QueueUrl=QUEUE_URL,
                ReceiptHandle=msg['ReceiptHandle']
            )
        except Exception:
            pass   # message reappears after VisibilityTimeout expires
```

---

## 9.4 SNS — Fan-Out Notifications

### 9.4.1 What It Is

Amazon SNS is a publish-subscribe messaging service. A single published message is delivered to all subscribers simultaneously.

### 9.4.2 Agent Pipeline Use Cases

- HITL notifications: agent escalates → SNS publishes → email + Slack + mobile push notified in parallel
- Alert broadcasting: supplier alert detected → multiple teams notified at once

### 9.4.3 Implementation

```python
sns = boto3.client('sns')

def notify_approval_required(checkpoint_id: str, value_usd: float, confidence: float) -> None:
    sns.publish(
        TopicArn='arn:aws:sns:us-east-1:123456789:procurement-approvals',
        Subject='[ACTION REQUIRED] Purchase Order Pending Approval',
        Message=json.dumps({
            'checkpoint_id': checkpoint_id,
            'value_usd': value_usd,
            'confidence': confidence,
            'review_url': f'https://your-app.com/approvals/{checkpoint_id}'
        })
    )
```

**Figure 9.2 — SQS vs. SNS Positioning**

```
SQS (Queue):                        SNS (Topic):
Producer ──► Queue ──► Consumer     Publisher ──► Topic ──► Subscriber A
                                                       ──► Subscriber B
One-to-one, consumed and deleted    One-to-many, fan-out, not deleted

Common pattern: SNS ──► multiple SQS queues (fan-out with per-consumer queue isolation)
```

---

## 9.5 MSK — Managed Kafka for Event Streaming

### 9.5.1 What It Is

Amazon MSK (Managed Streaming for Apache Kafka) is a fully managed Kafka service. It provides high-throughput, ordered, replayable event streams.

### 9.5.2 Agent Pipeline Integration Points

- Change Data Capture from ERP systems: every inventory change → Kafka topic
- Real-time demand signal aggregation
- Event sourcing: the Kafka topic *is* the append-only event log

### 9.5.3 Core Kafka Concepts

| Concept | Definition |
|---------|-----------|
| **Topic** | A named, ordered, immutable log (e.g., `inventory.changes`) |
| **Partition** | A topic split into parallel segments; messages with the same key go to the same partition |
| **Consumer Group** | A set of consumers sharing a topic's partitions; each partition is consumed by exactly one member |
| **Offset** | A position in a partition; consumers track their offset and resume from it on restart |
| **Retention** | Messages are kept for a configured period (default 7 days), enabling replay |

**Figure 9.3 — Kafka Consumer Group Partition Assignment**

```
Topic: inventory.changes (3 partitions)

Partition 0 ──► Consumer A  │
Partition 1 ──► Consumer B  │ Consumer Group "agent-processors"
Partition 2 ──► Consumer C  │

If Consumer B fails → Partition 1 reassigned to A or C (rebalance)
```

### 9.5.4 SQS vs. Kafka Selection

**Use SQS when:** Simple queue semantics, message deleted after consumption, one consumer group, max 14-day retention, no replay.

**Use Kafka (MSK) when:** Multiple independent consumer groups need the same events; replay is required; strict ordering per entity key (e.g., all events for `part_id=P-001` in order); long retention.

---

## 9.6 DynamoDB — Agent State Checkpoints

### 9.6.1 What It Is

Amazon DynamoDB is a serverless NoSQL key-value and document database with single-digit millisecond reads and writes at any scale.

### 9.6.2 Why DynamoDB for Checkpoints

Checkpoint reads and writes are key-value lookups: given a `checkpoint_id`, return the checkpoint record. This is DynamoDB's core access pattern. RDS adds relational overhead that provides no value for this access pattern and introduces connection pool complexity when called from Lambda.

### 9.6.3 Data Model

```python
# DynamoDB item structure for agent checkpoints
{
    'PK': 'CHECKPOINT#cp-abc123',         # partition key
    'SK': 'META',                          # sort key
    'status': 'pending',                   # pending | approved | rejected
    'created_at': '2026-04-30T14:23:00Z',
    'expires_at': 1777000000,              # TTL attribute — DynamoDB auto-deletes
    'agent_state': {
        'messages': [...],
        'tool_results': [...],
        'proposed_action': {...},
        'confidence': 0.71
    },
    'metadata': {
        'action_type': 'create_purchase_order',
        'value_usd': 45000,
        'part_id': 'P-00123'
    }
}
```

### 9.6.4 Implementation

```python
import boto3
import time
from datetime import datetime

dynamodb = boto3.resource('dynamodb')
table = dynamodb.Table('AgentCheckpoints')

def save_checkpoint(checkpoint_id: str, agent_state: dict, metadata: dict) -> None:
    table.put_item(Item={
        'PK': f'CHECKPOINT#{checkpoint_id}',
        'SK': 'META',
        'status': 'pending',
        'created_at': datetime.utcnow().isoformat(),
        'agent_state': agent_state,
        'metadata': metadata,
        'expires_at': int(time.time()) + 7 * 24 * 3600   # TTL: 7 days
    })

def update_checkpoint_status(checkpoint_id: str, status: str, approver: str) -> None:
    table.update_item(
        Key={'PK': f'CHECKPOINT#{checkpoint_id}', 'SK': 'META'},
        UpdateExpression='SET #s = :status, approver_id = :approver, decision_at = :ts',
        ExpressionAttributeNames={'#s': 'status'},
        ExpressionAttributeValues={
            ':status': status,
            ':approver': approver,
            ':ts': datetime.utcnow().isoformat()
        }
    )
```

---

## 9.7 Bedrock — Managed Foundation Model Inference

### 9.7.1 What It Is

AWS Bedrock provides managed access to foundation models (Anthropic Claude, Amazon Titan, Meta Llama) without managing model infrastructure. Authentication uses IAM rather than API keys.

### 9.7.2 Direct API vs. Bedrock

| Dimension | Direct Anthropic API | Bedrock |
|-----------|---------------------|---------|
| Authentication | API key (secret) | IAM role (no exposed secret) |
| Network | Public internet | VPC endpoint (private) |
| Model availability | Always latest | Slight lag behind latest |
| Cost consolidation | Separate billing | Unified AWS bill |
| Audit trail | Custom | CloudTrail (automatic) |

**Selection heuristic:** Bedrock when security posture requires no API keys and requests must stay in the private network. Direct Anthropic API when model availability (latest releases) and simplicity are the priorities.

### 9.7.3 Implementation

```python
import boto3
import json

bedrock = boto3.client('bedrock-runtime', region_name='us-east-1')

def invoke_claude(prompt: str, max_tokens: int = 1024) -> str:
    response = bedrock.invoke_model(
        modelId='anthropic.claude-sonnet-4-5',
        body=json.dumps({
            'anthropic_version': 'bedrock-2023-05-31',
            'max_tokens': max_tokens,
            'messages': [{'role': 'user', 'content': prompt}]
        })
    )
    result = json.loads(response['body'].read())
    return result['content'][0]['text']
```

---

## 9.8 Step Functions — Durable Agentic Workflows

### 9.8.1 What It Is

AWS Step Functions is a serverless workflow orchestration service. It models workflows as state machines that persist their state across Lambda invocations and can pause indefinitely for human input.

### 9.8.2 WaitForTaskToken — Native HITL

The `WaitForTaskToken` resource integration pauses the state machine at a given state until a specific token is returned via `SendTaskSuccess`. This is the AWS-native pattern for HITL pause-resume.

**Figure 9.4 — Step Functions HITL State Machine**

```
[CheckInventory]
      │
      ▼
[EvaluateConfidence]
      │
      ├── confidence ≥ 0.85 ──► [AutoDraftPO] ──► End
      │
      └── confidence < 0.85 ──► [RequestHumanApproval]
                                    │ WaitForTaskToken
                                    │ (state machine paused)
                                    │
                             Human approves →
                             SendTaskSuccess(token)
                                    │
                                    ▼
                             [ExecuteApprovedAction] ──► End
```

**Step Functions definition (excerpt):**

```json
{
  "States": {
    "RequestHumanApproval": {
      "Type": "Task",
      "Resource": "arn:aws:states:::sqs:sendMessage.waitForTaskToken",
      "Parameters": {
        "QueueUrl": "https://sqs.../approval-queue",
        "MessageBody": {
          "TaskToken.$": "$$.Task.Token",
          "ProposedAction.$": "$.proposed_action"
        }
      },
      "TimeoutSeconds": 86400,
      "Next": "ExecuteApprovedAction"
    }
  }
}
```

When `TimeoutSeconds` expires without a response, Step Functions transitions to the `TimeoutError` state — the workflow does not stall silently.

---

## 9.9 Reference Architecture — Full Agent Pipeline on AWS

**Figure 9.5 — Complete AWS Agent Pipeline**

```
[ERP Change Event]
        │
        ▼
[EventBridge] ← pattern-match on inventory change event type
        │
        ▼
[SQS: inventory-events]
        │
        ▼
[Lambda: agent-orchestrator]
  ├── Reads context from DynamoDB
  ├── Calls Bedrock (or direct Anthropic API)
  └── Calls tool Lambdas:
        ├── query-rds (inventory DB)
        ├── query-opensearch (RAG)
        └── call-supplier-api
        │
        ▼
[Confidence evaluation]
        ├── HIGH → Lambda: execute-action → ERP Write-back API
        └── LOW  → Step Functions (WaitForTaskToken)
                       │
                  [SQS: approval-queue]
                       │
                  [SNS → email + Slack]
                       │
                  [Human approves via approval API]
                       │
                  [Step Functions: SendTaskSuccess]
                       │
                  [Lambda: execute-action → ERP API]

[All paths]
        │
        ▼
[CloudWatch Logs + Metrics]
[DynamoDB: audit trail]
[S3: append-only compliance archive]
```

---

## 9.10 Cost Controls

**Table 9.1 — Production Cost Control Measures**

| Control | Purpose | Implementation |
|---------|---------|---------------|
| Lambda reserved concurrency | Cap max concurrent executions | `aws lambda put-function-concurrency` |
| SQS DLQ + CloudWatch alarm | Alert on processing failures | DLQ + alarm on `ApproximateNumberOfMessagesVisible > 0` |
| Hard `max_steps` in agent code | Prevent runaway LLM token costs | See Chapter 5 (Token Budget) |
| Bedrock guardrails | Content filtering, topic denial | Configured in Bedrock console |
| Lambda timeout ≈ p99 latency | Terminate runaway executions | Lambda timeout setting |
| Cost allocation tags | Attribute costs by team/project | Tag all agent Lambda and DynamoDB resources |

---

## 9.11 Key Terms

| Term | Definition |
|------|-----------|
| **Lambda** | AWS serverless compute; runs code in response to events without server management |
| **Cold start** | Latency caused by Lambda initializing a new execution environment for the first invocation |
| **Provisioned concurrency** | Pre-warmed Lambda environments that eliminate cold start latency |
| **SQS** | Simple Queue Service: managed FIFO or standard message queue |
| **Visibility timeout** | Duration a message is hidden from other consumers after one consumer reads it |
| **Dead-letter queue (DLQ)** | Destination for messages that fail processing after N retries |
| **SNS** | Simple Notification Service: publish-subscribe fan-out messaging |
| **MSK** | Managed Streaming for Kafka: managed Apache Kafka for high-throughput event streams |
| **Consumer group** | A set of Kafka consumers that jointly consume a topic's partitions |
| **DynamoDB** | Serverless NoSQL key-value and document database with single-digit millisecond latency |
| **TTL (DynamoDB)** | Time-to-Live: automatic item expiration after a specified Unix timestamp |
| **Bedrock** | AWS managed foundation model inference (Claude, Titan, Llama) |
| **Step Functions** | AWS serverless state machine orchestration service |
| **WaitForTaskToken** | Step Functions resource integration that pauses a state machine until a token is returned |
| **EventBridge** | AWS event routing service that matches events from AWS services and SaaS to targets |

---

## 9.12 Summary

Seven AWS services form the backbone of a production agent pipeline: Lambda (compute), SQS (async queuing and decoupling), SNS (fan-out notification), MSK (high-throughput streaming), DynamoDB (checkpoint storage), Bedrock (managed model inference), and Step Functions (durable workflow orchestration with native HITL support via WaitForTaskToken).

The services are not interchangeable. Lambda handles stateless short-lived computation; Step Functions adds durable state and human pause-resume. SQS handles task queuing; Kafka handles event streaming with replay. DynamoDB handles key-value checkpoint lookups; RDS handles relational analytics. Selecting the right service for each concern — and articulating why the alternative was rejected — is what distinguishes principled architecture from configuration.

---

## 9.13 References

1. Amazon Web Services. (2024). **AWS Lambda Developer Guide**. https://docs.aws.amazon.com/lambda/latest/dg/

2. Amazon Web Services. (2024). **Amazon SQS Developer Guide**. https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/

3. Amazon Web Services. (2024). **Amazon MSK Developer Guide**. https://docs.aws.amazon.com/msk/latest/developerguide/

4. Amazon Web Services. (2024). **AWS Step Functions Developer Guide: WaitForTaskToken**. https://docs.aws.amazon.com/step-functions/latest/dg/connect-to-resource.html

5. Kleppmann, M. (2017). **Designing Data-Intensive Applications**. O'Reilly Media. (Chapter 11: Stream Processing)

---

## 9.14 Review Questions

1. An agent requires 22 minutes to complete its full analysis on a complex multi-supplier scenario. Lambda's maximum execution time is 15 minutes. Describe two alternative architectures and explain the operational tradeoffs of each.

2. The SQS `VisibilityTimeout` for an agent task queue is set to 30 seconds, but agent processing takes an average of 4 minutes. What will happen when the timeout expires? How should the timeout be set?

3. Compare SQS and Kafka (MSK) as the event bus for ERP inventory change events. Under what specific conditions would you choose MSK over SQS?

4. You need to store agent checkpoints for HITL approval workflows with the following access patterns: (1) create checkpoint on agent pause, (2) fetch checkpoint by ID for human review, (3) update checkpoint status on approval. You also need automatic expiration after 14 days. Explain why DynamoDB is better suited than PostgreSQL RDS for this use case.

5. Design the Step Functions state machine for a procurement agent that: (1) checks inventory, (2) routes to auto-approve if confidence ≥ 0.85, (3) routes to human approval if confidence < 0.85, and (4) times out the human approval step after 24 hours with an alert. Name each state and its type.
