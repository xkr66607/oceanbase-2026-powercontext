import test from 'node:test';
import assert from 'node:assert/strict';
import * as metrics from '../src/metrics.mjs';

const tariff = {
  model: 'm',
  currency: 'CNY',
  busyHoursBeijing: [8, 22],
  busyInputPerMillion: 2,
  busyOutputPerMillion: 8,
  idleInputPerMillion: 1,
  idleOutputPerMillion: 4,
  version: 'test-tariff-v1',
  limitations: ['nominal estimate, not an actual bill'],
};

const busy = {
  startedAt: '2026-10-26T00:00:00.000Z',
  usage: { input_tokens: 100, output_tokens: 10 },
};
const idle = {
  startedAt: '2026-10-26T14:00:00.000Z',
  usage: { input_tokens: 100, output_tokens: 10 },
};

test('forecastCost is implemented', () => {
  assert.equal(
    typeof metrics.forecastCost,
    'function',
    'forecastCost must be implemented to unlock the target tests',
  );
});

test('complete coverage produces one exact planned-call estimate', () => {
  const result = metrics.forecastCost([busy, idle], tariff, 'm', 10);
  assert.equal(result.state, 'ESTIMATE');
  assert.equal(result.value, 0.0021);
  assert.equal(result.lowerBound, 0.0021);
  assert.equal(result.observedCalls, 2);
  assert.equal(result.missingCalls, 0);
  assert.equal(result.plannedCalls, 10);
  assert.equal(result.coverage, 1);
  assert.equal(result.actualBill, 'NOT VERIFIED');
});

test('incomplete coverage is partial and never an exact value', () => {
  const result = metrics.forecastCost([busy, { usage: null }], tariff, 'm', 10);
  assert.equal(result.state, 'PARTIAL');
  assert.equal(result.value, null);
  assert.equal(result.lowerBound, 0.0028);
  assert.equal(result.observedCalls, 1);
  assert.equal(result.missingCalls, 1);
  assert.equal(result.coverage, 0.5);
  assert.equal(result.reason, 'MISSING_USAGE');
});

test('no observed usage is NOT VERIFIED rather than a fabricated number', () => {
  const result = metrics.forecastCost([{ usage: null }, { startedAt: 'invalid', usage: {} }], tariff, 'm', 10);
  assert.equal(result.state, 'NOT VERIFIED');
  assert.equal(result.value, null);
  assert.equal(result.lowerBound, null);
  assert.equal(result.observedCalls, 0);
  assert.equal(result.coverage, 0);
  assert.equal(result.reason, 'NO_OBSERVED_USAGE');
});

test('planned calls below observed calls are rejected as invalid', () => {
  const result = metrics.forecastCost([busy, idle], tariff, 'm', 1);
  assert.equal(result.state, 'INVALID');
  assert.equal(result.value, null);
  assert.equal(result.lowerBound, null);
  assert.equal(result.reason, 'INVALID_PLANNED_CALLS');
});

test('tariff/model mismatch is NOT VERIFIED even with valid usage', () => {
  const result = metrics.forecastCost([busy, idle], tariff, 'other', 10);
  assert.equal(result.state, 'NOT VERIFIED');
  assert.equal(result.value, null);
  assert.equal(result.observedCalls, 0);
  assert.equal(result.reason, 'TARIFF_MODEL_MISMATCH');
});