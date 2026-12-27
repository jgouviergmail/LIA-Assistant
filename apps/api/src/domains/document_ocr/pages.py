"""What OCR reads: a document's pictures, as bounded PNG pages (owner request 2026-11-26).

Three shapes of a document whose words are pictures:

- a PDF, judged PAGE BY PAGE: a page with (almost) no text layer whose pictures cover a good share
  of it is a scan, and only it is read by OCR (a title page carrying a logo is not); the text of its other pages is kept as extracted (a PDF with one scanned page
  used to be indexed with that page lost in silence);
- an image: one page, or every page of a multi-page TIFF (the frames of an animation are not
  pages: only its first is read);
- the pictures embedded in a document whose extractor found no words (a Word, PowerPoint,
  OpenDocument or EPUB file of pasted scans), in the order the container stores them, an icon
  smaller than ``DOCUMENT_OCR_MIN_IMAGE_EDGE`` and the container's preview of its first page
  skipped.

Pages are COUNTED before any is rendered. Past the caller's bound, a reader that refuses the
document whole (a knowledge space) gets nothing rendered for nothing; a reader that reads the
first pages and states the rest (a turn, where someone waits) gets those pages and the exact count
of the pages it leaves. A page is rasterised at twice its nominal size, bounded BEFORE the
bitmap is made (a page 200 inches a side would allocate gigabytes), then held to the caller's
longest edge; a JPEG is decoded at a reduced scale. Every function here is CPU work: callers run
it in a thread. Heavy libraries are imported where they are used.
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

from src.core.constants import (
    DOCUMENT_OCR_MIN_IMAGE_EDGE,
    DOCUMENT_OCR_MIN_PAGE_TEXT_CHARS,
    DOCUMENT_OCR_MIN_PICTURE_COVERAGE,
    DOCUMENT_OCR_RENDER_SCALE,
)
from src.domains.document_ocr.page_tables import log_cut, page_text, table_deadline, within

if TYPE_CHECKING:
    from PIL.Image import Image as PillowImage

#: The picture formats a container may embed that a vision model reads (vector EMF/WMF are not).
_EMBEDDED_PICTURES: Final = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp")
#: An embedded picture larger than this, once inflated, is skipped rather than read in memory.
_EMBEDDED_PICTURE_MAX_BYTES: Final = 20 * 1024 * 1024
#: Where a container keeps the PREVIEW of its first page (Office ``docProps/thumbnail.jpeg``,
#: OpenDocument ``Thumbnails/thumbnail.png``): a copy of a page, never a page of its own.
_PREVIEW_FOLDERS: Final = ("docprops/", "thumbnails/")
#: The image format whose frames are the pages of one document.
_PAGED_IMAGE_FORMAT: Final = "TIFF"


@dataclass(frozen=True, slots=True)
class PageImage:
    """One page to read: its picture, and where it stands in the document (from 1)."""

    number: int
    png: bytes


@dataclass(frozen=True, slots=True)
class Pictures:
    """The pages a document's pictures make, and how many it holds."""

    pages: list[PageImage]
    #: How many pages of pictures the document holds; None when more than the caller's bound
    #: and the caller refuses past it (counting stopped there, nothing was rendered).
    total: int | None


@dataclass(frozen=True, slots=True)
class PdfPage:
    """One page of a PDF: its text layer, and whether its words are a picture."""

    text: str
    needs_ocr: bool


def _bounded_png(picture: PillowImage, max_edge: int) -> bytes:
    """A picture as a PNG whose longest edge is at most ``max_edge``."""
    shown = picture.convert("RGB") if picture.mode not in ("RGB", "L") else picture
    shown.thumbnail((max_edge, max_edge))
    buffer = io.BytesIO()
    shown.save(buffer, format="PNG")
    return buffer.getvalue()


def downscale(image_bytes: bytes, max_edge: int) -> bytes:
    """A picture as a PNG whose longest edge is at most ``max_edge`` (HEIC read too)."""
    from PIL import Image

    from src.infrastructure.media.heif import ensure_heif_support

    ensure_heif_support()
    with Image.open(io.BytesIO(image_bytes)) as img:
        # A JPEG decodes at a reduced scale: a 40-megapixel photograph never fills memory.
        img.draft("RGB", (max_edge, max_edge))
        return _bounded_png(img, max_edge)


def pdf_pages(data: bytes) -> list[PdfPage]:
    """Each page of a PDF: its text layer, and whether it is a scan.

    A scan is a page whose text layer holds fewer than ``DOCUMENT_OCR_MIN_PAGE_TEXT_CHARS``
    characters (a page number, a stamp) and whose pictures cover at least
    ``DOCUMENT_OCR_MIN_PICTURE_COVERAGE`` of it. The text kept for a page that is no scan
    is the one ``page_tables.page_text`` reads, its ruled tables as rows (ADR-400
    amendment 2026-12-21); the scan decision reads the plain layer.

    Args:
        data: The PDF.

    Returns:
        One entry per page, in page order.
    """
    import pymupdf

    pages: list[PdfPage] = []
    deadline, read_plain = table_deadline(), 0
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        for page in doc:
            text = page.get_text()
            words = "".join(text.split())
            scanned = (
                len(words) < DOCUMENT_OCR_MIN_PAGE_TEXT_CHARS
                and _picture_coverage(page) >= DOCUMENT_OCR_MIN_PICTURE_COVERAGE
            )
            tables = not scanned and within(deadline)
            read_plain += not scanned and not tables
            pages.append(PdfPage(page_text(page, plain=text, tables=tables), scanned))
    log_cut(len(pages), read_plain)
    return pages


def _picture_coverage(page: Any) -> float:
    """The share of a PDF page its pictures cover (their placements, clipped to the page)."""
    import pymupdf

    area = float(abs(page.rect))
    if not area:
        return 0.0
    covered = 0.0
    for info in page.get_image_info():
        placed = pymupdf.Rect(info["bbox"]) & page.rect
        covered += float(abs(placed)) if not placed.is_empty else 0.0
    return min(covered / area, 1.0)


def render_pdf_pages(data: bytes, numbers: Sequence[int], max_edge: int) -> list[PageImage]:
    """The pictures of the named pages of a PDF, bounded in size.

    Args:
        data: The PDF.
        numbers: The pages to render (from 1).
        max_edge: Longest edge in pixels a page is held to.

    Returns:
        One PNG per named page, in the order named.
    """
    import pymupdf

    rendered: list[PageImage] = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        for number in numbers:
            page = doc[number - 1]
            longest_pt = max(page.rect.width, page.rect.height, 1.0)
            scale = min(DOCUMENT_OCR_RENDER_SCALE, (2 * max_edge) / longest_pt)
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale))
            rendered.append(PageImage(number, downscale(pixmap.tobytes("png"), max_edge)))
    return rendered


def image_pages(data: bytes, max_edge: int, max_pages: int, *, keep_first: bool) -> Pictures:
    """The pages of an image, bounded in size.

    Args:
        data: The image (a TIFF may hold several pages).
        max_edge: Longest edge in pixels a page is held to.
        max_pages: Pages the caller reads.
        keep_first: Past ``max_pages``, render the first ones (True) or none (False).

    Returns:
        The rendered pages and how many the image holds.
    """
    from PIL import Image, ImageSequence

    from src.infrastructure.media.heif import ensure_heif_support

    ensure_heif_support()
    with Image.open(io.BytesIO(data)) as img:
        if img.format != _PAGED_IMAGE_FORMAT:
            img.draft("RGB", (max_edge, max_edge))
            return Pictures([PageImage(1, _bounded_png(img, max_edge))], total=1)
        total = int(getattr(img, "n_frames", 1) or 1)
        if total > max_pages and not keep_first:
            return Pictures([], total=None)
        pages: list[PageImage] = []
        for index, frame in enumerate(ImageSequence.Iterator(img)):
            if index == max_pages:
                break
            pages.append(PageImage(index + 1, _bounded_png(frame, max_edge)))
    return Pictures(pages, total=total)


def _large_enough(picture: bytes) -> bool:
    from PIL import Image

    with Image.open(io.BytesIO(picture)) as img:
        return max(img.size) >= DOCUMENT_OCR_MIN_IMAGE_EDGE


def embedded_images(data: bytes, max_edge: int, max_pages: int, *, keep_first: bool) -> Pictures:
    """The pictures a zipped document embeds, in the order its container stores them.

    One picture is held at a time beyond the ones kept: a document of a thousand pictures is
    counted without holding them all in memory, and a caller refusing past its bound stops
    counting at the first picture over it.

    Args:
        data: The document (Word, PowerPoint, Excel, OpenDocument or EPUB: a zip).
        max_edge: Longest edge in pixels a picture is held to.
        max_pages: Pictures the caller reads.
        keep_first: Past ``max_pages``, render the first ones (True) or none (False).

    Returns:
        The rendered pictures and how many readable ones the document holds.
    """
    kept: list[bytes] = []
    total = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for member in archive.infolist():
            name = member.filename.lower()
            if not name.endswith(_EMBEDDED_PICTURES) or name.startswith(_PREVIEW_FOLDERS):
                continue
            if member.file_size > _EMBEDDED_PICTURE_MAX_BYTES:
                continue
            picture = archive.read(member)
            try:
                if not _large_enough(picture):
                    continue
            except Exception:  # noqa: BLE001 — a picture Pillow cannot open is no page to read
                continue
            total += 1
            if total > max_pages and not keep_first:
                return Pictures([], total=None)
            if len(kept) < max_pages:
                kept.append(picture)
    return Pictures(
        [PageImage(index + 1, downscale(picture, max_edge)) for index, picture in enumerate(kept)],
        total=total,
    )


__all__ = [
    "PageImage",
    "PdfPage",
    "Pictures",
    "downscale",
    "embedded_images",
    "image_pages",
    "pdf_pages",
    "render_pdf_pages",
]
