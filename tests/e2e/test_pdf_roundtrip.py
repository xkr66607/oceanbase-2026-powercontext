"""Exercise raw PDF capture, revisions and exact citations across restarts."""

from __future__ import annotations

import asyncio
import hashlib
import io

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from powercontext.builtin.artifacts.memory import MemoryEntryInput
from powercontext.builtin.persistence.sqlite import SQLiteConfig
from powercontext.builtin.runtime import (
    BuiltinConfig,
    GetMemoryEntryRequest,
    SubmitSourceObservation,
    open_builtin_contexts,
    open_builtin_runtime,
)
from powercontext.builtin.scope import ScopeDraft
from powercontext.sources import (
    SourceDefinitionRegistry,
    SourceObservation,
    TextEvidence,
    manifest_for_definition,
    project_source_for_transport,
)
from powercontext.sources.pdf_pages import (
    PDF_PAGE_SOURCE_DEFINITION,
    PDFDocumentInput,
    parse_pdf_document,
    search_pdf_pages,
)
from powercontext.sources.projections import TEXT_EVIDENCE_PROJECTION_KEY


def _document(title: str) -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
    })
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 40 700 Td (Revenue 12345) Tj 300 0 Td (Assets 67890) Tj ET")
    page[NameObject("/Contents")] = stream
    writer.add_blank_page(width=612, height=792)
    writer.add_metadata({"/Title": title})
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


class _Pipeline:
    async def extract(self, request, /):
        return tuple(
            MemoryEntryInput(kind="pdf-page", text=s.projection(TEXT_EVIDENCE_PROJECTION_KEY)["content"], sources=(s,))
            for s in request.sources
        )


def test_pdf_bytes_revisions_and_blank_pages_survive_duplicate_capture_and_restart(tmp_path):
    async def scenario():
        config = BuiltinConfig(database=SQLiteConfig(url=f"sqlite+aiosqlite:///{tmp_path / 'roundtrip.db'}"))
        registry = SourceDefinitionRegistry((PDF_PAGE_SOURCE_DEFINITION,))
        expected = {}
        async with open_builtin_runtime(config, candidate_pipeline=_Pipeline()) as runtime:
            assert runtime.scopes is not None
            scope = await runtime.scopes.create(
                ScopeDraft(title="Reports", summary="Two revisions", idempotency_key="reports")
            )
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            for title in ("original", "revision"):
                raw = _document(title)
                pages = parse_pdf_document(PDFDocumentInput(document_id="synthetic-report", content=raw))
                assert pages[0].document_sha256 == hashlib.sha256(raw).hexdigest()
                assert pages[1].text == ""
                assert "12345" in pages[0].text and "67890" in pages[0].text
                for page in pages:
                    observation = project_source_for_transport(registry, await registry.resolve(page))
                    expected[observation.name] = page
                    for _ in range(2):
                        await runtime.ingestion.submit(
                            SubmitSourceObservation(scope_id=scope.scope_id, observation=observation)
                        )
            memory = runtime.memory.for_scope(scope.scope_id)
            processed = 0
            for _ in range(5):
                result = await memory.flush()
                if not result.processed:
                    break
                processed += result.source_count
            assert processed == 4
            before = await search_pdf_pages(memory, "Revenue Assets", limit=20)
            assert len(before) == 2

        async with open_builtin_contexts(config) as contexts:
            entries = await (await contexts.get(scope.scope_id)).sources.journal.entries()
            assert len(entries) == 4
            for entry in entries:
                source = entry.source
                assert isinstance(source, SourceObservation)
                page = expected[entry.source_ref.source_id]
                metadata = TextEvidence.model_validate(source.projection(TEXT_EVIDENCE_PROJECTION_KEY)).metadata
                assert metadata == {
                    "document_id": page.document_id,
                    "document_sha256": page.document_sha256,
                    "page_number": page.page_number,
                }

        async with open_builtin_runtime(config) as runtime:
            memory = runtime.memory.for_scope(scope.scope_id)
            after = await search_pdf_pages(memory, "Revenue Assets", limit=20)
            assert after == before
            for citation in before:
                record = await memory.get(GetMemoryEntryRequest(citation=citation))
                page = expected[record.entry.sources[0].source_id]
                assert record.entry.text == f"{page.document_id}\n{page.text}".strip()
            assert len(await search_pdf_pages(memory, "Revenue", limit=1)) == 1
            assert await search_pdf_pages(memory, "Revenue", limit=-1) == ()

    asyncio.run(scenario())


def test_failed_extraction_can_be_retried_after_restart_without_losing_pages(tmp_path):
    class UnavailablePipeline:
        async def extract(self, request, /):
            raise RuntimeError("temporary extraction failure")  # noqa: TRY003

    async def scenario():
        config = BuiltinConfig(database=SQLiteConfig(url=f"sqlite+aiosqlite:///{tmp_path / 'retry.db'}"))
        registry = SourceDefinitionRegistry((PDF_PAGE_SOURCE_DEFINITION,))
        pages = parse_pdf_document(PDFDocumentInput(document_id="retry-report", content=_document("retry")))
        async with open_builtin_runtime(config, candidate_pipeline=UnavailablePipeline()) as runtime:
            assert runtime.scopes is not None
            scope = await runtime.scopes.create(
                ScopeDraft(title="Retry", summary="Failure recovery", idempotency_key="retry")
            )
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            for page in pages:
                observation = project_source_for_transport(registry, await registry.resolve(page))
                await runtime.ingestion.submit(
                    SubmitSourceObservation(scope_id=scope.scope_id, observation=observation)
                )
            with pytest.raises(RuntimeError, match="temporary extraction failure"):
                await runtime.memory.for_scope(scope.scope_id).flush()

        async with open_builtin_runtime(config, candidate_pipeline=_Pipeline()) as runtime:
            memory = runtime.memory.for_scope(scope.scope_id)
            processed = 0
            for _ in range(3):
                result = await memory.flush()
                if not result.processed:
                    break
                processed += result.source_count
            assert processed == len(pages)
            citations = await search_pdf_pages(memory, "Revenue Assets", limit=20)
            assert len(citations) == 1
            record = await memory.get(GetMemoryEntryRequest(citation=citations[0]))
            assert "12345" in record.entry.text and "67890" in record.entry.text

    asyncio.run(scenario())


def test_separate_groups_preserve_duplicate_import_and_restart_evidence(tmp_path):
    import json
    import sqlite3

    async def scenario():
        for group, document_ids in [("single", ["red"]), ("collection", ["blue", "green"])]:
            db = tmp_path / f"{group}.db"
            config = BuiltinConfig(database=SQLiteConfig(url=f"sqlite+aiosqlite:///{db}"))
            registry = SourceDefinitionRegistry((PDF_PAGE_SOURCE_DEFINITION,))
            observations = []
            for document_id in document_ids:
                pages = parse_pdf_document(PDFDocumentInput(document_id=document_id, content=_document(document_id)))
                observations.extend([project_source_for_transport(registry, await registry.resolve(p)) for p in pages])
            before = None
            for round_number in (1, 2):
                async with open_builtin_runtime(config, candidate_pipeline=_Pipeline()) as runtime:
                    assert runtime.scopes is not None
                    scope = await runtime.scopes.create(
                        ScopeDraft(title=group, summary="Separate test collection", idempotency_key=group)
                    )
                    await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
                    for observation in observations:
                        await runtime.ingestion.submit(
                            SubmitSourceObservation(scope_id=scope.scope_id, observation=observation)
                        )
                    memory = runtime.memory.for_scope(scope.scope_id)
                    processed = 0
                    for _ in range(len(observations) + 1):
                        batch = await memory.flush()
                        if not batch.processed:
                            break
                        processed += batch.source_count
                    assert processed == (len(observations) if round_number == 1 else 0)
                async with open_builtin_contexts(config) as contexts:
                    journal = await (await contexts.get(scope.scope_id)).sources.journal.entries()
                    assert len(journal) == len(observations)
                with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as connection:
                    counts = {
                        "pc_memory_entry_heads": connection.execute(
                            "SELECT count(*) FROM pc_memory_entry_heads"
                        ).fetchone()[0],
                        "pc_memory_entry_versions": connection.execute(
                            "SELECT count(*) FROM pc_memory_entry_versions"
                        ).fetchone()[0],
                    }
                assert set(counts.values()) == {len(observations)}
                # A fresh runtime and scoped Memory must resolve both old and new citations.
                async with open_builtin_runtime(config) as runtime:
                    memory = runtime.memory.for_scope(scope.scope_id)
                    citations = await search_pdf_pages(memory, "Revenue Assets", limit=20)
                    assert len(citations) == len(document_ids)
                    if before is not None:
                        assert citations == before
                    details = []
                    for citation in citations:
                        record = await memory.get(GetMemoryEntryRequest(citation=citation))
                        source_id = record.entry.sources[0].source_id
                        observation = next(o for o in observations if o.name == source_id)
                        text = TextEvidence.model_validate(observation.projection(TEXT_EVIDENCE_PROJECTION_KEY))
                        assert text.metadata["document_id"] in document_ids
                        assert record.entry.text == text.content.strip()
                        details.append({"citation": citation.model_dump(mode="json"), "metadata": text.metadata})
                    before = citations
                print(
                    json.dumps(
                        {
                            "group": group,
                            "round": round_number,
                            "processed_sources": processed,
                            "journal_count": len(journal),
                            "counts": counts,
                            "after_restart_citations": details,
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )

    asyncio.run(scenario())
