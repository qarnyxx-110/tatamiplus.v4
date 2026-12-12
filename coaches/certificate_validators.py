"""Shared validation helpers for private coach certificate files.

This module intentionally does not import Django models. The migration can
import the validator without registering runtime models while Django loads
historical migration state.
"""
from pathlib import Path

from django.core.exceptions import ValidationError

MAX_CERTIFICATE_SIZE = 10 * 1024 * 1024
CERTIFICATE_MIME_BY_EXTENSION = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}
CERTIFICATE_EXTENSIONS = ("pdf", "jpg", "jpeg", "png")


def detect_certificate_mime(file_obj, filename=""):
    """Return a MIME type only when the file signature matches its extension."""
    extension = Path(filename or getattr(file_obj, "name", "")).suffix.lower()
    expected_mime = CERTIFICATE_MIME_BY_EXTENSION.get(extension)
    if not expected_mime:
        return None

    try:
        original_position = file_obj.tell()
    except (AttributeError, OSError, ValueError):
        original_position = 0

    try:
        file_obj.seek(0)
        signature = file_obj.read(16)
    except (AttributeError, OSError, ValueError):
        return None
    finally:
        try:
            file_obj.seek(original_position)
        except (AttributeError, OSError, ValueError):
            pass

    if extension == ".pdf" and signature.startswith(b"%PDF-"):
        return "application/pdf"
    if extension in (".jpg", ".jpeg") and signature.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if extension == ".png" and signature.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return None


def validate_certificate_upload(upload):
    """Validate file size, extension, and the actual file signature."""
    if not upload:
        return
    size = getattr(upload, "size", None)
    if size is not None and size > MAX_CERTIFICATE_SIZE:
        raise ValidationError("حجم هر فایل مدرک نباید بیشتر از ۱۰ مگابایت باشد.")

    extension = Path(getattr(upload, "name", "")).suffix.lower()
    if extension not in CERTIFICATE_MIME_BY_EXTENSION:
        raise ValidationError("فقط فایل PDF یا تصویر JPG، JPEG و PNG مجاز است.")
    if detect_certificate_mime(upload, getattr(upload, "name", "")) is None:
        raise ValidationError("محتوای فایل با پسوند آن مطابقت ندارد یا فایل معتبر نیست.")
