"""Source sections must survive narrative competition, including absent items."""

import asyncio

import pytest

from powercontext.builtin.runtime import GetMemoryEntryRequest, open_builtin_runtime
from powercontext.sources import manifest_for_definition
from powercontext.sources.pdf_pages import PDF_PAGE_SOURCE_DEFINITION, search_pdf_pages
from tests.e2e.test_pdf_pages_evidence import _config, _PDFPagePipeline
from tests.e2e.test_pdf_query_edges_runtime import _store


@pytest.mark.parametrize("documents", [1, 2])
@pytest.mark.parametrize("section", ["income", "operations", "legal"])
def test_requested_sections_are_not_displaced_by_longer_narrative_pages(tmp_path, documents, section):
    if section in {"income", "operations"}:
        title = "Income" if section == "income" else "Operations"
        phrase = "income statements" if section == "income" else "statements of Operations"
        label = "Income Statement" if section == "income" else "Statement of Operations"
        question = f"Are restructuring costs explicitly and directly outlined in the {phrase}?"
        evidence = f"Consolidated Statement of {title}\nRevenue 1200\nCost of sales 500\nOperating profit 700"
        # A column label inside a narrative is not a statement's page heading.
        noise = (
            "Operational Review\n"
            + "Operational context and procedures remain unchanged.\n" * 12
            + f"{label}\n"
            + f"Restructuring costs are explicitly and directly outlined in this operational review, "
            f"which references {phrase} but does not reproduce the statements.\n" * 4
        )
    else:
        question = "Have any materially important ongoing legal battles been reported in recent years?"
        evidence = (
            "Item 2. Properties.\n"
            + "Our properties are suitable for their intended purposes.\n" * 12
            + "Item 7. Legal Proceedings.\n"
            "We are party to litigation and claims. No material adverse effect is expected."
        )
        noise = (
            "Controls and Procedures\n"
            "Materially important ongoing changes have been reported in recent years. "
            "The legal team reviews process controls; this is not the pending litigation disclosure.\n" * 4
        )

    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            docs = [(f"issuer-{i}", [evidence]) for i in range(documents)]
            memory = await _store(runtime, [*docs, ("commentary", [noise] * 45)], "section-evidence")
            other = await _store(runtime, [("private", [evidence])], "private")
            citations = await search_pdf_pages(memory, question, 20)
            assert len(citations) == 20
            records = [(await memory.get(GetMemoryEntryRequest(citation=c))).entry for c in citations]
            sources = [entry.sources[0].source_id for entry in records]
            assert len(set(sources)) == 20
            for i in range(documents):
                assert any(source.startswith(f"pdf:issuer-{i}:") for source in sources)
            assert all("pdf:private:" not in source for source in sources)
            assert await search_pdf_pages(memory, "unmatched-quartz-marker", 20) == ()
            assert await search_pdf_pages(other, "unmatched-quartz-marker", 20) == ()

    asyncio.run(scenario())
