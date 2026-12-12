import uuid
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone

from store.models import Cart, CartItem

from .models import (
    ManualTransfer,
    ManualTransferAccount,
    ManualTransferAuditEvent,
    Order,
    Payment,
    TransferReceiptSubmission,
)
from .services import CheckoutError, _decrement_stock, create_order_from_cart
from .signals import payment_succeeded


MAX_RECEIPT_ATTEMPTS = 5
OPEN_RECEIPT_STATUSES = (
    TransferReceiptSubmission.Status.PENDING,
    TransferReceiptSubmission.Status.LATE_SUBMITTED,
    TransferReceiptSubmission.Status.REVIEWING,
    TransferReceiptSubmission.Status.NEEDS_RESOLUTION,
)


class ManualTransferError(Exception):
    """A manual-transfer business rule stopped the requested operation."""


def _require_review_permission(reviewer):
    if (
        reviewer is None
        or not getattr(reviewer, 'is_authenticated', False)
        or not getattr(reviewer, 'is_active', False)
        or not getattr(reviewer, 'is_staff', False)
        or not reviewer.has_perm('orders.change_transferreceiptsubmission')
    ):
        raise ManualTransferError('حساب کاربری مجوز فعال ویرایش/بررسی رسیدهای کارت‌به‌کارت را ندارد.')


def _restore_order_items_to_cart(*, order, cart=None):
    """Merge immutable order lines into the owner's current cart."""
    if cart is None:
        cart, _ = Cart.objects.get_or_create(user=order.user)
    locked_cart = (
        Cart.objects.select_for_update()
        .filter(pk=cart.pk, user_id=order.user_id)
        .first()
    )
    if locked_cart is None:
        raise ManualTransferError('سبد خرید برای بازگرداندن اقلام سفارش معتبر نیست.')
    for order_item in order.items.select_related('variant').all():
        cart_item, created = CartItem.objects.get_or_create(
            cart=locked_cart,
            variant=order_item.variant,
            defaults={'quantity': order_item.quantity},
        )
        if not created:
            cart_item.quantity += order_item.quantity
            cart_item.save(update_fields=['quantity'])
    locked_cart.save(update_fields=['updated_at'])
    return locked_cart

def _audit(*, transfer, action, actor=None, submission=None, note='', metadata=None):
    ManualTransferAuditEvent.objects.create(
        transfer=transfer,
        submission=submission,
        actor=actor,
        action=action,
        note=(note or '').strip()[:500],
        metadata=metadata or {},
    )


@transaction.atomic
def start_manual_transfer(*, cart, address, checkout_token=None):
    if cart.user_id is None:
        raise ManualTransferError('برای پرداخت کارت‌به‌کارت ابتدا وارد حساب کاربری شوید.')
    if address.user_id != cart.user_id:
        raise ManualTransferError('نشانی انتخاب‌شده متعلق به این حساب کاربری نیست.')
    try:
        token = uuid.UUID(str(checkout_token)) if checkout_token else uuid.uuid4()
    except (ValueError, TypeError, AttributeError) as exc:
        raise ManualTransferError('درخواست شروع پرداخت معتبر نیست؛ صفحه را تازه‌سازی کنید.') from exc

    locked_cart = cart.__class__.objects.select_for_update().filter(pk=cart.pk, user_id=cart.user_id).first()
    if locked_cart is None or not locked_cart.items.exists():
        raise ManualTransferError('سبد خرید خالی است یا قبلاً برای آن سفارش ثبت شده است.')

    account = ManualTransferAccount.objects.select_for_update().filter(pk=1, is_active=True).first()
    if account is None:
        raise ManualTransferError('پرداخت کارت‌به‌کارت در حال حاضر فعال نیست.')
    try:
        account.full_clean()
    except ValidationError as exc:
        raise ManualTransferError('اطلاعات حساب مقصد هنوز کامل یا معتبر نیست. با پشتیبانی تماس بگیرید.') from exc

    try:
        order = create_order_from_cart(locked_cart, address)
    except CheckoutError as exc:
        raise ManualTransferError(str(exc)) from exc

    payment = Payment.objects.create(
        user=order.user,
        amount=order.total,
        status=Payment.Status.PENDING,
        gateway='manual_transfer',
        authority=uuid.uuid4().hex,
        redirect_url='',
        metadata={'order_id': order.pk, 'method': 'manual_transfer'},
    )
    order.payment = payment
    order.save(update_fields=['payment'])

    transfer = ManualTransfer.objects.create(
        checkout_token=token,
        order=order,
        payment=payment,
        bank_name=account.bank_name,
        account_holder=account.account_holder,
        card_number=account.card_number,
        iban=account.iban,
        instructions=account.instructions,
        status=ManualTransfer.Status.AWAITING_RECEIPT,
        expires_at=timezone.now() + timedelta(minutes=account.payment_window_minutes),
    )

    # The order owns immutable item/price snapshots. Deleting the cart prevents
    # a second checkout from reusing the same lines; cancellation restores them.
    locked_cart.delete()
    _audit(transfer=transfer, action=ManualTransferAuditEvent.Action.STARTED, actor=order.user)
    return order, transfer


def submit_manual_transfer_receipt(
    *, transfer, user, receipt, payer_name='', tracking_code='', allow_late=False,
):
    submission = TransferReceiptSubmission(transfer_id=transfer.pk)
    saved_name = None
    try:
        with transaction.atomic():
            locked_transfer = (
                ManualTransfer.objects.select_for_update()
                .select_related('order', 'payment')
                .get(pk=transfer.pk)
            )
            if locked_transfer.order.user_id != user.pk:
                raise ManualTransferError('به این سفارش دسترسی ندارید.')
            if locked_transfer.payment.status != Payment.Status.PENDING:
                raise ManualTransferError('وضعیت پرداخت این سفارش دیگر در انتظار پرداخت نیست.')
            if (
                locked_transfer.payment.gateway != 'manual_transfer'
                or locked_transfer.order.payment_id != locked_transfer.payment_id
                or locked_transfer.payment.user_id != locked_transfer.order.user_id
                or locked_transfer.payment.amount != locked_transfer.order.total
            ):
                raise ManualTransferError('ارتباط سفارش و پرداخت معتبر نیست؛ ارسال رسید متوقف شد.')
            if locked_transfer.order.status != Order.Status.PENDING_PAYMENT:
                raise ManualTransferError('وضعیت سفارش اجازهٔ ارسال رسید جدید را نمی‌دهد.')

            now = timezone.now()
            is_late = now >= locked_transfer.expires_at or locked_transfer.status == ManualTransfer.Status.EXPIRED
            if is_late and not allow_late:
                raise ManualTransferError('مهلت پرداخت پایان یافته است. اگر پیش از پایان مهلت واریز کرده‌اید، مدرک را برای رسیدگی دستی ارسال کنید.')
            if not is_late and locked_transfer.status != ManualTransfer.Status.AWAITING_RECEIPT:
                raise ManualTransferError('در حال حاضر امکان ارسال رسید برای این سفارش وجود ندارد.')
            if is_late and locked_transfer.status not in (ManualTransfer.Status.EXPIRED, ManualTransfer.Status.AWAITING_RECEIPT):
                raise ManualTransferError('وضعیت پرداخت اجازهٔ ثبت مدرک دیرهنگام را نمی‌دهد.')

            attempts = locked_transfer.receipt_submissions.count()
            recent_attempts = ManualTransferAuditEvent.objects.filter(
                actor=user,
                action__in=(
                    ManualTransferAuditEvent.Action.RECEIPT_SUBMITTED,
                    ManualTransferAuditEvent.Action.LATE_RECEIPT_SUBMITTED,
                    ManualTransferAuditEvent.Action.RECEIPT_UPLOAD_INVALID,
                ),
                created_at__gte=now - timedelta(hours=1),
            ).count()
            if recent_attempts >= 10:
                raise ManualTransferError('تعداد ارسال رسید در یک ساعت اخیر بیش از حد مجاز است. کمی بعد دوباره تلاش کنید.')
            if attempts >= MAX_RECEIPT_ATTEMPTS:
                raise ManualTransferError('حداکثر تعداد دفعات ارسال رسید برای این سفارش استفاده شده است. با پشتیبانی تماس بگیرید.')
            if locked_transfer.receipt_submissions.filter(status__in=OPEN_RECEIPT_STATUSES).exists():
                raise ManualTransferError('یک رسید برای این سفارش در انتظار بررسی است.')

            submission = TransferReceiptSubmission(
                transfer=locked_transfer,
                receipt=receipt,
                payer_name=(payer_name or '').strip(),
                tracking_code=(tracking_code or '').strip(),
                status=(
                    TransferReceiptSubmission.Status.LATE_SUBMITTED
                    if is_late else TransferReceiptSubmission.Status.PENDING
                ),
            )
            submission.save()
            saved_name = submission.receipt.name
            locked_transfer.status = (
                ManualTransfer.Status.NEEDS_RESOLUTION if is_late
                else ManualTransfer.Status.RECEIPT_SUBMITTED
            )
            locked_transfer.save(update_fields=['status'])
            _audit(
                transfer=locked_transfer,
                submission=submission,
                actor=user,
                action=(
                    ManualTransferAuditEvent.Action.LATE_RECEIPT_SUBMITTED
                    if is_late else ManualTransferAuditEvent.Action.RECEIPT_SUBMITTED
                ),
                metadata={'attempt': attempts + 1},
            )
    except IntegrityError as exc:
        orphaned_name = saved_name or getattr(submission.receipt, 'name', None)
        if orphaned_name:
            submission.receipt.storage.delete(orphaned_name)
        raise ManualTransferError('یک مدرک دیگر هم‌زمان ثبت شده است؛ صفحه را تازه‌سازی کنید.') from exc
    except DatabaseError as exc:
        orphaned_name = saved_name or getattr(submission.receipt, 'name', None)
        if orphaned_name:
            submission.receipt.storage.delete(orphaned_name)
        raise ManualTransferError('ذخیرهٔ رسید به‌دلیل خطای پایگاه‌داده انجام نشد؛ کمی بعد دوباره تلاش کنید.') from exc
    except Exception:
        orphaned_name = saved_name or getattr(submission.receipt, 'name', None)
        if orphaned_name:
            submission.receipt.storage.delete(orphaned_name)
        raise
    return submission


@transaction.atomic
def approve_manual_transfer_receipt(*, submission, reviewer, review_note='', bank_check_confirmed=False):
    _require_review_permission(reviewer)
    if bank_check_confirmed is not True:
        raise ManualTransferError('تأیید بررسی گردش حساب بانکی الزامی است.')
    original_status = TransferReceiptSubmission.objects.filter(pk=submission.pk).values_list('status', flat=True).first()
    if original_status not in (TransferReceiptSubmission.Status.PENDING, TransferReceiptSubmission.Status.LATE_SUBMITTED):
        original_status = None
    claimed = bool(original_status) and TransferReceiptSubmission.objects.filter(
        pk=submission.pk, status=original_status,
    ).update(status=TransferReceiptSubmission.Status.REVIEWING)
    locked_submission = (
        TransferReceiptSubmission.objects.select_for_update()
        .select_related('transfer__order', 'transfer__payment')
        .get(pk=submission.pk)
    )
    transfer, order, payment = locked_submission.transfer, locked_submission.transfer.order, locked_submission.transfer.payment

    if not claimed:
        if (
            locked_submission.status == TransferReceiptSubmission.Status.APPROVED
            and transfer.status == ManualTransfer.Status.APPROVED
            and payment.status == Payment.Status.SUCCEEDED
            and order.status == Order.Status.PAID
        ):
            return 'already_approved'
        raise ManualTransferError('این رسید دیگر در وضعیت قابل تأیید نیست.')

    if locked_submission.status != TransferReceiptSubmission.Status.REVIEWING:
        raise ManualTransferError('وضعیت رسید در زمان بررسی تغییر کرده است.')
    if original_status == TransferReceiptSubmission.Status.LATE_SUBMITTED and len((review_note or '').strip()) < 5:
        raise ManualTransferError('برای تأیید رسید دیرهنگام، یادداشت بررسی حداقل ۵ نویسه الزامی است.')
    # Preserve the state observed before the conditional claim. A late receipt
    # is intentionally routed to manual resolution, never auto-approved.
    expected_transfer_status = (
        ManualTransfer.Status.NEEDS_RESOLUTION
        if original_status == TransferReceiptSubmission.Status.LATE_SUBMITTED
        else ManualTransfer.Status.RECEIPT_SUBMITTED
    )
    if transfer.status != expected_transfer_status:
        raise ManualTransferError('وضعیت پرداخت با وضعیت رسید هم‌خوانی ندارد.')
    if payment.gateway != 'manual_transfer' or payment.status != Payment.Status.PENDING:
        raise ManualTransferError('تراکنش کارت‌به‌کارت معتبر یا در انتظار تأیید نیست.')
    if order.payment_id != payment.pk or payment.user_id != order.user_id or payment.amount != order.total:
        raise ManualTransferError('ارتباط سفارش و پرداخت معتبر نیست؛ تأیید متوقف شد.')
    if order.status != Order.Status.PENDING_PAYMENT:
        raise ManualTransferError('سفارش در وضعیت قابل پرداخت قرار ندارد.')

    try:
        with transaction.atomic():
            _decrement_stock(order)
    except CheckoutError as exc:
        now = timezone.now()
        locked_submission.status = TransferReceiptSubmission.Status.NEEDS_RESOLUTION
        locked_submission.reviewer = reviewer
        locked_submission.reviewed_at = now
        locked_submission.review_note = f'موجودی برای تکمیل سفارش کافی نیست: {exc}'[:500]
        locked_submission.save(update_fields=['status', 'reviewer', 'reviewed_at', 'review_note'])
        transfer.status = ManualTransfer.Status.NEEDS_RESOLUTION
        transfer.save(update_fields=['status'])
        _audit(transfer=transfer, submission=locked_submission, actor=reviewer,
               action=ManualTransferAuditEvent.Action.NEEDS_RESOLUTION, note=locked_submission.review_note)
        return 'needs_resolution'

    return _finalize_manual_transfer_payment(
        locked_submission=locked_submission,
        reviewer=reviewer,
        review_note=review_note,
        audit_action=ManualTransferAuditEvent.Action.APPROVED,
    )


def _finalize_manual_transfer_payment(*, locked_submission, reviewer, review_note='', audit_action=None):
    transfer, order, payment = locked_submission.transfer, locked_submission.transfer.order, locked_submission.transfer.payment
    now = timezone.now()

    locked_submission.status = TransferReceiptSubmission.Status.APPROVED
    locked_submission.reviewer = reviewer
    locked_submission.reviewed_at = now
    locked_submission.review_note = (review_note or '').strip()[:500]
    locked_submission.save(update_fields=['status', 'reviewer', 'reviewed_at', 'review_note'])

    transfer.status = ManualTransfer.Status.APPROVED
    transfer.save(update_fields=['status'])

    payment.status = Payment.Status.SUCCEEDED
    payment.ref_id = f'MTR-{locked_submission.pk:08d}'
    payment.raw_response = {
        'method': 'manual_transfer',
        'approved_receipt_id': locked_submission.pk,
        'reviewed_by_id': reviewer.pk,
    }
    payment.verified_at = now
    payment.save(update_fields=['status', 'ref_id', 'raw_response', 'verified_at'])

    order.status = Order.Status.PAID
    order.paid_at = now
    order.save(update_fields=['status', 'paid_at'])

    _audit(transfer=transfer, submission=locked_submission, actor=reviewer,
           action=audit_action or ManualTransferAuditEvent.Action.APPROVED, note=review_note)
    payment_succeeded.send(sender=Payment, payment=payment)
    return 'approved'


@transaction.atomic
def retry_manual_transfer_after_restock(*, submission, reviewer, review_note='', bank_check_confirmed=False):
    _require_review_permission(reviewer)
    if bank_check_confirmed is not True:
        raise ManualTransferError('تأیید مجدد گردش حساب بانکی و موجودی الزامی است.')
    note = (review_note or '').strip()
    if len(note) < 5:
        raise ManualTransferError('برای تلاش دوباره، توضیح مدیر حداقل ۵ نویسه باشد.')

    claimed = TransferReceiptSubmission.objects.filter(
        pk=submission.pk,
        status=TransferReceiptSubmission.Status.NEEDS_RESOLUTION,
    ).update(status=TransferReceiptSubmission.Status.REVIEWING)
    if not claimed:
        raise ManualTransferError('این پرونده در وضعیت قابل تلاش مجدد نیست.')

    locked_submission = (
        TransferReceiptSubmission.objects.select_for_update()
        .select_related('transfer__order', 'transfer__payment')
        .get(pk=submission.pk)
    )
    transfer, order, payment = locked_submission.transfer, locked_submission.transfer.order, locked_submission.transfer.payment
    if (
        transfer.status != ManualTransfer.Status.NEEDS_RESOLUTION
        or payment.gateway != 'manual_transfer'
        or payment.status != Payment.Status.PENDING
        or order.status != Order.Status.PENDING_PAYMENT
        or order.payment_id != payment.pk
        or payment.user_id != order.user_id
        or payment.amount != order.total
    ):
        raise ManualTransferError('وضعیت سفارش یا پرداخت اجازهٔ تلاش مجدد را نمی‌دهد.')

    try:
        with transaction.atomic():
            _decrement_stock(order)
    except CheckoutError as exc:
        now = timezone.now()
        locked_submission.status = TransferReceiptSubmission.Status.NEEDS_RESOLUTION
        locked_submission.reviewer = reviewer
        locked_submission.reviewed_at = now
        locked_submission.review_note = f'موجودی همچنان کافی نیست: {exc}'[:500]
        locked_submission.save(update_fields=['status', 'reviewer', 'reviewed_at', 'review_note'])
        _audit(transfer=transfer, submission=locked_submission, actor=reviewer,
               action=ManualTransferAuditEvent.Action.NEEDS_RESOLUTION, note=locked_submission.review_note)
        return 'needs_resolution'

    return _finalize_manual_transfer_payment(
        locked_submission=locked_submission,
        reviewer=reviewer,
        review_note=note,
        audit_action=ManualTransferAuditEvent.Action.RESTOCK_APPROVED,
    )


@transaction.atomic
def record_manual_transfer_refund(
    *, submission, reviewer, refund_note, bank_check_confirmed=False, refund_confirmed=False,
):
    _require_review_permission(reviewer)
    if bank_check_confirmed is not True:
        raise ManualTransferError('پیش از ثبت بازپرداخت، دریافت اولیهٔ وجه باید در گردش حساب مقصد تأیید شود.')
    if refund_confirmed is not True:
        raise ManualTransferError('تأیید انجام واقعی بازپرداخت الزامی است.')
    if not reviewer.has_perm('orders.refund_manual_transfer'):
        raise ManualTransferError('حساب کاربری شما مجوز مستقل ثبت بازپرداخت را ندارد.')
    note = (refund_note or '').strip()
    if len(note) < 5:
        raise ManualTransferError('برای ثبت بازپرداخت، شماره پیگیری یا توضیح معتبر وارد کنید.')

    claimed = TransferReceiptSubmission.objects.filter(
        pk=submission.pk,
        status=TransferReceiptSubmission.Status.NEEDS_RESOLUTION,
    ).update(status=TransferReceiptSubmission.Status.REVIEWING)
    if not claimed:
        raise ManualTransferError('این پرونده در وضعیت قابل ثبت بازپرداخت نیست.')

    locked_submission = (
        TransferReceiptSubmission.objects.select_for_update()
        .select_related('transfer__order', 'transfer__payment')
        .get(pk=submission.pk)
    )
    transfer, order, payment = locked_submission.transfer, locked_submission.transfer.order, locked_submission.transfer.payment
    if (
        transfer.status != ManualTransfer.Status.NEEDS_RESOLUTION
        or payment.gateway != 'manual_transfer'
        or payment.status != Payment.Status.PENDING
        or order.status != Order.Status.PENDING_PAYMENT
        or order.payment_id != payment.pk
        or payment.user_id != order.user_id
        or payment.amount != order.total
    ):
        raise ManualTransferError('وضعیت سفارش یا پرداخت اجازهٔ ثبت بازپرداخت را نمی‌دهد.')

    # The customer has no successful purchase after a refund. Restore the
    # immutable order lines to their current cart without overwriting newer
    # quantities; normal cart/checkout validation will re-check stock.
    _restore_order_items_to_cart(order=order)

    now = timezone.now()
    locked_submission.status = TransferReceiptSubmission.Status.REFUNDED
    locked_submission.reviewer = reviewer
    locked_submission.reviewed_at = now
    locked_submission.review_note = f'بازپرداخت انجام‌شده توسط مدیر ثبت شد: {note}'[:500]
    locked_submission.save(update_fields=['status', 'reviewer', 'reviewed_at', 'review_note'])

    transfer.status = ManualTransfer.Status.REFUNDED
    transfer.save(update_fields=['status'])

    payment.status = Payment.Status.REFUNDED
    payment.raw_response = {
        'method': 'manual_transfer',
        'refund_recorded_by_staff': True,
        'refund_note': note[:300],
        'reviewed_by_id': reviewer.pk,
    }
    payment.refunded_at = now
    payment.save(update_fields=['status', 'raw_response', 'refunded_at'])

    order.status = Order.Status.CANCELLED
    order.save(update_fields=['status'])
    _audit(
        transfer=transfer,
        submission=locked_submission,
        actor=reviewer,
        action=ManualTransferAuditEvent.Action.REFUNDED,
        note=note,
        metadata={'bank_received_confirmed': True, 'refund_actual_confirmed': True},
    )
    return 'refunded'


@transaction.atomic
def reject_manual_transfer_receipt(*, submission, reviewer, review_note, bank_check_confirmed=False):
    _require_review_permission(reviewer)
    if bank_check_confirmed is not True:
        raise ManualTransferError('پیش از رد رسید، بررسی گردش حساب مقصد و نبود واریز متناظر را تأیید کنید.')
    note = (review_note or '').strip()
    if len(note) < 5:
        raise ManualTransferError('برای رد رسید، دلیل بررسی را حداقل در ۵ نویسه وارد کنید.')

    original_status = TransferReceiptSubmission.objects.filter(pk=submission.pk).values_list('status', flat=True).first()
    if original_status not in (
        TransferReceiptSubmission.Status.PENDING,
        TransferReceiptSubmission.Status.LATE_SUBMITTED,
        TransferReceiptSubmission.Status.NEEDS_RESOLUTION,
    ):
        original_status = None
    claimed = bool(original_status) and TransferReceiptSubmission.objects.filter(
        pk=submission.pk, status=original_status,
    ).update(status=TransferReceiptSubmission.Status.REVIEWING)
    if not claimed:
        raise ManualTransferError('این رسید دیگر در وضعیت قابل رد نیست.')
    locked_submission = (
        TransferReceiptSubmission.objects.select_for_update()
        .select_related('transfer__order', 'transfer__payment')
        .get(pk=submission.pk)
    )
    transfer = locked_submission.transfer
    if locked_submission.status != TransferReceiptSubmission.Status.REVIEWING:
        raise ManualTransferError('وضعیت رسید در زمان بررسی تغییر کرده است.')
    is_late_submission = locked_submission.is_late
    expected_transfer_statuses = (
        (ManualTransfer.Status.NEEDS_RESOLUTION,)
        if is_late_submission
        else (ManualTransfer.Status.RECEIPT_SUBMITTED,)
    )
    if transfer.status not in expected_transfer_statuses:
        raise ManualTransferError('وضعیت پرداخت با وضعیت رسید هم‌خوانی ندارد.')
    if (
        transfer.payment.gateway != 'manual_transfer'
        or transfer.payment.status != Payment.Status.PENDING
        or transfer.order.status != Order.Status.PENDING_PAYMENT
        or transfer.order.payment_id != transfer.payment_id
        or transfer.payment.user_id != transfer.order.user_id
        or transfer.payment.amount != transfer.order.total
    ):
        raise ManualTransferError('وضعیت سفارش یا پرداخت اجازهٔ رد این رسید را نمی‌دهد.')

    now = timezone.now()
    locked_submission.status = TransferReceiptSubmission.Status.REJECTED
    locked_submission.reviewer = reviewer
    locked_submission.reviewed_at = now
    locked_submission.review_note = note[:500]
    locked_submission.save(update_fields=['status', 'reviewer', 'reviewed_at', 'review_note'])

    transfer.status = ManualTransfer.Status.EXPIRED if now >= transfer.expires_at else ManualTransfer.Status.AWAITING_RECEIPT
    transfer.save(update_fields=['status'])
    _audit(transfer=transfer, submission=locked_submission, actor=reviewer,
           action=ManualTransferAuditEvent.Action.REJECTED, note=note)
    return 'rejected'


@transaction.atomic
def escalate_expired_rejected_receipt(*, submission, reviewer, review_note, bank_check_confirmed=False):
    _require_review_permission(reviewer)
    if bank_check_confirmed is not True:
        raise ManualTransferError('تأیید بررسی اطلاعات بانکی برای ارجاع الزامی است.')
    note = (review_note or '').strip()
    if len(note) < 5:
        raise ManualTransferError('برای ارجاع به بررسی دستی، توضیح مدیر حداقل ۵ نویسه باشد.')

    claimed = TransferReceiptSubmission.objects.filter(
        pk=submission.pk,
        status=TransferReceiptSubmission.Status.REJECTED,
    ).update(status=TransferReceiptSubmission.Status.REVIEWING)
    if not claimed:
        raise ManualTransferError('این رسید در وضعیت قابل ارجاع به بررسی دستی نیست.')

    locked_submission = (
        TransferReceiptSubmission.objects.select_for_update()
        .select_related('transfer__order', 'transfer__payment')
        .get(pk=submission.pk)
    )
    transfer, order, payment = locked_submission.transfer, locked_submission.transfer.order, locked_submission.transfer.payment
    if (
        locked_submission.status != TransferReceiptSubmission.Status.REVIEWING
        or transfer.status != ManualTransfer.Status.EXPIRED
        or timezone.now() < transfer.expires_at
        or payment.gateway != 'manual_transfer'
        or payment.status != Payment.Status.PENDING
        or order.status != Order.Status.PENDING_PAYMENT
        or order.payment_id != payment.pk
        or payment.user_id != order.user_id
        or payment.amount != order.total
    ):
        raise ManualTransferError('وضعیت سفارش یا پرداخت اجازهٔ ارجاع به بررسی دستی را نمی‌دهد.')

    now = timezone.now()
    locked_submission.status = TransferReceiptSubmission.Status.NEEDS_RESOLUTION
    locked_submission.reviewer = reviewer
    locked_submission.reviewed_at = now
    locked_submission.review_note = f'ارجاع به بررسی دستی: {note}'[:500]
    locked_submission.save(update_fields=['status', 'reviewer', 'reviewed_at', 'review_note'])
    transfer.status = ManualTransfer.Status.NEEDS_RESOLUTION
    transfer.save(update_fields=['status'])
    _audit(transfer=transfer, submission=locked_submission, actor=reviewer,
           action=ManualTransferAuditEvent.Action.ESCALATED, note=note)
    return 'needs_resolution'


@transaction.atomic
def close_manual_transfer_as_unpaid(*, submission, reviewer, review_note, bank_check_confirmed=False):
    """Close an expired rejected/escalated receipt only after staff verifies no funds arrived."""
    _require_review_permission(reviewer)
    if bank_check_confirmed is not True:
        raise ManualTransferError('تأیید بررسی گردش حساب مقصد و نبود واریز الزامی است.')
    note = (review_note or '').strip()
    if len(note) < 5:
        raise ManualTransferError('برای بستن سفارش، دلیل بررسی حداقل ۵ نویسه الزامی است.')

    original_status = TransferReceiptSubmission.objects.filter(pk=submission.pk).values_list('status', flat=True).first()
    if original_status not in (
        TransferReceiptSubmission.Status.REJECTED,
        TransferReceiptSubmission.Status.NEEDS_RESOLUTION,
    ):
        original_status = None
    claimed = bool(original_status) and TransferReceiptSubmission.objects.filter(
        pk=submission.pk, status=original_status,
    ).update(status=TransferReceiptSubmission.Status.REVIEWING)
    if not claimed:
        raise ManualTransferError('این رسید در وضعیت قابل بستن به‌عنوان پرداخت‌نشده نیست.')

    locked_submission = (
        TransferReceiptSubmission.objects.select_for_update()
        .select_related('transfer__order', 'transfer__payment')
        .get(pk=submission.pk)
    )
    transfer, order, payment = locked_submission.transfer, locked_submission.transfer.order, locked_submission.transfer.payment
    latest_submission_id = transfer.receipt_submissions.order_by('-submitted_at', '-pk').values_list('pk', flat=True).first()
    was_escalated = transfer.audit_events.filter(
        submission_id=locked_submission.pk,
        action=ManualTransferAuditEvent.Action.ESCALATED,
    ).exists()
    allowed_workflow = (
        original_status == TransferReceiptSubmission.Status.REJECTED
        and transfer.status == ManualTransfer.Status.EXPIRED
    ) or (
        original_status == TransferReceiptSubmission.Status.NEEDS_RESOLUTION
        and transfer.status == ManualTransfer.Status.NEEDS_RESOLUTION
        and was_escalated
    )
    if (
        locked_submission.status != TransferReceiptSubmission.Status.REVIEWING
        or latest_submission_id != locked_submission.pk
        or not allowed_workflow
        or timezone.now() < transfer.expires_at
        or payment.gateway != 'manual_transfer'
        or payment.status != Payment.Status.PENDING
        or order.status != Order.Status.PENDING_PAYMENT
        or order.payment_id != payment.pk
        or payment.user_id != order.user_id
        or payment.amount != order.total
        or transfer.payment_id != payment.pk
    ):
        raise ManualTransferError('وضعیت سفارش یا پرداخت اجازهٔ بستن به‌عنوان پرداخت‌نشده را نمی‌دهد.')

    _restore_order_items_to_cart(order=order)
    now = timezone.now()
    locked_submission.status = TransferReceiptSubmission.Status.CLOSED_UNPAID
    locked_submission.reviewer = reviewer
    locked_submission.reviewed_at = now
    locked_submission.review_note = f'سفارش پس از بررسی گردش حساب به‌عنوان پرداخت‌نشده بسته شد: {note}'[:500]
    locked_submission.save(update_fields=['status', 'reviewer', 'reviewed_at', 'review_note'])

    transfer.status = ManualTransfer.Status.CANCELLED
    transfer.save(update_fields=['status'])
    payment.status = Payment.Status.CANCELLED
    payment.raw_response = {
        'method': 'manual_transfer',
        'closed_as_unpaid_by_staff': True,
        'reviewed_by_id': reviewer.pk,
        'review_note': note[:300],
    }
    payment.save(update_fields=['status', 'raw_response'])
    order.status = Order.Status.CANCELLED
    order.save(update_fields=['status'])
    _audit(
        transfer=transfer,
        submission=locked_submission,
        actor=reviewer,
        action=ManualTransferAuditEvent.Action.CLOSED_UNPAID,
        note=note,
    )
    return 'closed_unpaid'


@transaction.atomic
def cancel_manual_transfer(*, transfer, user, cart):
    locked_transfer = (
        ManualTransfer.objects.select_for_update()
        .select_related('order', 'payment')
        .get(pk=transfer.pk)
    )
    if locked_transfer.order.user_id != user.pk:
        raise ManualTransferError('به این سفارش دسترسی ندارید.')
    if cart is None or cart.user_id != user.pk:
        raise ManualTransferError('سبد خرید کاربر برای بازگرداندن اقلام معتبر نیست.')
    if locked_transfer.status not in (ManualTransfer.Status.AWAITING_RECEIPT, ManualTransfer.Status.EXPIRED):
        raise ManualTransferError('این پرداخت در وضعیت قابل لغو قرار ندارد.')
    if locked_transfer.receipt_submissions.exists():
        raise ManualTransferError('پس از ارسال رسید، لغو مستقیم ممکن نیست؛ سفارش باید توسط پشتیبانی بررسی شود.')
    if (
        locked_transfer.payment.gateway != 'manual_transfer'
        or locked_transfer.order.payment_id != locked_transfer.payment_id
        or locked_transfer.payment.user_id != locked_transfer.order.user_id
        or locked_transfer.payment.amount != locked_transfer.order.total
        or locked_transfer.payment.status != Payment.Status.PENDING
    ):
        raise ManualTransferError('وضعیت یا ارتباط پرداخت اجازهٔ لغو نمی‌دهد.')
    if locked_transfer.order.status != Order.Status.PENDING_PAYMENT:
        raise ManualTransferError('وضعیت سفارش اجازهٔ لغو نمی‌دهد.')

    # Restore snapshot lines without overwriting quantities added later.
    _restore_order_items_to_cart(order=locked_transfer.order, cart=cart)

    locked_transfer.status = ManualTransfer.Status.CANCELLED
    locked_transfer.save(update_fields=['status'])
    locked_transfer.payment.status = Payment.Status.CANCELLED
    locked_transfer.payment.raw_response = {'method': 'manual_transfer', 'cancelled_by_customer': True}
    locked_transfer.payment.save(update_fields=['status', 'raw_response'])
    locked_transfer.order.status = Order.Status.CANCELLED
    locked_transfer.order.save(update_fields=['status'])
    _audit(transfer=locked_transfer, actor=user, action=ManualTransferAuditEvent.Action.CANCELLED,
           note='لغو توسط مشتری؛ اقلام سفارش به سبد خرید بازگردانده شد.')
    return locked_transfer
