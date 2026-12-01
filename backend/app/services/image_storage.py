"""Secure image upload validation and pluggable local / S3-compatible persistent storage."""

from __future__ import annotations

import logging
import tempfile
import uuid
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import settings

logger = logging.getLogger("wildlink.storage")

# Guard against decompression-bomb images
Image.MAX_IMAGE_PIXELS = 40_000_000

FORMAT_TO_MIME: dict[str, tuple[str, str]] = {
    "JPEG": ("image/jpeg", ".jpg"),
    "PNG": ("image/png", ".png"),
    "WEBP": ("image/webp", ".webp"),
}

EXTENSION_ALIASES: dict[str, str] = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
}


@dataclass(frozen=True)
class SavedUploadImage:
    """Validated image metadata with safe storage key and local/temp inference path."""

    storage_filename: str
    storage_key: str
    storage_backend: str
    absolute_path: Path
    mime_type: str
    width: int
    height: int
    size_bytes: int
    is_temp_inference_file: bool = False

    def cleanup_inference_file(self) -> None:
        """Delete temporary inference files (used when image is persisted in S3/R2)."""
        if self.is_temp_inference_file:
            self.absolute_path.unlink(missing_ok=True)

    def delete_persisted_copy(self) -> None:
        """Delete local persisted file on downstream abort (no-op for remote S3 unless temp)."""
        if self.storage_backend == "local":
            self.absolute_path.unlink(missing_ok=True)
        else:
            self.cleanup_inference_file()


def _sanitize_extension(filename: str | None) -> str:
    if not filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file must include a filename with an allowed image extension (.jpg, .jpeg, .png, .webp).",
        )
    safe_name = Path(filename.replace("\x00", "")).name
    ext = Path(safe_name).suffix.lower()
    if ext not in settings.allowed_image_extensions:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=(
                f"Unsupported file extension '{ext or 'none'}'. "
                f"Allowed extensions: {', '.join(settings.allowed_image_extensions)}."
            ),
        )
    return ext


def _validate_declared_mime(content_type: str | None) -> str:
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime not in settings.allowed_image_mime_types:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=(
                f"Unsupported MIME type '{mime or 'unknown'}'. "
                f"Allowed MIME types: {', '.join(settings.allowed_image_mime_types)}."
            ),
        )
    return mime


async def _read_bounded_bytes(upload_file: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    chunk_size = 256 * 1024
    while True:
        chunk = await upload_file.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Uploaded image exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
            )
        chunks.append(chunk)
    raw = b"".join(chunks)
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded image file is empty.",
        )
    return raw


def _upload_bytes_to_s3(
    sanitized_bytes: bytes,
    *,
    object_key: str,
    mime_type: str,
) -> None:
    """Persist sanitized image bytes to an S3-compatible bucket (Cloudflare R2 / AWS S3)."""
    if not settings.s3_bucket_name or not settings.s3_access_key_id or not settings.s3_secret_access_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Object storage is configured (STORAGE_BACKEND=s3) but bucket credentials are incomplete. "
                "Configure S3_BUCKET_NAME, S3_ACCESS_KEY_ID, and S3_SECRET_ACCESS_KEY."
            ),
        )

    try:
        import boto3
        from botocore.exceptions import BotoCoreError, ClientError

        client_kwargs = {
            "region_name": settings.s3_region or "auto",
            "aws_access_key_id": settings.s3_access_key_id,
            "aws_secret_access_key": settings.s3_secret_access_key,
        }
        if settings.s3_endpoint_url:
            client_kwargs["endpoint_url"] = settings.s3_endpoint_url

        s3_client = boto3.client("s3", **client_kwargs)
        s3_client.put_object(
            Bucket=settings.s3_bucket_name,
            Key=object_key,
            Body=sanitized_bytes,
            ContentType=mime_type,
        )
    except HTTPException:
        raise
    except (BotoCoreError, ClientError, Exception) as exc:
        logger.warning("S3 object upload failed for key '%s': %s", object_key, type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Persistent image storage upload failed; please retry or check object storage configuration.",
        ) from exc


def validate_and_store_upload(
    raw_bytes: bytes,
    *,
    filename: str | None,
    content_type: str | None,
    upload_dir: Path | None = None,
    storage_backend: str | None = None,
) -> SavedUploadImage:
    """Validate image bytes/format/MIME/dimensions, re-encode, and store locally or in S3/R2."""
    ext = _sanitize_extension(filename)
    declared_mime = _validate_declared_mime(content_type)

    try:
        with Image.open(BytesIO(raw_bytes)) as probe:
            probe.verify()
    except (
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
        ModuleNotFoundError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is corrupted or not a valid image.",
        ) from exc

    try:
        with Image.open(BytesIO(raw_bytes)) as img:
            img_format = (img.format or "").upper()
            if img_format not in FORMAT_TO_MIME:
                raise HTTPException(
                    status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                    detail=f"Unsupported actual image format '{img_format or 'unknown'}'.",
                )

            expected_mime, canonical_ext = FORMAT_TO_MIME[img_format]
            if declared_mime != expected_mime:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Declared MIME type '{declared_mime}' does not match actual image format '{img_format}'."
                    ),
                )
            if EXTENSION_ALIASES.get(ext) != img_format:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Filename extension '{ext}' does not match actual image format '{img_format}'."
                    ),
                )

            normalized = ImageOps.exif_transpose(img)
            width, height = normalized.size
            if width <= 0 or height <= 0 or width > 8000 or height > 8000:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Image dimensions must be between 1x1 and 8000x8000 pixels.",
                )

            if img_format == "JPEG" and normalized.mode != "RGB":
                normalized = normalized.convert("RGB")
            elif img_format in {"PNG", "WEBP"} and normalized.mode not in {"RGB", "RGBA"}:
                normalized = normalized.convert("RGB")

            sanitized_buf = BytesIO()
            normalized.save(sanitized_buf, format=img_format)
            sanitized_bytes = sanitized_buf.getvalue()
            storage_filename = f"{uuid.uuid4().hex}{canonical_ext}"
            active_backend = (storage_backend or settings.storage_backend or "local").lower()

            if active_backend == "s3":
                prefix = settings.s3_key_prefix or "uploads"
                object_key = f"{prefix}/{storage_filename}"
                _upload_bytes_to_s3(
                    sanitized_bytes,
                    object_key=object_key,
                    mime_type=expected_mime,
                )
                with tempfile.NamedTemporaryFile(
                    suffix=canonical_ext, delete=False
                ) as tmp_file:
                    tmp_file.write(sanitized_bytes)
                    inference_path = Path(tmp_file.name)

                return SavedUploadImage(
                    storage_filename=storage_filename,
                    storage_key=object_key,
                    storage_backend="s3",
                    absolute_path=inference_path,
                    mime_type=expected_mime,
                    width=width,
                    height=height,
                    size_bytes=len(sanitized_bytes),
                    is_temp_inference_file=True,
                )

            if active_backend != "local":
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Unsupported STORAGE_BACKEND '{active_backend}'.",
                )

            target_dir = (upload_dir or settings.upload_dir).resolve()
            target_dir.mkdir(parents=True, exist_ok=True)

            target_path = (target_dir / storage_filename).resolve()
            if target_path.parent != target_dir:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Unsafe storage target path rejected.",
                )
            target_path.write_bytes(sanitized_bytes)

            return SavedUploadImage(
                storage_filename=storage_filename,
                storage_key=storage_filename,
                storage_backend="local",
                absolute_path=target_path,
                mime_type=expected_mime,
                width=width,
                height=height,
                size_bytes=len(sanitized_bytes),
                is_temp_inference_file=False,
            )
    except HTTPException:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
        ModuleNotFoundError,
        ValueError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to decode or sanitize uploaded image.",
        ) from exc


async def save_uploaded_image(
    upload_file: UploadFile,
    *,
    upload_dir: Path | None = None,
    max_bytes: int | None = None,
) -> SavedUploadImage:
    """Read an UploadFile safely within size limits, validate it, and store cleanly."""
    _sanitize_extension(upload_file.filename)
    _validate_declared_mime(upload_file.content_type)
    raw_bytes = await _read_bounded_bytes(
        upload_file, max_bytes if max_bytes is not None else settings.max_upload_size_bytes
    )
    return validate_and_store_upload(
        raw_bytes,
        filename=upload_file.filename,
        content_type=upload_file.content_type,
        upload_dir=upload_dir,
    )
