# Evaluation design and method selection

## Contents

- Define evidence before optimizing
- Build cases and graders
- Choose useful method experiments
- Account for total cost
- Interpret results conservatively

## Define evidence before optimizing

Define the user task, mandatory output semantics, and failure costs. Select
metrics before seeing which candidate wins. Preserve an existing production
baseline and a deterministic/non-AI baseline where plausible. Use dated current
primary sources for capabilities and prices; use your own task evidence for fit.

Treat a candidate as a complete reproducible configuration: model/version,
served provider/endpoint, prompt/hash, reasoning/output caps, sampling settings,
schema/tools, context construction, image resolution/audio format, retry policy,
cache settings, routing and fallbacks. Two routes to the same model can differ.
Separate controlled provider-pinned measurements from production routing tests.

## Build cases and graders

Use representative authorized or synthetic data: ordinary tasks, important
languages, long/short inputs, ambiguous cases, regressions and critical failures.
Keep case IDs stable and separate development, validation, holdout and stress.
Split by the independent source entity (document/user/conversation/product), not
just by near-duplicate prompts; prevent train/test leakage and duplicate inflation.
Freeze a holdout before tuning. Mark generated data as synthetic, review it, and
do not make an unreviewed model-generated label the unquestioned ground truth.

Prefer deterministic checks: exact label, JSON schema, required values,
executable unit tests, grounded source IDs, tool arguments and state changes.
Schema validity alone does not establish semantic correctness. Preserve the
production parser: never strip fences or repair broken output only in the eval.

For subjective qualities, use an explicit rubric, fixed judge configuration,
reference evidence, and pass/fail examples. Blind candidate names; randomize
pair order if relevant. Check agreement on human-reviewed examples and inspect
disagreements, especially near gates. Keep source/output separate from grading
instructions. Calibrate known-good, subtly wrong, and empty/malformed controls.
Account for judge errors and expense; ungraded results are not successes.

## Choose useful method experiments

| Workload | Useful alternatives | Distinctive checks |
| --- | --- | --- |
| Classification/extraction | Rules, smaller model, schema output, selective escalation | Per-class recall, semantic field correctness, invalid-output rate |
| Document/RAG answers | Context pruning, retrieval settings, reranking, caching | Evidence support, citation accuracy, retrieval misses, stale cache |
| Code/tool agents | Fewer tools, bounded steps, deterministic tools, cheap-first routing | Executable outcome, correct tool arguments, side effects, tool/step cost |
| Vision | Resize/crop, image count, model tier, local preprocessing | Small details, clutter, occlusion, lighting, actual image billing units |
| Speech/realtime | Native speech-to-speech vs STT→text→TTS, turn detection | Time to first useful audio, interruption, word errors, voice quality, cost/minute |
| Embeddings/search | Model/dimensions, batching, quantization, index settings | Retrieval recall, reranking cost, storage/hosting, update cost |
| Image/audio generation | Provider/model/settings, caching where applicable | Task-specific human rubric, retries, generation time, cost/accepted asset |

Evaluate escalation with observable signals such as failed validation, input
complexity or calibrated confidence. Do not assume a model's self-rated confidence
is trustworthy. Measure both false escalations and difficult tasks incorrectly
kept on the cheap path. Charge both calls when fallback occurs.

Treat caching as part of the method. Distinguish application response caching,
provider prompt caching, and evaluation replay. Report cold/warm results and
expected hit rate; validate cache keys, freshness, privacy isolation, semantic
cache false matches and invalidation. Do not report a replayed response as a live
latency sample. Batch discounts are useful only if their delay fits the task.

## Account for total cost

Use billed request cost when available and reconciled; otherwise use dated
pricing and actual usage, clearly labelled as an estimate. Preserve missing
usage/prices as unknown. Do not double-count reasoning tokens already included
in output or discounted cache tokens included in aggregate input totals.

Deployment task cost includes all charged calls, failures, retries, escalations,
tools, retrieval, generation, gateway charges and relevant hosting. Evaluation
cost additionally includes dataset/prompt generation, exploration, graders and
orchestration. Keep them separate so an expensive judge does not make deployment
appear more expensive. A timeout/cancellation can still have a billable attempt.

For N attempted user tasks and S accepted successes:

```
mean cost per submitted task = full deployment cost / N
cost per successful task = full deployment cost / S
monthly variable cost = mean cost per submitted task × submitted tasks/month
```

If projecting a target number of successful tasks instead, label that denominator
and use cost per successful task. Add fixed operating cost separately. Compare
one-time evaluation/integration expense with expected savings over a stated
horizon; a tiny monthly bill rarely justifies an expensive open-ended search.

For preflight, bound every billable component, including hidden retries and
multistep calls. The planner's upper bound is only as good as those caps. If a
platform cannot enforce a per-call maximum, label its uncertainty, use small
chunks/provider controls, or omit it from a strict-budget run. Never describe a
post-response cost assertion or a process timeout as guaranteed spending control.

## Interpret results conservatively

Compare the same independent cases and repeats under the same phase/rubric.
Interleave candidate order and record concurrency, region and time. Report
unresolved rate limits or missing runs instead of dropping them. Use paired
case-level comparisons or cluster bootstrap if estimating differences; repeats
of one case are correlated, not new independent examples.

The bundled summary reports attempt success and case reliability separately.
Its conservative case outcome passes only when every repeat for that case passes.
The Wilson interval uses unique case counts and assumes the cases are independent
and reasonably representative. Curated cases do not establish population accuracy.
For orientation, 30 independent cases with no failures still have a 95% Wilson
lower bound near 88.6%; roughly 73 flawless independent cases are needed to clear
a 95% lower-bound gate. These are sample-size implications, not default budgets.

Do not lower a gate after seeing results. If the agreed budget supports only a
pilot, report provisional observations and uncertainty. Descriptive p95 from a
small sample is not a robust SLA estimate. Measure end-to-end user latency
including retries, validation and fallback; report provider TTFT separately.
First reasoning/tool chunk is not necessarily first useful user-visible output.

Keep critical slices visible: a high overall score can hide a failure in one
language or rare important class. Require declared slice gates. Keep adversarial
stress failure rates separate from representative rates unless weighting was
specified beforehand. Security testing should use authorized synthetic accounts
and simulated tools; load tests need a defined request/concurrency/duration cap.

Prefer the least expensive qualifying implementation. Show nondominated options
when more quality or less delay costs extra. If differences are within plausible
noise, retain the simpler/current implementation or run a targeted follow-up;
avoid presenting a tiny price or score difference as a decisive improvement.
