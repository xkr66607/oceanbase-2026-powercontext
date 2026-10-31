---
source_id: spec:forecast-cost
version: 1
status: superseded
title: Forecast agent-call cost for planned calls
applies_to: examples/target_project/src/metrics.mjs
superseded_by: 2
---

# Forecast agent-call cost for planned calls (v1)

## Context

AI-Fitness evaluates agent runs with observed token usage and a nominal tariff.
A planning question is: if the same workload is repeated for a larger number of
agent calls, what will it nominally cost?

## Requirements

- **R1 — Observed usage only.** A provider row is usable only when it has a
  valid `startedAt` and non-negative safe-integer `usage.input_tokens` and
  `usage.output_tokens`.
- **R2 — Tariff identity.** If the tariff is absent or `tariff.model` does not
  equal the requested model, the result is `NOT VERIFIED`; do not guess.
- **R3 — Cost rules.** For usable rows, apply the same Beijing busy/idle hour
  rules as `estimateCost`. Do not charge `reasoning_tokens` separately.
- **R4 — Forecast.** If at least one row is usable, compute the observed mean
  cost per usable call and multiply by `plannedCalls`. When some rows have
  missing usage, return `PARTIAL` but still return the numeric estimate in
  `value`.
- **R5 — Input.** `plannedCalls` must be a positive safe integer.

## Out of scope

- Actual provider billing, taxes, discounts, and currency conversion.
- Predicting token counts for future tasks.
- Model/provider failover or retry cost.

## Acceptance examples

| Case | Expected |
|---|---|
| Two usable calls, planned 10 | `ESTIMATE` with a numeric `value` |
| One usable + one missing, planned 10 | `PARTIAL` with a numeric `value` |
| No usable calls | `NOT VERIFIED` |
| Tariff/model mismatch | `NOT VERIFIED` |