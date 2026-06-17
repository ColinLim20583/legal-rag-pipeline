from app.chunking.chunker import chunk_document, _split_into_sections
from app.ingestion.parser import ParsedDocument, ParsedPage
from app.core.models import DocumentMetadata, DocumentType, ConfidentialityLevel


def _make_metadata(**overrides) -> DocumentMetadata:
    defaults = dict(
        document_id="doc_test",
        title="Test Document",
        document_type=DocumentType.CONTRACT,
        matter_id="matter_test",
        client_name="Test Client",
        confidentiality=ConfidentialityLevel.INTERNAL,
        source_filename="test.txt",
    )
    defaults.update(overrides)
    return DocumentMetadata(**defaults)


def test_chunks_carry_section_path():
    text = (
        "ARTICLE 1. DEFINITIONS\n\n"
        "1.1 Confidential Information\n"
        "Confidential Information means anything not public.\n\n"
        "ARTICLE 2. OBLIGATIONS\n\n"
        "2.1 Use Restriction\n"
        "The receiving party shall use information solely for evaluation."
    )
    parsed = ParsedDocument(source_filename="test.txt", pages=[ParsedPage(page_number=1, text=text)])
    chunks = chunk_document(parsed, _make_metadata(), max_tokens=400, overlap_tokens=20)

    assert len(chunks) >= 2
    assert any(c.section_path and "ARTICLE 1" in c.section_path for c in chunks)
    assert any(c.section_path and "ARTICLE 2" in c.section_path for c in chunks)


def test_oversized_section_is_split_with_overlap():
    # build text long enough to exceed a small max_tokens to force splitting
    long_paragraph = " ".join(["This is a sentence about indemnification."] * 200)
    text = f"ARTICLE 4. INDEMNIFICATION\n\n{long_paragraph}"
    parsed = ParsedDocument(source_filename="test.txt", pages=[ParsedPage(page_number=1, text=text)])
    chunks = chunk_document(parsed, _make_metadata(), max_tokens=50, overlap_tokens=10)

    assert len(chunks) > 1
    # every chunk should still carry the same section heading
    assert all(c.section_path and "ARTICLE 4" in c.section_path for c in chunks)


def test_document_with_no_headings_returns_single_section():
    text = "This is a plain document with no structural headings at all."
    sections = _split_into_sections(text)
    assert len(sections) == 1
    assert sections[0].text == text


def test_chunks_preserve_document_metadata():
    text = "ARTICLE 1. TEST\n\nSome content here."
    parsed = ParsedDocument(source_filename="test.txt", pages=[ParsedPage(page_number=1, text=text)])
    metadata = _make_metadata(matter_id="matter_007", confidentiality=ConfidentialityLevel.PRIVILEGED)
    chunks = chunk_document(parsed, metadata, max_tokens=400, overlap_tokens=20)

    assert all(c.metadata.matter_id == "matter_007" for c in chunks)
    assert all(c.metadata.confidentiality == ConfidentialityLevel.PRIVILEGED for c in chunks)


def test_numbered_sentence_is_not_misclassified_as_a_heading():
    """Regression test: a full sentence that happens to start with a
    clause number ("1.1 The Landlord leases...") must NOT be detected as
    a structural heading -- only short label-style headings ("1.1 Initial
    Term") should be. Misclassifying full sentences as headings breaks
    the parent/child breadcrumb (e.g. produces 'ARTICLE 1 > 2.1 Initial
    Term' instead of 'ARTICLE 2 > 2.1 Initial Term') because the bogus
    heading consumes the section boundary the real heading should own.
    """
    text = (
        "ARTICLE 1. PREMISES\n\n"
        '1.1 The Landlord leases to the Tenant the premises located at '
        '88 Robinson Road, comprising approximately 3,200 square feet.\n\n'
        "ARTICLE 2. TERM\n\n"
        "2.1 Initial Term\n"
        "The term of this Lease shall be three years."
    )
    parsed = ParsedDocument(source_filename="test.txt", pages=[ParsedPage(page_number=1, text=text)])
    chunks = chunk_document(parsed, _make_metadata(), max_tokens=400, overlap_tokens=20)

    term_chunk = next(c for c in chunks if "three years" in c.text)
    assert term_chunk.section_path is not None
    assert "ARTICLE 2" in term_chunk.section_path
    assert "ARTICLE 1" not in term_chunk.section_path


def test_visual_exhibit_page_becomes_its_own_chunk():
    """A page flagged is_visual_exhibit (a vision-model description of a
    photo/diagram, see app/ingestion/parser.py::_describe_image_page)
    should become its own dedicated chunk, tagged is_visual_exhibit=True,
    rather than being fed through the clause-structure splitter meant
    for contract/memo body text.
    """
    exhibit_page = ParsedPage(
        page_number=3,
        text="The photograph shows water damage along the base of a drywall interior wall, "
        "with visible discoloration extending approximately two feet up from the floor.",
        is_visual_exhibit=True,
    )
    parsed = ParsedDocument(source_filename="test.pdf", pages=[exhibit_page])
    chunks = chunk_document(parsed, _make_metadata(), max_tokens=400, overlap_tokens=20)

    assert len(chunks) == 1
    assert chunks[0].is_visual_exhibit is True
    assert chunks[0].page_number == 3
    assert "water damage" in chunks[0].text
    assert chunks[0].section_path == "Exhibit (page 3)"


def test_mixed_text_and_exhibit_pages_both_produce_chunks():
    """A document with both ordinary text pages and a photographic
    exhibit page should produce chunks for both -- the exhibit doesn't
    get silently dropped just because most of the document is normal
    contract text.
    """
    text_page = ParsedPage(page_number=1, text="ARTICLE 1. BACKGROUND\n\nThis is ordinary contract text.")
    exhibit_page = ParsedPage(page_number=2, text="The diagram shows the property boundary.", is_visual_exhibit=True)
    parsed = ParsedDocument(source_filename="test.pdf", pages=[text_page, exhibit_page])
    chunks = chunk_document(parsed, _make_metadata(), max_tokens=400, overlap_tokens=20)

    assert any(c.is_visual_exhibit for c in chunks)
    assert any(not c.is_visual_exhibit for c in chunks)
    exhibit_chunk = next(c for c in chunks if c.is_visual_exhibit)
    assert "property boundary" in exhibit_chunk.text
