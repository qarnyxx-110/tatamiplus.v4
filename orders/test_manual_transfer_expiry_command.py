import uuid
from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from .models import (
    ManualTransfer,
    ManualTransferAuditEvent,
    Order,
    Payment,
    TransferReceiptSubmission,
)


class ExpireManualTransfersCommandTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='expiry-command-user',
            password='Test-only-Password-934!',
        )

    def make_transfer(
        self,
        *,
        expires_at=None,
        transfer_status=ManualTransfer.Status.AWAITING_RECEIPT,
        payment_status=Payment.Status.PENDING,
        order_status=Order.Status.PENDING_PAYMENT,
        open_receipt_status=None,
        valid_link=True,
    ):
        payment = Payment.objects.create(
            user=self.user,
            amount=Decimal('1500.00'),
            status=payment_status,
            gateway='manual_transfer',
            authority=uuid.uuid4().hex,
            metadata={},
        )
        order = Order.objects.create(
            user=self.user,
            status=order_status,
            payment=payment if valid_link else None,
            subtotal=Decimal('1000.00'),
            shipping_cost=Decimal('500.00'),
            total=Decimal('1500.00'),
            province='تهران',
            city='تهران',
            full_address='نشانی آزمایشی',
            postal_code='1234567890',
        )
        transfer = ManualTransfer.objects.create(
            order=order,
            payment=payment,
            bank_name='بانک آزمایشی',
            account_holder='صاحب حساب آزمایشی',
            card_number='6037991234567890',
            iban='IR120000000000000000000000',
            status=transfer_status,
            expires_at=expires_at or (timezone.now() - timedelta(minutes=1)),
        )
        if open_receipt_status:
            TransferReceiptSubmission.objects.create(
                transfer=transfer,
                receipt='test-only/receipt.jpg',
                status=open_receipt_status,
            )
        return transfer

    def test_expires_only_overdue_clean_pending_transfers_and_is_idempotent(self):
        expired = self.make_transfer()
        future = self.make_transfer(
            expires_at=timezone.now() + timedelta(minutes=30)
        )
        with_open_receipt = self.make_transfer(
            open_receipt_status=TransferReceiptSubmission.Status.PENDING
        )
        already_submitted = self.make_transfer(
            transfer_status=ManualTransfer.Status.RECEIPT_SUBMITTED
        )
        paid_payment = self.make_transfer(payment_status=Payment.Status.SUCCEEDED)
        closed_order = self.make_transfer(order_status=Order.Status.CANCELLED)
        broken_order_link = self.make_transfer(valid_link=False)

        output = StringIO()
        call_command('expire_manual_transfers', stdout=output)

        expired.refresh_from_db()
        future.refresh_from_db()
        with_open_receipt.refresh_from_db()
        already_submitted.refresh_from_db()
        paid_payment.refresh_from_db()
        closed_order.refresh_from_db()
        broken_order_link.refresh_from_db()

        self.assertEqual(expired.status, ManualTransfer.Status.EXPIRED)
        self.assertEqual(future.status, ManualTransfer.Status.AWAITING_RECEIPT)
        self.assertEqual(with_open_receipt.status, ManualTransfer.Status.AWAITING_RECEIPT)
        self.assertEqual(already_submitted.status, ManualTransfer.Status.RECEIPT_SUBMITTED)
        self.assertEqual(paid_payment.status, ManualTransfer.Status.AWAITING_RECEIPT)
        self.assertEqual(closed_order.status, ManualTransfer.Status.AWAITING_RECEIPT)
        self.assertEqual(broken_order_link.status, ManualTransfer.Status.AWAITING_RECEIPT)

        self.assertEqual(
            ManualTransferAuditEvent.objects.filter(
                transfer=expired,
                action=ManualTransferAuditEvent.Action.EXPIRED,
            ).count(),
            1,
        )
        self.assertEqual(
            ManualTransferAuditEvent.objects.filter(
                action=ManualTransferAuditEvent.Action.EXPIRED,
            ).count(),
            1,
        )
        self.assertIn('Expired: 1', output.getvalue())

        # Re-running the command must not add duplicate expiration events.
        call_command('expire_manual_transfers', stdout=StringIO())
        self.assertEqual(
            ManualTransferAuditEvent.objects.filter(
                transfer=expired,
                action=ManualTransferAuditEvent.Action.EXPIRED,
            ).count(),
            1,
        )

    def test_dry_run_does_not_change_transfer_or_create_audit_event(self):
        transfer = self.make_transfer()
        output = StringIO()

        call_command('expire_manual_transfers', '--dry-run', stdout=output)

        transfer.refresh_from_db()
        self.assertEqual(transfer.status, ManualTransfer.Status.AWAITING_RECEIPT)
        self.assertFalse(
            ManualTransferAuditEvent.objects.filter(
                transfer=transfer,
                action=ManualTransferAuditEvent.Action.EXPIRED,
            ).exists()
        )
        self.assertIn('DRY RUN', output.getvalue())

    def test_command_does_not_change_order_or_payment_or_stock_side_effects(self):
        transfer = self.make_transfer()
        order = transfer.order
        payment = transfer.payment

        call_command('expire_manual_transfers', stdout=StringIO())

        order.refresh_from_db()
        payment.refresh_from_db()
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, ManualTransfer.Status.EXPIRED)
        self.assertEqual(order.status, Order.Status.PENDING_PAYMENT)
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(payment.gateway, 'manual_transfer')
