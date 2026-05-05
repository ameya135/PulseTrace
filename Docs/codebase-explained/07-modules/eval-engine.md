# Module: Evaluation Engine

**Directory:** `eval/`
**Language:** Python 3.11+
**Entry Point:** `eval/main.py`

---

## Purpose

The evaluation engine is PulseTrace's **quality assessment system**. It consumes spans from Redis Streams, runs them through a tiered evaluation pipeline (Tier 1 → 4), persists results, publishes to streams, and feeds the circuit breaker engine. The core insight: **most spans can be evaluated cheaply** — only genuinely ambiguous cases need expensive models.

---

## Pipeline Orchestration (`pipeline.py`)

`EvalPipeline.evaluate(span)` is the main entry point. It orchestrates the tier escalation:

1. **Tier 1 always runs** — SchemaValidator, TokenStatsEvaluator, IsolationForestEvaluator, SHA-256 stall check.
2. **Tier 2 runs if** Tier 1 is inconclusive (verdict == "unknown" OR confidence < 0.8) AND output text exists AND `PULSETRACE_EVAL_TIER_MAX >= 2`.
3. **Tier 3 runs if** Tier 2 is inconclusive AND `PULSETRACE_EVAL_TIER_MAX >= 3`.
4. **Tier 4 runs if** lower tiers are inconclusive AND `PULSETRACE_EVAL_TIER_MAX >= 4` AND API key is set.

The pipeline also supports a RAG-specific evaluation path (`_evaluate_rag`) triggered when span payloads contain retrieval chunks.

Key design: the `IsolationForestEvaluator` is scored **before** being updated with the current span's data (`fit_one`). This prevents data leakage — the current span is evaluated against the model trained on previous spans, not including itself.

Session-level `DriftDetector` instances are cached per session (LRU cap of 500 sessions) to maintain session-specific baselines and CUSUM state.

---

## Tier 1: Deterministic Evaluators

### SchemaValidator (`tier1/schema_validator.py`)
Maps span status to a quality score: `error` → warn (score 0.3), `timeout` → warn (score 0.5), `ok` → pass (score 1.0). Despite its name, this is a status validator rather than a JSON schema validator. Evaluation type: `quality_regression`.

### TokenStatsEvaluator (`tier1/token_stats.py`)
Per-agent rolling z-score anomaly detection on token counts. Requires >=5 historical data points before evaluating (returns inconclusive during the warm-up phase). A z-score > 3 is "fail" (extreme anomaly); > 2 is "warn" (moderate anomaly). The history is updated **after** scoring to prevent data leakage. Evaluation type: `cost_anomaly`.

### IsolationForestEvaluator (`tier1/isolation_forest.py`)
Multivariate outlier detection on three features: cost_usd, total tokens, duration_ms. Uses scikit-learn's `IsolationForest` with lazy import (sklearn is heavy). Refits the model after accumulating `min_samples` data points. Includes a fallback heuristic: if a span's feature value exceeds 50x the historical mean, it's flagged as an extreme outlier even before the model has enough data. Evaluation type: `cost_anomaly`.

### SHA-256 Stall Check (`tier1/sha256_stall.py`)
Thin re-export of `analyzer.algorithms.sha256` functions. Single source of truth for the stall detection algorithm shared between the analyzer and eval engine.

---

## Tier 2: Embedding-Based Evaluators

### DriftDetector (`tier2/drift.py`)
Session-level semantic drift detection using sentence embeddings + CUSUM. The first observation in a session establishes a baseline embedding. Subsequent observations compute cosine distance from the baseline and feed it to a CUSUM change-point detector. A significant CUSUM shift indicates the session is drifting (quality degradation). Uses the mpnet model for higher-quality embeddings. Evaluation type: `session_degradation`.

Thread-safe: uses a lock around baseline/CUSUM state because drift detection is per-session and sessions can receive concurrent spans.

### LoopConvergenceDetector (`tier2/loop_convergence.py`)
Detects repetitive agent outputs via embedding similarity over a sliding window. Maintains a per-agent bounded buffer of recent output embeddings. For each new output, computes all-pairs cosine similarity within the window. If the mean similarity > 0.98 → "fail" (definite convergence); > 0.90 → "warn" (probable convergence). Uses MiniLM for fast embeddings.

Per-agent locks + global dict lock for thread safety. `_BoundedBufferDict` implements an LRU of per-agent deques to bound memory.

### Model Loader (`tier2/model_loader.py`)
Singleton cache of `SentenceTransformer` models. Loads MiniLM always; loads mpnet only when `PULSETRACE_EVAL_TIER_MAX >= 2`. Models are loaded once at startup and shared across all evaluators.

---

## Tier 3: NLI + Fact-Checking

### EntailmentEvaluator (`tier3/entailment.py`)
NLI (Natural Language Inference) between input (premise) and output (hypothesis) using a cross-encoder DeBERTa model. Determines whether the output logically follows from the input:
- **Entailment** → pass (output is consistent with input)
- **Contradiction** → fail (output contradicts input)
- **Neutral** → unknown (insufficient evidence)

Uses a shared model loader to avoid loading the same model multiple times. Evaluation type: `faithfulness`.

### FaithfulnessEvaluator (`tier3/faithfulness.py`)
Claim-level fact-checking using MiniCheck-Flan-T5-Large (text-to-text generation). For each claim in the output, checks whether it's grounded in source documents. Generates "yes" or "no" verdicts per claim. Sanitizes inputs to prevent prompt injection.

Runs on CPU (`device=-1`) to maintain the air-gap commitment. Evaluation type: `faithfulness`.

---

## Tier 4: LLM Fallback

### LLMFallbackDispatcher (`tier4/llm_fallback.py`)
External LLM evaluation for cases where local models are insufficient. Gated by multiple conditions:
- `PULSETRACE_EVAL_TIER_MAX >= 4`
- API key is set (`PULSETRACE_EVAL_LLM_FALLBACK_KEY`)
- Not in slim mode (`PULSETRACE_SLIM_MODE != true`)
- Task type is in the whitelist (`TIER4_TASK_WHITELIST`: rubric_scoring, mathematical_fact_check, complex_reasoning, open_ended_quality)

Features: per-task timeouts, structured JSON response contract, deduplication cache (OrderedDict + TTL) to avoid re-evaluating identical content, retry with exponential backoff, cost tracking via `Tier4CostTracker`.

### Cost Tracker (`tier4/cost_tracker.py`)
In-process accumulator for Tier 4 LLM API costs. Exposed via `GET /api/v1/evaluations/tier4/usage` for transparency.

---

## Circuit Breaker Engine (`circuit_breaker_engine.py`)

Evaluates circuit breaker rules against alerts and evaluation results:

- **Alert matching** (`evaluate_alert`): Checks if an alert type (loop_detected, cascade_failure, etc.) matches any enabled rule's `trigger_type`. Loop trigger aliases unify several loop-related alert types.
- **Quality threshold matching** (`evaluate_eval_result`): Tracks consecutive low scores per `(rule_id, trace_id)`. If an agent's evaluation score drops below the threshold for N consecutive outputs, the rule fires.
- **Risk score matching** (`evaluate_risk_score`): Triggered by AISPM risk scores exceeding thresholds.

When a rule fires: record event in DB, publish to `pt:stream:alerts`, dispatch webhooks via `AlertDispatcher` (Slack webhook, generic HTTP).

Rules are cached for 30 seconds from the database to avoid per-event queries.

---

## RAG Faithfulness Pipeline (`rag/pipeline.py`)

A four-component pipeline for RAG quality evaluation without LLM calls:

1. **BM25 Scorer** (`rag/bm25_scorer.py`): Keyword-based relevance between query and retrieved chunks.
2. **Chunk Similarity** (`rag/chunk_similarity.py`): Embedding-based cosine similarity between query and chunks.
3. **Claim Grounder** (`rag/claim_grounder.py`): MiniCheck-based claim-level verification against source documents.
4. **Entity Detector** (`rag/entity_detector.py`): Named entity extraction to detect hallucinated entities not present in source documents.

Final score: weighted aggregate — 50% claim-based (minus entity hallucination penalty), 25% average cosine, 25% normalized BM25.

---

## Supporting Components

### Span Bridge (`span_bridge.py`)
Converts Redis stream JSON messages into PulseTrace `Span` model instances. Handles hex-to-UUID conversion, framework/operation normalization, and payload attachment.

### Alert Utils (`alert_utils.py`)
Persists evaluation alerts and circuit breaker dispatch records to the `operational_alerts` table and `pt:stream:alerts` stream. All alerts are tagged `llm_free=True` for the audit trail.

---

## Where To Look

| File | Purpose |
|------|---------|
| `eval/main.py` | Entry point, Redis consumer loop |
| `eval/pipeline.py` | Tier orchestration logic |
| `eval/tier1/*.py` | Deterministic evaluators |
| `eval/tier2/*.py` | Embedding-based evaluators |
| `eval/tier3/*.py` | NLI + fact-checking evaluators |
| `eval/tier4/*.py` | LLM fallback + cost tracking |
| `eval/circuit_breaker_engine.py` | Rule engine + webhook dispatch |
| `eval/rag/pipeline.py` | RAG faithfulness pipeline |
| `eval/span_bridge.py` | Stream message → Span conversion |
| `eval/alert_utils.py` | Alert persistence helpers |
