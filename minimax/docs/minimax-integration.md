# MiniMax Code integration plan

## 1. Current availability (read-only check)

Verified on this machine without launching the application or calling a model:

| Item | Evidence |
|---|---|
| MiniMax Code app data | `%USERPROFILE%\.minimax\config.yaml` exists (2906 bytes) |
| Default model | `defaultModel: minimax/MiniMax-M3.1-Flash` |
| Permission mode | `permissionMode: bypassPermissions`; `skipWindowsHardSafetyChecks: false` |
| Worker agent tools | `read`, `write`, `edit`, `bash`, `task_query`, `task_output`, `task_stop`, `grep`, `glob`, `todowrite`, `web_fetch`, `website_deploy` |
| Verifier agent | read/grep/glob/bash; designed not to modify the reviewed object |
| Historical model call | latest inspected `llm-call.json` has `model=MiniMax-M3.1-Flash`, `provider=minimax` |
| CLI | no `minimax`/`minimax-code` executable on PATH; this is an app-driven workflow, not a CLI |

This confirms that the local app and its worker tool surface are present. It does
**not** prove that MiniMax Code has participated in this competition task. No
MiniMax edit, session, or UID is claimed for M1.

The separate `llm_call.py` 401 is outside this workflow: it is a standalone
script without the app's injected credential. It does not describe the worker's
ability to edit files or run tests. The official item 2 requires a development
record, not a product runtime model dependency.

## 2. Preconditions for the M2 development run

1. MiniMax Code is open and the `worker` agent is available.
2. The new worktree is `D:\OceanBase-2026\powercontext-minimax`, branch
   `minimax/sdd-context`, with only `minimax/` changes.
3. The context bundle is produced by this module (not hand-written) and saved
   as JSON.
4. The target fixture's red baseline is reproduced before the edit:
   - 4 preserved tests pass;
   - 6 target tests fail with `forecastCost is not a function` / the explicit
     "must be implemented" assertion.
5. The prompt tells MiniMax Code to edit only
   `examples/target_project/src/metrics.mjs` and not the tests.

## 3. Development flow

```text
1. Context Module builds bundle
   - spec: spec:forecast-cost v2
   - code: examples/target_project/src/metrics.mjs
   - test: examples/target_project/tests/forecast-cost.test.mjs
   - task: completed/todo/verification
        │
        ▼
2. Save bundle JSON + hash under evidence/context/
        │
        ▼
3. Provide bundle and v2 spec to MiniMax Code worker
        │
        ▼
4. MiniMax Code edits src/metrics.mjs (and only that production file if possible)
        │
        ▼
5. Run target test and preserved metrics tests
        │
        ▼
6. Record diff, test logs, session id/screenshot, and write dev record
```

The context bundle is the only task input MiniMax should need beyond the
repository. If MiniMax asks for information not in the bundle, that is a context
gap to fix, not a reason to paste secrets or unrelated files.

## 4. Prompt template for MiniMax Code

The following is a template, not a claim that it has been executed:

```text
You are the MiniMax Code worker for the MiniMax SDD M1→M2 task.

Task: implement forecastCost in
examples/target_project/src/metrics.mjs.

Authoritative spec: spec:forecast-cost v2 (provided below / attached).
Context bundle: <path to context JSON>
Target tests: examples/target_project/tests/forecast-cost.test.mjs
Preserved tests: examples/target_project/tests/metrics.test.mjs

Constraints:
- Edit only examples/target_project/src/metrics.mjs.
- Do not edit, delete, skip, or weaken tests.
- Do not add npm dependencies.
- Do not use network, model APIs, databases, or secrets.
- Use observed usage only; missing usage must never be treated as zero.
- PARTIAL must return value: null and lowerBound; never an exact value.
- Keep existing estimateCost/summarize/compareRuns behaviour unchanged.

Before editing:
1. Read the spec and context bundle.
2. Reproduce the red baseline:
   node --test tests/metrics.test.mjs
   node --test tests/forecast-cost.test.mjs
3. Report the exact failure reason.

After editing:
1. Run the target test.
2. Run the preserved test.
3. Run node --test.
4. Report commands, exit codes, and output.

Do not claim success unless the commands pass and the diff is real.
```

## 5. Evidence required for official item 2

| Evidence | Where |
|---|---|
| MiniMax Code session id/UID and screenshot | `evidence/minimax/` |
| Prompt containing task + context reference | `evidence/minimax/prompt.md` |
| Context bundle used as input | `evidence/context/task-*.json` |
| Actual diff | `git diff -- examples/target_project/src/metrics.mjs` |
| Red baseline log | `evidence/tests/red-baseline.txt` |
| Green target log | `evidence/tests/green-target.txt` |
| Regression log | `evidence/tests/regression.txt` |
| MiniMax dev record | `evidence/minimax/dev-record.md` |

Do not fabricate session IDs, screenshots, diffs, or logs. If MiniMax Code cannot
complete the edit, record the blocker and leave the target red.

## 6. Why this is not a DeepSeek implementation

The M1 skeleton (models, ports, parser, in-memory tests, docs) was created as
project scaffolding. The target feature `forecastCost` is deliberately **not
implemented** by DeepSeek. The M2 target edit must be performed by MiniMax Code,
and the evidence must show the session and the resulting diff. If DeepSeek
implements the feature, official item 2 is not satisfied even if tests pass.

## 7. M2 exit criteria

- MiniMax Code session and prompt/context evidence exist.
- Target feature diff is real and limited to the agreed production file.
- Red baseline was reproduced before the edit.
- `node --test` passes 10/10 after the edit; exit code 0.
- `node --test tests/metrics.test.mjs` passes 4/4 after the edit.
- No test was edited, skipped, or weakened.
- Evidence log and completion report link the commands and results.