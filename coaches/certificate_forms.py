from pathlib import Path

from django import forms
from django.core.validators import FileExtensionValidator

from .certificate_validators import CERTIFICATE_EXTENSIONS, validate_certificate_upload

MAX_FILES_PER_UPLOAD = 10
MAX_TOTAL_UPLOAD_SIZE = 30 * 1024 * 1024


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            if self.required and not initial:
                raise forms.ValidationError(self.error_messages["required"], code="required")
            return []
        files = data if isinstance(data, (list, tuple)) else [data]
        cleaned = []
        for uploaded in files:
            if uploaded:
                cleaned.append(super().clean(uploaded, initial))
        return cleaned


class CoachCertificateUploadForm(forms.Form):
    documents = MultipleFileField(
        label="فایل‌های مدارک",
        required=True,
        validators=[
            FileExtensionValidator(
                allowed_extensions=list(CERTIFICATE_EXTENSIONS),
                message="فقط فایل PDF یا تصویر JPG و PNG مجاز است.",
            ),
            validate_certificate_upload,
        ],
        help_text="حداکثر ۱۰ فایل در هر نوبت؛ PDF، JPG، JPEG یا PNG؛ حداکثر ۱۰ مگابایت برای هر فایل.",
        widget=MultipleFileInput(attrs={"accept": ".pdf,.jpg,.jpeg,.png"}),
    )

    def clean_documents(self):
        documents = self.cleaned_data["documents"]
        if len(documents) > MAX_FILES_PER_UPLOAD:
            raise forms.ValidationError("در هر نوبت حداکثر ۱۰ فایل می‌توانید بارگذاری کنید.")
        total_size = sum(getattr(upload, "size", 0) or 0 for upload in documents)
        if total_size > MAX_TOTAL_UPLOAD_SIZE:
            raise forms.ValidationError("حجم مجموع فایل‌های هر نوبت نباید بیشتر از ۳۰ مگابایت باشد.")
        return documents


def title_from_upload(upload):
    return (Path(upload.name).stem.strip() or "مدرک مربیگری")[:200]
