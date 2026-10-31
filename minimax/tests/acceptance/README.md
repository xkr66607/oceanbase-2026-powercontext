# Acceptance fixture notes

The executable acceptance fixture is the Node project in
`examples/target_project/`.

## Current status

The target implementation is already present: `forecastCost` was written by
MiniMax Code in the recorded M2-C session. The historical red baseline was
captured **before** that edit (`tests 10 / pass 4 / fail 6 / exit 1`); it is
preserved in `evidence/m2c_red_baseline_session.txt`. Running the tests today is
expected to produce the green result only. The red baseline is not claimed to be
reproducible without first reverting `metrics.mjs`, which M3 does not do.

## Commands

From `examples/target_project/`:

```powershell
# Target feature: 6 tests.
node --test tests/forecast-cost.test.mjs

# Preserved regression behaviour: 4 tests.
node --test tests/metrics.test.mjs

# Full fixture: 10 tests.
node --test
```

Expected current result: `10 pass / 0 fail`, exit `0` (6 target + 4 regression).

## Acceptance interpretation

- The 4 preserved tests pass both before and after the target change.
- The 6 target tests failed before the implementation with a missing-function
  error, not with a missing dependency, skipped test, or environment error.
- After MiniMax Code implemented the feature, all 10 tests passed.
- Test files and spec files are unchanged from the red-baseline snapshot; the
  hashes are in `evidence/m2c_test_integrity.json`.
- The full security/gateway suite is out of scope for this fixture; only the
  extracted metrics unit is copied.

Python-side context tests are run from `minimax/`:

```powershell
python -m unittest discover -s tests -t . -v
```

The M3 one-click wrapper is `scripts/verify-all.ps1`. It reports the current
green result and does not hide the fact that the red baseline is historical.