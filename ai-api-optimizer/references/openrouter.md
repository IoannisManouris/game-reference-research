# OpenRouter discovery, evaluation, implementation and analytics

## Contents

- Catalog and provider discovery
- External benchmark evidence
- Optional Ori evaluation
- TypeScript implementation
- Production analytics
- Provenance and maintenance

These are optional integration routes inside the optimizer. Use the project's
existing provider when appropriate; OpenRouter access is not a prerequisite for
the whole skill. No command in the catalog helper performs inference, changes
account settings, creates credentials or starts a paid evaluation.

## Catalog and provider discovery

Run the bundled original helper with Python 3.10+:

```bash
python <skill-dir>/scripts/openrouter_catalog.py --output <run-dir>/catalog.json
python <skill-dir>/scripts/openrouter_catalog.py --model <exact-author/slug> --endpoints --output <run-dir>/candidate.json
```

Repeat `--model` to select several exact IDs. `--endpoints` requires 1–20 selected
IDs. The public catalog request sends no credential. Endpoint requests use an
existing `OPENROUTER_API_KEY` from the process environment when present, never a
command-line key. Read dependencies and source code before running third-party
scripts; no additional package is needed for this helper.

The helper reads `GET /api/v1/models` and, when requested,
`GET /api/v1/models/{author}/{slug}/endpoints`. It saves retrieval timestamps,
source URLs and payload hashes. It preserves canonical IDs, input/output
modalities, context limits, supported parameters and prices. Its normalized
money fields are decimal strings in USD per million tokens, or `null` for
unknown. Only documented prompt/completion/cache token rates are multiplied by
one million. Image, audio, request, search and other billing units stay separate.

For reproducible offline use:

```bash
python <skill-dir>/scripts/openrouter_catalog.py --input <fixture.json> --model <exact-author/slug> --output <snapshot.json>
```

Fixture shape is the raw API shape, `{"data": [<model>, ...]}`. To exercise
`--endpoints` offline, include an `endpoints_by_model` object mapping each model
ID to its raw endpoint response, `{"data":{"endpoints":[...]}}`. Fixture mode
never connects to the network. Missing exact IDs or requested endpoint fixtures
fail clearly; they never fall back to substring matches. Fixture provenance is
marked as fixture and never claims a current live retrieval.

Shortlist by required modalities, schema/tool support, context, usable provider,
region/data handling and cost. Then verify:

1. The requested model is an exact routable `id`, not just a benchmark label or
   `canonical_slug`.
2. The selected provider supports every required parameter. Preserve provider,
   quantization and routing settings as part of the candidate identity.
3. There is a usable endpoint and no contradictory access/deprecation signal.
   Catalog presence or `status: 0` alone does not establish access.
4. The application's own smoke test succeeds, within the already authorized
   budget. Until then label the candidate discovered, not verified.

`max_output_tokens_capacity` is a limit, never a speed score. Endpoint latency,
throughput and uptime are provider snapshots, not the application's E2E latency.
The helper preserves these metrics with `_raw` suffixes; inspect the current
API's units before calculations. Unknown prices are not zero-cost offers.

Sources: [models skill](https://github.com/OpenRouterTeam/skills/tree/main/skills/openrouter-models),
[models reference](https://openrouter.ai/docs/guides/overview/models),
[provider routing](https://openrouter.ai/docs/guides/routing/provider-selection).

## External benchmark evidence

The `openrouter-benchmarks` integration is a source for shortlisting, not a
substitute for workload evaluation. `GET /api/v1/benchmarks` uses a normal
OpenRouter API key. Inspect its current documentation and live response before
choosing filters; benchmark dimensions and index names change.

Preserve `meta.as_of`, `meta.citation`, `meta.source_url` and each row's source.
Do not mix Artificial Analysis indices with Design Arena ELO as though their
scales were comparable. A visual/code benchmark does not establish writing,
translation, speech or the user's business-task quality. Note when no directly
relevant benchmark exists.

Map benchmark `model_permaslug` to an exact catalog ID or verified canonical
mapping, then check endpoints. Do not select an unavailable benchmark leader.
Do not hardcode old coding/agentic index fields: current server metadata and
official docs take precedence over examples in a repository snapshot.

Sources: [benchmark skill](https://github.com/OpenRouterTeam/skills/tree/main/skills/openrouter-benchmarks),
[API reference](https://openrouter.ai/docs/api/api-reference/benchmarks/get-benchmarks),
[MCP reference](https://openrouter.ai/docs/guides/overview/mcp-server).

## Optional Ori evaluation

Ori can author and execute an evaluation using the application's code and
candidate models. Use it when that authoring help is worth its overhead or the
user requests Ori. A small Promptfoo or existing application evaluation usually
gives more direct control over a limited comparison budget. The main skill's
same quality criteria, cost accounting and holdout rules apply to either route.

Prerequisites: an Ori binary, Bun for `*.eval.ts`, network access and existing
OpenRouter credentials. First inspect installed versions and live instructions:

```bash
ori --version
bun --version
ori auth
ori eval -h
ori eval skill
```

If the last command is unavailable, try `ori skills get create-eval`. Read the
current [spawn-ori-eval skill](https://openrouter.ai/skills/spawn-ori-eval) and
official CLI guide before constructing the invocation. `ori auth` must resolve
access; an inherited key can satisfy it. If access is missing, `ori login` is the
documented interactive setup. Do not display credential output. If software is
missing, use the official installation instructions and verify the installed
version; do not silently replace the user's normal Codex/model configuration.

The inspected upstream skill uses a headless `ori code` invocation with explicit
`--model` and `--prompt-file`, one authoring process, separate answer/error files,
and a fixed run/judge configuration. Resolve its current pins from the live
instructions; do not inherit an arbitrary local default or permanently embed a
dated model ID in a new evaluator. Existing evaluations run with:

```bash
ori eval <file.eval.ts> --report <report.md>
```

Check installed help before adding any further flags. The `*.eval.ts` extension
matters; a normal pytest/Vitest file is not an Ori evaluation. Pin CLI/library
versions, prompt, candidate settings, judge, dataset and provider configuration.
Raw API comparisons or Promptfoo runs must retain their own names.

### Cost, state and interaction

- Account for authoring/repository exploration, candidate requests, tools,
  judging and every restarted conversation turn. Upstream's time estimate is
  10–30 minutes, not a guaranteed dollar price. Treat a missing cost summary as
  unmeasured, never zero.
- Use the user's existing authorized budget and constraints; do not ask for
  them again. If a necessary limit is missing, finish the free preparation and
  request only that missing spending decision before paid work. A prompt saying
  “stay under budget” does not enforce a cap.
- Verify how this Ori version enforces spend before claiming any limit. Reserve
  worst-case spend and use bounded requests/concurrency/provider controls where
  available. In-flight requests can overshoot provider budget boundaries; do not
  promise an absolute cap that the chosen backend cannot enforce.
- Current upstream authoring can ask five or six questions and reread the full
  prompt on subsequent turns. If invoking that workflow, relay genuine unanswered
  questions and preserve its state. Do not invent user replies or call a modified
  autonomous workflow an unchanged upstream Ori run. Where its interaction or
  cost pattern does not fit, use the other evaluation backend.
- Keep each experiment in an isolated run directory. Preserve earlier paid run
  artifacts. Record the scratch workspace and include the actual current
  production model in the comparison. Never overwrite another experiment.
- Send only relevant, authorized code/data to external models. Exclude secrets
  and unrelated private files. Use synthetic/redacted cases where suitable, and
  enforce the project's provider/data policy throughout judging and fallbacks.

Sources: [Ori skill source](https://github.com/OpenRouterTeam/skills/tree/main/skills/spawn-ori-eval),
[eval CI guide](https://openrouter.ai/blog/tutorials/how-to-gate-pull-requests-on-llm-evals-in-ci/),
[judge guide](https://openrouter.ai/blog/tutorials/llm-as-a-judge-evaluate-ai-agents/),
[spend controls](https://openrouter.ai/blog/insights/governing-team-ai-spend/).

## TypeScript implementation

Use the project's existing SDK/framework if it supports the winning configuration.
The inspected OpenRouter SDK split is:

| Package | Role |
|---|---|
| `@openrouter/agent` | `callModel`, tools, multi-turn execution, streaming and stop conditions |
| `@openrouter/sdk` | Catalog/platform APIs, direct model calls, credits and OAuth |

For a project that needs these packages, install with its existing package
manager, pin the resolved version and check the local type declarations:

```bash
npm install @openrouter/agent
npm install @openrouter/sdk
```

Install only the package(s) actually used. Agent helpers currently import from
`@openrouter/agent/tool` and `@openrouter/agent/stop-conditions`; old examples
importing them from `@openrouter/sdk` need version-aware migration. Do not paste
model IDs or API signatures from stale examples without checking.

Implement schemas, server-side credentials, bounded tool turns/token output,
timeouts/cancellation and retries for eligible transient failures. Record
requested versus served model/provider, usage, complete E2E time and routing.
Pin provider selection during controlled comparisons; then separately evaluate
the production routing and fallback configuration. `maxCost` or a post-call
budget check may stop the next turn but cannot undo the charge for a completed
request. Account for the fallback branch in both cost and quality.

Sources: [SDK skill](https://github.com/OpenRouterTeam/skills/tree/main/skills/openrouter-typescript-sdk),
[migration guide](https://github.com/OpenRouterTeam/skills/tree/main/skills/openrouter-agent-migration),
[agent package](https://github.com/OpenRouterTeam/typescript-agent),
[platform SDK](https://github.com/OpenRouterTeam/typescript-sdk).

## Production analytics

For OpenRouter production spend, discover the schema before querying:

```text
GET  https://openrouter.ai/api/v1/analytics/meta
POST https://openrouter.ai/api/v1/analytics/query
```

These endpoints require a management/provisioning key; ordinary inference keys
return 403. Keep it separate, such as `OPENROUTER_MANAGEMENT_KEY`, and load it
only inside the analytics process. Do not pass keys as CLI arguments, send a
management key to inference/judges, or put it in browser/client code. Use an
available connector or a small HTTPS client with the key in its Authorization
header. Do not create/modify keys, budgets or logging policies for a read-only
analytics task. Without access, analyze user-provided exports or local telemetry
and identify the missing production evidence.

A query payload, after confirming the fields with `/analytics/meta`:

```json
{
  "metrics": ["total_usage", "request_count", "cache_hit_rate"],
  "dimensions": ["model"],
  "order_by": {"field": "total_usage", "direction": "desc"},
  "limit": 100
}
```

Add the requested explicit `time_range` with UTC timestamps including seconds.
Raw rows are at `data.data`; inspect `data.metadata.truncated`, `data.cachedAt`
and `data.warnings`. Count metrics can be strings. Cost/rate metrics are numeric.
Never claim whole-period totals from truncated rows; partition the range or
increase limits as the live API supports. Do not invent an offset parameter.

`total_usage` includes BYOK inference. Do not add its component costs a second
time. Keep discounts/credits distinct, and do not sum ratios or average
percentiles. Provider TTFT, router latency and generation time are distinct from
client E2E time. Current time-range constraints depend on metric, granularity
and dimension; use the live schema/error response instead of a fixed assumption.

Find the largest spend by task/model/provider and inspect cache misses, excess
context/output/reasoning, retries/fallbacks and search/file charges. Turn each
proposed saving into a tested candidate. Re-evaluate workload quality before a
production switch; a lower catalog price is not proof of lower cost per success.

Sources: [analytics skill and scripts](https://github.com/OpenRouterTeam/skills/tree/main/skills/openrouter-analytics),
[schema skill](https://github.com/OpenRouterTeam/skills/tree/main/skills/openrouter-analytics-schema),
[query skill](https://github.com/OpenRouterTeam/skills/tree/main/skills/openrouter-analytics-query),
[data handling](https://openrouter.ai/docs/guides/privacy/data-collection).

## Provenance and maintenance

Inspected on 2026-12-02: `OpenRouterTeam/skills` commit
`a110aad6072364da5e8017efc7a7873262164b11`. The five upstream skills and relevant
scripts/reference files informed these original adapters and workflow notes.
No upstream source/text is vendored: that snapshot contains no explicit license
grant. Keep the references and discover fresh official API/CLI documentation
before use; current local package types and server schemas override examples.
