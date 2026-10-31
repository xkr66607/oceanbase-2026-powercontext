# Provenance record

## Source project

| Field | Value |
|---|---|
| Project | AI-Fitness |
| Local path | `D:\AI-Fitness` |
| Branch | `feature/phase-1-24-ux-fast-track` |
| Commit | `2a065edf82e0b91d5400bffe97cf691b03bcb162` |
| License | No repository-level LICENSE file; package is `private: true` |
| Usage | Internal validation fixture only; not redistributed as a standalone product |

## Exact source file copied

| Field | Value |
|---|---|
| Source path | `scripts/agent-eval/metrics.mjs` |
| Source SHA-256 | `23FA4A7E007630A597A099827FCF51BED54C8C4395928FC9B4C228AD732584F9` |
| Source size | 7303 bytes |
| Destination | `src/metrics.mjs` |
| Destination SHA-256 | `23FA4A7E007630A597A099827FCF51BED54C8C4395928FC9B4C228AD732584F9` |
| Modification | None (byte-for-byte copy) |

## Extracted existing tests

| Field | Value |
|---|---|
| Source path | `scripts/agent-eval/evaluation.test.mjs` |
| Tests extracted | `distribution`, `summarize`, `compareRuns`, `estimateCost` |
| Destination | `tests/metrics.test.mjs` |
| Modification | Import path changed from `./metrics.mjs` to `../src/metrics.mjs`; only the four metrics tests were retained |

The source test file also covers dataset/runner/budget behaviour. Those tests
were intentionally excluded because they depend on the AI-Fitness mobile
runtime, SQLite fixtures, or budget filesystem state and are not needed for this
local metric regression check.

## New files

| File | Purpose |
|---|---|
| `package.json` | Dependency-free Node package and test command |
| `README.md` | Fixture scope, commands, expected baseline |
| `tests/forecast-cost.test.mjs` | New target feature tests; must fail before implementation |
| `PROVENANCE.md` | This record |

## What was not copied

- No `node_modules`, `.env`, credentials, build output, database, or AI-Fitness
  application shell.
- No model/API code and no network dependency.
- No full security/gateway runtime; the fixture is a metrics unit only.

## Integrity checks

Run from this directory:

```powershell
Get-FileHash -Algorithm SHA256 src/metrics.mjs
```

The result must equal the source hash above. The target feature test file is
new work and must not be described as copied from AI-Fitness.