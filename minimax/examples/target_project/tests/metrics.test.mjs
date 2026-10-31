import test from 'node:test';
import assert from 'node:assert/strict';
import { distribution, summarize, compareRuns, estimateCost } from '../src/metrics.mjs';

test('nearest-rank excludes unobserved data and keeps real zero', () => {
  assert.deepEqual(distribution([null, 0, 10, 20, 30]), {
    samples: 4,
    mean: 15,
    p50: 10,
    p95: 30,
    method: 'nearest-rank',
  });
  assert.equal(distribution([]).p95, null);
});

test('usage gaps stay missing, reasoning is not added to output, and fixture is not accuracy', () => {
  const run = {
    layer: 'deterministic',
    results: [
      {
        passed: true,
        checks: [],
        tools: [],
        executions: [],
        provider: [
          { usage: null },
          { usage: { input_tokens: 0, output_tokens: 2, reasoning_tokens: 1, total_tokens: 2 } },
        ],
        totalMs: 1,
      },
    ],
  };
  const m = summarize(run);
  assert.equal(m.tokens.input_tokens.observedSum, 0);
  assert.equal(m.tokens.input_tokens.missingCalls, 1);
  assert.equal(m.tokens.output_tokens.observedSum, 2);
  assert.equal(m.toolSelection.rate, null);
});

test('old incompatible evidence and new failures cannot become claimed improvement', () => {
  const a = {
    fixtureVersion: 'v1',
    promptSha256: 'p',
    schemaSha256: 's',
    model: 'm',
    effort: 'none',
    sampling: {},
    caseSetSha256: 'c',
    datasetSha256: 'v1',
    results: [{ caseId: 'a', passed: true }],
    layer: 'real',
  };
  assert.equal(compareRuns(a, { ...a, datasetSha256: 'v2' }).status, 'NOT COMPARABLE');
  const b = {
    ...a,
    results: [{ caseId: 'a', passed: false, checks: [], tools: [], executions: [] }],
  };
  a.results[0] = { ...a.results[0], checks: [], tools: [], executions: [] };
  assert.deepEqual(compareRuns(a, b).regressions, ['a']);
  assert.equal(compareRuns({ ...a, results: [] }, b).taskSuccessDelta, null);
});

test('nominal cost respects Beijing hours, missing usage, and no duplicate reasoning charge', () => {
  const tariff = {
    model: 'm',
    currency: 'CNY',
    busyHoursBeijing: [8, 22],
    busyInputPerMillion: 2,
    busyOutputPerMillion: 8,
    idleInputPerMillion: 1,
    idleOutputPerMillion: 4,
  };
  const rows = [
    {
      startedAt: '2026-10-26T00:00:00.000Z',
      usage: { input_tokens: 100, output_tokens: 10, reasoning_tokens: 5 },
    },
    { startedAt: '2026-10-26T14:00:00.000Z', usage: { input_tokens: 100, output_tokens: 10 } },
    { usage: null },
  ];
  assert.equal(estimateCost(rows, tariff, 'm').value, 0.00042);
  assert.equal(estimateCost(rows, tariff, 'm').missingCalls, 1);
  assert.equal(estimateCost(rows, tariff, 'other').state, 'NOT VERIFIED');
  assert.equal(
    estimateCost(
      [{ startedAt: 'invalid', usage: { input_tokens: 1, output_tokens: 1 } }],
      tariff,
      'm',
    ).value,
    null,
  );
});