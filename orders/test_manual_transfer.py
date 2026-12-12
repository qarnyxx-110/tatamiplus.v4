import io
import stat
import tempfile
from datetime import timedelta
from pathlib import Path
from decimal import Decimal
from unittest import mock

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import SuspiciousFileOperation, ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from store.models import Cart, CartItem, Category, Product, ProductVariant

from .manual_transfer_forms import TransferReceiptForm
from .manual_transfer_storage import PaymentReceiptStorage
from .manual_transfer_services import (
    ManualTransferError,
    approve_manual_transfer_receipt,
    cancel_manual_transfer,
    close_manual_transfer_as_unpaid,
    escalate_expired_rejected_receipt,
    reject_manual_transfer_receipt,
    record_manual_transfer_refund,
    retry_manual_transfer_after_restock,
)
from .manual_transfer_validators import normalize_card_number, normalize_iranian_iban
from .models import (
    Address,
    ManualTransfer,
    ManualTransferAccount,
    ManualTransferAuditEvent,
    Order,
    Payment,
    TransferReceiptSubmission,
)


def _valid_card_number():
    prefix = '603799123456789'
    for digit in '0123456789':
        candidate = prefix + digit
        try:
            normalize_card_number(candidate)
            return candidate
        except ValidationError:
            continue
    raise AssertionError('Could not generate a Luhn-valid test card number.')


def _valid_iban():
    body = '1234567890123456789012'
    check = 98 - (int(body + '182700') % 97)
    return f'IR{check:02d}{body}'


def _receipt_upload():
    output = io.BytesIO()
    Image.new('RGB', (32, 32), 'white').save(output, format='PNG')
    return SimpleUploadedFile('receipt.png', output.getvalue(), content_type='image/png')


@override_settings(SHIPPING_FLAT_RATE=Decimal('25000'))
class ManualTransferFlowTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='manual-shopper',
            password='Safe-Training-Password-914!',
        )
        self.category = Category.objects.create(name='لباس جودو', slug='judo-wear-manual')
        self.product = Product.objects.create(
            category=self.category,
            name='لباس آزمایشی',
            slug='manual-transfer-sample',
            is_active=True,
        )
        self.variant = ProductVariant.objects.create(
            product=self.product,
            sku='MANUAL-1',
            size='M',
            color='سفید',
            price=Decimal('1000'),
            stock_quantity=5,
        )
        self.address = Address.objects.create(
            user=self.user,
            province='تهران',
            city='تهران',
            full_address='خیابان آزمایشی، پلاک ۱',
            postal_code='1234567890',
        )
        self.account = ManualTransferAccount.objects.create(
            bank_name='بانک آزمایشی',
            account_holder='صاحب حساب آزمایشی',
            card_number=_valid_card_number(),
            iban=_valid_iban(),
            payment_window_minutes=240,
            is_active=True,
        )
        self.client.force_login(self.user)

    def create_cart(self, quantity=2):
        cart, _ = Cart.objects.get_or_create(user=self.user)
        CartItem.objects.create(cart=cart, variant=self.variant, quantity=quantity)
        return cart

    def start_transfer(self, quantity=2):
        self.create_cart(quantity)
        session = self.client.session
        session['checkout_address_id'] = self.address.pk
        session.save()
        review_response = self.client.get(reverse('orders:review'))
        token = review_response.context['manual_transfer_checkout_token']
        response = self.client.post(reverse('orders:manual_transfer_start'), {'checkout_token': token})
        order = Order.objects.get(user=self.user)
        transfer = ManualTransfer.objects.get(order=order)
        return response, order, transfer

    def make_pending_submission(self, transfer):
        transfer.status = ManualTransfer.Status.RECEIPT_SUBMITTED
        transfer.save(update_fields=['status'])
        return TransferReceiptSubmission.objects.create(
            transfer=transfer,
            receipt='test-receipts/receipt.jpg',
            status=TransferReceiptSubmission.Status.PENDING,
        )

    def test_manual_transfer_page_loads_external_interaction_asset(self):
        _, order, _ = self.start_transfer()
        response = self.client.get(reverse('orders:manual_transfer', kwargs={'number': order.number}))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '/static/js/manual-transfer.js?v=20261210-manual-transfer-preview-v1')
        self.assertNotContains(response, "const root = document.querySelector('.tp-manual-transfer-page')")

    def test_account_numbers_are_normalized_and_validated(self):
        valid_card = _valid_card_number()
        persian_card = valid_card.translate(str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹'))
        self.assertEqual(normalize_card_number(persian_card), valid_card)
        self.assertEqual(normalize_iranian_iban(_valid_iban()), _valid_iban())
        with self.assertRaises(ValidationError):
            normalize_card_number('1111111111111111')
        with self.assertRaises(ValidationError):
            normalize_card_number('0000000000000000')
        with self.assertRaises(ValidationError):
            normalize_iranian_iban('IR000000000000000000000000')

    def test_review_exposes_manual_transfer_only_when_account_is_active(self):
        self.create_cart()
        session = self.client.session
        session['checkout_address_id'] = self.address.pk
        session.save()

        response = self.client.get(reverse('orders:review'))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['manual_transfer_available'])
        self.assertContains(response, 'کارت‌به‌کارت')
        self.assertContains(response, 'name="checkout_token"')
        self.assertContains(response, response.context['manual_transfer_checkout_token'])

    def test_start_creates_pending_order_and_snapshot_without_decrementing_stock(self):
        response, order, transfer = self.start_transfer()

        self.assertEqual(response.status_code, 302)
        self.assertEqual(order.status, Order.Status.PENDING_PAYMENT)
        self.assertEqual(order.total, Decimal('27000.00'))
        self.assertEqual(order.payment.amount, order.total)
        self.assertEqual(order.payment.gateway, 'manual_transfer')
        self.assertEqual(order.payment.status, Payment.Status.PENDING)
        self.assertEqual(transfer.card_number, self.account.card_number)
        self.assertEqual(transfer.iban, self.account.iban)
        self.assertEqual(self.variant.stock_quantity, 5)
        self.assertFalse(Cart.objects.filter(user=self.user).exists())
        self.assertEqual(order.items.count(), 1)
        self.assertTrue(ManualTransferAuditEvent.objects.filter(transfer=transfer, action=ManualTransferAuditEvent.Action.STARTED).exists())

    def test_receipt_upload_does_not_confirm_payment_or_decrement_stock(self):
        _, order, transfer = self.start_transfer()
        storage = TransferReceiptSubmission._meta.get_field('receipt').storage

        with mock.patch.object(storage, 'save', return_value='private-test/receipt.jpg'):
            with mock.patch('orders.manual_transfer_services.payment_succeeded.send') as signal_send:
                response = self.client.post(
                    reverse('orders:manual_transfer', args=[order.number]),
                    {'receipt': _receipt_upload(), 'payer_name': 'واریزکننده آزمایشی'},
                )

        transfer.refresh_from_db()
        order.refresh_from_db()
        order.payment.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(transfer.status, ManualTransfer.Status.RECEIPT_SUBMITTED)
        self.assertEqual(order.status, Order.Status.PENDING_PAYMENT)
        self.assertEqual(order.payment.status, Payment.Status.PENDING)
        self.assertEqual(self.variant.stock_quantity, 5)
        self.assertEqual(TransferReceiptSubmission.objects.filter(transfer=transfer).count(), 1)
        signal_send.assert_not_called()

    @override_settings(DEBUG=True)
    def test_gateway_callback_and_mock_page_cannot_settle_manual_transfer(self):
        _, order, _ = self.start_transfer()

        callback = self.client.get(
            reverse('orders:callback'),
            {'Status': 'OK', 'Authority': order.payment.authority},
        )
        mock_page = self.client.get(reverse('orders:mock_gateway', args=[order.payment.authority]))

        order.refresh_from_db()
        order.payment.refresh_from_db()
        self.assertEqual(callback.status_code, 404)
        self.assertEqual(mock_page.status_code, 404)
        self.assertEqual(order.status, Order.Status.PENDING_PAYMENT)
        self.assertEqual(order.payment.status, Payment.Status.PENDING)

    def test_staff_approval_decrements_stock_and_is_idempotent(self):
        _, order, transfer = self.start_transfer()
        submission = self.make_pending_submission(transfer)
        staff = get_user_model().objects.create_superuser(
            phone='09120000991',
            password='Safe-Training-Password-914!',
        )

        with mock.patch('orders.manual_transfer_services.payment_succeeded.send') as signal_send:
            first = approve_manual_transfer_receipt(submission=submission, reviewer=staff, bank_check_confirmed=True)
            second = approve_manual_transfer_receipt(submission=submission, reviewer=staff, bank_check_confirmed=True)

        order.refresh_from_db()
        transfer.refresh_from_db()
        submission.refresh_from_db()
        order.payment.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(first, 'approved')
        self.assertEqual(second, 'already_approved')
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertEqual(order.payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(transfer.status, ManualTransfer.Status.APPROVED)
        self.assertEqual(submission.status, TransferReceiptSubmission.Status.APPROVED)
        self.assertEqual(self.variant.stock_quantity, 3)
        self.assertEqual(signal_send.call_count, 1)

    def test_stock_shortage_never_marks_manual_payment_paid(self):
        _, order, transfer = self.start_transfer()
        submission = self.make_pending_submission(transfer)
        staff = get_user_model().objects.create_superuser(
            phone='09120000992',
            password='Safe-Training-Password-914!',
        )
        ProductVariant.objects.filter(pk=self.variant.pk).update(stock_quantity=0)

        result = approve_manual_transfer_receipt(submission=submission, reviewer=staff, bank_check_confirmed=True)

        order.refresh_from_db()
        transfer.refresh_from_db()
        submission.refresh_from_db()
        order.payment.refresh_from_db()
        self.assertEqual(result, 'needs_resolution')
        self.assertEqual(order.status, Order.Status.PENDING_PAYMENT)
        self.assertEqual(order.payment.status, Payment.Status.PENDING)
        self.assertEqual(transfer.status, ManualTransfer.Status.NEEDS_RESOLUTION)
        self.assertEqual(submission.status, TransferReceiptSubmission.Status.NEEDS_RESOLUTION)

    def test_stock_restock_retry_completes_payment_once(self):
        _, order, transfer = self.start_transfer()
        submission = self.make_pending_submission(transfer)
        staff = get_user_model().objects.create_superuser(
            phone='09120000995',
            password='Safe-Training-Password-914!',
        )
        ProductVariant.objects.filter(pk=self.variant.pk).update(stock_quantity=0)
        result = approve_manual_transfer_receipt(submission=submission, reviewer=staff, bank_check_confirmed=True)
        self.assertEqual(result, 'needs_resolution')

        ProductVariant.objects.filter(pk=self.variant.pk).update(stock_quantity=5)
        with mock.patch('orders.manual_transfer_services.payment_succeeded.send') as signal_send:
            retry_result = retry_manual_transfer_after_restock(
                submission=submission,
                reviewer=staff,
                review_note='موجودی سفارش تأمین و کنترل شد.',
                bank_check_confirmed=True,
            )

        order.refresh_from_db()
        transfer.refresh_from_db()
        submission.refresh_from_db()
        order.payment.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(retry_result, 'approved')
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertEqual(order.payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(transfer.status, ManualTransfer.Status.APPROVED)
        self.assertEqual(submission.status, TransferReceiptSubmission.Status.APPROVED)
        self.assertEqual(self.variant.stock_quantity, 3)
        self.assertEqual(signal_send.call_count, 1)

    def test_refund_can_only_be_recorded_for_resolution_case(self):
        _, order, transfer = self.start_transfer()
        submission = self.make_pending_submission(transfer)
        staff = get_user_model().objects.create_superuser(
            phone='09120000996',
            password='Safe-Training-Password-914!',
        )
        ProductVariant.objects.filter(pk=self.variant.pk).update(stock_quantity=0)
        approve_manual_transfer_receipt(submission=submission, reviewer=staff, bank_check_confirmed=True)

        result = record_manual_transfer_refund(
            submission=submission,
            reviewer=staff,
            refund_note='رسید بانکی بازپرداخت: REF-12345',
            bank_check_confirmed=True,
            refund_confirmed=True,
        )

        order.refresh_from_db()
        transfer.refresh_from_db()
        submission.refresh_from_db()
        order.payment.refresh_from_db()
        self.assertEqual(result, 'refunded')
        self.assertEqual(transfer.status, ManualTransfer.Status.REFUNDED)
        self.assertEqual(submission.status, TransferReceiptSubmission.Status.REFUNDED)
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(order.payment.status, Payment.Status.REFUNDED)
        self.assertIsNotNone(order.payment.refunded_at)

    def test_rejected_receipt_keeps_history_and_reopens_upload_before_expiry(self):
        _, order, transfer = self.start_transfer()
        submission = self.make_pending_submission(transfer)
        staff = get_user_model().objects.create_superuser(
            phone='09120000993',
            password='Safe-Training-Password-914!',
        )

        result = reject_manual_transfer_receipt(
            submission=submission,
            reviewer=staff,
            review_note='تصویر رسید خوانا نیست.',
            bank_check_confirmed=True,
        )

        transfer.refresh_from_db()
        submission.refresh_from_db()
        self.assertEqual(result, 'rejected')
        self.assertEqual(transfer.status, ManualTransfer.Status.AWAITING_RECEIPT)
        self.assertEqual(submission.status, TransferReceiptSubmission.Status.REJECTED)
        self.assertEqual(transfer.receipt_submissions.count(), 1)
        self.assertEqual(order.payment.status, Payment.Status.PENDING)

    def test_expired_rejected_receipt_can_be_escalated_without_marking_payment_paid(self):
        _, order, transfer = self.start_transfer()
        submission = self.make_pending_submission(transfer)
        staff = get_user_model().objects.create_superuser(
            phone='09120000997',
            password='Safe-Training-Password-914!',
        )
        transfer.expires_at = timezone.now()
        transfer.save(update_fields=['expires_at'])
        reject_manual_transfer_receipt(
            submission=submission,
            reviewer=staff,
            review_note='رسید برای تطبیق بانکی کافی نیست.',
            bank_check_confirmed=True,
        )

        submission.refresh_from_db()
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, ManualTransfer.Status.EXPIRED)
        self.assertEqual(submission.status, TransferReceiptSubmission.Status.REJECTED)

        result = escalate_expired_rejected_receipt(
            submission=submission,
            reviewer=staff,
            review_note='در گردش حساب احتمال دریافت وجه دیده شد.',
            bank_check_confirmed=True,
        )
        order.refresh_from_db()
        order.payment.refresh_from_db()
        transfer.refresh_from_db()
        submission.refresh_from_db()
        self.assertEqual(result, 'needs_resolution')
        self.assertEqual(transfer.status, ManualTransfer.Status.NEEDS_RESOLUTION)
        self.assertEqual(submission.status, TransferReceiptSubmission.Status.NEEDS_RESOLUTION)
        self.assertEqual(order.status, Order.Status.PENDING_PAYMENT)
        self.assertEqual(order.payment.status, Payment.Status.PENDING)
        self.assertEqual(self.variant.stock_quantity, 5)

    def test_customer_can_cancel_only_before_any_receipt_is_submitted(self):
        _, order, transfer = self.start_transfer()
        cart, _ = Cart.objects.get_or_create(user=self.user)
        cancel_manual_transfer(transfer=transfer, user=self.user, cart=cart)
        order.refresh_from_db()
        order.payment.refresh_from_db()
        transfer.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(order.payment.status, Payment.Status.CANCELLED)
        self.assertEqual(transfer.status, ManualTransfer.Status.CANCELLED)
        cart.refresh_from_db()
        self.assertEqual(cart.items.get(variant=self.variant).quantity, 2)

    def test_customer_cannot_cancel_after_receipt_history_exists(self):
        _, order, transfer = self.start_transfer()
        submission = self.make_pending_submission(transfer)
        staff = get_user_model().objects.create_superuser(
            phone='09120000994',
            password='Safe-Training-Password-914!',
        )
        reject_manual_transfer_receipt(
            submission=submission,
            reviewer=staff,
            review_note='رسید ناقص است.',
            bank_check_confirmed=True,
        )
        transfer.refresh_from_db()

        with self.assertRaises(ManualTransferError):
            cart, _ = Cart.objects.get_or_create(user=self.user)
            cancel_manual_transfer(transfer=transfer, user=self.user, cart=cart)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING_PAYMENT)

    def test_another_user_cannot_view_transfer_page(self):
        _, order, _ = self.start_transfer()
        other = get_user_model().objects.create_user(
            username='other-manual-shopper',
            password='Safe-Training-Password-914!',
        )
        self.client.force_login(other)

        response = self.client.get(reverse('orders:manual_transfer', args=[order.number]))

        self.assertEqual(response.status_code, 404)

    def test_expired_transfer_blocks_new_receipt_submission(self):
        _, order, transfer = self.start_transfer()
        ManualTransfer.objects.filter(pk=transfer.pk).update(expires_at=timezone.now())

        response = self.client.get(reverse('orders:manual_transfer', args=[order.number]))

        transfer.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(transfer.status, ManualTransfer.Status.EXPIRED)
        self.assertContains(response, 'می‌توانید مدرک را برای بررسی دستی ثبت کنید')
        self.assertContains(response, 'ثبت مدرک واریز دیرهنگام')
        self.assertTrue(response.context['can_submit_late'])

    def test_receipt_form_rejects_non_image(self):
        form = TransferReceiptForm(data={}, files={
            'receipt': SimpleUploadedFile('receipt.txt', b'not an image', content_type='text/plain'),
        })
        self.assertFalse(form.is_valid())

    def test_receipt_form_rejects_oversized_sanitized_output(self):
        from .manual_transfer_forms import MAX_RECEIPT_BYTES

        def write_oversized_output(_image, output, *args, **kwargs):
            output.write(b'x' * (MAX_RECEIPT_BYTES + 1))

        receipt_upload = _receipt_upload()
        with mock.patch('orders.manual_transfer_forms.Image.Image.save', new=write_oversized_output):
            form = TransferReceiptForm(files={'receipt': receipt_upload})
            self.assertFalse(form.is_valid())
        self.assertIn('حجم تصویر پردازش‌شده', form.errors['receipt'][0])


    def test_duplicate_checkout_post_returns_existing_order(self):
        self.create_cart()
        session = self.client.session
        session['checkout_address_id'] = self.address.pk
        session.save()
        review = self.client.get(reverse('orders:review'))
        token = review.context['manual_transfer_checkout_token']
        first = self.client.post(reverse('orders:manual_transfer_start'), {'checkout_token': token})
        second = self.client.post(reverse('orders:manual_transfer_start'), {'checkout_token': token})
        self.assertEqual(first.status_code, 302)
        self.assertEqual(second.status_code, 302)
        self.assertEqual(Order.objects.filter(user=self.user).count(), 1)
        self.assertEqual(ManualTransfer.objects.filter(order__user=self.user).count(), 1)

    def test_late_receipt_is_routed_to_manual_review_without_settlement(self):
        _, order, transfer = self.start_transfer()
        ManualTransfer.objects.filter(pk=transfer.pk).update(
            expires_at=timezone.now(), status=ManualTransfer.Status.EXPIRED,
        )
        transfer.refresh_from_db()
        storage = TransferReceiptSubmission._meta.get_field('receipt').storage
        with mock.patch.object(storage, 'save', return_value='private-test/late-receipt.jpg'):
            response = self.client.post(
                reverse('orders:manual_transfer', args=[order.number]),
                {'receipt': _receipt_upload(), 'tracking_code': 'LATE-123'},
            )
        submission = TransferReceiptSubmission.objects.get(transfer=transfer)
        transfer.refresh_from_db()
        order.refresh_from_db()
        order.payment.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(submission.status, TransferReceiptSubmission.Status.LATE_SUBMITTED)
        self.assertTrue(submission.is_late)
        self.assertEqual(transfer.status, ManualTransfer.Status.NEEDS_RESOLUTION)
        self.assertEqual(order.status, Order.Status.PENDING_PAYMENT)
        self.assertEqual(order.payment.status, Payment.Status.PENDING)
        self.assertEqual(self.variant.stock_quantity, 5)

    def test_late_receipt_requires_staff_approval_before_stock_and_payment_change(self):
        _, order, transfer = self.start_transfer()
        transfer.status = ManualTransfer.Status.NEEDS_RESOLUTION
        transfer.expires_at = timezone.now()
        transfer.save(update_fields=['status', 'expires_at'])
        submission = TransferReceiptSubmission.objects.create(
            transfer=transfer, receipt='test-receipts/late.jpg',
            status=TransferReceiptSubmission.Status.LATE_SUBMITTED,
        )
        staff = get_user_model().objects.create_superuser(
            phone='09120000998', password='Safe-Training-Password-914!',
        )
        with mock.patch('orders.manual_transfer_services.payment_succeeded.send') as signal_send:
            result = approve_manual_transfer_receipt(
                submission=submission, reviewer=staff,
                review_note='تراکنش پیش از انقضا در حساب بانکی تطبیق داده شد.',
                bank_check_confirmed=True,
            )
        order.refresh_from_db()
        order.payment.refresh_from_db()
        transfer.refresh_from_db()
        submission.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(result, 'approved')
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertEqual(order.payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(transfer.status, ManualTransfer.Status.APPROVED)
        self.assertEqual(submission.status, TransferReceiptSubmission.Status.APPROVED)
        self.assertEqual(self.variant.stock_quantity, 3)
        signal_send.assert_called_once()

    def test_receipt_attempts_are_limited_per_order(self):
        _, order, transfer = self.start_transfer()
        for index in range(5):
            TransferReceiptSubmission.objects.create(
                transfer=transfer,
                receipt=f'test-receipts/{index}.jpg',
                status=TransferReceiptSubmission.Status.REJECTED,
            )
        transfer.status = ManualTransfer.Status.AWAITING_RECEIPT
        transfer.save(update_fields=['status'])
        response = self.client.get(reverse('orders:manual_transfer', args=[order.number]))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['can_submit'])
        self.assertContains(response, 'سقف مجاز ارسال رسید تکمیل شده')

    def test_refund_is_recorded_as_refunded_not_failed(self):
        _, order, transfer = self.start_transfer(quantity=1)
        submission = self.make_pending_submission(transfer)
        staff = get_user_model().objects.create_superuser(
            phone='09120000999', password='Safe-Training-Password-914!',
        )
        ProductVariant.objects.filter(pk=self.variant.pk).update(stock_quantity=0)
        approve_manual_transfer_receipt(submission=submission, reviewer=staff, bank_check_confirmed=True)
        with self.assertRaises(ManualTransferError):
            close_manual_transfer_as_unpaid(
                submission=submission,
                reviewer=staff,
                review_note='موجودی کافی نیست و وجه دریافت شده است.',
                bank_check_confirmed=True,
            )
        record_manual_transfer_refund(
            submission=submission, reviewer=staff,
            refund_note='شماره پیگیری بازپرداخت REFUND-98765', bank_check_confirmed=True, refund_confirmed=True,
        )
        order.payment.refresh_from_db()
        self.assertEqual(order.payment.status, Payment.Status.REFUNDED)
        self.assertIsNotNone(order.payment.refunded_at)
        restored_cart = Cart.objects.get(user=self.user)
        self.assertEqual(restored_cart.items.get(variant=self.variant).quantity, 1)
        self.assertTrue(ManualTransferAuditEvent.objects.filter(
            transfer=transfer, action=ManualTransferAuditEvent.Action.REFUNDED,
        ).exists())

    def test_refund_requires_confirmation_of_original_receipt_and_actual_refund(self):
        _, order, transfer = self.start_transfer()
        submission = self.make_pending_submission(transfer)
        staff = get_user_model().objects.create_superuser(
            phone='09120001003', password='Safe-Training-Password-914!',
        )
        ProductVariant.objects.filter(pk=self.variant.pk).update(stock_quantity=0)
        approve_manual_transfer_receipt(
            submission=submission, reviewer=staff, bank_check_confirmed=True,
        )

        with self.assertRaises(ManualTransferError):
            record_manual_transfer_refund(
                submission=submission, reviewer=staff,
                refund_note='شماره پیگیری بازپرداخت REFUND-123456',
                refund_confirmed=True,
            )
        with self.assertRaises(ManualTransferError):
            record_manual_transfer_refund(
                submission=submission, reviewer=staff,
                refund_note='شماره پیگیری بازپرداخت REFUND-123456',
                bank_check_confirmed=True, refund_confirmed=False,
            )
        order.payment.refresh_from_db()
        self.assertEqual(order.payment.status, Payment.Status.PENDING)

    def test_refund_requires_separate_permission(self):
        staff = get_user_model().objects.create_user(
            username='review-only-staff', password='Safe-Training-Password-914!', is_staff=True,
        )
        change_permission = Permission.objects.get(
            content_type__app_label='orders',
            codename='change_transferreceiptsubmission',
        )
        staff.user_permissions.add(change_permission)
        staff = get_user_model().objects.get(pk=staff.pk)
        _, order, transfer = self.start_transfer()
        submission = self.make_pending_submission(transfer)
        with self.assertRaises(ManualTransferError):
            record_manual_transfer_refund(
                submission=submission, reviewer=staff,
                refund_note='REFUND-TRACKING-12345', bank_check_confirmed=True, refund_confirmed=True,
            )
        order.payment.refresh_from_db()
        self.assertEqual(order.payment.status, Payment.Status.PENDING)

    def test_private_storage_writes_restrictive_permissions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            private_root = Path(temp_dir) / 'private'
            private_root.mkdir(mode=0o700)
            with override_settings(
                PRIVATE_UPLOAD_ROOT=str(private_root),
                MEDIA_ROOT=str(Path(temp_dir) / 'media'),
                STATIC_ROOT=str(Path(temp_dir) / 'static'),
            ):
                storage = PaymentReceiptStorage()
                saved_name = storage.save('2026/12/test.jpg', ContentFile(b'test-image-bytes'))
                saved_path = Path(storage.path(saved_name))
                self.assertEqual(stat.S_IMODE(saved_path.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(saved_path.parent.stat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE(saved_path.parent.parent.stat().st_mode), 0o700)

    def test_private_storage_rejects_symlinked_receipt_directories(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            private_root = Path(temp_dir) / 'private'
            private_root.mkdir(mode=0o700)
            receipt_root = private_root / 'payment_receipts'
            receipt_root.mkdir(mode=0o700)
            outside = Path(temp_dir) / 'outside'
            outside.mkdir()
            (receipt_root / '2026').symlink_to(outside, target_is_directory=True)
            with override_settings(
                PRIVATE_UPLOAD_ROOT=str(private_root),
                MEDIA_ROOT=str(Path(temp_dir) / 'media'),
                STATIC_ROOT=str(Path(temp_dir) / 'static'),
            ):
                storage = PaymentReceiptStorage()
                with self.assertRaises(SuspiciousFileOperation):
                    storage.save('2026/12/escape.jpg', ContentFile(b'test-image-bytes'))

    def test_private_receipt_storage_does_not_expose_urls(self):
        storage = TransferReceiptSubmission._meta.get_field('receipt').storage
        with self.assertRaises(ValueError):
            storage.url('some-receipt.jpg')

    def test_shop_online_pay_endpoint_is_fail_closed_for_direct_post(self):
        self.create_cart()
        session = self.client.session
        session['checkout_address_id'] = self.address.pk
        session.save()

        response = self.client.post(reverse('orders:pay'))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('orders:review'))
        self.assertFalse(Order.objects.filter(user=self.user).exists())
        self.assertFalse(Payment.objects.filter(user=self.user).exists())

    def test_cancel_endpoint_requires_explicit_no_transfer_confirmation(self):
        _, order, transfer = self.start_transfer()

        response = self.client.post(reverse('orders:manual_transfer_cancel', args=[order.number]))

        self.assertEqual(response.status_code, 302)
        order.refresh_from_db()
        transfer.refresh_from_db()
        order.payment.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING_PAYMENT)
        self.assertEqual(transfer.status, ManualTransfer.Status.AWAITING_RECEIPT)
        self.assertEqual(order.payment.status, Payment.Status.PENDING)

    def test_staff_must_have_django_add_permission_for_destination_account(self):
        ManualTransferAccount.objects.all().delete()
        staff = get_user_model().objects.create_user(
            username='account-config-staff',
            password='Safe-Training-Password-914!',
            is_staff=True,
        )
        request = RequestFactory().get('/admin/')
        request.user = staff
        model_admin = admin.site._registry[ManualTransferAccount]

        self.assertFalse(model_admin.has_add_permission(request))
        permission = Permission.objects.get(
            content_type__app_label='orders',
            codename='add_manualtransferaccount',
        )
        staff.user_permissions.add(permission)
        request.user = get_user_model().objects.get(pk=staff.pk)
        self.assertFalse(model_admin.has_add_permission(request))

        change_permission = Permission.objects.get(
            content_type__app_label='orders',
            codename='change_manualtransferaccount',
        )
        staff.user_permissions.add(change_permission)
        request.user = get_user_model().objects.get(pk=staff.pk)
        self.assertTrue(model_admin.has_add_permission(request))

    def test_late_receipt_can_be_rejected_after_stock_resolution_state(self):
        _, order, transfer = self.start_transfer()
        transfer.status = ManualTransfer.Status.NEEDS_RESOLUTION
        transfer.expires_at = timezone.now()
        transfer.save(update_fields=['status', 'expires_at'])
        submission = TransferReceiptSubmission.objects.create(
            transfer=transfer,
            receipt='test-receipts/late-needs-resolution.jpg',
            status=TransferReceiptSubmission.Status.NEEDS_RESOLUTION,
        )
        ManualTransferAuditEvent.objects.create(
            transfer=transfer,
            submission=submission,
            actor=self.user,
            action=ManualTransferAuditEvent.Action.LATE_RECEIPT_SUBMITTED,
        )
        staff = get_user_model().objects.create_superuser(
            phone='09120001001',
            password='Safe-Training-Password-914!',
        )

        result = reject_manual_transfer_receipt(
            submission=submission,
            reviewer=staff,
            review_note='در گردش حساب واریز متناظر مشاهده نشد.',
            bank_check_confirmed=True,
        )

        submission.refresh_from_db()
        transfer.refresh_from_db()
        self.assertEqual(result, 'rejected')
        self.assertEqual(submission.status, TransferReceiptSubmission.Status.REJECTED)
        self.assertEqual(transfer.status, ManualTransfer.Status.EXPIRED)
        self.assertTrue(submission.is_late)

    def test_escalated_rejected_receipt_can_be_closed_after_second_bank_check(self):
        _, order, transfer = self.start_transfer(quantity=1)
        submission = self.make_pending_submission(transfer)
        staff = get_user_model().objects.create_superuser(
            phone='09120001004',
            password='Safe-Training-Password-914!',
        )
        transfer.expires_at = timezone.now() - timedelta(minutes=1)
        transfer.save(update_fields=['expires_at'])

        reject_manual_transfer_receipt(
            submission=submission,
            reviewer=staff,
            review_note='در گردش حساب اولیه واریز متناظر پیدا نشد.',
            bank_check_confirmed=True,
        )
        escalate_expired_rejected_receipt(
            submission=submission,
            reviewer=staff,
            review_note='برای تطبیق نهایی، پرونده به رسیدگی دستی ارجاع شد.',
            bank_check_confirmed=True,
        )
        result = close_manual_transfer_as_unpaid(
            submission=submission,
            reviewer=staff,
            review_note='در بررسی نهایی نیز واریز متناظر دریافت نشده است.',
            bank_check_confirmed=True,
        )

        submission.refresh_from_db()
        transfer.refresh_from_db()
        order.refresh_from_db()
        order.payment.refresh_from_db()
        cart = Cart.objects.get(user=self.user)
        self.assertEqual(result, 'closed_unpaid')
        self.assertEqual(submission.status, TransferReceiptSubmission.Status.CLOSED_UNPAID)
        self.assertEqual(transfer.status, ManualTransfer.Status.CANCELLED)
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(order.payment.status, Payment.Status.CANCELLED)
        self.assertEqual(cart.items.get(variant=self.variant).quantity, 1)

    def test_close_unpaid_closes_submission_and_restores_cart_after_bank_check(self):
        _, order, transfer = self.start_transfer()
        submission = self.make_pending_submission(transfer)
        staff = get_user_model().objects.create_superuser(
            phone='09120001002',
            password='Safe-Training-Password-914!',
        )
        transfer.expires_at = timezone.now() - timedelta(minutes=1)
        transfer.save(update_fields=['expires_at'])
        reject_manual_transfer_receipt(
            submission=submission,
            reviewer=staff,
            review_note='در گردش حساب مقصد واریز متناظر مشاهده نشد.',
            bank_check_confirmed=True,
        )

        result = close_manual_transfer_as_unpaid(
            submission=submission,
            reviewer=staff,
            review_note='حساب مقصد تا پایان بازه بررسی شد و وجهی دریافت نشده است.',
            bank_check_confirmed=True,
        )

        submission.refresh_from_db()
        transfer.refresh_from_db()
        order.refresh_from_db()
        order.payment.refresh_from_db()
        cart = Cart.objects.get(user=self.user)
        self.assertEqual(result, 'closed_unpaid')
        self.assertEqual(submission.status, TransferReceiptSubmission.Status.CLOSED_UNPAID)
        self.assertEqual(transfer.status, ManualTransfer.Status.CANCELLED)
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(order.payment.status, Payment.Status.CANCELLED)
        self.assertEqual(cart.items.get(variant=self.variant).quantity, 2)
        self.assertTrue(ManualTransferAuditEvent.objects.filter(
            transfer=transfer,
            action=ManualTransferAuditEvent.Action.CLOSED_UNPAID,
        ).exists())

    def test_review_service_rejects_staff_without_change_permission(self):
        _, order, transfer = self.start_transfer()
        submission = self.make_pending_submission(transfer)
        staff = get_user_model().objects.create_user(
            username='unprivileged-reviewer',
            password='Safe-Training-Password-914!',
            is_staff=True,
        )

        with self.assertRaises(ManualTransferError):
            approve_manual_transfer_receipt(
                submission=submission,
                reviewer=staff,
                bank_check_confirmed=True,
            )

        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING_PAYMENT)

