import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models, transaction
from django.urls import reverse
from django_jalali.db import models as jmodels

from store.models import ProductVariant

from .manual_transfer_storage import PaymentReceiptStorage, receipt_upload_to


class Address(models.Model):
	"""A shipping address owned by one user.

	Addresses are copied onto the order when it is placed, so editing or
	deleting an address later never rewrites an existing order.
	"""

	objects = jmodels.jManager()

	user = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		verbose_name='کاربر',
		on_delete=models.CASCADE,
		related_name='addresses',
	)
	province = models.CharField('استان', max_length=50)
	city = models.CharField('شهر', max_length=60)
	full_address = models.TextField('نشانی کامل')
	postal_code = models.CharField(
		'کد پستی',
		max_length=10,
		validators=[RegexValidator(r'^\d{10}$', 'کد پستی باید ۱۰ رقم باشد.')],
	)
	receiver_name = models.CharField('نام گیرنده', max_length=150, blank=True)
	receiver_phone = models.CharField('همراه گیرنده', max_length=11, blank=True)
	latitude = models.DecimalField('عرض جغرافیایی', max_digits=9, decimal_places=6, null=True, blank=True)
	longitude = models.DecimalField('طول جغرافیایی', max_digits=9, decimal_places=6, null=True, blank=True)
	is_default = models.BooleanField('نشانی پیش‌فرض', default=False)
	created_at = jmodels.jDateTimeField('زمان ایجاد', auto_now_add=True)
	updated_at = jmodels.jDateTimeField('آخرین ویرایش', auto_now=True)

	class Meta:
		verbose_name = 'نشانی'
		verbose_name_plural = 'نشانی‌ها'
		ordering = ['-is_default', '-pk']
		constraints = [
			models.UniqueConstraint(
				fields=['user'],
				condition=models.Q(is_default=True),
				name='one_default_address_per_user',
			),
		]

	def save(self, *args, **kwargs):
		# Only one default address may exist per user; clear the previous one
		# in the same transaction so the partial unique constraint cannot fire.
		with transaction.atomic():
			if self.is_default and self.user_id:
				Address.objects.filter(user_id=self.user_id, is_default=True).exclude(pk=self.pk).update(
					is_default=False,
				)
			super().save(*args, **kwargs)

	def __str__(self):
		return f'{self.province}، {self.city} — {self.full_address[:40]}'


class Payment(models.Model):
	"""A single gateway transaction.

	Payment deliberately does not point at what it pays for: `Order.payment`
	(and later `Enrollment.payment`) point here. Adding a new kind of
	purchasable thing therefore needs no schema change on Payment.
	"""

	objects = jmodels.jManager()

	class Status(models.TextChoices):
		PENDING = 'pending', 'در انتظار پرداخت'
		SUCCEEDED = 'succeeded', 'موفق'
		FAILED = 'failed', 'ناموفق'
		CANCELLED = 'cancelled', 'لغوشده'
		REFUNDED = 'refunded', 'بازپرداخت‌شده'

	user = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		verbose_name='کاربر',
		on_delete=models.PROTECT,
		related_name='payments',
	)
	amount = models.DecimalField(
		'مبلغ',
		max_digits=12,
		decimal_places=2,
		validators=[MinValueValidator(Decimal('0.00'))],
	)
	status = models.CharField('وضعیت', max_length=20, choices=Status.choices, default=Status.PENDING)
	gateway = models.CharField('درگاه', max_length=120)
	authority = models.CharField('شناسهٔ تراکنش درگاه', max_length=64, unique=True)
	redirect_url = models.CharField('آدرس بازگشت به درگاه', max_length=500, blank=True)
	ref_id = models.CharField('کد پیگیری', max_length=64, blank=True)
	raw_response = models.JSONField('پاسخ خام درگاه', default=dict, blank=True)
	# What the payment is for, without a hard foreign key per purchasable type:
	# {'order_id': 12} or {'course_id': 7}. Receivers read this on success.
	metadata = models.JSONField('فراداده', default=dict, blank=True)
	created_at = jmodels.jDateTimeField('زمان ایجاد', auto_now_add=True)
	verified_at = jmodels.jDateTimeField('زمان تأیید', null=True, blank=True)
	refunded_at = jmodels.jDateTimeField('زمان ثبت بازپرداخت', null=True, blank=True)

	class Meta:
		verbose_name = 'پرداخت'
		verbose_name_plural = 'پرداخت‌ها'
		ordering = ['-created_at']

	def __str__(self):
		return f'{self.authority} ({self.get_status_display()})'


class Order(models.Model):
	"""A placed order.

	`subtotal`, `shipping_cost`, `total`, and every receiver field are stored
	here as fixed values. They are computed on the server at checkout time and
	never read back from the browser.
	"""

	objects = jmodels.jManager()

	class Status(models.TextChoices):
		PENDING_PAYMENT = 'pending_payment', 'در انتظار پرداخت'
		PAID = 'paid', 'پرداخت‌شده'
		FAILED = 'failed', 'ناموفق'
		CANCELLED = 'cancelled', 'لغو‌شده'

	number = models.CharField('شمارهٔ سفارش', max_length=20, unique=True, editable=False)
	user = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		verbose_name='کاربر',
		on_delete=models.PROTECT,
		related_name='orders',
	)
	status = models.CharField('وضعیت', max_length=20, choices=Status.choices, default=Status.PENDING_PAYMENT)
	payment = models.OneToOneField(
		Payment,
		verbose_name='پرداخت',
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name='order',
	)
	subtotal = models.DecimalField('جمع اقلام', max_digits=12, decimal_places=2)
	shipping_cost = models.DecimalField('هزینهٔ ارسال', max_digits=12, decimal_places=2)
	total = models.DecimalField('مبلغ کل', max_digits=12, decimal_places=2)

	# Address snapshot: the order must keep the address it was shipped to even
	# if the user edits or deletes that address afterwards.
	receiver_name = models.CharField('نام گیرنده', max_length=150, blank=True)
	receiver_phone = models.CharField('همراه گیرنده', max_length=11, blank=True)
	province = models.CharField('استان', max_length=50)
	city = models.CharField('شهر', max_length=60)
	full_address = models.TextField('نشانی کامل')
	postal_code = models.CharField('کد پستی', max_length=10)

	created_at = jmodels.jDateTimeField('زمان ثبت', auto_now_add=True)
	paid_at = jmodels.jDateTimeField('زمان پرداخت', null=True, blank=True)

	class Meta:
		verbose_name = 'سفارش'
		verbose_name_plural = 'سفارش‌ها'
		ordering = ['-created_at']

	def save(self, *args, **kwargs):
		if not self.number:
			self.number = f'TP-{uuid.uuid4().hex[:10].upper()}'
		super().save(*args, **kwargs)

	def get_absolute_url(self):
		return reverse('orders:detail', args=[self.number])

	def __str__(self):
		return self.number


class OrderItem(models.Model):
	"""One ordered line.

	Product name, size, and color are copied from the catalog at checkout so
	the order still shows what was bought after the product is renamed.
	"""

	order = models.ForeignKey(Order, verbose_name='سفارش', on_delete=models.CASCADE, related_name='items')
	variant = models.ForeignKey(
		ProductVariant,
		verbose_name='تنوع محصول',
		on_delete=models.PROTECT,
		related_name='order_items',
	)
	product_name = models.CharField('نام محصول', max_length=180)
	size = models.CharField('سایز', max_length=40, blank=True)
	color = models.CharField('رنگ', max_length=60, blank=True)
	unit_price = models.DecimalField(
		'قیمت واحد',
		max_digits=12,
		decimal_places=2,
		validators=[MinValueValidator(Decimal('0.00'))],
	)
	quantity = models.PositiveIntegerField('تعداد', validators=[MinValueValidator(1)])

	class Meta:
		verbose_name = 'قلم سفارش'
		verbose_name_plural = 'اقلام سفارش'
		constraints = [
			models.UniqueConstraint(fields=['order', 'variant'], name='unique_variant_per_order'),
			models.CheckConstraint(condition=models.Q(quantity__gte=1), name='order_item_quantity_positive'),
			models.CheckConstraint(condition=models.Q(unit_price__gte=0), name='order_item_price_nonnegative'),
		]

	@property
	def subtotal(self):
		return self.unit_price * self.quantity

	def __str__(self):
		return f'{self.product_name} × {self.quantity}'


class ManualTransferAccount(models.Model):
    """The single destination account configured by staff for manual transfers."""

    bank_name = models.CharField('نام بانک', max_length=80)
    account_holder = models.CharField('نام صاحب حساب', max_length=150)
    card_number = models.CharField('شماره کارت', max_length=16)
    iban = models.CharField('شماره شبا', max_length=26)
    instructions = models.TextField('توضیحات پرداخت', blank=True)
    payment_window_minutes = models.PositiveSmallIntegerField(
        'مهلت پرداخت به دقیقه',
        default=240,
        validators=[MinValueValidator(15), MaxValueValidator(1440)],
    )
    is_active = models.BooleanField('فعال بودن پرداخت کارت‌به‌کارت', default=False)
    updated_at = models.DateTimeField('آخرین ویرایش', auto_now=True)

    class Meta:
        verbose_name = 'حساب مقصد کارت‌به‌کارت'
        verbose_name_plural = 'تنظیمات حساب مقصد کارت‌به‌کارت'

    def clean(self):
        from .manual_transfer_validators import normalize_card_number, normalize_iranian_iban

        super().clean()
        errors = {}
        try:
            self.card_number = normalize_card_number(self.card_number)
        except ValidationError as exc:
            errors['card_number'] = exc.messages
        try:
            self.iban = normalize_iranian_iban(self.iban)
        except ValidationError as exc:
            errors['iban'] = exc.messages
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        # This configuration is intentionally a singleton, so old transfers
        # can safely retain their own immutable account snapshot.
        self.pk = 1
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.bank_name} — {self.account_holder}'


class ManualTransfer(models.Model):
    class Status(models.TextChoices):
        AWAITING_RECEIPT = 'awaiting_receipt', 'در انتظار بارگذاری رسید'
        RECEIPT_SUBMITTED = 'receipt_submitted', 'رسید ارسال شده و در انتظار بررسی'
        APPROVED = 'approved', 'تأیید شده'
        EXPIRED = 'expired', 'مهلت پرداخت پایان یافته'
        NEEDS_RESOLUTION = 'needs_resolution', 'نیازمند رسیدگی دستی'
        CANCELLED = 'cancelled', 'لغو شده'
        REFUNDED = 'refunded', 'وجه بازپرداخت شده'

    checkout_token = models.UUIDField('شناسهٔ یکتای شروع پرداخت', unique=True, default=uuid.uuid4, editable=False)
    order = models.OneToOneField(
        Order,
        verbose_name='سفارش',
        on_delete=models.PROTECT,
        related_name='manual_transfer',
    )
    payment = models.OneToOneField(
        Payment,
        verbose_name='پرداخت',
        on_delete=models.PROTECT,
        related_name='manual_transfer',
    )
    bank_name = models.CharField('بانک مقصد', max_length=80)
    account_holder = models.CharField('صاحب حساب مقصد', max_length=150)
    card_number = models.CharField('شماره کارت مقصد', max_length=16)
    iban = models.CharField('شبا مقصد', max_length=26)
    instructions = models.TextField('توضیحات پرداخت', blank=True)
    status = models.CharField(
        'وضعیت کارت‌به‌کارت',
        max_length=24,
        choices=Status.choices,
        default=Status.AWAITING_RECEIPT,
    )
    created_at = models.DateTimeField('زمان ایجاد', auto_now_add=True)
    expires_at = models.DateTimeField('مهلت پرداخت')

    class Meta:
        verbose_name = 'پرداخت کارت‌به‌کارت'
        verbose_name_plural = 'پرداخت‌های کارت‌به‌کارت'
        ordering = ['-created_at']

    def __str__(self):
        return f'کارت‌به‌کارت سفارش {self.order.number}'


class TransferReceiptSubmission(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'در انتظار بررسی'
        REVIEWING = 'reviewing', 'در حال بررسی'
        APPROVED = 'approved', 'تأیید شده'
        REJECTED = 'rejected', 'رد شده'
        NEEDS_RESOLUTION = 'needs_resolution', 'نیازمند رسیدگی دستی'
        LATE_SUBMITTED = 'late_submitted', 'رسید دیرهنگام، در انتظار بررسی دستی'
        REFUNDED = 'refunded', 'وجه بازپرداخت شده'
        CLOSED_UNPAID = 'closed_unpaid', 'سفارش به‌عنوان پرداخت‌نشده بسته شده'

    transfer = models.ForeignKey(
        ManualTransfer,
        verbose_name='پرداخت کارت‌به‌کارت',
        on_delete=models.PROTECT,
        related_name='receipt_submissions',
    )
    receipt = models.ImageField(
        'تصویر رسید',
        upload_to=receipt_upload_to,
        storage=PaymentReceiptStorage(),
    )
    payer_name = models.CharField('نام واریزکننده', max_length=150, blank=True)
    tracking_code = models.CharField('کد پیگیری بانکی', max_length=80, blank=True)
    status = models.CharField('وضعیت رسید', max_length=24, choices=Status.choices, default=Status.PENDING)
    review_note = models.CharField('یادداشت بررسی', max_length=500, blank=True)
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name='بررسی‌کننده',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_transfer_receipts',
    )
    submitted_at = models.DateTimeField('زمان ارسال', auto_now_add=True)
    reviewed_at = models.DateTimeField('زمان بررسی', null=True, blank=True)

    @property
    def is_late(self):
        """Whether this receipt originally arrived after the payment deadline.

        The audit event is immutable and remains available after the workflow
        moves the submission through REVIEWING or NEEDS_RESOLUTION.
        """
        if self.status == self.Status.LATE_SUBMITTED:
            return True
        if not self.pk:
            return False
        return self.audit_events.filter(action='late_receipt_submitted').exists()

    class Meta:
        verbose_name = 'رسید کارت‌به‌کارت'
        verbose_name_plural = 'رسیدهای کارت‌به‌کارت'
        ordering = ['-submitted_at']
        permissions = [
            ('refund_manual_transfer', 'Can record an already completed manual-transfer refund'),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['transfer'],
                condition=models.Q(status__in=['pending', 'late_submitted', 'reviewing', 'needs_resolution']),
                name='one_open_receipt_per_transfer',
            ),
        ]

    def __str__(self):
        return f'رسید سفارش {self.transfer.order.number} ({self.get_status_display()})'


class ManualTransferAuditEvent(models.Model):
    class Action(models.TextChoices):
        STARTED = 'started', 'ایجاد پرداخت کارت‌به‌کارت'
        RECEIPT_SUBMITTED = 'receipt_submitted', 'ارسال رسید'
        LATE_RECEIPT_SUBMITTED = 'late_receipt_submitted', 'ارسال دیرهنگام رسید'
        RECEIPT_UPLOAD_INVALID = 'receipt_upload_invalid', 'تلاش نامعتبر برای بارگذاری رسید'
        APPROVED = 'approved', 'تأیید پرداخت'
        REJECTED = 'rejected', 'رد رسید'
        NEEDS_RESOLUTION = 'needs_resolution', 'ارجاع به رسیدگی دستی'
        RESTOCK_APPROVED = 'restock_approved', 'تکمیل پس از تأمین موجودی'
        REFUNDED = 'refunded', 'ثبت بازپرداخت'
        ESCALATED = 'escalated', 'ارجاع پرونده منقضی'
        CANCELLED = 'cancelled', 'لغو توسط مشتری'
        CLOSED_UNPAID = 'closed_unpaid', 'بستن سفارش پس از تأیید عدم دریافت وجه'
        EXPIRED = 'expired', 'پایان مهلت پرداخت'

    transfer = models.ForeignKey(
        ManualTransfer,
        verbose_name='پرداخت کارت‌به‌کارت',
        on_delete=models.PROTECT,
        related_name='audit_events',
    )
    submission = models.ForeignKey(
        TransferReceiptSubmission,
        verbose_name='رسید',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='audit_events',
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name='انجام‌دهنده',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='manual_transfer_audit_events',
    )
    action = models.CharField('عملیات', max_length=32, choices=Action.choices)
    note = models.CharField('توضیح', max_length=500, blank=True)
    metadata = models.JSONField('اطلاعات تکمیلی', default=dict, blank=True)
    created_at = models.DateTimeField('زمان ثبت', auto_now_add=True)

    class Meta:
        verbose_name = 'رویداد حسابرسی کارت‌به‌کارت'
        verbose_name_plural = 'سوابق حسابرسی کارت‌به‌کارت'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['actor', 'action', 'created_at'], name='mta_actor_action_time_idx')]

    def __str__(self):
        return f'{self.get_action_display()} — {self.transfer.order.number}'
