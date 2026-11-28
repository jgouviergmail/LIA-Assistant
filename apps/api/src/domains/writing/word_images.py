"""Read embedded raster pictures without fetching relationships or exposing document markup."""

import base64
import posixpath
import warnings
from io import BytesIO
from zipfile import ZipFile

from lxml import etree
from pydantic import BaseModel, Field

from src.core.config import settings
from src.domains.writing.word_package import WORD, read_xml

_DRAWING = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_POSITION = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
_OFFICE_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PACKAGE_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_VML = "{urn:schemas-microsoft-com:vml}"


class NativePicture(BaseModel):
    """An inert raster at its native visible-text boundary."""

    offset: int = Field(ge=0, description="UTF-16 text offset before the picture")
    data_url: str | None = Field(
        default=None, description="Validated embedded raster; no remote URL"
    )
    width_pt: float | None = Field(default=None, description="Native display width in points")
    height_pt: float | None = Field(default=None, description="Native display height in points")
    alt: str = Field(default="", description="Native picture description")


def raster_picture(raw: bytes, *, office: bool = False) -> tuple[bytes, str] | None:
    """Validate a bounded raster; unsupported or excessive pictures remain explicit placeholders."""
    # Pillow is intentionally loaded on the owning CPU worker, never on module import.
    from PIL import Image, UnidentifiedImageError

    if settings.writing_max_image_bytes and len(raw) > settings.writing_max_image_bytes:
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(BytesIO(raw), formats=["PNG", "JPEG", "GIF", "WEBP", "TIFF", "BMP"])
        with image:
            if (
                settings.writing_image_max_pixels
                and image.width * image.height > settings.writing_image_max_pixels
            ):
                return None
            format = image.format or ""
            image.verify()
        native_formats = ("PNG", "JPEG") if office else ("PNG", "JPEG", "GIF", "WEBP")
        if format in native_formats:
            return (
                raw,
                {
                    "PNG": "image/png",
                    "JPEG": "image/jpeg",
                    "GIF": "image/gif",
                    "WEBP": "image/webp",
                }[format],
            )
        with Image.open(BytesIO(raw)) as image:
            output = BytesIO()
            image.convert("RGBA").save(output, format="PNG")
            return output.getvalue(), "image/png"
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        return None


class WordPictures:
    """Cache one validated rendition per package relationship, never across accounts."""

    def __init__(self, package: ZipFile) -> None:
        self.package = package
        self.relationships: dict[str, str] = {}
        self.cache: dict[str, str | None] = {}
        name = "word/_rels/document.xml.rels"
        if name in package.NameToInfo:
            for rel in read_xml(package, name).iter(_PACKAGE_REL + "Relationship"):
                if rel.get("TargetMode", "Internal") != "Internal":
                    continue
                target = rel.get("Target", "")
                path = posixpath.normpath(
                    target.lstrip("/") if target.startswith("/") else "word/" + target
                )
                if path.startswith("word/media/") and path in package.NameToInfo:
                    self.relationships[rel.get("Id", "")] = path

    def _data_url(self, identity: str) -> str | None:
        path = self.relationships.get(identity)
        if path is None:
            return None
        if path not in self.cache:
            data = raster_picture(self.package.read(path))
            self.cache[path] = (
                f"data:{data[1]};base64,{base64.b64encode(data[0]).decode('ascii')}"
                if data
                else None
            )
        return self.cache[path]

    def read(self, paragraph: etree._Element, prefix: int = 0) -> tuple[NativePicture, ...]:
        """Keep actual text offsets; property tab definitions never advance a drawing's offset."""
        pictures: list[NativePicture] = []
        offset = prefix
        for node in paragraph.iter():
            if next(node.iterancestors(WORD + "del", WORD + "moveFrom"), None) is not None:
                continue
            parent = node.getparent()
            if parent is not None and parent.tag == WORD + "r":
                if node.tag == WORD + "t":
                    offset += len((node.text or "").encode("utf-16-le")) // 2
                elif node.tag in (WORD + "tab", WORD + "br", WORD + "cr"):
                    offset += 1
            if node.tag == WORD + "drawing":
                pictures.extend(self._drawing(node, offset))
            elif node.tag == _VML + "imagedata":
                pictures.append(
                    NativePicture(
                        offset=offset, data_url=self._data_url(node.get(_OFFICE_REL + "id", ""))
                    )
                )
        return tuple(pictures)

    def _drawing(self, node: etree._Element, offset: int) -> list[NativePicture]:
        extent = next(node.iter(_POSITION + "extent"), None)
        width, height = _extent(extent, "cx"), _extent(extent, "cy")
        if width and height:
            scale = min(1, 1440 / max(width, height))
            width, height = width * scale, height * scale
        description = next(node.iter(_POSITION + "docPr"), None)
        return [
            NativePicture(
                offset=offset,
                data_url=self._data_url(blip.get(_OFFICE_REL + "embed", "")),
                width_pt=width,
                height_pt=height,
                alt=description.get("descr", "") if description is not None else "",
            )
            for blip in node.iter(_DRAWING + "blip")
        ]


def _extent(node: etree._Element | None, key: str) -> float | None:
    value = node.get(key, "") if node is not None else ""
    return int(value) / 12700 if value.isascii() and value.isdecimal() and len(value) < 12 else None
