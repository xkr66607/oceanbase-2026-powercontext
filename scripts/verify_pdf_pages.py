"""Scan native strict parsing and product projections, with a bounded worker per PDF."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pypdf
from pypdf import PdfReader
from pypdf.generic import IndirectObject

from powercontext.builtin.artifacts.memory.canonical import normalize_text
from powercontext.sources import SourceDefinitionRegistry, TextEvidence, project_source_for_transport
from powercontext.sources.pdf_pages import PDF_PAGE_SOURCE_DEFINITION, PDFDocumentInput, _PDFReader, parse_pdf_document
from powercontext.sources.projections import TEXT_EVIDENCE_PROJECTION_KEY


def _structure_errors(result: dict[str, Any]) -> list[str]:
    errors = []
    if result["root_count"] != result["native_pages"]:
        errors.append("Root Count differs from native page count")
    if result["duplicate_page_references"] != 0:
        errors.append("Duplicate page references")
    if result["product_pages"] != result["native_pages"]:
        errors.append("Product/native page count mismatch")
    return errors


async def scan(path: Path) -> dict[str, Any]:
    raw = await asyncio.to_thread(path.read_bytes)
    result: dict[str, Any] = {
        "path": str(path),
        "filename": path.name,
        "document_id": path.stem,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "python": sys.version,
        "pypdf": pypdf.__version__,
        "native_strict": True,
        "integrity_scope": [
            "authoritative live direct-object xref offsets: token boundary, object number, generation",
            "strict product page parsing, root count, unique page references, physical order",
            "standard projection and Memory normalize_text byte limit",
        ],
    }
    try:
        start = time.perf_counter()
        reader = PdfReader(io.BytesIO(raw), strict=True)
        native_pages = list(reader.pages)
        for page in native_pages:
            page.extract_text()
        references = [
            (p.indirect_reference.idnum, p.indirect_reference.generation) for p in native_pages if p.indirect_reference
        ]
        root: Any = reader.trailer["/Root"]
        result.update(
            native_pages=len(native_pages),
            root_count=int(root["/Pages"]["/Count"]),
            distinct_page_references=len(set(references)),
            duplicate_page_references=len(references) - len(set(references)),
            native_seconds=round(time.perf_counter() - start, 4),
        )
        integrity_reader = _PDFReader(io.BytesIO(raw), strict=True)
        checked_offsets = 0
        for number, (kind, generation) in integrity_reader._page_object_states.items():
            if kind == 1:
                integrity_reader._validate_object_offset(IndirectObject(number, generation, integrity_reader))
                checked_offsets += 1
        result["direct_object_offsets_checked"] = checked_offsets
        start = time.perf_counter()
        pages = parse_pdf_document(PDFDocumentInput(document_id=path.stem, content=raw))
        result.update(product_pages=len(pages), product_seconds=round(time.perf_counter() - start, 4))
        if [p.page_number for p in pages] != list(range(1, len(native_pages) + 1)):
            raise ValueError("Product and native physical page sequences disagree")  # noqa: TRY003, TRY301
        registry = SourceDefinitionRegistry((PDF_PAGE_SOURCE_DEFINITION,))
        maximum = (0, 0)
        over_limit = []
        for page in pages:
            source = await registry.resolve(page)
            evidence = TextEvidence.model_validate(
                project_source_for_transport(registry, source).projection(TEXT_EVIDENCE_PROJECTION_KEY)
            )
            if evidence.content != f"{path.stem}\n{page.text}":
                raise ValueError("Standard page projection differs from the contract")  # noqa: TRY003, TRY301
            try:
                size = len(normalize_text(evidence.content).encode("utf-8"))
            except ValueError as error:
                over_limit.append({
                    "page": page.page_number,
                    "projection_bytes": len(evidence.content.encode("utf-8")),
                    "error": str(error),
                })
                continue
            maximum = max(maximum, (size, page.page_number))
        structural_errors = _structure_errors(result)
        result.update(
            structural_errors=structural_errors,
            max_normalized_bytes=maximum[0],
            max_physical_page=maximum[1],
            over_limit=over_limit,
            status="PASS" if not over_limit and not structural_errors else "FAIL",
        )
    except Exception as error:
        causes = []
        current: BaseException | None = error
        while current is not None:
            causes.append(f"{type(current).__name__}: {current}")
            current = current.__cause__
        result.update(status="FAIL", errors=causes)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, nargs="+")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--timeout", type=float, default=180)
    parser.add_argument("--expected-total-pages", type=int, help="Explicit caller expectation, not official provenance")
    args = parser.parse_args()
    if args.worker is not None:
        result = asyncio.run(scan(args.worker.resolve()))
        print(json.dumps(result, ensure_ascii=False), flush=True)
        return 0 if result["status"] == "PASS" else 1
    if not args.pdf or args.output is None:
        parser.error("--pdf and --output are required")
    rows = []
    for path in args.pdf:
        row: dict[str, Any]
        try:
            completed = subprocess.run(  # noqa: S603 - fixed interpreter/script, PDF path is an argument.
                [sys.executable, str(Path(__file__).resolve()), "--worker", str(path.resolve())],
                capture_output=True,
                text=True,
                timeout=args.timeout,
                check=False,
            )
            row = json.loads(completed.stdout) if completed.stdout.strip() else {"path": str(path), "status": "FAIL"}
            row.update(exit_code=completed.returncode, stderr=completed.stderr)
        except subprocess.TimeoutExpired:
            row = {"path": str(path), "status": "TIMEOUT", "timeout_seconds": args.timeout}
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    summary = {
        "pypdf": pypdf.__version__,
        "python": sys.version,
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "documents": rows,
        "sample_total_pages": sum(r.get("product_pages", 0) for r in rows),
        "integrity_scope": "sample checks listed per document; not full PDF semantic validation or official quality validation",
        "official_total_pages": "UNKNOWN",
        "official_data_validation": "UNKNOWN",
        "sample_status": "PASS" if all(r["status"] == "PASS" and r.get("exit_code") == 0 for r in rows) else "FAIL",
        "expected_total_pages": args.expected_total_pages,
    }
    if args.expected_total_pages is not None and summary["sample_total_pages"] != args.expected_total_pages:
        summary["sample_status"] = "FAIL"
        summary["total_pages_error"] = "Sample total differs from caller expectation"
    args.output.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if summary["sample_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
