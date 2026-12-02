# Implement the measured winner

Read this when integrating an AI feature, comparing architectures, or hardening a selected candidate. For discovery, pricing, Ori, and OpenRouter-specific commands, use the OpenRouter reference linked from `SKILL.md`. Do not load SDK documentation unrelated to the project's stack.

## Contents

- [Select the implementation route](#select-the-implementation-route)
- [Compare methods](#compare-methods)
- [Implement against the installed version](#implement-against-the-installed-version)
- [Enforce request and spending bounds](#enforce-request-and-spending-bounds)
- [Validate and observe](#validate-and-observe)
- [Release and maintain](#release-and-maintain)
- [Sources and attribution](#sources-and-attribution)

## Select the implementation route

Inspect the runtime, package manifest, lockfile, existing API wrapper, deployment constraints, and tests. Preserve a working abstraction unless changing it produces a measured benefit.

| Route | Use when | Verify before choosing |
|---|---|---|
| Vercel AI SDK | TypeScript needs typed tools, structured output, streaming, provider switching, or framework integration | Installed `ai` and provider versions; exact API support; route used by the selected model |
| OpenRouter SDK or documented OpenRouter API | The project benefits from OpenRouter's catalog, provider controls, or consolidated access | Current SDK interfaces and endpoint capabilities; routing, fallback, billing, and data settings |
| Direct provider SDK | An existing integration works, or native features materially improve the task | Actual model/endpoint capabilities, region, account limits, and full delivered cost |
| Application adapter over existing code | Comparing a pipeline, local model, specialist API, or non-LLM baseline | Same input/output contract and end-to-end instrumentation for every candidate |

A provider abstraction is not a promise of feature equivalence. Verify image, audio, video, realtime, tool, schema, reasoning, and streaming support separately. Bare model strings in some AI SDK versions route through Vercel AI Gateway; record the endpoint instead of assuming a direct provider call. Gateway and direct API trials are distinct configurations even when their model names match.

For live voice or camera interaction, check native realtime APIs and transports when a gateway cannot express the necessary modality or session controls. Do not silently replace a realtime session with repeated text requests and call it equivalent.

## Compare methods

Choose a small set of plausible alternatives for the workload; do not expand every row into a full Cartesian search.

| Candidate method | What to measure or control |
|---|---|
| Conventional code, rules, OCR, existing search, or specialist API | Task correctness, maintenance cost, and whether an LLM adds value |
| Single model call | Prompt, reasoning effort, output limit, schema, task success, and full response time |
| Cheap first pass with escalation | Router mistakes, escalation rate, both calls' costs, and latency through the slow path |
| Retrieval plus generation | Retrieval quality, ingestion/embedding/reranking/storage cost, grounding, and freshness |
| Multiple calls, tools, or an agent loop | Improvement over one call, per-step failure propagation, bounded tool execution, and total cost |
| Prompt or application caching | Real hit rate, warm/cold behavior, correctness, and invalidation; preserve an uncached comparison |
| Batch processing | Queue delay and deadline compliance alongside actual batch price and throughput |
| Vision or video preprocessing | Crop/resolution/frame frequency, missed details, preprocessing cost, and end-to-end delay |
| Native realtime versus speech-to-text → model → text-to-speech | Time to first useful audio, interruptions, reconnects, task success, speech quality, session duration, and all audio/model charges |

Use the same evaluation cases and acceptance criteria for alternative methods. Report extra infrastructure and operational complexity; recurring savings may not justify a migration at low traffic. Do not describe a newer model, larger model, or gateway as the default winner.

Cache keys must include the relevant model/version, prompt/template, parameters, schema, retrieval/index version, tenant, authorization scope, and normalized input. Add expiry or invalidation for changing information. Do not reuse sensitive outputs across tenants. Treat semantic-cache mistakes as quality failures. Benchmark the expected production hit rate separately from the uncached baseline.

## Implement against the installed version

1. Locate the dependency in the correct workspace package and read its version and lockfile. Inspect its `.d.ts`, bundled docs, and source. For AI SDK, start with `node_modules/ai/docs/` and `node_modules/ai/src/`; provider packages may have their own docs. Search the official versioned documentation if files are unavailable.
2. Verify imports, parameters, model IDs, provider-specific options, default retry behavior, output schemas, stop conditions, and streaming lifecycle. Names and usage semantics change between major releases. Never fix type errors by casting away incompatibility.
3. Keep the existing package manager and runtime. Install only needed dependencies. Assess major upgrades as separate implementation changes rather than silently upgrading during a benchmark.
4. Implement a small callable adapter with an explicit input/output contract. Evaluate the same production function or endpoint, including retrieval, preprocessing, tools, validation, retries, and fallbacks.
5. Keep API secrets on the server or in the platform's secret mechanism. Browser/mobile apps should call an authenticated backend or use documented short-lived client credentials where supported. Do not embed permanent keys in generated examples or logs.
6. Generate code from the checked interfaces, run the project's type checker, and fix errors using those interfaces. A generic remembered SDK snippet is not sufficient evidence that the integration works.

Structured output requires both shape validation and task-specific checks. A valid JSON object can contain incorrect facts. Do not execute actions from incomplete streamed objects. Distinguish provider refusals, truncation, invalid output, rate limits, authentication errors, network errors, and task failure.

## Enforce request and spending bounds

Apply the budget rules in `SKILL.md` to the actual dispatch path. Reserve a conservative upper bound before starting each billable request, including in-flight work, fallback routes, grading, and possible retries. Release unused reservation only after trustworthy accounting; keep uncertain charges unresolved. Reconcile with the provider's billing records when available.

**Do not enforce a budget by throwing from an observability callback.** AI SDK lifecycle callback errors can be caught internally while the request continues. Put admission checks in the callable provider/adapter or pre-dispatch wrapper where a failed check prevents network execution. A post-step cost condition detects overspending after it occurs.

Set explicit limits for output tokens, attempts, agent steps, tool executions, concurrency, and elapsed time. Inspect SDK and HTTP client retry defaults and disable hidden retries for raw model comparisons. When testing production recovery, count every attempt and measure the recovery path separately. Automatic routing or fallback needs a known candidate set and cost bounds.

Use timeouts and cancellation, while recognizing that a dispatched request can still be billed after local cancellation. Restrict retries to suitable transient failures, respect provider backoff guidance, and bound total retry time. Avoid duplicate side effects with idempotency controls where supported. Midstream fallback can duplicate text or tool actions; design and test that behavior deliberately.

## Validate and observe

Record one end-user request and its child provider attempts: configuration ID, provider/model/endpoint, route, start/end timestamps, success/error category, schema/task validation, retries, tools, token/audio/image units, cost basis, and price timestamp. Keep payload logging minimal and redact secrets and personal data. Preserve failure and timeout records; they belong in the denominator.

Report complete request latency separately from provider latency and first useful output. Reasoning chunks, empty chunks, and transport connection success do not establish that the user received a useful answer. For voice, measure audible response and interruption behavior.

Inspect usage semantics for the installed SDK. Do not sum an already aggregated total with per-step totals. Avoid charging reasoning or cached tokens twice. Missing usage or price means unknown cost, not zero. Failed attempts can be billed even when successful-finish callbacks omit them; retain per-attempt records and reconcile uncertainty.

Use deterministic mocks or a local test endpoint for orchestration, errors, timeouts, streaming, and tool behavior. Use real authorized API calls for quality and live performance evidence. A passing mock suite does not establish model accuracy, provider latency, or savings.

## Release and maintain

Check the winning configuration against the untouched holdout and run the project's relevant type/build/integration checks. Preserve the baseline and make routing/configuration reversible. Add a measured fallback only if it improves the required reliability within budget; explain any latency or cost tradeoff.

Prepare a concrete deployment diff and verification results before any approval required by the session. A request to benchmark or implement does not by itself authorize an unrelated production deployment. Existing deployment authorization persists.

When release is authorized, use an appropriately sized canary or shadow evaluation, with a rollback criterion based on task success, error rates, tail latency, and cost per successful task. Shadow traffic is additional billable work and belongs in the budget. Re-evaluate when traffic, prompts, models, prices, routing, retrieval, or acceptance requirements change; do not launch recurring work without a scheduling request.

## Sources and attribution

Original synthesis; no upstream code or passages copied. Vercel material was inspected at revision `ee6bb4ffed37683f34eb7339508a1bd5cd4fa8c2` (Apache-2.0; Copyright 2023 Vercel, Inc.). This inspection record is not a runtime version pin. Recheck installed-version documentation when implementing.

- https://github.com/vercel/ai/blob/ee6bb4ffed37683f34eb7339508a1bd5cd4fa8c2/skills/ai-sdk/SKILL.md
- https://github.com/vercel/ai/blob/ee6bb4ffed37683f34eb7339508a1bd5cd4fa8c2/skills/migrate-ai-sdk-v6-to-v7/SKILL.md
- https://github.com/vercel/ai/blob/ee6bb4ffed37683f34eb7339508a1bd5cd4fa8c2/packages/ai/src/types/usage.ts
- https://ai-sdk.dev/docs/ai-sdk-core/generating-structured-data
- https://ai-sdk.dev/docs/ai-sdk-core/settings
- https://ai-sdk.dev/docs/ai-sdk-core/error-handling
- https://ai-sdk.dev/docs/ai-sdk-core/lifecycle-callbacks
- https://ai-sdk.dev/docs/agents/loop-control
- https://ai-sdk.dev/docs/ai-sdk-core/testing
- https://github.com/vercel/ai/blob/ee6bb4ffed37683f34eb7339508a1bd5cd4fa8c2/LICENSE
