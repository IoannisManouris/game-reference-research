# Source provenance and refresh rules

Inspected on 2026-12-02. These are inspection snapshots, not permanently pinned
runtime versions or claims that a provider/model remains cheapest. Recheck
official docs, installed interfaces, pricing and export schemas when using them.

## Upstream repositories inspected

| Source | Inspected revision | Relevant material | Reuse |
| --- | --- | --- | --- |
| [OpenRouterTeam/skills](https://github.com/OpenRouterTeam/skills) | `a110aad6072364da5e8017efc7a7873262164b11` | `skills/spawn-ori-eval`, `openrouter-models`, `openrouter-benchmarks`, `openrouter-typescript-sdk`, `openrouter-analytics`; associated model/endpoint scripts, benchmark API reference, analytics schema/query and generation helpers | Original implementation and factual API interoperability; no substantial upstream code/text copied |
| [promptfoo/promptfoo](https://github.com/promptfoo/promptfoo) | `07a2023104fb1b2f9ee23d4ca306a1a4ec344e11` | `plugins/promptfoo/skills/promptfoo-evals`, `promptfoo-provider-setup`, `promptfoo-redteam-setup`, `promptfoo-redteam-run`; eval/provider references; CLI, export types, evaluator cost/cache and assertion behavior | Adapted workflow/configuration patterns; original optimizer helpers and fixture adapter; upstream MIT notice retained |
| [vercel/ai](https://github.com/vercel/ai) | `ee6bb4ffed37683f34eb7339508a1bd5cd4fa8c2` | `skills/ai-sdk`, `skills/migrate-ai-sdk-v6-to-v7`; package versions/types, usage, settings, structured-output, lifecycle, error/testing/loop-control docs | Original implementation guidance and factual API behavior; no source code/passages copied |

OpenRouter's inspected tree had no LICENSE/COPYING/NOTICE grant and its repository
license field was null. Public visibility alone does not grant permission to
redistribute substantial code. Keep the original helpers here or invoke a
separately available upstream installation; do not vendor its skill bundle
without an applicable license or permission.

Promptfoo's inspected root license is MIT, Copyright (c) Promptfoo 2025. The
complete notice is retained in `licenses/promptfoo-MIT.txt` at the skill root.
It applies to the upstream adapted material, not a claim that Promptfoo authored
these new optimizer scripts. Workflow/configuration changes add cost bounds,
strict provenance/coverage, synthetic controls and conservative selection.

Vercel's inspected root states Apache-2.0, Copyright 2023 Vercel, Inc. No source
code was copied. If future updates copy or substantially adapt its material,
include the full Apache-2.0 license, preserve applicable notices, and mark changes.

## Official skill design guidance

- [Agent Skills specification](https://agentskills.io/specification): portable
  frontmatter, skill resources and progressive loading.
- [Agent Skills creator best practices](https://agentskills.io/skill-creation/best-practices):
  ground procedures in domain artifacts, keep the core concise, iterate on execution.
- [Anthropic skill authoring](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices):
  concrete triggers, conditional references, deterministic helpers and fresh-agent tests.
- [OpenAI skill evaluations](https://developers.openai.com/blog/eval-skills):
  measurable outcome/process checks and realistic task traces.
- [OpenAI build skills](https://developers.openai.com/plugins/build/skills):
  focused workflow boundaries, explicit inputs/outputs and representative tests.

The core workflow and original evaluation scenarios synthesize these practices.
No benchmark-quality claim is inferred merely from following an authoring guide.

## Runtime integration sources

- [OpenRouter skills catalog](https://openrouter.ai/skills/)
- [OpenRouter provider routing](https://openrouter.ai/docs/guides/routing/provider-selection)
- [OpenRouter data handling](https://openrouter.ai/docs/guides/privacy/data-collection)
- [Ori evaluation source](https://github.com/OpenRouterTeam/skills/tree/main/skills/spawn-ori-eval)
- [OpenRouter analytics source](https://github.com/OpenRouterTeam/skills/tree/main/skills/openrouter-analytics)
- [Promptfoo agent skills](https://www.promptfoo.dev/docs/integrations/agent-skill/)
- [Promptfoo CLI](https://www.promptfoo.dev/docs/usage/command-line/)
- [Promptfoo custom providers](https://www.promptfoo.dev/docs/providers/custom-api/)
- [Promptfoo configuration](https://www.promptfoo.dev/docs/configuration/reference/)
- [Promptfoo outputs](https://www.promptfoo.dev/docs/configuration/outputs/)
- [Promptfoo caching](https://www.promptfoo.dev/docs/configuration/caching/)
- [AI SDK documentation](https://ai-sdk.dev/docs/introduction)
- [AI SDK lifecycle callbacks](https://ai-sdk.dev/docs/ai-sdk-core/lifecycle-callbacks)
- [AI SDK settings](https://ai-sdk.dev/docs/ai-sdk-core/settings)
- [AI SDK testing](https://ai-sdk.dev/docs/ai-sdk-core/testing)

## Refresh without breaking reproducibility

Preserve the versions of an existing completed experiment. For a new run,
discover current candidates/prices and verify the installed harness and SDK.
When a command or schema changes, inspect its current implementation, update
only the relevant adapter/reference, and run helper and behavior checks. Record
the new source revision and changed assumptions. Never auto-refresh a skill by
executing arbitrary code downloaded from a repository or model response.
