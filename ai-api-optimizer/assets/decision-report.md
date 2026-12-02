# AI API decision

## Recommendation

Selected configuration: [candidate ID, exact model/provider/method/version].
Status: [measured winner / provisional pilot / no qualifying candidate / live tests blocked].
Why it qualifies: [quality, reliability and latency gates with sample counts].
Expected deployment cost: [currency per submitted task, per successful task,
and monthly at stated volume; measured versus estimated].

## Contract and scope

Task and unit of success: [...]
Hard requirements and critical slices: [...]
Quality gate and confidence rule: [...]
Latency definition, target and concurrency: [...]
Budget authorized / spent / unresolved charges: [...]
Development and holdout split, data provenance and independent cases: [...]

## Comparison

| Candidate/config | Cases × repeats | Success / case reliability | Error / critical failures | p50 / p95 / first useful output | Cost/success | Gate status |
| --- | --- | --- | --- | --- | --- | --- |
| [baseline] | [...] | [...] | [...] | [...] | [...] | [...] |
| [candidate] | [...] | [...] | [...] | [...] | [...] | [...] |

Mark unknown/unmeasured explicitly. Include confidence intervals, important
slices, cache state, provider route, retries/fallbacks, and discarded candidates.
Keep stress results and representative traffic results separate.

## Economics

Deployment variable cost and fixed operating costs: [...]
Monthly input volume and cache/fallback assumptions: [...]
One-time evaluation cost: [inference, graders, generation, setup, unmeasured].
Migration/maintenance effort and payback at expected usage: [...]
Pricing sources and retrieval dates: [...]

## Implementation and verification

Changed code/config and selected SDK versions: [...]
Validation, parsing, retries/timeouts, dispatch budgets and fallback behavior: [...]
Regression/holdout results through the final application path: [...]
Deployment status, canary checks and rollback: [...]

## Reproduce and revisit

Dataset/config/code hashes; harness/model/judge/SDK versions: [...]
Exact commands and unique run artifact paths: [...]
Measured / estimated / synthetic / unknown evidence: [...]
Limits, missing data, and smallest justified next experiment: [...]
Re-evaluate after [task drift, price/model change, regression, or usage change].
