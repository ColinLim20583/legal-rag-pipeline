"""
Document ingestion: turns raw files (PDF, DOCX, TXT) into plain text plus
structural markers (detected headings/clause numbers) that the chunker
uses downstream.

For scanned PDFs, OCR is delegated to pytesseract. We detect whether a
PDF page has extractable text vs. is image-only and route accordingly --
mixed scanned/native PDFs are common in real legal document sets (e.g. a
contract with a hand-signed signature page scanned back in).
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

import fitz  # PyMuPDF
from docx import Document as DocxDocument


@dataclass
class ParsedPage:
    page_number: int
    text: str
    was_ocr: bool = False
    is_visual_exhibit: bool = False  # True if `text` is a model-generated description of a photo/exhibit, not OCR'd or native text


@dataclass
class ParsedDocument:
    source_filename: str
    pages: list[ParsedPage] = field(default_factory=list)

    @property
    def full_text(self) -> str:
        return "\n\n".join(p.text for p in self.pages)


# Legal documents commonly number clauses like "4.2", "Article IV", "Section 12(a)"
# Detecting these lets the chunker keep clause boundaries instead of cutting
# blindly by character count.
CLAUSE_HEADING_PATTERNS = [
    re.compile(r"^\s*(Article\s+([IVXLC]+|\d+)\.?.*)$", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^\s*(Section\s+\d+(\.\d+)*\.?.*)$", re.IGNORECASE | re.MULTILINE),
    # "4.2 Indemnification" -- a short label, NOT a full sentence. Capped
    # at ~12 words so a numbered sentence like "1.1 The Landlord leases
    # to the Tenant the premises located at..." isn't misclassified as
    # a heading just because it starts with a clause number.
    re.compile(r"^\s*(\d+(\.\d+)+\s+[A-Z][A-Za-z',\-]*(?:\s[A-Za-z',\-]+){0,10})\s*$", re.MULTILINE),
    re.compile(r"^\s*([A-Z][A-Z\s]{4,60})\s*$", re.MULTILINE),  # ALL CAPS headings
]


def _needs_ocr(page: "fitz.Page") -> bool:
    """A page with negligible extractable text is almost certainly a scan
    OR a photographic exhibit -- _classify_image_page distinguishes those
    two cases for pages that land here."""
    text = page.get_text().strip()
    return len(text) < 20


def _classify_image_page(page: "fitz.Page") -> str:
    """For a page with no extractable text, decide whether it's a SCANNED
    TEXT document (route to OCR) or a PHOTOGRAPHIC EXHIBIT (route to a
    vision-model description instead -- OCR on a photo produces garbled,
    meaningless text, not a useful index).

    This is a deliberately simple, explainable heuristic rather than a
    trained classifier: scanned text pages are near-grayscale (printed
    black text on a white/light background), so they have low color
    saturation and a bimodal brightness histogram (mostly near-white
    background, some near-black text). Photographs have continuous tone
    and meaningfully higher average color saturation. This won't be
    perfect on every edge case (e.g. a black-and-white photo), but it's
    a defensible, auditable first pass -- and the failure mode of a
    wrong guess is "OCR runs on a photo and produces low-quality text,"
    which is the status quo today, not a regression.

    Returns "scan" or "photo".
    """
    from PIL import Image
    import io

    pix = page.get_pixmap(dpi=150)  # lower dpi is fine for a statistics check, not OCR
    img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")

    # Downsample for speed -- we only need rough statistics, not per-pixel precision.
    img.thumbnail((200, 200))
    pixels = list(img.getdata())
    n = len(pixels)
    if n == 0:
        return "scan"

    avg_saturation = 0.0
    for r, g, b in pixels:
        max_c, min_c = max(r, g, b), min(r, g, b)
        saturation = 0 if max_c == 0 else (max_c - min_c) / max_c
        avg_saturation += saturation
    avg_saturation /= n

    # Threshold chosen empirically: printed black-on-white text pages
    # measure well under 0.1 average saturation; color photographs
    # (the typical case for evidence/exhibit photos) measure well above it.
    return "photo" if avg_saturation > 0.12 else "scan"


def _describe_image_page(page: "fitz.Page") -> str:
    """For a photographic exhibit page, generate a factual text
    description via a vision-capable LLM so the page becomes searchable
    -- OCR is skipped entirely since there's no text to recognize, only
    visual content to describe.

    This makes a real API call (Anthropic) and therefore needs
    ANTHROPIC_API_KEY configured -- callers should treat this as
    optional/best-effort, not assume it always succeeds (see
    parse_pdf's try/except around this call).
    """
    import base64
    import io

    import anthropic

    from app.core.config import get_settings

    settings = get_settings()
    pix = page.get_pixmap(dpi=200)
    img_bytes = pix.tobytes("png")
    img_b64 = base64.standard_b64encode(img_bytes).decode("utf-8")

    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    response = client.messages.create(
        model=settings.anthropic_model,
        max_tokens=500,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": "image/png", "data": img_b64},
                    },
                    {
                        "type": "text",
                        "text": (
                            "This image is a page from a legal case file (e.g. a photographic "
                            "exhibit, evidence photo, or diagram). Describe factually and "
                            "objectively what is shown -- physical condition, visible damage, "
                            "objects, people's actions if depicted, any visible text, labels, or "
                            "annotations, and spatial layout if it's a diagram. Do not speculate "
                            "about legal conclusions, fault, or causation. This description will "
                            "be indexed for search, so be specific and concrete."
                        ),
                    },
                ],
            }
        ],
    )
    return "".join(block.text for block in response.content if block.type == "text")


def _ocr_page(page: "fitz.Page") -> str:
    try:
        import pytesseract
        from PIL import Image
        import io

        pix = page.get_pixmap(dpi=300)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        return pytesseract.image_to_string(img)
    except ImportError as e:
        raise RuntimeError(
            "OCR dependencies missing. Install with: "
            "pip install pytesseract pillow && apt-get install tesseract-ocr"
        ) from e


def parse_pdf(file_path: str) -> ParsedDocument:
    doc = fitz.open(file_path)
    pages = []
    for i, page in enumerate(doc):
        if _needs_ocr(page):
            page_type = _classify_image_page(page)
            if page_type == "photo":
                try:
                    text = _describe_image_page(page)
                    pages.append(
                        ParsedPage(page_number=i + 1, text=text, was_ocr=False, is_visual_exhibit=True)
                    )
                    continue
                except Exception:
                    # Vision description is best-effort: if the API call
                    # fails (no key configured, network issue, etc.) fall
                    # back to OCR rather than dropping the page's content
                    # entirely. The output will likely be low-quality
                    # garbled text for a real photo, but that's the
                    # pre-existing behavior, not a new regression.
                    text = _ocr_page(page)
                    pages.append(ParsedPage(page_number=i + 1, text=text, was_ocr=True))
                    continue
            else:
                text = _ocr_page(page)
                was_ocr = True
        else:
            text = page.get_text()
            was_ocr = False
        pages.append(ParsedPage(page_number=i + 1, text=text, was_ocr=was_ocr))
    doc.close()
    return ParsedDocument(source_filename=Path(file_path).name, pages=pages)


def parse_docx(file_path: str) -> ParsedDocument:
    doc = DocxDocument(file_path)
    # python-docx has no native page concept; we treat the whole doc as
    # "page 1" and rely on heading styles for structure instead.
    paragraphs = []
    for para in doc.paragraphs:
        if not para.text.strip():
            continue
        if para.style.name.startswith("Heading") or para.style.name == "Title":
            paragraphs.append(f"\n## {para.text}\n")
        else:
            paragraphs.append(para.text)

    # Tables matter a lot in contracts (fee schedules, defined terms tables).
    for table in doc.tables:
        rows_text = []
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            rows_text.append(" | ".join(cells))
        if rows_text:
            paragraphs.append("\n[TABLE]\n" + "\n".join(rows_text) + "\n[/TABLE]\n")

    text = "\n".join(paragraphs)
    return ParsedDocument(
        source_filename=Path(file_path).name,
        pages=[ParsedPage(page_number=1, text=text)],
    )


def parse_txt(file_path: str) -> ParsedDocument:
    text = Path(file_path).read_text(encoding="utf-8", errors="ignore")
    return ParsedDocument(
        source_filename=Path(file_path).name,
        pages=[ParsedPage(page_number=1, text=text)],
    )


def parse_document(file_path: str) -> ParsedDocument:
    suffix = Path(file_path).suffix.lower()
    if suffix == ".pdf":
        return parse_pdf(file_path)
    elif suffix == ".docx":
        return parse_docx(file_path)
    elif suffix in (".txt", ".md"):
        return parse_txt(file_path)
    else:
        raise ValueError(f"Unsupported file type: {suffix}")


def detect_headings(text: str) -> list[tuple[int, str]]:
    """Return [(char_offset, heading_text), ...] sorted by position.
    Used by the chunker to split on structural boundaries rather than
    arbitrary character counts.
    """
    found = []
    for pattern in CLAUSE_HEADING_PATTERNS:
        for match in pattern.finditer(text):
            found.append((match.start(), match.group(1).strip()))
    found.sort(key=lambda x: x[0])
    return found
