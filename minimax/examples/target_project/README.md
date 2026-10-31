# AI-Fitness metrics fixture

This is a minimal, dependency-free Node.js fixture extracted from the real
`D:\AI-Fitness` project. It keeps the original agent-evaluation metrics module
and four existing behaviour tests, then adds a target feature test for
`forecastCost` that must fail before the feature is implemented.

## Source

- Project: AI-Fitness
- Branch: `feature/phase-1-24-ux-fast-track`
- Commit: `2a065edf82e0b91d5400bffe97cf691b03bcb162`
- Original module: `scripts/agent-eval/metrics.mjs`
- Original test source: `scripts/agent-eval/evaluation.test.mjs`

See [PROVENANCE.md](PROVENANCE.md) for hashes and the exact copy/edit record.

## Scope

This fixture is a **local metrics unit**, not the whole AI-Fitness app. It was
chosen because it is real business logic, has no third-party dependencies, and
can run with Node's built-in test runner on Windows without installing packages.

The fixture does not call any model, database, network service, or API key.

## Commands

Run the preserved existing behaviour tests:

```powershell
node --test tests/metrics.test.mjs
```

Run the target feature test (expected to fail before implementation):

```powershell
node --test tests/forecast-cost.test.mjs
```

Run the complete fixture:

```powershell
node --test
```

Expected baseline:

- `tests/metrics.test.mjs`: 4 passing tests.
- `tests/forecast-cost.test.mjs`: 6 failing tests because `forecastCost` is not
  implemented.
- `node --test`: non-zero exit with 4 passes and 6 failures.

After the MiniMax Code implementation, all 10 tests must pass and the command
exit code must be 0.

## Target feature

`forecastCost(providers, tariff, model, plannedCalls)` produces a planned-call
cost forecast from observed provider usage.

It must:

1. Reuse the existing token/cost validation rules from `estimateCost`.
2. Return `ESTIMATE` only when every provider call has valid usage.
3. Return `PARTIAL` with `value: null` and a `lowerBound` when usage coverage is
   incomplete; it must never present an exact value as if coverage were complete.
4. Return `NOT VERIFIED` when there is no usable tariff or no observed usage.
5. Reject `plannedCalls` that is not a safe integer or is less than the number
   of observed calls.
6. Never charge reasoning tokens a second time and never invent missing usage.

The authoritative requirements are in `../../specs/v2/forecast-cost.md`.