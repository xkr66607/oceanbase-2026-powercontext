# Supplied PDF implementation import — 2026-11-01

## Scope and provenance

- Parent commit: `1e3c83f3f1446b24a82c899a15502119dcdade54`.
- Branch: `competition/source-03-pdf`.
- User-supplied archive: `D:/chrome/powercontext-902b55e.zip`.
- Archive SHA-256: `dcd7213dccc9beeb604f8ea28dbaa91436828d56b775db482e401acad72dd46a`.
- Imported `src/powercontext/sources/pdf_pages.py` and `pdf_ranking.py` only. CSV, Pi, native Runtime/Memory, dependencies, official acceptance and frozen inputs were not modified. Existing evidence and tests were retained.
- The supplied PDF module needs a deferred `MemoryCitation` import because the current package exposes additional PDF symbols during initialization. The original import failed with a circular import; the adapted import succeeds. Parsing, identity, projection and ranking logic are otherwise identical by AST comparison. The ranker is byte-for-byte identical to the archive.
- Exact source hashes and identity checks: `FRIEND_IDENTITY.json`. The archive's reported official success is user-provided information, not independently verified by this import.
- Git's existing `core.autocrlf=true` normalizes the two source files from CRLF to LF in staged blobs. Binary comparison confirms that this is the only staging difference; local evidence: `staged-proof.json`. The byte identity claim above refers to the working/extracted ranker, before Git line-ending normalization.

## Actual validation

Environment: Python 3.12.16, pypdf 6.19.0; the existing test environment matches all 78 official pinned package versions. Commands run from the repository under WSL.

1. Official public PDF acceptance, exit **0**, **6 passed in 40.27s** (wrapper wall time 41.21s):

   `/home/dev/venvs/pc-csv/bin/python -m pytest -q -s -c competition/pytest.ini --confcutdir=competition competition/challenges/source-03-pdf-retrieval/acceptance`

   Evidence: `official-pdf-command.json`, `official-pdf.log`.

2. Actual parse → Source → Runtime/Memory → duplicate input → two reopens → search/get lifecycle, exit **0**, **131.94s**:

   `wsl -e /home/dev/venvs/pc-csv/bin/python -B /mnt/d/OceanBase-2026/powercontext-pdf/work/pdf-friend-902b55e/resource503.py`

   Public PepsiCo SHA-256 `7d8a9f3374e429c58f101319e2da8a0e601a89859e1e4f6854163dd5f8ce6b47`: 503 pages; 503 stored pages after each reopen; duplicate full input triggers no additional flush; **1006 exact per-page get checks**; five public questions on each reopen return valid citations. Maximum normalized projection is **4951 bytes**, physical page 19. The child ran under actual cgroup limits of one CPU, 2 GiB memory and 512 processes; peak memory **161288192 bytes**, memory fail count **0**. Dedicated test cgroups were removed afterward. This is not execution of the official Docker image. Evidence: `resource503-command.json`, `public503.json`, `public503-resource-proof.json`, `resource503.log`, `cgroup-cleanup.json`.

3. `/home/dev/venvs/powercontext-dev/bin/ruff check --no-cache --no-fix src/powercontext/sources/pdf_pages.py src/powercontext/sources/pdf_ranking.py`: exit **0**.

4. `/home/dev/venvs/powercontext-dev/bin/ruff format --no-cache --check src/powercontext/sources/pdf_pages.py src/powercontext/sources/pdf_ranking.py`: exit **1**; the supplied ranker needs formatting. It was preserved as supplied.

5. `/home/dev/venvs/powercontext-dev/bin/ty check --python /home/dev/venvs/pc-csv/bin/python --python-version 3.12 src/powercontext/sources/pdf_pages.py src/powercontext/sources/pdf_ranking.py`: exit **1**; seven missing generic type arguments in the supplied ranker. No runtime failure was observed in the executed acceptance/lifecycle checks. Evidence: `static-checks.json`, `ruff.log`, `format.log`, `ty.log`.

6. `work/pdf-friend-902b55e/verify_friend.py`: exit **0**, AST identity except imports and ranker byte identity confirmed. Product source hashes stayed unchanged during both runtime validations.

## Limits

The prior custom algorithm's 585-test, 81-query and 16-financial-query results do **not** describe this supplied implementation; those suites were not rerun here. Existing implementation-specific tests were not deleted or weakened. CSV/Pi and unrelated regressions were not rerun in this import.

Official hidden quality, frozen page term counts, evidence recall, full-page F1 and hidden Recall@20 remain **NOT VERIFIED**. The local five-file 1192-page collection has not been established as the official 1151-page collection. Valid citations and public acceptance do not establish evidence-page accuracy or guarantee 50 points. No private answers, evidence annotations or hidden assets were read. No platform submission was made.

## Delivery

Only the PDF branch is authorized for commit/push. Main and both integration refs are protected and checked before/after delivery. Exact final commit and remote verification are recorded separately in local `SUBMISSION.json` after the push. Historical untracked evidence remains outside the commit.
