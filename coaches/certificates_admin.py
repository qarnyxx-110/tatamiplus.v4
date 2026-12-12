from django import forms
from django.contrib import admin

from .certificates import CoachCertificate
from .storage import PrivateFileInput


class CoachCertificateAdminForm(forms.ModelForm):
    class Meta:
        model = CoachCertificate
        fields = "__all__"
        widgets = {"document": PrivateFileInput}


@admin.register(CoachCertificate)
class CoachCertificateAdmin(admin.ModelAdmin):
    form = CoachCertificateAdminForm
    list_display = ("title", "coach", "sort_order", "created_at")
    list_filter = ("created_at",)
    search_fields = ("title", "coach__display_name", "coach__user__phone")
    list_select_related = ("coach", "coach__user")
    ordering = ("coach__display_name", "sort_order", "created_at")
    readonly_fields = ("created_at",)
    fields = ("coach", "title", "document", "sort_order", "created_at")

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if obj is not None and "document" in form.base_fields:
            # File replacement is handled through the owner upload flow. Keeping
            # an existing document immutable here prevents stale legacy references.
            form.base_fields["document"].disabled = True
        return form

    def _delete_certificate(self, certificate):
        legacy_file = certificate.coach.certificate_document
        legacy_name = legacy_file.name if legacy_file else ""
        if legacy_name and legacy_name == certificate.document.name:
            # Keep the old single-file field and its staff-only download route
            # consistent with the gallery deletion.
            coach = certificate.coach
            coach.certificate_document = ""
            coach.save(update_fields=["certificate_document"])
        else:
            certificate.delete()

    def delete_model(self, request, obj):
        self._delete_certificate(obj)

    def delete_queryset(self, request, queryset):
        # Materialize before deletes because clearing a legacy field may remove
        # its mirrored certificate row through the synchronization signal.
        for certificate in list(queryset.select_related("coach")):
            self._delete_certificate(certificate)
