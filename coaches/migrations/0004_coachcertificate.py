from pathlib import Path

import coaches.storage
import django.core.validators
import django.db.models.deletion
import django_jalali.db.models
from django.db import migrations, models

import coaches.certificate_validators


def copy_legacy_certificates(apps, schema_editor):
    CoachPortfolio = apps.get_model("coaches", "CoachPortfolio")
    CoachCertificate = apps.get_model("coaches", "CoachCertificate")
    database = schema_editor.connection.alias

    legacy_profiles = (
        CoachPortfolio.objects.using(database)
        .exclude(certificate_document="")
        .exclude(certificate_document__isnull=True)
        .only("pk", "certificate_document")
        .iterator()
    )
    for profile in legacy_profiles:
        stored_name = str(profile.certificate_document or "")
        if not stored_name:
            continue
        title = Path(stored_name).stem.strip()[:200] or "مدرک مربیگری"
        CoachCertificate.objects.using(database).get_or_create(
            coach_id=profile.pk,
            document=stored_name,
            defaults={"title": title, "sort_order": 0},
        )


class Migration(migrations.Migration):
    dependencies = [
        ("coaches", "0003_add_gym_fk_preserve_legacy_club"),
    ]

    operations = [
        migrations.CreateModel(
            name="CoachCertificate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=200, verbose_name="عنوان مدرک")),
                (
                    "document",
                    models.FileField(
                        storage=coaches.storage.PrivateUploadStorage(),
                        upload_to="coach-certificates/%Y/%m/",
                        validators=[
                            django.core.validators.FileExtensionValidator(
                                allowed_extensions=["pdf", "jpg", "jpeg", "png"],
                                message="فقط فایل PDF یا تصویر JPG و PNG مجاز است.",
                            ),
                            coaches.certificate_validators.validate_certificate_upload,
                        ],
                        verbose_name="فایل مدرک",
                    ),
                ),
                ("sort_order", models.PositiveIntegerField(default=0, verbose_name="ترتیب نمایش")),
                ("created_at", django_jalali.db.models.jDateTimeField(auto_now_add=True, verbose_name="زمان ثبت")),
                (
                    "coach",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="certificates",
                        to="coaches.coachportfolio",
                        verbose_name="مربی",
                    ),
                ),
            ],
            options={
                "verbose_name": "مدرک مربی",
                "verbose_name_plural": "مدارک مربیان",
                "ordering": ("sort_order", "created_at", "pk"),
            },
        ),
        migrations.AddIndex(
            model_name="coachcertificate",
            index=models.Index(fields=["coach", "sort_order"], name="coach_cert_order_idx"),
        ),
        migrations.RunPython(copy_legacy_certificates, migrations.RunPython.noop),
    ]
