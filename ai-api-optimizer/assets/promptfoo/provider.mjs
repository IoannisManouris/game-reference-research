// Original application adapter using Promptfoo's documented custom-provider API.
// Module contract: evaluateTask({ input, candidateId, signal, config }) ->
// { output, costUsd?, evaluationCostUsd?, ttftMs?, tokenUsage?, metadata? }.
// costUsd covers the entire deployment task, including retries/tools/fallbacks.
// Omit unknown costs. Place budget reservations inside every billable dispatch.
import { resolve, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { performance } from 'node:perf_hooks';

const baseDir = dirname(fileURLToPath(import.meta.url));
function nonnegative(value, field) {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) {
    throw new TypeError(`${field} must be a finite nonnegative number`);
  }
  return value;
}

export default class ApplicationProvider {
  constructor(options = {}) {
    this.config = options.config ?? {};
    if (typeof this.config.candidateId !== 'string' || !this.config.candidateId) {
      throw new TypeError('Configure candidateId for this method');
    }
    if (typeof this.config.module !== 'string' || !this.config.module) {
      throw new TypeError('Configure a local application adapter module');
    }
    if (!['live', 'synthetic'].includes(this.config.measurementMode)) {
      throw new TypeError('Set measurementMode explicitly to live or synthetic');
    }
    this.moduleUrl = pathToFileURL(resolve(baseDir, this.config.module)).href;
  }

  id() { return this.config.candidateId; }

  async callApi(prompt, _context, options = {}) {
    // Load code before timing; the application must include its own full pipeline.
    const app = await import(this.moduleUrl);
    if (typeof app.evaluateTask !== 'function') {
      throw new TypeError('Application module must export evaluateTask');
    }
    const started = performance.now();
    // Deliberately do not forward context.vars: it may contain expected answers.
    const result = await app.evaluateTask({
      input: prompt,
      candidateId: this.id(),
      signal: options.abortSignal,
      config: this.config.appConfig ?? {},
    });
    const elapsed = performance.now() - started;
    if (!result || typeof result !== 'object' || result.output == null ||
        !['string', 'object'].includes(typeof result.output)) {
      throw new TypeError('Application output is missing or malformed');
    }
    const response = {
      output: result.output,
      latencyMs: elapsed,
      cached: false, // Harness replay is different from application/prompt caching.
      metadata: {
        ...result.metadata,
        candidate_id: this.id(),
        measurement_mode: this.config.measurementMode,
      },
    };
    if (result.costUsd !== undefined && result.costUsd !== null) {
      response.cost = nonnegative(result.costUsd, 'costUsd');
    }
    if (result.evaluationCostUsd !== undefined && result.evaluationCostUsd !== null) {
      response.metadata.evaluation_cost_usd = nonnegative(result.evaluationCostUsd, 'evaluationCostUsd');
    }
    if (result.ttftMs !== undefined && result.ttftMs !== null) {
      response.metadata.ttft_ms = nonnegative(result.ttftMs, 'ttftMs');
    }
    if (result.tokenUsage !== undefined) response.tokenUsage = result.tokenUsage;
    return response;
  }
}
