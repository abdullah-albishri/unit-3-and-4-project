"""Checks and storage names for profile photos."""

import uuid

from django import forms
from django.conf import settings

CONTENT_TYPES = {
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "gif": "image/gif",
}


def detect_type(file):
    """The real image type from the file's first bytes: the name and browser type can lie."""
    file.seek(0)
    head = file.read(12)
    file.seek(0)
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    return None


def clean_image(file):
    """Check size and type, and give the file the extension of its real type."""
    if file.size > settings.MAX_UPLOAD_SIZE:
        raise forms.ValidationError(f"حجم الصورة أكبر من {settings.MAX_UPLOAD_SIZE // (1024 * 1024)} ميجا.")
    kind = detect_type(file)
    if kind not in ("jpg", "png", "webp"):
        raise forms.ValidationError("الصورة لازم تكون JPG أو PNG أو WebP.")
    file.name = f"upload.{kind}"
    return file


def photo_path(instance, filename):
    # Random name: the original may contain personal details
    return f"profile_photos/{uuid.uuid4().hex}.{filename.rsplit('.', 1)[-1]}"
