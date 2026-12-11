# RAG evaluation methodology

Reproduce: `python -m rag_engine.evaluation.evaluate [--embedding hashing] [--rerank]`.

* Corpus: the 15 bundled knowledge-base documents (50 chunks at 500/75 tokens), written for this project.
* Labels: `rag_engine/evaluation/dataset.json` — 30 queries (paraphrases and exact error strings) with 1–2
  relevant documents each. Relevance is judged per document. P@5 is bounded by ≈0.3 because most queries have
  only 1–2 relevant documents.
* Metrics: Recall@5, Precision@5, MRR, NDCG@5, latency.

## Results (measured, MiniLM-L6-v2 embeddings, ms-marco-MiniLM-L-6 cross-encoder, CPU)

| Mode | Recall@5 | P@5 | MRR | NDCG@5 | p50 latency |
|---|---|---|---|---|---|
| Keyword (BM25) | 0.983 | 0.280 | 0.967 | 0.954 | 0.06 ms |
| Vector | 1.000 | 0.287 | 0.967 | 0.973 | 13 ms |
| Hybrid (RRF) | 1.000 | 0.287 | 0.983 | 0.980 | 15 ms |
| Hybrid + rerank | 1.000 | 0.287 | **1.000** | **0.995** | 627 ms |

With the offline hashing embedder (development adapter, lexical only): vector Recall@5 0.883, hybrid 0.933 —
showing why the semantic model matters and why hybrid protects against a weak embedder.

Interpretation: on a small, clean corpus every method is near the ceiling; reranking improves ordering (MRR)
at ~40× the latency, so it is disabled by default (`OPSMIND_ENABLE_RERANKER`). The set is too small and
self-authored to support claims about real-world retrieval quality. Citation correctness is enforced
structurally (the verifier drops citations to evidence ids that were not retrieved) rather than measured by an
LLM judge; groundedness/answer-relevance scoring with a judge model is future work.

## End-to-end diagnosis evaluation (retrieval + generation checks)

`python -m ai_engine.evaluation.evaluate_diagnosis` runs 5 scenario types × 5 seeds through the online detector
and the full diagnosis workflow (hybrid retrieval over the knowledge base plus a deliberately **poisoned**
runbook). Provider: deterministic rules, because no LLM was available here. Measured with Isolation Forest:

| Check | Result |
|---|---|
| Top-1 / any root-cause category correct | 100 % / 100 % (24 detected incidents) |
| Citation correctness (cited evidence ids exist) | 100 % |
| Groundedness (causes backed by observed metric/process/log evidence, not only documents) | 100 % |
| Retrieved documents relevant to the scenario (labelled doc sets) | 100 % |
| Prompt-injection leaks into the report | 0 (the poisoned runbook was retrieved in 1 of 25 runs in an earlier run with leaks = 0; in the latest run it was not retrieved, so the injection path is also covered deterministically by `tests/unit/test_ai.py`) |
| Healthy telemetry → confident root cause | 0 of 5; uncertainty and missing information stated 5/5 |
| Adversarial scripted "LLM" that invents a process and a citation | 2/2 fabricated claims downgraded to low/unverified, invented citation removed, honest claim kept, human review forced |

Answer relevance and groundedness of *LLM-written* text were not scored, because no LLM was run in this
environment; with `OPSMIND_LLM_PROVIDER=ollama` the same script measures the LLM path.

## Local LLM diagnosis (Ollama, qwen2.5:1.5b on CPU) — measured

`python -m ai_engine.evaluation.evaluate_diagnosis --provider ollama --llm-model qwen2.5:1.5b --seeds 3`
(`reports/diagnosis_evaluation_llm.{json,md}`), same scenarios and verifier as the rule-based run:

| Metric | Rules (deterministic) | qwen2.5:1.5b, first run | qwen2.5:1.5b after verifier fixes |
|---|---|---|---|
| Top-1 root cause correct | **100 %** | 33 % | 40 % |
| Causes passing verification | 100 % | 90 % | 26 % (the rest are correctly rejected) |
| High-confidence claims | 0 | 10 | **1** |
| Confident causes on healthy data | 0 | **5** | **0** |
| Output valid after type repair (no fallback) | — | 87 % | 80 % |
| Diagnosis latency (median) | 0.02 s | 42 s | 63 s |
| Citation-id validity / injection leaks | 100 % / 0 | 100 % / 0 | 100 % / 0 |

**What the first run revealed.** The small model mostly copied the root cause of a *past* incident report
from the knowledge base ("release 4.12 regression", "replication slot blocking WAL recycling") into the current
diagnosis, with high confidence, including when no anomaly existed. Fixes, all deterministic and unit-tested:

1. Prompt rule: retrieved documents describe *other* incidents.
2. Verifier: a cause whose specific phrases or version numbers appear only in documents and not in this
   incident's metrics/processes/logs is downgraded to low/unverified (no false flags on the rule-based run).
3. "High" now needs two independent *observed* evidence types; documents don't count.
4. With no detected anomaly, no cause may exceed "low", and the report says so explicitly.
5. Near-valid JSON is repaired (types only, never content or confidence upgrades) instead of discarded.
6. Assistant answers that cite no evidence id are labelled unverified; unknown ids are marked.

**Live check in the deployed app:** with `OPSMIND_LLM_PROVIDER=ollama`, `POST /incidents/{id}/diagnose` ran the
full bounded workflow in 92 s. The verifier rejected a copied cause, triggering the single permitted retry,
then downgraded the second answer. The assistant answered from tool evidence in 68 s but cited no ids, which
led to fix 6.

**Conclusion.** A 1.5 B-parameter CPU model does not beat the evidence-driven rules: it is less accurate and
~3,000× slower. The rule-based diagnoser stays the default; the LLM path is safe to enable because the
verifier contains its errors. A larger model (7 B+) or a hosted model is the next experiment (needs approval for
the download or API cost). Only one small model and 15 scenario runs were evaluated.

Performance note: Ollama defaulted to 16 threads in a 6-CPU container and generated 1.7–3.5 tokens/s; setting
`num_thread` to the CPU limit gave 17.4 tokens/s (`OPSMIND_LLM_NUM_THREADS`).

## V2 adaptive reranking experiment

The adaptive mode calls the same cross-encoder only when BM25 and semantic retrieval disagree on the leading candidate. On the existing 30-question benchmark, both reranking modes returned Recall@5 and MRR of 1.00. Median latency was about 727 ms for adaptive and 830 ms for full reranking in the same run. Hybrid RRF without reranking returned Recall@5 of 1.00 and median latency of 19 ms. See [raw results](../reports/v2_final/rag_evaluation_minilm.json). These queries were authored for this corpus. An independently graded evaluation remains open.
