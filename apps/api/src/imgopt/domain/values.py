from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath
from uuid import UUID, uuid4

from imgopt.domain.errors import (
    InvalidJobId,
    InvalidUpload,
    UnsupportedContentType,
    UploadTooLarge,
)


class ContentType(StrEnum):
    """Image media types accepted by v1."""

    JPEG = "image/jpeg"
    PNG = "image/png"
    WEBP = "image/webp"
    AVIF = "image/avif"

    @property
    def extension(self) -> str:
        return {
            ContentType.JPEG: "jpg",
            ContentType.PNG: "png",
            ContentType.WEBP: "webp",
            ContentType.AVIF: "avif",
        }[self]

    @property
    def image_format(self) -> str:
        return {
            ContentType.JPEG: "jpeg",
            ContentType.PNG: "png",
            ContentType.WEBP: "webp",
            ContentType.AVIF: "avif",
        }[self]


# AVIF input is temporarily disabled: rav1d 1.1.0 can abort the worker on a
# malformed bitstream and the panic crosses an FFI boundary, so catch_unwind
# cannot contain it. AVIF remains an output variant.
INPUT_CONTENT_TYPES: tuple[ContentType, ...] = (
    ContentType.JPEG,
    ContentType.PNG,
    ContentType.WEBP,
)


class Tool(StrEnum):
    OPTIMIZE = "optimize"


class VariantId(StrEnum):
    OPTIMIZED = "optimized"
    AVIF = "avif"
    THUMB = "thumb"
    WEBP = "webp"


@dataclass(frozen=True, slots=True)
class VariantSpec:
    id: VariantId
    label: str
    format_hint: str


VARIANT_SPECS: tuple[VariantSpec, ...] = (
    VariantSpec(VariantId.OPTIMIZED, "Optimized", "same"),
    VariantSpec(VariantId.AVIF, "AVIF", "avif"),
    VariantSpec(VariantId.THUMB, "480 px thumbnail", "webp"),
)


@dataclass(frozen=True, slots=True)
class JobId:
    """Validated job identifier. The UUID is public; reads require the job token."""

    value: UUID

    @classmethod
    def new(cls) -> JobId:
        return cls(uuid4())

    @classmethod
    def parse(cls, raw: str) -> JobId:
        try:
            return cls(UUID(str(raw)))
        except (AttributeError, TypeError, ValueError) as exc:
            raise InvalidJobId from exc

    def __str__(self) -> str:
        return str(self.value)


_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_WHITESPACE = re.compile(r"\s+")
_MAX_FILENAME_LENGTH = 180


def normalize_filename(raw: str) -> str:
    """Return a display-only filename stripped of paths and control characters.

    The value is never used as a filesystem path or an S3 key. Object keys are
    derived from the job id, so traversal sequences cannot escape their prefix.
    """

    name = unicodedata.normalize("NFKC", raw or "")
    name = PurePosixPath(name.replace("\\", "/")).name.strip()
    name = _CONTROL_CHARS.sub("", name)
    name = _WHITESPACE.sub(" ", name)

    if name in {"", ".", ".."}:
        raise InvalidUpload("A filename is required.")

    if len(name) > _MAX_FILENAME_LENGTH:
        stem, dot, extension = name.rpartition(".")
        if dot and len(extension) <= 10:
            keep = _MAX_FILENAME_LENGTH - len(extension) - 1
            name = f"{stem[:keep]}.{extension}"
        else:
            name = name[:_MAX_FILENAME_LENGTH]

    return name


def parse_content_type(raw: str) -> ContentType:
    try:
        return ContentType(raw.strip().lower())
    except ValueError as exc:
        raise UnsupportedContentType("Only JPEG, PNG and WebP images are accepted.") from exc


@dataclass(frozen=True, slots=True)
class ImageLimits:
    """Upload limits shared by the presigned policy and the worker."""

    max_bytes: int = 25 * 1024 * 1024
    max_pixels: int = 40_000_000
    max_side: int = 12_000

    def validate_upload(self, *, filename: str, content_type: ContentType, size: int) -> str:
        """Validate an upload request and return its normalized filename."""

        normalized = normalize_filename(filename)
        if size <= 0:
            raise InvalidUpload("The file is empty.")
        if size > self.max_bytes:
            raise UploadTooLarge(
                f"The file exceeds the {self.max_bytes // (1024 * 1024)} MB limit."
            )
        if content_type not in INPUT_CONTENT_TYPES:
            raise UnsupportedContentType(
                "AVIF input is temporarily unavailable while the decoder crash is fixed."
            )
        return normalized

    def validate_dimensions(self, *, width: int, height: int) -> None:
        if width <= 0 or height <= 0:
            raise InvalidUpload("The image has invalid dimensions.")
        if width > self.max_side or height > self.max_side:
            raise InvalidUpload(f"Images larger than {self.max_side} px per side are rejected.")
        if width * height > self.max_pixels:
            megapixels = self.max_pixels // 1_000_000
            raise InvalidUpload(f"Images larger than {megapixels} MP are rejected.")
