from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, SuspiciousFileOperation
from django.db import DatabaseError
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html

from .manual_transfer_services import (
    ManualTransferError,
    approve_manual_transfer_receipt,
    close_manual_transfer_as_unpaid,
    escalate_expired_rejected_receipt,
    record_manual_transfer_refund,
    reject_manual_transfer_receipt,
    retry_manual_transfer_after_restock,
)
from .models import ManualTransfer, ManualTransferAccount, ManualTransferAuditEvent, TransferReceiptSubmission


@admin.register(ManualTransferAccount)
class ManualTransferAccountAdmin(admin.ModelAdmin):
    list_display = ('bank_name', 'account_holder', 'is_active', 'payment_window_minutes', 'updated_at')
    fields = (
        'bank_name',
        'account_holder',
        'card_number',
        'iban',
        'instructions',
        'payment_window_minutes',
        'is_active',
        'updated_at',
    )
    readonly_fields = ('updated_at',)

    def has_add_permission(self, request):
        # Singleton status must never bypass Django's actual add permission.
        return (
            super().has_add_permission(request)
            and request.user.has_perm('orders.change_manualtransferaccount')
            and not ManualTransferAccount.objects.filter(pk=1).exists()
        )

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ManualTransfer)
class ManualTransferAdmin(admin.ModelAdmin):
    list_display = ('order', 'payment', 'status', 'expires_at', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('order__number', 'payment__authority', 'order__user__phone')
    readonly_fields = (
        'checkout_token',
        'order',
        'payment',
        'bank_name',
        'account_holder',
        'card_number',
        'iban',
        'instructions',
        'status',
        'created_at',
        'expires_at',
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TransferReceiptSubmission)
class TransferReceiptSubmissionAdmin(admin.ModelAdmin):
    list_display = ('id', 'order_number', 'payer_name', 'tracking_code', 'status', 'submitted_at', 'review_link')
    list_filter = ('status', 'submitted_at')
    search_fields = ('transfer__order__number', 'payer_name', 'tracking_code', 'transfer__order__user__phone')
    readonly_fields = (
        'transfer',
        'receipt_link',
        'payer_name',
        'tracking_code',
        'status',
        'review_note',
        'reviewer',
        'submitted_at',
        'reviewed_at',
    )
    fields = readonly_fields

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('transfer__order', 'transfer__payment', 'reviewer')

    @admin.display(description='شماره سفارش', ordering='transfer__order__number')
    def order_number(self, obj):
        return obj.transfer.order.number

    @admin.display(description='تصویر رسید')
    def receipt_link(self, obj):
        if not obj.receipt:
            return 'فایلی ثبت نشده است'
        url = reverse('admin:orders_transferreceiptsubmission_receipt', args=[obj.pk])
        return format_html('<a href="{}" target="_blank" rel="noopener">نمایش رسید خصوصی</a>', url)

    @admin.display(description='بررسی')
    def review_link(self, obj):
        url = reverse('admin:orders_transferreceiptsubmission_review', args=[obj.pk])
        return format_html('<a class="button" href="{}">بررسی رسید</a>', url)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        # Changes must go through the audited approve/reject service below.
        return request.user.has_perm('orders.change_transferreceiptsubmission')

    def get_urls(self):
        custom_urls = [
            path(
                '<path:object_id>/review/',
                self.admin_site.admin_view(self.review_view),
                name='orders_transferreceiptsubmission_review',
            ),
            path(
                '<path:object_id>/receipt/',
                self.admin_site.admin_view(self.receipt_view),
                name='orders_transferreceiptsubmission_receipt',
            ),
        ]
        return custom_urls + super().get_urls()

    def review_view(self, request, object_id):
        submission = self.get_object(request, object_id)
        if submission is None:
            raise Http404
        if not self.has_change_permission(request, submission):
            raise PermissionDenied

        if request.method == 'POST':
            action = request.POST.get('action', '')
            note = (request.POST.get('review_note') or '').strip()
            if action == 'record_refund':
                if not request.user.has_perm('orders.refund_manual_transfer'):
                    raise PermissionDenied
                if request.POST.get('confirm_bank_check') != 'yes':
                    self.message_user(request, 'برای ثبت بازپرداخت، ابتدا دریافت وجه اصلی را در گردش حساب مقصد تأیید کنید.', messages.ERROR)
                    return HttpResponseRedirect(request.path)
                if request.POST.get('confirm_refund') != 'yes':
                    self.message_user(request, 'برای ثبت بازپرداخت، انجام واقعی بازپرداخت را صریحاً تأیید کنید.', messages.ERROR)
                    return HttpResponseRedirect(request.path)
            if action in ('approve', 'reject', 'reject_late', 'retry_restock', 'escalate_expired', 'close_unpaid') and request.POST.get('confirm_bank_check') != 'yes':
                self.message_user(request, 'برای این عملیات، تأیید بررسی گردش حساب بانکی الزامی است.', messages.ERROR)
                return HttpResponseRedirect(request.path)
            try:
                if action == 'approve':
                    result = approve_manual_transfer_receipt(
                        submission=submission,
                        reviewer=request.user,
                        review_note=note,
                        bank_check_confirmed=True,
                    )
                    if result == 'approved':
                        self.message_user(request, 'رسید تأیید شد؛ سفارش پرداخت‌شده و موجودی به‌روزرسانی شد.', messages.SUCCESS)
                    elif result == 'already_approved':
                        self.message_user(request, 'این رسید قبلاً تأیید شده است و تغییری انجام نشد.', messages.INFO)
                    else:
                        self.message_user(
                            request,
                            'موجودی کافی نیست. پرداخت و سفارش پرداخت‌شده نشدند و رسید برای رسیدگی دستی علامت‌گذاری شد.',
                            messages.WARNING,
                        )
                elif action in ('reject', 'reject_late'):
                    if action == 'reject_late' and not submission.is_late:
                        raise ManualTransferError('این رسید دیرهنگام نیست و از این مسیر قابل رد نیست.')
                    if action == 'reject' and submission.is_late:
                        raise ManualTransferError('برای رسید دیرهنگام از عملیات رد مدرک دیرهنگام استفاده کنید.')
                    reject_manual_transfer_receipt(
                        submission=submission,
                        reviewer=request.user,
                        review_note=note,
                        bank_check_confirmed=True,
                    )
                    self.message_user(request, 'رسید رد شد و دلیل بررسی ثبت شد.', messages.SUCCESS)
                elif action == 'retry_restock':
                    result = retry_manual_transfer_after_restock(
                        submission=submission,
                        reviewer=request.user,
                        review_note=note,
                        bank_check_confirmed=True,
                    )
                    if result == 'approved':
                        self.message_user(request, 'پس از ثبت موجودی کافی، سفارش تکمیل و پرداخت تأیید شد.', messages.SUCCESS)
                    else:
                        self.message_user(request, 'موجودی هنوز کافی نیست؛ سفارش همچنان نیازمند رسیدگی است.', messages.WARNING)
                elif action == 'escalate_expired':
                    escalate_expired_rejected_receipt(
                        submission=submission,
                        reviewer=request.user,
                        review_note=note,
                        bank_check_confirmed=True,
                    )
                    self.message_user(request, 'پرونده برای بررسی دستی بانکی و کنترل موجودی ارجاع شد؛ هنوز پرداخت تأیید نشده است.', messages.WARNING)
                elif action == 'close_unpaid':
                    close_manual_transfer_as_unpaid(
                        submission=submission,
                        reviewer=request.user,
                        review_note=note,
                        bank_check_confirmed=True,
                    )
                    self.message_user(request, 'پس از ثبت بررسی گردش حساب، سفارش پرداخت‌نشده بسته و اقلام به سبد خرید بازگردانده شد.', messages.SUCCESS)
                elif action == 'record_refund':
                    record_manual_transfer_refund(
                        submission=submission,
                        reviewer=request.user,
                        refund_note=note,
                        bank_check_confirmed=True,
                        refund_confirmed=True,
                    )
                    self.message_user(request, 'بازپرداخت انجام‌شده ثبت شد و سفارش لغو گردید.', messages.SUCCESS)
                else:
                    self.message_user(request, 'درخواست بررسی معتبر نیست.', messages.ERROR)
            except ManualTransferError as exc:
                self.message_user(request, str(exc), messages.ERROR)
            except DatabaseError:
                # SQLite may reject a simultaneous staff action with a lock error.
                # The transaction rolls back; staff can refresh and retry safely.
                self.message_user(request, 'عملیات هم‌زمان دیگری در حال ثبت است یا پایگاه‌داده موقتاً قفل شده است. وضعیت را تازه‌سازی و دوباره بررسی کنید.', messages.WARNING)
            return HttpResponseRedirect(reverse('admin:orders_transferreceiptsubmission_changelist'))

        context = {
            **self.admin_site.each_context(request),
            'title': f'بررسی رسید سفارش {submission.transfer.order.number}',
            'opts': self.model._meta,
            'original': submission,
            'submission': submission,
            'receipt_url': reverse('admin:orders_transferreceiptsubmission_receipt', args=[submission.pk]),
            'has_view_permission': self.has_view_permission(request, submission),
            'can_refund_manual_transfer': request.user.has_perm('orders.refund_manual_transfer'),
            'can_close_unpaid_after_escalation': (
                submission.status == TransferReceiptSubmission.Status.NEEDS_RESOLUTION
                and submission.transfer.status == ManualTransfer.Status.NEEDS_RESOLUTION
                and submission.transfer.audit_events.filter(
                    submission_id=submission.pk,
                    action=ManualTransferAuditEvent.Action.ESCALATED,
                ).exists()
            ),
            'audit_events': submission.transfer.audit_events.select_related('actor').all(),
        }
        return TemplateResponse(request, 'admin/orders/transferreceiptsubmission/review.html', context)

    def receipt_view(self, request, object_id):
        submission = self.get_object(request, object_id)
        if submission is None:
            raise Http404
        if not self.has_view_permission(request, submission):
            raise PermissionDenied
        if not submission.receipt:
            raise Http404
        try:
            file_handle = submission.receipt.storage.open(submission.receipt.name, 'rb')
        except (OSError, ValueError, SuspiciousFileOperation):
            raise Http404

        response = FileResponse(
            file_handle,
            content_type='image/jpeg',
            as_attachment=False,
            filename=f'payment-receipt-{submission.pk}.jpg',
        )
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cache-Control'] = 'private, no-store, max-age=0'
        response['Referrer-Policy'] = 'no-referrer'
        response['Content-Security-Policy'] = "default-src 'none'; sandbox"
        return response


@admin.register(ManualTransferAuditEvent)
class ManualTransferAuditEventAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'transfer', 'action', 'actor', 'submission')
    list_filter = ('action', 'created_at')
    search_fields = ('transfer__order__number', 'actor__phone', 'note')
    readonly_fields = ('transfer', 'submission', 'actor', 'action', 'note', 'metadata', 'created_at')

    def has_add_permission(self, request):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm('orders.view_manualtransferauditevent')

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
