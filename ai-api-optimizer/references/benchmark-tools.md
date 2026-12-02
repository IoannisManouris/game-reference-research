# Offline benchmark tools

## Contents

- Commands and gates
- Cost plan contract
- Normalized results contract
- Promptfoo import
- Expected coverage manifest
- Interpretation limits

Use the installed `scripts/benchmark_tools.py` by absolute path. It needs Python
3.10+ and the standard library. All three commands are offline: they neither call
providers nor enforce spending limits. Write generated artifacts to the project's
eval/run directory, never into this installed skill.

## Commands and gates

```bash
python /ABSOLUTE/SKILL/scripts/benchmark_tools.py plan evals/cost-plan.json --output evals/cost-plan-report.json
python /ABSOLUTE/SKILL/scripts/benchmark_tools.py import-promptfoo evals/run/results.json --phase held-out --evidence-kind live --output evals/run/normalized.jsonl
python /ABSOLUTE/SKILL/scripts/benchmark_tools.py summarize evals/run/normalized.jsonl --phase held-out --expected-coverage evals/coverage.json --max-p95-ms 5000 --monthly-tasks 10000 --output evals/run/comparison.json
```

Summary defaults: at least 30 independent cases; case success of at least 0.95;
execution/grader error rate at most 0.02; no critical failure; complete comparable
coverage; verified live evidence; no evaluation response-cache replays; known deployment cost. Quality
uses the **lower 95% Wilson bound on cases that pass every repeat**. With this
default, even 30/30 passes are insufficient for a 0.95 lower bound; about 73/73
are needed. More repeated runs do not manufacture independent cases.

Use `--quality-gate observed-case` only for an explicitly chosen observed-rate
decision, and label the weaker evidence. `--min-cases`, `--min-success`,
`--max-error`, and `--max-p95-ms` override the named requirements. No latency
limit is assumed if `--max-p95-ms` is omitted; missing latency then remains a
coverage warning and excludes the candidate from the three-dimensional Pareto
comparison. Do not lower gates after seeing results merely to obtain a winner.

`plan` exits 2 for invalid data or a bound exceeding the budget. A valid summary
can have no winner and exits 0; add `--require-winner` for exit 3 in that case.
Invalid inputs exit 2. Output is full JSON without `--output`; with `--output`,
the file receives full JSON and stdout gives a concise result. Import writes
JSONL and a concise count. Output paths are explicit and replace existing files;
use a fresh run directory.

## Cost plan contract

```json
{
  "budget_usd": 5,
  "reserve_usd": 1,
  "external_cost_bound_usd": 0,
  "candidates": [
    {
      "id": "example-method",
      "per_task_overhead_usd": 0,
      "calls": [
        {
          "name": "primary",
          "role": "inference",
          "count": 1,
          "max_attempts": 2,
          "input_tokens_cap": 2000,
          "output_tokens_cap": 300,
          "input_usd_per_million": 1,
          "output_usd_per_million": 3,
          "fixed_usd_per_attempt": 0
        }
      ]
    }
  ],
  "stages": [
    {"name": "pilot", "cases": 10, "repeats": 1, "candidate_ids": ["example-method"]}
  ]
}
```

The prices above are fictional arithmetic inputs. Replace them using timestamped
official pricing and the applicable account/provider rates. All listed fields
are required except `external_cost_bound_usd` (defaults to zero for no external
work). A zero must be explicit and justified; missing prices fail validation.

`count` is calls per task; `max_attempts` includes the first attempt plus retries.
List all possible fallback/repair/model calls conservatively, including expensive
branches. `role` is `inference` or `grader`. Per-task overhead belongs to the
deployment method; evaluation-only exploration/generation/setup costs belong in
`external_cost_bound_usd` or explicit grader calls. A no-model method may use an
empty `calls` list and explicit measured/estimated per-task overhead.

For multimodal or another non-token billing unit, replace all five token/fixed
fields with `bound_usd_per_attempt`. That alternative is the **complete** bound
for one attempt; do not combine it with the token/fixed fields. Stage costs
multiply cases × repeats × candidates × calls × maximum attempts. Reserve is
added before comparing with the authorized budget. None of these calculations
enforce token limits, retries, or the provider's final bill.

## Normalized results contract

Each JSONL line is one complete deployment-task attempt, including the method's
internal retries/fallbacks. Repeats are repeated task attempts, not internal
retry records. Keep per-call detail separately for auditability.

```json
{"candidate_id":"method-a","case_id":"case-001","repeat":0,"phase":"held-out","success":true,"error":false,"critical_failure":false,"latency_ms":800,"cost_usd":0.002,"evaluation_cost_usd":0,"evaluation_cache_hit":false,"cost_source":"provider-usage-and-current-prices","evidence_kind":"live","ttft_ms":200,"slices":["ordinary"]}
```

Required keys are shown before `evidence_kind`. `evidence_kind` defaults to
`unknown`; only verified `live` evidence can qualify for a live recommendation.
`synthetic` marks mock/fixture results and never qualifies. `ttft_ms` and
string-list `slices` are optional. Numeric cost/latency fields accept a finite nonnegative number or
`null` for unknown. `repeat` is a zero-based nonnegative integer. Boolean fields
require actual JSON booleans. A success cannot also be an error or critical
failure. Duplicate candidate/case/repeat/phase identities are rejected.

- `cost_usd`: deployment cost of the whole task, including billed failures,
  retries, fallbacks, tool calls, and all modalities. It excludes evaluation-only
  graders. An estimate must say so in `cost_source`.
- `evaluation_cost_usd`: extra evaluation-only overhead for that row, such as
  grading or allocated generation. It excludes `cost_usd`. Unknown overhead is
  reported and is never assumed to be free. Avoid double-counting shared costs.
- `latency_ms`: full deployment-task latency; include retries and fallback time.
  Record failed-task durations too. Do not replace timeouts with zero.
- `error`: transport/execution/grader failure that prevents a valid result.
  A valid wrong answer is `success:false,error:false`.
- `critical_failure`: a failed hard requirement. Mark it explicitly; a high
  average score cannot compensate for it. Errors and critical failures may
  coexist.
- `evaluation_cache_hit`: replay of a prior target response by the evaluation
  harness. This is different from real provider prompt caching or a deployed
  application cache; those are evaluated as part of the production method.

Optional `incurred_inference_cost_usd` preserves Promptfoo's actual incurred
target cost when present. Logical deployment costs remain separate from actual
evaluation expense. The script does not infer a complete bill from partial
per-row cost fields.

Optional `measurement_mode` retains instrumentation provenance. A synthetic,
fixture, mock, simulation, or dry-run mode cannot be labeled live. The example
values above describe the schema; they are not measured model performance.

## Promptfoo import

The importer accepts nested JSON exports with `results.version` equal to 2 or 3,
`results.results` containing rows, and nonnegative integer `results.stats`
success/failure/error counters whose total matches coverage. Unsupported schemas
fail rather than being guessed. Verify the installed Promptfoo version/schema
when this changes.

Candidate identity is `provider.label` (or `provider.id`) plus `::` plus the
required `promptId`, keeping separate methods/prompts distinct. Use stable labels
for each model/provider/method combination. Case identity comes from
`testCase.metadata.case_id` or `vars.case_id`; otherwise it hashes input vars.
Prefer explicit stable case IDs. Repeated indistinguishable input records are
rejected instead of counted as extra independent evidence. Missing
`repeatIndex` means zero; duplicate repeated rows then fail and require an
explicit mapping from the inspected upstream schema.

`failureReason` values 0/1/2 mean none/assertion/error. A nonempty `error` message
alone does not turn an assertion failure into an execution error. An unsuccessful
unclassified result, or a grader-error flag, is inconclusive and counts as an
error. `metadata.critical_failure` and `testCase.metadata.critical` preserve hard
failure markers. The importer does not invent domain-specific critical checks.

Missing provider cost remains unknown. Promptfoo's reported costs may be pricing
estimates and may cover only one model call; reconcile them with the complete
method and current provider billing before selecting. Grader costs are separate:
`metadata.evaluation_cost_usd` can supply explicit accounting; absent values stay
unknown. `response.cached` flags response replays. If the summary supplies
`stats.cacheHits`, it must match those row flags.

Import defaults to `evidence_kind:unknown`. Supply `--evidence-kind live` only
after verifying that target calls and grading actually ran against the intended
services/data. A synthetic `response.metadata.measurement_mode` is retained and
forces synthetic evidence even when the flag requests live. Fixture checks must
remain synthetic. This explicit provenance flag is an operator assertion, not a
cryptographic verification of the original run.

## Expected coverage manifest

```json
{
  "candidate_ids": ["method-a", "method-b"],
  "cases": [
    {"case_id": "case-001", "repeat": 0},
    {"case_id": "case-001", "repeat": 1},
    {"case_id": "case-002", "repeat": 0},
    {"case_id": "case-002", "repeat": 1}
  ]
}
```

Create this from the planned suite **before running it**, using normalized
candidate identities (including `::promptId` for Promptfoo). Pass its path as
`--expected-coverage`. Every candidate must match all listed pairs exactly.
An entirely absent candidate blocks the comparison, and completely absent cases
are visible as missing pairs. Unexpected candidate IDs are rejected. Duplicate
case/repeat pairs or candidate IDs are invalid. The manifest applies to the
single phase requested on the command line.

## Interpretation limits

The summary selects the cheapest **eligible cost per successful task**:
all task costs, including failed tasks, divided by successful tasks. It also
reports cost per attempted task and monthly estimates for both a specified
number of attempted tasks and a specified number of successful tasks. Those
monthly projections assume the measured workload mix and rates persist.

The Pareto frontier contains eligible candidates with complete fresh latency,
minimizing cost and p95 and maximizing the chosen quality statistic. p50 uses
the median; p95 uses nearest rank. Small latency samples are exploratory, and
the result warns when there are fewer than 20. Repeated samples still share
case-level dependencies.

Only one requested phase is compared. With an explicit manifest, coverage is
checked against the planned set. Without it, each candidate must cover the
identical observed set and `coverage_basis` is `observed_union_only`: **cases or
candidates missing from every result cannot be inferred**. Supply the manifest
or independently reconcile planned IDs/counts before accepting a decision.
A per-case Wilson interval assumes reasonably independent cases; it
does not validate synthetic labels, representativeness, or grader correctness.
These are required workflow checks outside this arithmetic helper.
