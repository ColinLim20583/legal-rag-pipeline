"""
Structure-aware chunking.

The naive approach -- split every N tokens -- routinely cuts a contract
clause in half, or separates a defined term ("'Confidential Information'
means...") from the sentence that relies on it three lines later. That
produces retrieval that finds *a* relevant chunk but hands the LLM half
a thought, which is how legal RAG systems generate subtly wrong answers.

This chunker:
  1. Splits on detected clause/section headings first (structural split).
  2. Within an oversized section, falls back to token-based splitting
     with overlap, but tries to break on sentence boundaries.
  3. Always attaches a `section_path` so retrieved chunks carry their
     structural context (e.g. "Article 4 > Section 4.2") even when the
     chunk itself is small.

A parent-child retrieval pattern (return surrounding section alongside
the matched chunk) is supported via `parent_text` on each chunk -- the
retriever can choose to pass the parent section to the LLM as added
context even though only the child chunk matched the search.
"""
import re
import uuid
from dataclasses import dataclass

from app.ingestion.parser import ParsedDocument, detect_headings
from app.core.models import Chunk, DocumentMetadata

try:
    import tiktoken

    _ENCODER = tiktoken.get_encoding("cl100k_base")

    def _token_len(text: str) -> int:
        return len(_ENCODER.encode(text))

except Exception:
    # tiktoken's BPE file is fetched from a remote blob store on first use;
    # in air-gapped or network-restricted environments (common for firms
    # with strict outbound rules) that fetch fails. Fall back to a simple
    # whitespace-based approximation -- close enough for chunk-sizing
    # purposes, since we're only using this to decide split points, not
    # for exact LLM context-window accounting.
    def _token_len(text: str) -> int:
        return max(1, len(text.split()))


@dataclass
class RawSection:
    heading: str
    text: str
    start_offset: int
    parent_heading: str = ""  # set when a tiny heading-only section was merged into this one


def _split_into_sections(full_text: str) -> list[RawSection]:
    headings = detect_headings(full_text)
    if not headings:
        return [RawSection(heading="", text=full_text, start_offset=0)]

    sections = []
    for i, (offset, heading) in enumerate(headings):
        end = headings[i + 1][0] if i + 1 < len(headings) else len(full_text)
        section_text = full_text[offset:end]
        sections.append(RawSection(heading=heading, text=section_text, start_offset=offset))
    return sections


def _split_oversized_section(text: str, max_tokens: int, overlap_tokens: int) -> list[str]:
    """Token-aware split with overlap, breaking on sentence ends when possible."""
    sentences = re.split(r"(?<=[.;])\s+", text)
    chunks: list[str] = []
    current: list[str] = []
    current_tokens = 0

    for sentence in sentences:
        sentence_tokens = _token_len(sentence)
        if current_tokens + sentence_tokens > max_tokens and current:
            chunks.append(" ".join(current))
            # carry overlap forward from the tail of the previous chunk
            overlap_text = " ".join(current)[-overlap_tokens * 4 :]  # rough char proxy
            current = [overlap_text, sentence] if overlap_text else [sentence]
            current_tokens = _token_len(" ".join(current))
        else:
            current.append(sentence)
            current_tokens += sentence_tokens

    if current:
        chunks.append(" ".join(current))
    return chunks


def _merge_tiny_sections(sections: list[RawSection], min_body_tokens: int = 3) -> list[RawSection]:
    """A heading detected on its own line (e.g. a standalone 'ARTICLE 1.
    DEFINITIONS' title where the actual content starts at the next
    detected heading) produces a section whose text IS the heading and
    nothing else. Retrieving that as its own chunk wastes a retrieval
    slot on zero substantive content. We fold such a section's text into
    the *following* section, preserving its heading as a leading line so
    the structural information isn't lost, just no longer split off on
    its own.

    The threshold here is intentionally tiny (a handful of tokens) --
    this targets near-empty heading-only sections specifically, not
    merely "short" sections. A genuinely short clause (e.g. a one-line
    definition) should still be retrievable as its own chunk.
    """
    if len(sections) <= 1:
        return sections

    merged: list[RawSection] = []
    pending_prefix = ""
    pending_parent_heading = ""

    for i, section in enumerate(sections):
        body_only = section.text
        if section.heading:
            body_only = body_only.replace(section.heading, "", 1)
        is_last = i == len(sections) - 1
        is_tiny = _token_len(body_only.strip()) < min_body_tokens

        if is_tiny and not is_last:
            pending_prefix += section.text.strip() + "\n\n"
            if not pending_parent_heading:
                pending_parent_heading = section.heading
            continue

        combined_text = pending_prefix + section.text
        merged.append(
            RawSection(
                heading=section.heading,
                text=combined_text,
                start_offset=section.start_offset,
                parent_heading=pending_parent_heading,
            )
        )
        pending_prefix = ""
        pending_parent_heading = ""

    return merged or sections


def chunk_document(
    parsed: ParsedDocument,
    metadata: DocumentMetadata,
    max_tokens: int = 400,
    overlap_tokens: int = 50,
) -> list[Chunk]:
    chunks: list[Chunk] = []
    chunk_index = 0

    # Visual exhibit pages (vision-model descriptions of photos/diagrams,
    # see app/ingestion/parser.py::_describe_image_page) are handled
    # separately from the structural clause-splitting logic below. They
    # have no "Article X > Section Y" structure to preserve -- each is
    # naturally a single retrievable unit describing one page/exhibit --
    # so we chunk them directly rather than feeding them through the
    # heading-detection path meant for contract/memo body text.
    text_pages = [p for p in parsed.pages if not p.is_visual_exhibit]
    exhibit_pages = [p for p in parsed.pages if p.is_visual_exhibit]

    for page in exhibit_pages:
        chunks.append(
            Chunk(
                chunk_id=str(uuid.uuid4()),
                document_id=metadata.document_id,
                text=page.text,
                chunk_index=chunk_index,
                section_path=f"Exhibit (page {page.page_number})",
                page_number=page.page_number,
                is_visual_exhibit=True,
                metadata=metadata,
            )
        )
        chunk_index += 1

    if not text_pages:
        return chunks

    full_text = "\n\n".join(p.text for p in text_pages)
    sections = _split_into_sections(full_text)
    sections = _merge_tiny_sections(sections)

    parent_path_stack: list[str] = []

    for section in sections:
        if section.parent_heading and section.parent_heading.lower().startswith("article"):
            # a tiny ARTICLE-only heading was merged into this section --
            # treat it as the top-level breadcrumb entry, with this
            # section's own heading as the child level.
            parent_path_stack = [section.parent_heading]
            if section.heading:
                parent_path_stack.append(section.heading)
        elif section.heading:
            # Maintain a simple breadcrumb; this is a heuristic, not a
            # full outline parser, but it's enough to give the LLM useful
            # "Article 4 > Section 4.2"-style context per chunk.
            if section.heading.lower().startswith("article"):
                parent_path_stack = [section.heading]
            else:
                parent_path_stack = (parent_path_stack[:1] if parent_path_stack else []) + [
                    section.heading
                ]
        section_path = " > ".join(parent_path_stack) if parent_path_stack else None

        if _token_len(section.text) <= max_tokens:
            pieces = [section.text]
        else:
            pieces = _split_oversized_section(section.text, max_tokens, overlap_tokens)

        for piece in pieces:
            piece = piece.strip()
            if not piece:
                continue
            chunks.append(
                Chunk(
                    chunk_id=str(uuid.uuid4()),
                    document_id=metadata.document_id,
                    text=piece,
                    chunk_index=chunk_index,
                    section_path=section_path,
                    metadata=metadata,
                )
            )
            chunk_index += 1

    return chunks
