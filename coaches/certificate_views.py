from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET, require_POST

from accounts.models import User
from .certificate_forms import CoachCertificateUploadForm, title_from_upload
from .certificates import CoachCertificate
from .certificate_validators import detect_certificate_mime
from .models import CoachPortfolio

PUBLIC_STATUSES = (CoachPortfolio.Status.APPROVED, CoachPortfolio.Status.PUBLISHED)


@login_required
def certificate_manager(request):
    """Allow a coach to add and remove certificates from only their own portfolio."""
    if request.user.role != User.Role.COACH:
        raise PermissionDenied
    profile = CoachPortfolio.objects.filter(user=request.user).first()
    if profile is None:
        return redirect("coaches:apply")

    if request.method == "POST":
        form = CoachCertificateUploadForm(request.POST, request.FILES)
        if form.is_valid():
            uploads = form.cleaned_data["documents"]
            created = []
            next_order = (profile.certificates.aggregate(value=Max("sort_order"))["value"] or 0) + 1
            try:
                with transaction.atomic():
                    for offset, upload in enumerate(uploads):
                        certificate = CoachCertificate(
                            coach=profile,
                            title=title_from_upload(upload),
                            document=upload,
                            sort_order=next_order + offset,
                        )
                        created.append(certificate)
                        certificate.save()
            except Exception:
                # Database rollback does not roll back filesystem writes.
                for certificate in created:
                    if certificate.document and certificate.document.name:
                        certificate.document.storage.delete(certificate.document.name)
                raise
            messages.success(request, f"{len(created)} مدرک با موفقیت ثبت شد.")
            return redirect("coaches:certificate_manager")
    else:
        form = CoachCertificateUploadForm()

    return render(request, "coaches/certificate_manager.html", {
        "profile": profile,
        "form": form,
        "certificates": profile.certificates.all(),
        "is_public": profile.is_published and profile.status in PUBLIC_STATUSES,
    })


@login_required
@require_POST
def delete_certificate(request, certificate_id):
    if request.user.role != User.Role.COACH:
        raise PermissionDenied
    profile = CoachPortfolio.objects.filter(user=request.user).first()
    if profile is None:
        return redirect("coaches:apply")

    certificate = get_object_or_404(
        CoachCertificate,
        pk=certificate_id,
        coach=profile,
    )
    legacy_name = profile.certificate_document.name if profile.certificate_document else ""
    if legacy_name and legacy_name == certificate.document.name:
        profile.certificate_document = ""
        profile.save(update_fields=["certificate_document"])
        # The legacy synchronization signal removes the mirrored gallery row
        # and its delete signal removes the now-unreferenced physical file.
    else:
        certificate.delete()
    messages.success(request, "مدرک انتخاب‌شده حذف شد.")
    return redirect("coaches:certificate_manager")


@xframe_options_sameorigin
@require_GET
def public_certificate(request, certificate_id):
    """Serve a certificate only while its coach's public portfolio is published."""
    certificate = get_object_or_404(
        CoachCertificate.objects.select_related("coach"),
        pk=certificate_id,
        coach__is_published=True,
        coach__status__in=PUBLIC_STATUSES,
    )
    if not certificate.document:
        raise Http404

    file_handle = None
    try:
        file_handle = certificate.document.open("rb")
        mime_type = detect_certificate_mime(file_handle, certificate.document.name)
        file_handle.seek(0)
    except (OSError, ValueError, ValidationError):
        if file_handle is not None:
            file_handle.close()
        raise Http404

    if mime_type not in ("application/pdf", "image/jpeg", "image/png"):
        file_handle.close()
        raise Http404

    filename = Path(certificate.document.name).name
    response = FileResponse(
        file_handle,
        as_attachment=False,
        filename=filename,
        content_type=mime_type,
    )
    # Avoid a stale public browser cache after the coach's profile is unpublished.
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
