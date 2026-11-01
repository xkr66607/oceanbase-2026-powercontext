"""A source title is distinct from a metadata line or a table column label."""

import pytest

from powercontext.sources.pdf_pages import _matching_headings

INCOME = frozenset({"income", "profit", "earning"})
STATEMENT = frozenset({"statement"})


@pytest.mark.parametrize("ending", [".", ":"])
def test_prose_boundary_prevents_a_table_column_from_becoming_a_source_title(ending):
    text = (
        "document\nHedge Results\nThe following table categorizes all gains and losses" + ending + "\nIncome Statement"
    )
    assert _matching_headings(text, {INCOME, STATEMENT}, {INCOME}) == []


def test_initial_statement_title_retains_its_two_independent_query_concepts():
    text = "document\nContents\nConsolidated Statement of Income\nIssuer Inc.\n2023 2022\nRevenue 100 90"
    matches = _matching_headings(text, {INCOME, STATEMENT}, {INCOME})
    assert any(profile == frozenset({INCOME, STATEMENT}) for profile, _priority in matches)


def test_numbered_section_after_prose_is_not_limited_to_the_page_title_block():
    legal = frozenset({"legal", "litigation", "proceeding"})
    text = "document\nOur facilities are suitable for their intended purposes.\nItem 17A. Legal Proceedings."
    assert any(profile == frozenset({legal}) for profile, _priority in _matching_headings(text, {legal}, {legal}))


def test_document_identifier_cannot_supply_a_statement_heading():
    text = "Income Statement\nOperational review contains unrelated information."
    assert _matching_headings(text, {INCOME, STATEMENT}, {INCOME}) == []


def test_two_title_concepts_can_identify_a_statement_which_omits_the_asked_about_item():
    operations = frozenset({"operation"})
    restructuring = frozenset({"restructuring"})
    matches = _matching_headings(
        "document\nConsolidated Statement of Operations\nRevenue 100 90",
        {STATEMENT, operations, restructuring},
        {restructuring},
    )
    assert any(profile == frozenset({STATEMENT, operations}) for profile, _priority in matches)


def test_a_lone_question_framing_word_does_not_identify_the_financial_section():
    legal = frozenset({"legal", "litigation", "proceeding"})
    important = frozenset({"important"})
    assert _matching_headings("document\nImportant\nUnrelated procedures.", {legal, important}, {legal}) == []
