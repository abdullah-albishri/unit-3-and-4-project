"""
Files attached to chat messages and tasks.

chat.MessageFile and projects.TaskFile extend Attachment. The files are private:
each app has a view that checks access and then calls serve_attachment().
"""

import uuid

from django import forms
from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.http import FileResponse, Http404
from django.template.defaultfilters import filesizeformat

from .uploads import CONTENT_TYPES, detect_type

MAX_FILES = 5
# Always downloaded, never opened inside the site, so the extension is enough.
# HTML and SVG are left out on purpose: they can contain scripts.
DOCUMENT_EXTENSIONS = (
    "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "csv", "zip", "heic",
)
IMAGE_EXTENSIONS = ("jpg", "jpeg", "png", "webp", "gif")
ACCEPT = ",".join(f".{extension}" for extension in IMAGE_EXTENSIONS + DOCUMENT_EXTENSIONS)


def attachment_path(instance, filename):
    # Random name on disk; the original name is kept in the database
    return f"shared_files/{uuid.uuid4().hex}.{filename.rsplit('.', 1)[-1]}"


class Attachment(models.Model):
    file = models.FileField("الملف", upload_to=attachment_path)
    name = models.CharField("اسم الملف", max_length=150)
    size = models.PositiveIntegerField("الحجم")
    created_at = models.DateTimeField("تاريخ الرفع", auto_now_add=True)

    class Meta:
        abstract = True
        ordering = ["pk"]

    def __str__(self):
        return self.name

    @property
    def extension(self):
        return self.file.name.rsplit(".", 1)[-1]

    @property
    def is_image(self):
        return self.extension in CONTENT_TYPES

    @property
    def size_label(self):
        return filesizeformat(self.size)


@receiver(post_delete)
def delete_attachment_file(sender, instance, **kwargs):
    """Remove the file from disk with its row, also when a task or conversation is deleted."""
    if isinstance(instance, Attachment) and instance.file:
        instance.file.delete(save=False)


def save_attachments(model, files, **owner):
    """Save the cleaned files of an AttachmentsField, e.g. save_attachments(TaskFile, files, task=task)."""
    for file in files:
        model.objects.create(file=file, name=file.original_name[-150:], size=file.size, **owner)


def serve_attachment(attachment):
    """Images open in the page; everything else is downloaded. Check access BEFORE calling this."""
    try:
        file = attachment.file.open("rb")
    except (OSError, ValueError):
        raise Http404
    response = FileResponse(
        file,
        as_attachment=not attachment.is_image,
        filename=attachment.name,
        content_type=CONTENT_TYPES.get(attachment.extension, "application/octet-stream"),
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, max-age=3600"
    return response


# =============================================================================
# Form field
# =============================================================================

def clean_attachment(file):
    """Check one file's size and type. Images are recognised by their content, not their name."""
    name = file.name
    if file.size > settings.MAX_UPLOAD_SIZE:
        raise forms.ValidationError(f"«{name}» أكبر من {settings.MAX_UPLOAD_SIZE // (1024 * 1024)} ميجا.")
    extension = detect_type(file)
    if extension is None:
        extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if extension in IMAGE_EXTENSIONS:
            raise forms.ValidationError(f"«{name}» مو صورة صالحة.")
        if extension not in DOCUMENT_EXTENSIONS:
            raise forms.ValidationError(f"نوع الملف «{name}» غير مدعوم. المسموح: صور، PDF، Word، Excel، PowerPoint، نص، و ZIP.")
    file.original_name = name
    file.name = f"upload.{extension}"
    return file


class MultipleFileInput(forms.FileInput):
    allow_multiple_selected = True

    def value_from_datadict(self, data, files, name):
        return files.getlist(name)


class AttachmentsField(forms.FileField):
    """Several optional files. cleaned_data is always a list."""

    def __init__(self, *, label="مرفقات", **attrs):
        super().__init__(label=label, required=False, widget=MultipleFileInput(attrs={
            "multiple": True, "accept": ACCEPT, "data-max-files": MAX_FILES,
            "data-max-size": settings.MAX_UPLOAD_SIZE, **attrs,
        }), help_text=f"صور أو ملفات، لحد {MAX_FILES} ملفات وكل ملف {settings.MAX_UPLOAD_SIZE // (1024 * 1024)} ميجا.")

    def clean(self, data, initial=None):
        files = data or []
        if len(files) > MAX_FILES:
            raise forms.ValidationError(f"تقدر ترفق {MAX_FILES} ملفات بالكثير.")
        return [clean_attachment(super(AttachmentsField, self).clean(file)) for file in files]


class AttachmentsForm(forms.Form):
    files = AttachmentsField()


def first_error(form):
    return next(iter(form.errors.values()))[0]
