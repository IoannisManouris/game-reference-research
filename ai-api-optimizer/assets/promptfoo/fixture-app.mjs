// Synthetic local controls only. No API calls; zero cost is genuinely local here.
export async function evaluateTask({ input, candidateId, signal }) {
  if (signal?.aborted) throw new Error('Fixture cancelled');
  if (typeof input !== 'string') throw new TypeError('Fixture input must be text');
  const parsed = /^type=(shirt|coat|trousers)$/.exec(input)?.[1] ?? 'unknown';
  if (!['fixture-parser', 'fixture-constant'].includes(candidateId)) {
    throw new TypeError('Unknown fixture candidate');
  }
  return {
    output: candidateId === 'fixture-constant' ? 'shirt' : parsed,
    costUsd: 0,
    evaluationCostUsd: 0,
    metadata: { synthetic: true },
  };
}
