# Architecture: Scheme B SDD context module

## 1. Scope

The official task is 《规有所依——面向软件持续演进的 SDD 上下文管理系统》.
The six mandatory acceptance items are:

1. Clean environment can initialize, start, and run a validation sample.
2. MiniMax actually participates: this task, context, and real code-change record.
3. Context is correct: valid spec, code, and test sources; after a spec update,
   re-import must use the updated content.
4. seekdb or OceanBase stores engineering material or indexes, and query results
   are used in task context.
5. State is reusable: save a task from empty state, restart the module, load and
   use it.
6. Code change is effective: target test fails before the change because the
   feature is missing, passes after, and regression tests pass.

M1 builds the **testable structure** for these items. It does not claim that all
six already pass; see `official-six-matrix.md`.

## 2. Why Scheme B

Scheme B separates the two systems by data ownership:

| System | Owns | Does not own |
|---|---|---|
| seekdb | Engineering specs, code refs, test refs, chunks, vector/full-text indexes, spec versions | Live task state |
| PowerContext | Task state, completed/todo items, verification results, task resume | Engineering source index |
| Git / files | Source of truth for specs, code, tests | Runtime state |
| Context Module | Version resolution, retrieval orchestration, context assembly | Duplicate storage |

Scheme B satisfies official item 4 directly: seekdb stores engineering material
and indexes, and its query results are assembled into the task context. It does
not require PowerContext's own `DATABASE_KIND` to become `seekdb`; that is a
different migration and is not needed for the official six items.

PowerContext's existing SQLite database is **not migrated and not modified**.
The task-state adapter is an M2 boundary; it must use public APIs or a dedicated
integration surface, not a schema rewrite.

## 3. Components

```text
┌─────────────────────┐       ┌──────────────────────────┐
│ specs/v1, specs/v2  │       │ examples/target_project  │
│ Markdown specs      │       │ code + tests             │
└─────────┬───────────┘       └────────────┬─────────────┘
          │                                │
          ▼                                ▼
┌─────────────────────────────────────────────────────────┐
│ Ingestion                                               │
│  • parse spec front matter                              │
│  • stable source_id + monotonic version                 │
│  • chunk spec/code/test                                 │
│  • mark old version superseded, active pointer = v2     │
└──────────────────────────┬──────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────┐
│ seekdb                                                   │
│  spec_sources / spec_versions / spec_chunks              │
│  code_refs / test_refs / evidence_chunks                 │
│  FULLTEXT + VECTOR indexes (M2)                          │
└──────────────────────────┬──────────────────────────────┘
                           │ filtered query results
                           ▼
┌─────────────────────────────────────────────────────────┐
│ Context Builder                                          │
│  • resolve requested active/historical spec version      │
│  • retrieve code refs + test refs                        │
│  • load live task state                                  │
│  • require spec + code + test evidence                   │
│  • return ContextBundle with trace                       │
└───────────────┬─────────────────────────────┬───────────┘
                │                             │
                ▼                             ▼
┌───────────────────────────┐   ┌──────────────────────────┐
│ PowerContext              │   │ MiniMax Code             │
│ task state / completed /  │   │ reads context, edits     │
│ todo / verification       │   │ target, runs tests       │
└───────────────────────────┘   └──────────────────────────┘
```

## 4. Data ownership and write paths

### 4.1 seekdb write path

1. Parse a spec file (`specs/v1` or `specs/v2`) into `SpecDocument`.
2. `SpecIngestionService` validates `source_id`, positive `version`, and body.
3. The store replaces the active pointer **in one transaction**:
   - old active row becomes `superseded`;
   - new version becomes `active`;
   - old version remains queryable by `(source_id, version)`.
4. Chunks for the old version are marked `is_current=0` (or deleted after audit
   retention); chunks for the new version are `is_current=1`.
5. Retrieval always filters `is_current=1` and the active version, except when a
   caller explicitly requests a historical version for audit.

The stable key is `source_id`, not `content_hash`. A new content hash creates a
new version under the same source_id; it must not create a new document identity
that leaves the old document active.

### 4.2 PowerContext write path

1. Task is created with `task_id`, objective, `spec_source_id`, and
   `spec_version`.
2. Completed work, todo items, and verification results are appended/updated.
3. State is saved before the module stops.
4. After restart, the adapter loads by `task_id`; the context builder uses the
   saved spec version unless the caller explicitly requests another version.
5. A missing state is not silently recreated as if it existed; the caller gets a
   clear not-found or new-task path.

### 4.3 Context read path

1. Resolve spec version: explicit request > saved task state > active version.
2. Load spec content and provenance.
3. Query seekdb for code/test references relevant to the task.
4. Load task state.
5. Reject the bundle if any of spec/code/test is missing.
6. Return `ContextBundle` with completed, todo, verification, changed files, and
   trace metadata (selected version, active version, candidate counts).

## 5. Context bundle contract

`ContextBundle` contains:

- `task_id`, `objective`;
- `spec_source_id`, `spec_version`;
- `specs[]`, `code[]`, `tests[]` with path, excerpt, line range, version/commit;
- `completed[]`, `todo[]`, `verification[]`;
- `changed_files[]`;
- `trace` with selection and counts.

The API contract wrapper is in `context_module/api/contract.py` and is versioned
as `minimax-context-v1`.

### HTTP surface (M2 implementation target)

The M1 code defines the shapes but does not start a server:

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Liveness + storage boundary report |
| `POST` | `/api/context` | Build a context bundle |
| `POST` | `/api/ingest` | Import one Markdown spec, replace active version |
| `GET` | `/api/tasks/{task_id}` | Load live task state |
| `PUT` | `/api/tasks/{task_id}` | Save live task state |

The endpoint constants and DTOs are in `context_module/api/endpoints.py`.

## 6. Spec update semantics (official item 3)

The M1 reference implementation proves:

- v1 and v2 have the same `source_id: spec:forecast-cost`;
- v2 is ingested after v1;
- only v2 is active;
- v1 remains readable as `superseded`;
- re-importing v1 after v2 raises `SpecVersionConflict`;
- the context bundle uses v2 and does not include the old exact-value rule.

The M2 seekdb implementation must preserve the same semantics in a transaction.
The test to keep is `tests/integration/test_spec_update_flow.py` plus a real
seekdb-backed variant.

## 7. State recovery (official item 5)

M1 proves the save/load contract with `InMemoryTaskStateStore`:

- save a task with objective, spec version, completed, todo, verification,
  changed files;
- build a context with `task_state_loaded: true`;
- the selected spec version comes from the saved state.

M2 must add the real restart test:

1. start from an empty state;
2. create and save a task;
3. stop the module/process;
4. restart;
5. load the task and build context again;
6. assert the objective, completed, todo, verification, and spec version survived.

The current in-memory test is not sufficient for official item 5; it is a
contract test.

## 8. Red→green testing (official item 6)

The target fixture is intentionally red:

- `node --test tests/metrics.test.mjs`: 4 existing tests pass.
- `node --test tests/forecast-cost.test.mjs`: 6 target tests fail because
  `forecastCost` is absent.
- `node --test`: 4 pass, 6 fail; exit code 1.

MiniMax Code must implement `forecastCost` in
`examples/target_project/src/metrics.mjs`; the target tests and the four
preserved tests must then pass. The `git diff` and test logs are evidence that
the change was made by MiniMax Code, not by this M1 skeleton.

## 9. M1 vs M2

| Area | M1 | M2 |
|---|---|---|
| Python domain/ports | Implemented | Extend if needed |
| Spec parser/version replacement | In-memory reference | Real seekdb transaction |
| SeekDB adapter | Interface skeleton | pylibseekdb + DDL + vector/full-text |
| PowerContext adapter | Interface skeleton | Public API mapping + restart test |
| Context API | Contract dataclasses | HTTP endpoint (FastAPI or equivalent) |
| Target feature | Red baseline | MiniMax Code implements, green |
| Docker Compose | Not started | Clean-environment compose |
| Official six | Partial/not verified | Must pass with evidence |

## 10. Security and resource boundaries

- No secrets in the repository; `.env.example` has empty placeholders.
- PowerContext token is never logged; adapter `__repr__` redacts it.
- M1 does not start Docker, seekdb, PowerContext, Ollama, Dify, or Harbor.
- M2 seekdb runs on Windows embedded `pylibseekdb` for development, then Docker
  Compose for clean-environment validation.
- Do not stop existing Ollama/Dify/Harbor/PowerContext services without explicit
  approval; the VM is shared.

## 11. Open decisions for M2

1. Which PowerContext public API is the canonical live-task surface? The M1
   adapter contract is ready, but the mapping must be proven against 1.4.0.
2. Exact seekdb DDL, index parameters, and embedding dimension/model.
3. Whether the context HTTP API is FastAPI or a stdlib server; dependency budget.
4. How the clean-environment compose isolates ports and data from the shared VM.

These are implementation decisions, not reasons to change the Scheme B data
ownership boundary.