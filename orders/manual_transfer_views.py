import math
import uuid
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import DatabaseError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .manual_transfer_forms import TransferReceiptForm
from .manual_transfer_services import (
    MAX_RECEIPT_ATTEMPTS,
    ManualTransferError,
    cancel_manual_transfer,
    start_manual_transfer,
    submit_manual_transfer_receipt,
)
from .models import ManualTransfer, ManualTransferAuditEvent, Order, TransferReceiptSubmission
from store.services import get_or_create_cart


@login_required
@require_POST
def start_manual_transfer_view(request):
    raw_token = request.POST.get('checkout_token', '')
    try:
        token = uuid.UUID(raw_token)
    except (ValueError, TypeError, AttributeError):
        messages.error(request, 'درخواست شروع پرداخت معتبر نیست؛ صفحه را تازه‌سازی کنید.')
        return redirect('orders:review')

    # Check replay before touching the cart or address session. The first
    # successful request clears those session keys, but a double-click must
    # still resolve to the already-created order.
    existing = ManualTransfer.objects.filter(
        checkout_token=token, order__user=request.user,
    ).select_related('order').first()
    if existing:
        return redirect('orders:manual_transfer', number=existing.order.number)
    if token.hex != str(request.session.get('manual_transfer_checkout_token', '')):
        messages.error(request, 'نشست پرداخت منقضی شده است؛ صفحه را تازه‌سازی کنید.')
        return redirect('orders:review')

    address_id = request.session.get('checkout_address_id')
    address = request.user.addresses.filter(pk=address_id).first() if address_id else None
    if address is None:
        messages.info(request, 'ابتدا نشانی ارسال را انتخاب یا ثبت کنید.')
        return redirect('orders:address')
    try:
        cart = get_or_create_cart(request)
        order, transfer = start_manual_transfer(cart=cart, address=address, checkout_token=token)
    except DatabaseError:
        existing = ManualTransfer.objects.filter(
            checkout_token=token, order__user=request.user,
        ).select_related('order').first()
        if existing:
            return redirect('orders:manual_transfer', number=existing.order.number)
        messages.error(request, 'ثبت سفارش هم‌زمان انجام نشد. صفحه را تازه‌سازی و دوباره بررسی کنید.')
        return redirect('orders:review')
    except ManualTransferError as exc:
        messages.error(request, str(exc))
        return redirect('orders:review')

    request.session.pop('shopping_cart_id', None)
    request.session.pop('checkout_address_id', None)
    request.session.pop('manual_transfer_checkout_token', None)
    return redirect('orders:manual_transfer', number=order.number)


@login_required
def manual_transfer_detail(request, number):
    transfer = get_object_or_404(
        ManualTransfer.objects.select_related('order', 'payment'),
        order__number=number,
        order__user=request.user,
    )

    now = timezone.now()
    if transfer.status == ManualTransfer.Status.AWAITING_RECEIPT and now >= transfer.expires_at:
        try:
            with transaction.atomic():
                changed = ManualTransfer.objects.filter(
                    pk=transfer.pk,
                    status=ManualTransfer.Status.AWAITING_RECEIPT,
                    expires_at__lte=now,
                ).update(status=ManualTransfer.Status.EXPIRED)
                if changed:
                    ManualTransferAuditEvent.objects.create(
                        transfer=transfer,
                        action=ManualTransferAuditEvent.Action.EXPIRED,
                        note='مهلت پرداخت بدون ارسال رسید پایان یافت.',
                    )
        except DatabaseError:
            # SQLite can briefly reject a concurrent write; do not turn a read
            # of the customer's payment page into an unhandled server error.
            messages.warning(request, 'به‌روزرسانی وضعیت مهلت پرداخت موقتاً انجام نشد. صفحه را دوباره تازه‌سازی کنید.')
        transfer.refresh_from_db()

    latest_submission = transfer.receipt_submissions.first()
    open_submission = transfer.receipt_submissions.filter(
        status__in=(
            TransferReceiptSubmission.Status.PENDING,
            TransferReceiptSubmission.Status.LATE_SUBMITTED,
            TransferReceiptSubmission.Status.REVIEWING,
            TransferReceiptSubmission.Status.NEEDS_RESOLUTION,
        ),
    ).exists()
    can_submit = (
        transfer.status == ManualTransfer.Status.AWAITING_RECEIPT
        and now < transfer.expires_at
        and transfer.payment.status == 'pending'
        and transfer.order.status == Order.Status.PENDING_PAYMENT
        and not open_submission
    )
    can_submit_late = (
        transfer.status == ManualTransfer.Status.EXPIRED
        and transfer.payment.status == 'pending'
        and transfer.order.status == Order.Status.PENDING_PAYMENT
        and not open_submission
    )
    receipt_attempts = transfer.receipt_submissions.count()
    can_submit = can_submit and receipt_attempts < MAX_RECEIPT_ATTEMPTS
    can_submit_late = can_submit_late and receipt_attempts < MAX_RECEIPT_ATTEMPTS
    can_cancel = (
        transfer.status in (ManualTransfer.Status.AWAITING_RECEIPT, ManualTransfer.Status.EXPIRED)
        and transfer.payment.status == 'pending'
        and transfer.order.status == Order.Status.PENDING_PAYMENT
        and not transfer.receipt_submissions.exists()
    )

    form = TransferReceiptForm()
    if request.method == 'POST':
        if not (can_submit or can_submit_late):
            messages.error(request, 'در حال حاضر امکان ارسال رسید برای این پرداخت وجود ندارد.')
            return redirect('orders:manual_transfer', number=number)
        recent_upload_attempts = ManualTransferAuditEvent.objects.filter(
            actor=request.user,
            action__in=(
                ManualTransferAuditEvent.Action.RECEIPT_SUBMITTED,
                ManualTransferAuditEvent.Action.LATE_RECEIPT_SUBMITTED,
                ManualTransferAuditEvent.Action.RECEIPT_UPLOAD_INVALID,
            ),
            created_at__gte=now - timedelta(hours=1),
        ).count()
        if recent_upload_attempts >= 10:
            messages.error(request, 'تعداد تلاش‌های بارگذاری رسید در یک ساعت اخیر بیش از حد مجاز است. کمی بعد دوباره تلاش کنید.')
            return redirect('orders:manual_transfer', number=number)

        form = TransferReceiptForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                submit_manual_transfer_receipt(
                    transfer=transfer,
                    user=request.user,
                    receipt=form.cleaned_data['receipt'],
                    payer_name=form.cleaned_data.get('payer_name', ''),
                    tracking_code=form.cleaned_data.get('tracking_code', ''),
                    allow_late=can_submit_late,
                )
            except ManualTransferError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(request, 'رسید دریافت شد و پس از بررسی مدیر نتیجهٔ آن اعلام می‌شود.')
                return redirect('orders:manual_transfer', number=number)
        else:
            ManualTransferAuditEvent.objects.create(
                transfer=transfer,
                actor=request.user,
                action=ManualTransferAuditEvent.Action.RECEIPT_UPLOAD_INVALID,
                note='فایل یا اطلاعات ارسالی در اعتبارسنجی فرم رد شد.',
            )

    return render(request, 'orders/manual_transfer.html', {
        'order': transfer.order,
        'transfer': transfer,
        'form': form,
        'latest_submission': latest_submission,
        'can_submit': can_submit,
        'can_submit_late': can_submit_late,
        'can_cancel': can_cancel,
        'receipt_attempts': receipt_attempts,
        'receipt_attempts_remaining': max(0, MAX_RECEIPT_ATTEMPTS - receipt_attempts),
        # ceil prevents a 0-second render while the server still considers the
        # payment window open; the UI reloads once expiry is reached.
        'remaining_seconds': max(0, math.ceil((transfer.expires_at - now).total_seconds())),
        'server_now': now,
    })


@login_required
@require_POST
def cancel_manual_transfer_view(request, number):
    if request.POST.get('confirm_no_transfer') != 'yes':
        messages.error(request, 'برای لغو پرداخت باید تأیید کنید که هیچ وجهی واریز نکرده‌اید.')
        return redirect('orders:manual_transfer', number=number)
    transfer = get_object_or_404(
        ManualTransfer.objects.select_related('order', 'payment'),
        order__number=number,
        order__user=request.user,
    )
    try:
        cart = get_or_create_cart(request)
        cancel_manual_transfer(transfer=transfer, user=request.user, cart=cart)
    except ManualTransferError as exc:
        messages.error(request, str(exc))
    except DatabaseError:
        messages.warning(request, 'لغو پرداخت به‌دلیل هم‌زمانی درخواست‌ها انجام نشد. وضعیت سفارش را تازه‌سازی و دوباره بررسی کنید.')
    else:
        messages.success(request, 'پرداخت لغو شد و اقلام سفارش به سبد خرید شما بازگشت.')
    return redirect('orders:detail', number=number)
