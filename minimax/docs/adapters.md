# Adapter responsibilities and interfaces

## 1. Non-negotiable boundary

| Concern | seekdb | PowerContext |
|---|---|---|
| Engineering specification content | **Owner** | Not stored |
| Spec version / active pointer | **Owner** | Reads selected version only |
| Code references and symbols | **Owner** | Not stored |
| Test references and commands | **Owner** | Not stored |
| Vector/full-text indexes | **Owner** | Not used as document index |
| Live task state | Not stored | **Owner** |
| Completed / todo items | Context snapshot only | **Owner** |
| Verification results | Source refs may be indexed | **Owner** of task history |
| Task restart/resume | Not responsible | **Owner** |

PowerContext's existing SQLite database is not migrated or altered. The adapter
uses the product's public integration surface; the exact endpoint mapping is an
M2 spike.

## 2. Ports

Defined in `context_module/core/ports.py`:

### `SpecStore`

| Method | Contract |
|---|---|
| `replace_active(document)` | Atomically make this version active; previous active becomes superseded; old version remains auditable. Returns `SpecVersion`. |
| `get_active(source_id)` | Active version or `None`. |
| `get_version(source_id, version)` | Exact historical version or `None`. |
| `list_versions(source_id)` | Newest-first version records, including superseded. |

### `EvidenceIndex`

| Method | Contract |
|---|---|
| `add(reference, excerpt)` | Index one code/test reference with path, lines, commit, and excerpt. |
| `find(source_type, query, limit)` | Return `(SourceRef, excerpt)` pairs filtered by type and relevance. |

### `TaskStateStore`

| Method | Contract |
|---|---|
| `save(state)` | Create or replace live task state. |
| `load(task_id)` | Return last saved state or `None`. |

## 3. seekdb planned schema (M2)

The M1 skeleton does not execute DDL. The M2 implementation must create:

```text
spec_sources
  source_id           VARCHAR primary key
  active_version      INT not null
  updated_at          TIMESTAMP

spec_versions
  source_id           VARCHAR
  version             INT
  status              ENUM('active','superseded','retired')
  title               VARCHAR
  content             TEXT
  content_hash        CHAR(64)
  path                VARCHAR
  commit_sha          CHAR(40)
  created_at          TIMESTAMP
  primary key (source_id, version)

spec_chunks
  chunk_id            VARCHAR primary key
  source_id           VARCHAR
  version             INT
  seq                 INT
  heading             VARCHAR
  content             TEXT
  is_current          TINYINT
  embedding           VECTOR(1024)
  FULLTEXT content WITH PARSER ngram

code_refs / test_refs
  ref_id              VARCHAR primary key
  path                VARCHAR
  symbol              VARCHAR
  line_start          INT
  line_end            INT
  commit_sha          CHAR(40)
  excerpt             TEXT
  embedding           VECTOR(1024)
  FULLTEXT excerpt WITH PARSER ngram
```

M2 must verify the exact seekdb syntax with `SHOW INDEX` and real queries. The
schema above is the design target, not a claim that M1 created it.

### Version replacement transaction

```text
BEGIN
  SELECT active_version FROM spec_sources WHERE source_id = ? FOR UPDATE
  if new.version <= active_version: ROLLBACK / conflict
  UPDATE spec_versions SET status='superseded'
    WHERE source_id=? AND version=active_version
  UPDATE spec_chunks SET is_current=0
    WHERE source_id=? AND version=active_version
  INSERT spec_versions(new version, status='active')
  INSERT spec_chunks(new version, is_current=1)
  UPDATE spec_sources SET active_version=new.version
COMMIT
```

Retrieval filters `status='active'` and `is_current=1`. Historical audit is an
explicit `get_version` path only.

## 4. PowerContext mapping (M2)

M1 defines the domain object `TaskState`:

```text
task_id, objective, status,
spec_source_id, spec_version,
completed[], todo[], verification[],
changed_files[], context_snapshot{}
```

M2 must map it to a PowerContext public surface without modifying PowerContext
schema. The adapter must prove:

- save from empty state;
- process restart;
- load by task_id;
- completed/todo/verification preserved;
- spec version preserved and used by the next context build;
- no token or secret in logs.

If the 1.4.0 public API cannot represent a live task directly, the M2 spike must
report the exact limitation and choose a supported composition (for example,
PowerContext memory/outcome plus a documented companion record). It must not
silently move task state into seekdb, because that would violate the agreed
ownership boundary and weaken official item 5 evidence.

## 5. In-memory reference adapters

`context_module/adapters/seekdb/in_memory.py` and
`context_module/adapters/powercontext/in_memory.py` implement the same ports for
M1 tests. They are not production storage and are not evidence for official
items 4 or 5.

## 6. Failure behavior

- Missing spec: `SpecNotFound`.
- Older/equal version re-import: `SpecVersionConflict`.
- Missing code or test evidence: `ContextIncomplete`.
- Production adapter not wired: `AdapterNotConfigured`.
- PowerContext token: redacted in `repr`, never logged.

The context builder must fail closed rather than return a bundle that looks
complete but lacks a required evidence class.