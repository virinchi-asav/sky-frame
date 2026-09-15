"""
Phase 1 / Section 5.1 — PDF Parsing Service.

Extracts positioned text and vector drawing paths from an architectural
floor-plan PDF using PyMuPDF, and classifies the page as "vector"
(parseable deterministically) or "scanned/flat" (needs the vision fallback
in Section 5.6).

Confirmed against a real test file (Pavithra_LOFT.pdf, see BUILD.md Section 2):
1 page, 149 text words, 9718 drawing paths (mostly 'l' line items, some
'c' curves = door swings, some 'qu' quads), no embedded raster images.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import fitz  # PyMuPDF


@dataclass
class Word:
    """A single text token with its bounding box, in PDF point coordinates."""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    block_no: int
    line_no: int
    word_no: int

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)


@dataclass
class DrawingPath:
    """One vector drawing path as returned by page.get_drawings().

    `items` holds raw PyMuPDF item tuples, e.g.:
      ("l", Point, Point)                       -- line segment
      ("c", Point, Point, Point, Point)         -- bezier curve
      ("re", Rect)                              -- rectangle
      ("qu", Quad)                              -- quad
    """

    items: list[tuple]
    color: tuple[float, ...] | None
    fill: tuple[float, ...] | None
    width: float | None
    closePath: bool

    @property
    def line_count(self) -> int:
        return sum(1 for it in self.items if it[0] == "l")

    @property
    def curve_count(self) -> int:
        return sum(1 for it in self.items if it[0] == "c")

    @property
    def quad_count(self) -> int:
        return sum(1 for it in self.items if it[0] == "qu")


@dataclass
class PageParseResult:
    page_number: int
    width: float
    height: float
    words: list[Word] = field(default_factory=list)
    paths: list[DrawingPath] = field(default_factory=list)
    image_count: int = 0
    is_vector: bool = True

    @property
    def total_line_items(self) -> int:
        return sum(p.line_count for p in self.paths)

    @property
    def total_curve_items(self) -> int:
        return sum(p.curve_count for p in self.paths)

    @property
    def total_quad_items(self) -> int:
        return sum(p.quad_count for p in self.paths)

    def summary(self) -> dict:
        return {
            "page_number": self.page_number,
            "width": self.width,
            "height": self.height,
            "word_count": len(self.words),
            "path_count": len(self.paths),
            "line_items": self.total_line_items,
            "curve_items": self.total_curve_items,
            "quad_items": self.total_quad_items,
            "image_count": self.image_count,
            "is_vector": self.is_vector,
        }


# Below these thresholds a page is considered "scanned/flat" and should be
# routed to the vision-based fallback (Section 5.6) instead of the
# deterministic pipeline.
MIN_WORDS_FOR_VECTOR = 3
MIN_PATHS_FOR_VECTOR = 10


def _extract_words(page: fitz.Page) -> list[Word]:
    raw = page.get_text("words")  # (x0, y0, x1, y1, "word", block_no, line_no, word_no)
    return [
        Word(
            text=w[4],
            x0=w[0],
            y0=w[1],
            x1=w[2],
            y1=w[3],
            block_no=w[5],
            line_no=w[6],
            word_no=w[7],
        )
        for w in raw
    ]


def _extract_paths(page: fitz.Page) -> list[DrawingPath]:
    drawings = page.get_drawings()
    paths: list[DrawingPath] = []
    for d in drawings:
        paths.append(
            DrawingPath(
                items=d.get("items", []),
                color=d.get("color"),
                fill=d.get("fill"),
                width=d.get("width"),
                closePath=bool(d.get("closePath", False)),
            )
        )
    return paths


def parse_page(page: fitz.Page, page_number: int) -> PageParseResult:
    words = _extract_words(page)
    paths = _extract_paths(page)
    image_count = len(page.get_images(full=True))

    is_vector = len(words) >= MIN_WORDS_FOR_VECTOR and len(paths) >= MIN_PATHS_FOR_VECTOR

    return PageParseResult(
        page_number=page_number,
        width=page.rect.width,
        height=page.rect.height,
        words=words,
        paths=paths,
        image_count=image_count,
        is_vector=is_vector,
    )


def parse_pdf(path: str | Path) -> list[PageParseResult]:
    """Parse every page of a PDF into words + drawing paths + vector/scanned flag."""
    doc = fitz.open(str(path))
    try:
        return [parse_page(doc[i], i) for i in range(doc.page_count)]
    finally:
        doc.close()


if __name__ == "__main__":
    import json
    import sys

    target = sys.argv[1] if len(sys.argv) > 1 else "../samples/Pavithra_LOFT.pdf"
    results = parse_pdf(target)
    print(json.dumps([r.summary() for r in results], indent=2))
