from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction
from django.db.models import Exists, F, OuterRef
from django.utils import timezone

from orders.models import (
    ManualTransfer,
    ManualTransferAuditEvent,
    Order,
    Payment,
    TransferReceiptSubmission,
)


OPEN_RECEIPT_STATUSES = (
    TransferReceiptSubmission.Status.PENDING,
    TransferReceiptSubmission.Status.LATE_SUBMITTED,
    TransferReceiptSubmission.Status.REVIEWING,
    TransferReceiptSubmission.Status.NEEDS_RESOLUTION,
)


class Command(BaseCommand):
    help = (
        'Expire overdue manual transfers that are still awaiting a receipt, '
        'without changing the order, payment, cart, or stock.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Report eligible transfers without changing any record.',
        )
        parser.add_argument(
            '--batch-size',
            type=int,
            default=500,
            help='Maximum number of transfers to process in one run (1..5000).',
        )

    def handle(self, *args, **options):
        batch_size = options['batch_size']
        if not 1 <= batch_size <= 5000:
            raise CommandError('--batch-size must be between 1 and 5000.')

        now = timezone.now()
        open_submission = TransferReceiptSubmission.objects.filter(
            transfer_id=OuterRef('pk'),
            status__in=OPEN_RECEIPT_STATUSES,
        )

        eligible = (
            ManualTransfer.objects
            .filter(
                status=ManualTransfer.Status.AWAITING_RECEIPT,
                expires_at__lte=now,
                payment__gateway='manual_transfer',
                payment__status=Payment.Status.PENDING,
                payment__user_id=F('order__user_id'),
                payment__amount=F('order__total'),
                order__status=Order.Status.PENDING_PAYMENT,
                order__payment_id=F('payment_id'),
            )
            .annotate(has_open_submission=Exists(open_submission))
            .filter(has_open_submission=False)
            .order_by('expires_at', 'pk')
        )

        candidate_ids = list(
            eligible.values_list('pk', flat=True)[:batch_size]
        )
        self.stdout.write(f'Eligible overdue transfers: {len(candidate_ids)}')

        if options['dry_run']:
            self.stdout.write(self.style.WARNING(
                'DRY RUN: no records were changed.'
            ))
            return

        expired_count = 0
        skipped_count = 0

        for transfer_id in candidate_ids:
            try:
                with transaction.atomic():
                    transfer = (
                        ManualTransfer.objects
                        .select_for_update()
                        .select_related('order', 'payment')
                        .filter(pk=transfer_id)
                        .first()
                    )
                    if transfer is None:
                        skipped_count += 1
                        continue

                    # Re-check every eligibility condition after obtaining the
                    # row lock. A receipt may have been submitted since the
                    # initial candidate query.
                    still_eligible = (
                        transfer.status == ManualTransfer.Status.AWAITING_RECEIPT
                        and transfer.expires_at <= now
                        and transfer.payment.gateway == 'manual_transfer'
                        and transfer.payment.status == Payment.Status.PENDING
                        and transfer.payment.user_id == transfer.order.user_id
                        and transfer.payment.amount == transfer.order.total
                        and transfer.order.status == Order.Status.PENDING_PAYMENT
                        and transfer.order.payment_id == transfer.payment_id
                    )
                    has_open_submission = transfer.receipt_submissions.filter(
                        status__in=OPEN_RECEIPT_STATUSES
                    ).exists()

                    if not still_eligible or has_open_submission:
                        skipped_count += 1
                        continue

                    transfer.status = ManualTransfer.Status.EXPIRED
                    transfer.save(update_fields=['status'])
                    ManualTransferAuditEvent.objects.create(
                        transfer=transfer,
                        action=ManualTransferAuditEvent.Action.EXPIRED,
                        note='مهلت پرداخت بدون رسید باز پایان یافت؛ وضعیت سفارش و پرداخت تغییر نکرد.',
                        metadata={
                            'source': 'management_command',
                            'command': 'expire_manual_transfers',
                        },
                    )
                    expired_count += 1
            except DatabaseError as exc:
                raise CommandError(
                    f'Could not safely process manual transfer {transfer_id}; '
                    'the run stopped. Re-run after checking the database. '
                    'Already committed rows are idempotently skipped.'
                ) from exc

        self.stdout.write(self.style.SUCCESS(
            f'Expired: {expired_count}; skipped after re-check: {skipped_count}.'
        ))
        self.stdout.write(
            'Orders, payments, carts, and stock were not modified.'
        )
