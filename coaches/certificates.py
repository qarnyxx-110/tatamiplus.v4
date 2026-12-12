"""Private multi-document certificate storage for coach portfolios.

Public access is granted only by the dedicated view after checking that the
owning portfolio is approved/published. Files never receive public storage URLs.
"""
from pathlib import Path

from django.db import models, transaction
from django.core.validators import FileExtensionValidator
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver
from django_jalali.db import models as jmodels

from .models import CoachPortfolio
from .storage import PrivateUploadStorage
from .certificate_validators import (
    CERTIFICATE_EXTENSIONS,
    detect_certificate_mime,
    validate_certificate_upload,
)


class CoachCertificate(models.Model):
    """One independently managed certificate attached to one coach."""

    coach = models.ForeignKey(
        CoachPortfolio,
        on_delete=models.CASCADE,
        related_name="certificates",
        verbose_name="مربی",
    )
    title = models.CharField("عنوان مدرک", max_length=200)
    document = models.FileField(
        "فایل مدرک",
        storage=PrivateUploadStorage(),
        upload_to="coach-certificates/%Y/%m/",
        validators=[
            FileExtensionValidator(
                allowed_extensions=list(CERTIFICATE_EXTENSIONS),
                message="فقط فایل PDF یا تصویر JPG و PNG مجاز است.",
            ),
            validate_certificate_upload,
        ],
    )
    sort_order = models.PositiveIntegerField("ترتیب نمایش", default=0)
    created_at = jmodels.jDateTimeField("زمان ثبت", auto_now_add=True)

    class Meta:
        verbose_name = "مدرک مربی"
        verbose_name_plural = "مدارک مربیان"
        ordering = ("sort_order", "created_at", "pk")
        indexes = [models.Index(fields=("coach", "sort_order"), name="coach_cert_order_idx")]

    def __str__(self):
        return f"{self.coach.display_name} | {self.title}"


@receiver(pre_save, sender=CoachPortfolio, dispatch_uid="coaches.capture_legacy_certificate")
def capture_previous_legacy_certificate(sender, instance, **kwargs):
    """Remember the previous single-file value so clearing/replacing it syncs."""
    if not instance.pk:
        instance._previous_legacy_certificate_name = ""
        return
    instance._previous_legacy_certificate_name = (
        sender.objects.filter(pk=instance.pk)
        .values_list("certificate_document", flat=True)
        .first()
        or ""
    )


@receiver(post_save, sender=CoachPortfolio, dispatch_uid="coaches.sync_legacy_certificate")
def sync_legacy_certificate(sender, instance, **kwargs):
    """Mirror the legacy slot into the gallery and remove stale legacy mirrors."""
    previous_name = getattr(instance, "_previous_legacy_certificate_name", "") or ""
    legacy_file = getattr(instance, "certificate_document", None)
    current_name = getattr(legacy_file, "name", "") if legacy_file else ""

    if previous_name and previous_name != current_name:
        CoachCertificate.objects.filter(
            coach_id=instance.pk,
            document=previous_name,
        ).delete()

    if not current_name:
        return
    if CoachCertificate.objects.filter(coach_id=instance.pk, document=current_name).exists():
        return

    title = Path(current_name).stem.strip()[:200] or "مدرک مربیگری"
    CoachCertificate.objects.create(
        coach_id=instance.pk,
        title=title,
        document=current_name,
        sort_order=0,
    )


@receiver(post_delete, sender=CoachCertificate, dispatch_uid="coaches.delete_unreferenced_certificate_file")
def delete_unreferenced_certificate_file(sender, instance, **kwargs):
    """Delete a removed certificate file only when nothing else references it."""
    name = getattr(instance.document, "name", "")
    if not name:
        return
    if CoachPortfolio.objects.filter(certificate_document=name).exists():
        return
    if CoachCertificate.objects.filter(document=name).exists():
        return
    storage = instance.document.storage

    def delete_after_commit():
        # Re-check after commit so a concurrent transaction cannot restore a
        # reference between this signal and the actual storage deletion.
        if CoachPortfolio.objects.filter(certificate_document=name).exists():
            return
        if CoachCertificate.objects.filter(document=name).exists():
            return
        storage.delete(name)

    transaction.on_commit(delete_after_commit)
