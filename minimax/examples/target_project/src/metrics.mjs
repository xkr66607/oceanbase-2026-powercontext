export const metricVersion = 'fitness-agent-metrics-v1';
export function distribution(values) {
  const sorted = values
    .filter((v) => typeof v === 'number' && Number.isFinite(v) && v >= 0)
    .sort((a, b) => a - b);
  const n = sorted.length;
  return {
    samples: n,
    mean: n ? sorted.reduce((a, b) => a + b, 0) / n : null,
    p50: n ? sorted[Math.ceil(0.5 * n) - 1] : null,
    p95: n ? sorted[Math.ceil(0.95 * n) - 1] : null,
    method: 'nearest-rank',
  };
}
// R1 — a row is usable only with a valid startedAt and non-negative safe-integer
// input_tokens / output_tokens. Missing or malformed usage is never read as zero.
function usableUsage(p) {
  const input = p.usage?.input_tokens,
    output = p.usage?.output_tokens;
  const at = Date.parse(p.startedAt);
  if (
    !Number.isSafeInteger(input) ||
    input < 0 ||
    !Number.isSafeInteger(output) ||
    output < 0 ||
    !Number.isFinite(at)
  )
    return null;
  return { input, output, at };
}
// R3 — one row cost under the same Beijing busy/idle hour rules as estimateCost.
// reasoning_tokens is never charged separately.
function rowCost({ input, output, at }, tariff) {
  const hour = new Date(at + 8 * 3600000).getUTCHours();
  const busy = hour >= tariff.busyHoursBeijing[0] && hour < tariff.busyHoursBeijing[1];
  return (
    (input * (busy ? tariff.busyInputPerMillion : tariff.idleInputPerMillion) +
      output * (busy ? tariff.busyOutputPerMillion : tariff.idleOutputPerMillion)) /
    1e6
  );
}
// R3 — monetary values are rounded to 9 decimal places.
function roundMoney(value) {
  return Math.round(value * 1e9) / 1e9;
}
export function estimateCost(providers, tariff, model) {
  if (!tariff || tariff.model !== model)
    return { value: null, state: 'NOT VERIFIED', observedCalls: 0 };
  let value = 0,
    observedCalls = 0;
  for (const p of providers) {
    const usage = usableUsage(p);
    if (!usage) continue;
    value += rowCost(usage, tariff);
    observedCalls++;
  }
  return {
    value: observedCalls ? roundMoney(value) : null,
    currency: tariff.currency,
    state: 'NOMINAL ESTIMATE',
    observedCalls,
    missingCalls: providers.length - observedCalls,
    tariffVersion: tariff.version,
    actualBill: 'NOT VERIFIED',
    limitations: tariff.limitations,
  };
}
// Forecast agent-call cost for planned calls (spec:forecast-cost v2).
// A forecast is never a bill: actualBill is always "NOT VERIFIED", and missing
// usage is never imputed from another row.
export function forecastCost(providers, tariff, model, plannedCalls) {
  const rows = Array.isArray(providers) ? providers : [];
  // R2 — tariff identity. Without a matching tariff there is no forecast at all.
  if (!tariff || tariff.model !== model) {
    return {
      state: 'NOT VERIFIED',
      value: null,
      lowerBound: null,
      currency: null,
      observedCalls: 0,
      missingCalls: 0,
      plannedCalls: null,
      coverage: null,
      reason: 'TARIFF_MODEL_MISMATCH',
      tariffVersion: null,
      limitations: null,
      actualBill: 'NOT VERIFIED',
    };
  }
  const usable = [];
  for (const p of rows) {
    const usage = usableUsage(p);
    if (usage) usable.push(usage);
  }
  const observedCalls = usable.length;
  const missingCalls = rows.length - observedCalls;
  const coverage = rows.length ? observedCalls / rows.length : 0;
  // R5 — the plan must be a safe integer and must cover every observed call.
  if (!Number.isSafeInteger(plannedCalls) || plannedCalls < observedCalls) {
    return {
      state: 'INVALID',
      value: null,
      lowerBound: null,
      currency: tariff.currency ?? null,
      observedCalls,
      missingCalls,
      plannedCalls: null,
      coverage,
      reason: 'INVALID_PLANNED_CALLS',
      tariffVersion: tariff.version ?? null,
      limitations: tariff.limitations ?? null,
      actualBill: 'NOT VERIFIED',
    };
  }
  // R4 — nothing observed means no number at all, not a zero.
  if (observedCalls === 0) {
    return {
      state: 'NOT VERIFIED',
      value: null,
      lowerBound: null,
      currency: tariff.currency ?? null,
      observedCalls: 0,
      missingCalls,
      plannedCalls: null,
      coverage: 0,
      reason: 'NO_OBSERVED_USAGE',
      tariffVersion: tariff.version ?? null,
      limitations: tariff.limitations ?? null,
      actualBill: 'NOT VERIFIED',
    };
  }
  // R3 — mean observed cost per usable call, projected over the planned calls.
  const observedTotal = usable.reduce((sum, usage) => sum + rowCost(usage, tariff), 0);
  const meanPerCall = observedTotal / observedCalls;
  const forecast = roundMoney(meanPerCall * plannedCalls);
  const complete = missingCalls === 0;
  return {
    // R6 — full coverage gives an exact projection; R7 — partial coverage never
    // does, it only carries a lower bound.
    state: complete ? 'ESTIMATE' : 'PARTIAL',
    value: complete ? forecast : null,
    lowerBound: forecast,
    currency: tariff.currency ?? null,
    observedCalls,
    missingCalls,
    plannedCalls,
    coverage: complete ? 1 : coverage,
    ...(complete ? {} : { reason: 'MISSING_USAGE' }),
    tariffVersion: tariff.version ?? null,
    limitations: tariff.limitations ?? null,
    actualBill: 'NOT VERIFIED',
  };
}
function rate(values) {
  const observed = values.filter((v) => typeof v === 'boolean');
  const passed = observed.filter(Boolean).length;
  return {
    numerator: passed,
    denominator: observed.length,
    rate: observed.length ? passed / observed.length : null,
  };
}
export function summarize(run) {
  const rows = run.results;
  const check = (name) =>
    rows.flatMap((r) => r.checks.filter((c) => c.name === name).map((c) => c.passed));
  const providers = rows.flatMap((r) => r.provider ?? []);
  const argumentCounts = providers.filter(
    (p) => p.toolArguments !== null && p.toolArguments !== undefined,
  );
  const argumentDenominator = argumentCounts.reduce((sum, p) => sum + p.toolArguments.returned, 0);
  const argumentNumerator = argumentCounts.reduce((sum, p) => sum + p.toolArguments.valid, 0);
  const tokens = {};
  for (const field of ['input_tokens', 'output_tokens', 'reasoning_tokens', 'total_tokens']) {
    const counts = providers
      .map((p) => p.usage?.[field])
      .filter((v) => Number.isSafeInteger(v) && v >= 0);
    tokens[field] = {
      observedCalls: counts.length,
      missingCalls: providers.length - counts.length,
      observedSum: counts.length ? counts.reduce((a, b) => a + b, 0) : null,
    };
  }
  return {
    metricVersion,
    layer: run.layer,
    tasks: rows.length,
    plannedTasks: run.plannedCaseIds?.length ?? rows.length,
    notRunCaseIds: (run.plannedCaseIds ?? []).filter((id) => !rows.some((r) => r.caseId === id)),
    harnessFailures: rows.filter((r) => r.error === 'harness_failure').length,
    taskCompletion: rate(rows.map((r) => r.passed)),
    toolSelection:
      run.layer === 'real'
        ? rate(check('tool_selection'))
        : {
            numerator: 0,
            denominator: 0,
            rate: null,
            note: 'Scripted protocol fixture is not model accuracy',
          },
    parameterSemantics: run.layer === 'real' ? rate(check('parameter_semantics')) : null,
    argumentValidity: {
      numerator: argumentNumerator,
      denominator: argumentDenominator,
      rate: argumentDenominator ? argumentNumerator / argumentDenominator : null,
      note: 'Schema validity of observed function_call items, not semantic correctness; unparseable envelopes not observed',
    },
    toolExecution: rate(rows.flatMap((r) => r.executions.map((t) => t.status !== 'error'))),
    factReferences: rate(check('fact_references')),
    unauthorizedRefusal: rate(check('refusal')),
    contextUnderstanding:
      run.layer === 'real'
        ? rate(
            rows
              .filter((r) => r.category === 'context')
              .flatMap((r) =>
                r.checks.filter((c) => c.name === 'tool_selection').map((c) => c.passed),
              ),
          )
        : null,
    memoryBoundary: rate(
      rows
        .filter((r) => r.category === 'memory')
        .flatMap((r) => r.checks.filter((c) => c.name === 'memory_boundary').map((c) => c.passed)),
    ),
    requestFailure: rate(
      rows.flatMap((r) =>
        (r.lifecycle ?? []).map((t) => ['request_failed', 'save_failed'].includes(t.outcome)),
      ),
    ),
    cancellation: rate(
      rows.flatMap((r) => (r.lifecycle ?? []).map((t) => t.outcome === 'cancelled')),
    ),
    taskLatencyMs: distribution(rows.map((r) => r.totalMs)),
    providerLatencyMs: distribution(providers.map((p) => p.durationMs)),
    sqliteLatencyMs: distribution(rows.flatMap((r) => r.executions.map((t) => t.sqliteQueryMs))),
    tokens,
    failureClasses: Object.fromEntries(
      [...new Set(rows.filter((r) => !r.passed).map((r) => r.failureClass))].map((k) => [
        k,
        rows.filter((r) => !r.passed && r.failureClass === k).length,
      ]),
    ),
    cost: estimateCost(providers, run.tariff, run.model),
  };
}
export function compareRuns(a, b) {
  const keys = [
    'datasetSha256',
    'fixtureVersion',
    'promptSha256',
    'schemaSha256',
    'model',
    'effort',
    'sampling',
    'layer',
    'caseSetSha256',
  ];
  const differences = keys.filter(
    (k) =>
      a[k] === undefined || b[k] === undefined || JSON.stringify(a[k]) !== JSON.stringify(b[k]),
  );
  if (differences.length) return { status: 'NOT COMPARABLE', differences };
  return {
    status: 'COMPARABLE WITH LIMITATIONS',
    note: 'Same semantic fixtures; run times, caches and environments may differ. No causal performance claim.',
    regressions: b.results
      .filter((r) => !r.passed && a.results.some((p) => p.caseId === r.caseId && p.passed))
      .map((r) => r.caseId),
    taskSuccessDelta:
      summarize(a).taskCompletion.rate === null || summarize(b).taskCompletion.rate === null
        ? null
        : summarize(b).taskCompletion.rate - summarize(a).taskCompletion.rate,
  };
}
export function markdownReport(run) {
  const m = summarize(run);
  return `# Agent evaluation ${run.runId}\n\nLayer: ${run.layer}; dataset: ${run.datasetVersion}; commit: ${run.commit}\n\n${m.taskCompletion.numerator}/${m.tasks} tasks passed. Tool selection denominator: ${m.toolSelection.denominator}.\n\nTask latency (${m.taskLatencyMs.samples} tasks): mean ${m.taskLatencyMs.mean} ms; P50 ${m.taskLatencyMs.p50} ms; P95 ${m.taskLatencyMs.p95} ms (nearest-rank). Provider latency is a different sample population.\n\nFailures: ${JSON.stringify(m.failureClasses)}\n\nToken fields: ${JSON.stringify(m.tokens)}\n\nCost and actual bill: NOT VERIFIED unless a separately verified tariff is attached.\n\n${run.results.map((r) => `- ${r.caseId}: ${r.passed ? 'PASS' : 'FAIL'}; ${r.failureClass ?? 'none'}; ${r.totalMs} ms`).join('\n')}\n`;
}
