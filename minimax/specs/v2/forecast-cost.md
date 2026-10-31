---
source_id: spec:forecast-cost
version: 2
status: active
title: Forecast agent-call cost for planned calls
applies_to: examples/target_project/src/metrics.mjs
supersedes: 1
---

# Forecast agent-call cost for planned calls (v2)

## Change from v1

v1 allowed a `PARTIAL` result to carry a single numeric `value` computed from
only the observed rows. That makes incomplete coverage look like an exact
forecast. v2 forbids that: incomplete coverage returns `value: null` and a
`lowerBound` only. v2 also rejects a planned-call count below the number of
already observed calls.

This v2 is the authoritative specification. v1 is retained only for traceability
and must not be used as the active specification after v2 is imported.

## Requirements

- **R1 — Observed usage only.** A provider row is usable only when it has a
  valid `startedAt` and non-negative safe-integer `usage.input_tokens` and
  `usage.output_tokens`. Missing or malformed usage must not be treated as zero.
- **R2 — Tariff identity.** If the tariff is absent or `tariff.model` does not
  equal the requested model, return `NOT VERIFIED`, `value: null`,
  `lowerBound: null`, `observedCalls: 0`, and
  `reason: "TARIFF_MODEL_MISMATCH"`.
- **R3 — Cost rules.** For usable rows, apply the same Beijing busy/idle hour
  rules as `estimateCost`. Do not charge `reasoning_tokens` separately. Round
  monetary values to 9 decimal places.
- **R4 — No usable rows.** Return `NOT VERIFIED`, `value: null`,
  `lowerBound: null`, `observedCalls: 0`, `coverage: 0`, and
  `reason: "NO_OBSERVED_USAGE"`.
- **R5 — Planned calls.** `plannedCalls` must be a safe integer greater than or
  equal to the number of observed calls. Otherwise return `INVALID`,
  `value: null`, `lowerBound: null`, and
  `reason: "INVALID_PLANNED_CALLS"`.
- **R6 — Complete coverage.** When every provider row is usable, return
  `ESTIMATE`; `value` and `lowerBound` are the observed mean cost per call
  multiplied by `plannedCalls`; `coverage` is `1`.
- **R7 — Incomplete coverage.** When at least one row has missing usage and at
  least one row is usable, return `PARTIAL`; `value` must be `null`;
  `lowerBound` is the observed mean cost per usable call multiplied by
  `plannedCalls`; `missingCalls` is the number of unusable rows; `coverage` is
  `observedCalls / providers.length`; `reason: "MISSING_USAGE"`.
- **R8 — Honesty boundary.** `actualBill` is always `"NOT VERIFIED"`. A
  forecast is not a bill. Missing usage is never imputed from another row.
- **R9 — Tariff metadata.** When usable, include `currency`, `tariffVersion`,
  and `limitations` from the tariff without inventing values.

## Result shape

```text
{
  state: "ESTIMATE" | "PARTIAL" | "NOT VERIFIED" | "INVALID",
  value: number | null,
  lowerBound: number | null,
  currency: string | null,
  observedCalls: number,
  missingCalls: number,
  plannedCalls: number | null,
  coverage: number | null,
  reason?: string,
  tariffVersion: string | null,
  actualBill: "NOT VERIFIED"
}
```

## Acceptance examples

| Case | Expected |
|---|---|
| Two usable calls, planned 10 | `ESTIMATE`, exact `value`, `coverage: 1` |
| One usable + one missing, planned 10 | `PARTIAL`, `value: null`, `lowerBound` numeric, `coverage: 0.5` |
| No usable calls | `NOT VERIFIED`, `reason: "NO_OBSERVED_USAGE"` |
| Planned 1 with 2 observed | `INVALID`, `reason: "INVALID_PLANNED_CALLS"` |
| Tariff/model mismatch | `NOT VERIFIED`, `reason: "TARIFF_MODEL_MISMATCH"` |
| `reasoning_tokens` present | Not charged twice; output cost only uses `output_tokens` |

## Traceability

- Source: `spec:forecast-cost`
- Version: `2`
- Active: `true`
- Applies to: `examples/target_project/src/metrics.mjs`
- Target tests: `examples/target_project/tests/forecast-cost.test.mjs`
- Supersedes: version `1` (`specs/v1/forecast-cost.md`)