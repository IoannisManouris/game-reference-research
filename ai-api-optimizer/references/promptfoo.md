# Promptfoo evaluation and application adapters

## Contents

- Discover and connect
- Configure cases and assertions
- Validate and run in bounded stages
- Account for cost and cache behavior
- Export and analyze
- Optional security stress tests
- Sources and reuse

## Discover and connect

Find existing Promptfoo config, the local installed CLI, runtime version and
provider wrappers before adding another suite. Prefer the locked project version;
inspect its help and official docs before using flags. If absent, install a
reviewed pinned release using the project's package manager and compatible Node
version. The inspected upstream snapshot was `0.126.0`; that is provenance, not
an evergreen install recommendation. `npx` can download packages, so use the
resolved local binary for discovery when no installation is intended.

Choose a native provider for one straightforward model call. Use an HTTP or
custom JS/Python provider to exercise a complete application method. Preserve
the actual authentication, session, parsing, middleware, tools and fallback path.
Do not pass expected labels/answers into the application adapter. Keep synthetic
test identity separate from attacker-controlled input. Read local provider types
and current official docs when mapping request/response fields.

The original starter in `assets/promptfoo/` runs entirely local fixture methods.
Copy that directory into the project's eval folder. Its two providers and four
tests intentionally include a bad control. **Fixture results establish wiring,
not model quality, latency, or savings.** To evaluate the real app, replace the
fixture module with a small `evaluateTask` export calling the production path,
and set `measurementMode: live` only when it actually uses that path. The provider
does not implement a spend cap; add the budget guard at each billable dispatch.

The module contract is documented in `provider.mjs`: return output plus known
full-task cost, optional TTFT and usage. Never invent zero when accounting is
unknown. Emit candidate ID and telemetry without secrets. For native providers,
record the requested and served endpoint/model using their supported options.

## Configure cases and assertions

Use a unique provider label for each model/method configuration. Multiple prompts
multiply comparisons; preserve prompt identity. Give each test an explicit
`metadata.case_id`, and keep `phase` and important slices in dataset metadata.
Keep production input in `vars.input` and expected values only in assertion data.
Use separate configs/files for development, holdout and stress.

Use exact/code/schema checks for objective requirements. Validate semantic fields,
not merely parseable JSON. For subjective quality, explicitly pin the grader,
provide evidence, and calibrate good/bad controls before evaluating candidates.
Record grading errors separately from a valid failed answer. Keep critical
requirements as independent mandatory assertions; a test-level weighted-score
threshold can otherwise allow a hard requirement to fail while the test passes.

Keep credentials in environment references such as `{{env.OPENROUTER_API_KEY}}`.
Do not put real keys into YAML, command arguments, screenshots, result files or
judge prompts. Do not repair output in an eval transform unless the application
performs the same repair.

## Validate and run in bounded stages

After discovering a local executable, equivalent verified commands are:

```bash
./node_modules/.bin/promptfoo --version
./node_modules/.bin/promptfoo validate config -c evals/ai-api-optimizer/promptfooconfig.yaml
./node_modules/.bin/promptfoo eval -c evals/ai-api-optimizer/promptfooconfig.yaml -o evals/ai-api-optimizer/runs/RUN_ID/results.json --no-cache --no-share --repeat 3 --max-concurrency 2
```

Use the equivalent project package-manager command on other platforms. Replace
paths, repeats and concurrency with the agreed plan. Always use a new run path.
`validate config` validates structure; it does not prove credentials or model fit.
Run explicit small known-input smoke cases before broad comparisons. Avoid
`validate target` as an assumed local check: it can call the target and transmit
config/responses to Promptfoo's remote diagnostic helper.

When supported by installed help, bound a chunk using `--filter-range 0:10`
(zero-based end-exclusive), `--filter-providers '^candidate-label$'`, one repeat
and one concurrent request. Verify the matched case/candidate counts; an empty
successful command is not evidence. Different filters compose and change coverage.

Supported runtime config at the inspected snapshot includes:

```yaml
evaluateOptions:
  maxConcurrency: 2
  repeat: 1
  cache: false
  timeoutMs: 30000
  maxEvalTimeMs: 300000
```

These are request/runtime settings, **not dollar limits**. Cost assertions check
after a response; they do not stop it from being billed. A latency assertion is
not cancellation. Repeat counts, retries, model graders, generation, adaptive
attacks, application tools/fallbacks and multiple prompts add billable requests.
Use the planner and pre-dispatch ledger on every billable path. Stop dispatching
when reservation fails. Existing in-flight requests can still complete/be billed.

## Account for cost and cache behavior

Keep full production task cost distinct from evaluation overhead. Promptfoo's
row `cost` normally comes from `response.cost`; grader token usage does not imply
grader cost was included. Aggregate zero can conceal missing row costs. Inspect
per-row cost coverage and reconcile separately with provider billing.

The response replay cache can retain logical `cost` while `incurredCost` is zero.
That does not make the deployed method free. Keep cached results for appropriate
deterministic regression checks, but use `--no-cache` for fresh timing and repeats.
Provider prompt caches and application caches are different mechanisms and need
separate realistic measurements. Do not infer replay simply from a zero cost.

An `error` string can describe an assertion failure, so classify using the
supported export's failure reason and grading details. Preserve execution/grader
errors in coverage and denominators; never silently drop inconvenient cases.

## Export and analyze

Use JSON output, preserve the raw file and hashes, and normalize it with
`scripts/benchmark_tools.py import-promptfoo`; consult its `--help` and reference
for evidence-kind and expected-coverage options. The importer accepts known
nested result schemas and fails clearly on incompatible exports. Update the
adapter against the installed schema instead of guessing at new fields.

The imported candidate combines provider label and prompt identity. Match those
identities to the planned coverage manifest before ranking. Assert that expected
cases, repeats, candidates and phases actually ran; identical gaps in all
candidates cannot be detected from observed rows alone. Preserve missing latency
and costs as unknown. Do not mix test and pilot phases or compare incompatible
grader configurations. Use the complete integrated pipeline for final evidence.

## Optional security stress tests

Operational resilience tests (timeouts, malformed outputs, long inputs, load)
are useful by default when relevant. Adversarial scans are a separate scoped
workflow. Map the real input, identity, data and tool boundaries; use synthetic
accounts and simulated destructive tools. Select attacks relevant to evidence,
not an unrestricted default sweep. Bound generated probes, adaptive turns,
backtracks, target requests and judge costs.

Inspect the current upstream redteam setup/run skills and installed CLI before
executing one. The inspected workflow can use remote attack generation. `--no-share`
only disables report sharing; it does not stop provider/grader/remote-generator
data transfer. Preserve a fixed probe set for comparisons and keep adaptive
transcripts because dynamic attacks are not automatically identical on replay.

## Sources and reuse

Adapted workflow patterns from Promptfoo's MIT-licensed eval/provider skills,
with original optimizer-specific code and templates. Retained the full upstream
license at `licenses/promptfoo-MIT.txt`; source paths/revision are in `sources.md`.

- https://www.promptfoo.dev/docs/integrations/agent-skill/
- https://www.promptfoo.dev/docs/configuration/reference/
- https://www.promptfoo.dev/docs/providers/custom-api/
- https://www.promptfoo.dev/docs/usage/command-line/
- https://www.promptfoo.dev/docs/configuration/caching/
- https://www.promptfoo.dev/docs/configuration/outputs/
