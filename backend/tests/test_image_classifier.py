"""
Tests for the scanned-text-vs-photo classifier added to handle
photographic exhibits (e.g. evidence photos) distinctly from scanned
text pages (e.g. a signed signature page scanned back into a PDF).

These tests build real, minimal PDF pages with PyMuPDF rather than
mocking image data, so the classifier is exercised against actual
pixel statistics, not a stand-in.
"""
import io

import fitz
import pytest
from PIL import Image

from app.ingestion.parser import _classify_image_page, _needs_ocr


def _make_pdf_with_page(draw_fn) -> "fitz.Page":
    """Creates a single-page PDF in memory and lets draw_fn render onto it."""
    doc = fitz.open()
    page = doc.new_page(width=400, height=500)
    draw_fn(page)
    return page


def test_text_like_page_is_classified_as_scan():
    # simulate a printed page: white background, black text-like rectangles
    def draw(page):
        page.draw_rect(fitz.Rect(0, 0, 400, 500), color=(1, 1, 1), fill=(1, 1, 1))
        for y in range(40, 460, 20):
            page.draw_rect(fitz.Rect(30, y, 350, y + 8), color=(0, 0, 0), fill=(0, 0, 0))

    page = _make_pdf_with_page(draw)
    assert _classify_image_page(page) == "scan"


def test_colorful_photo_like_page_is_classified_as_photo():
    # simulate a photograph: broad areas of saturated, varied color
    # (a printed text page is never this colorful)
    def draw(page):
        page.draw_rect(fitz.Rect(0, 0, 200, 250), color=(0.8, 0.2, 0.1), fill=(0.8, 0.2, 0.1))
        page.draw_rect(fitz.Rect(200, 0, 400, 250), color=(0.1, 0.6, 0.2), fill=(0.1, 0.6, 0.2))
        page.draw_rect(fitz.Rect(0, 250, 200, 500), color=(0.1, 0.2, 0.9), fill=(0.1, 0.2, 0.9))
        page.draw_rect(fitz.Rect(200, 250, 400, 500), color=(0.9, 0.7, 0.1), fill=(0.9, 0.7, 0.1))

    page = _make_pdf_with_page(draw)
    assert _classify_image_page(page) == "photo"


def test_blank_page_does_not_crash_classifier():
    # edge case: a fully blank page (e.g. an intentional spacer page).
    # Should classify as "scan" (the safe/no-op default) rather than
    # raising or misrouting to a vision API call for nothing.
    def draw(page):
        page.draw_rect(fitz.Rect(0, 0, 400, 500), color=(1, 1, 1), fill=(1, 1, 1))

    page = _make_pdf_with_page(draw)
    assert _classify_image_page(page) == "scan"


def test_needs_ocr_true_for_image_only_page():
    def draw(page):
        page.draw_rect(fitz.Rect(0, 0, 400, 500), color=(1, 1, 1), fill=(1, 1, 1))

    page = _make_pdf_with_page(draw)
    # no actual text layer was added, so this should report needing OCR
    assert _needs_ocr(page) is True
