import django.core.validators
import django.db.models.deletion
import orders.manual_transfer_storage
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('orders', '0003_payment_redirect_url'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ManualTransferAccount',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('bank_name', models.CharField(max_length=80, verbose_name='نام بانک')),
                ('account_holder', models.CharField(max_length=150, verbose_name='نام صاحب حساب')),
                ('card_number', models.CharField(max_length=16, verbose_name='شماره کارت')),
                ('iban', models.CharField(max_length=26, verbose_name='شماره شبا')),
                ('instructions', models.TextField(blank=True, verbose_name='توضیحات پرداخت')),
                ('payment_window_minutes', models.PositiveSmallIntegerField(default=240, validators=[django.core.validators.MinValueValidator(15), django.core.validators.MaxValueValidator(1440)], verbose_name='مهلت پرداخت به دقیقه')),
                ('is_active', models.BooleanField(default=False, verbose_name='فعال بودن پرداخت کارت‌به‌کارت')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='آخرین ویرایش')),
            ],
            options={
                'verbose_name': 'حساب مقصد کارت‌به‌کارت',
                'verbose_name_plural': 'تنظیمات حساب مقصد کارت‌به‌کارت',
            },
        ),
        migrations.CreateModel(
            name='ManualTransfer',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('bank_name', models.CharField(max_length=80, verbose_name='بانک مقصد')),
                ('account_holder', models.CharField(max_length=150, verbose_name='صاحب حساب مقصد')),
                ('card_number', models.CharField(max_length=16, verbose_name='شماره کارت مقصد')),
                ('iban', models.CharField(max_length=26, verbose_name='شبا مقصد')),
                ('instructions', models.TextField(blank=True, verbose_name='توضیحات پرداخت')),
                ('status', models.CharField(choices=[('awaiting_receipt', 'در انتظار بارگذاری رسید'), ('receipt_submitted', 'رسید ارسال شده و در انتظار بررسی'), ('approved', 'تأیید شده'), ('expired', 'مهلت پرداخت پایان یافته'), ('needs_resolution', 'نیازمند رسیدگی دستی'), ('cancelled', 'لغو شده'), ('refunded', 'وجه بازپرداخت شده')], default='awaiting_receipt', max_length=24, verbose_name='وضعیت کارت‌به‌کارت')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='زمان ایجاد')),
                ('expires_at', models.DateTimeField(verbose_name='مهلت پرداخت')),
                ('order', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='manual_transfer', to='orders.order', verbose_name='سفارش')),
                ('payment', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='manual_transfer', to='orders.payment', verbose_name='پرداخت')),
            ],
            options={
                'verbose_name': 'پرداخت کارت‌به‌کارت',
                'verbose_name_plural': 'پرداخت‌های کارت‌به‌کارت',
                'ordering': ['-created_at'],
            },
        ),
        migrations.CreateModel(
            name='TransferReceiptSubmission',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('receipt', models.ImageField(storage=orders.manual_transfer_storage.PaymentReceiptStorage(), upload_to=orders.manual_transfer_storage.receipt_upload_to, verbose_name='تصویر رسید')),
                ('payer_name', models.CharField(blank=True, max_length=150, verbose_name='نام واریزکننده')),
                ('tracking_code', models.CharField(blank=True, max_length=80, verbose_name='کد پیگیری بانکی')),
                ('status', models.CharField(choices=[('pending', 'در انتظار بررسی'), ('reviewing', 'در حال بررسی'), ('approved', 'تأیید شده'), ('rejected', 'رد شده'), ('needs_resolution', 'نیازمند رسیدگی دستی'), ('refunded', 'وجه بازپرداخت شده')], default='pending', max_length=24, verbose_name='وضعیت رسید')),
                ('review_note', models.CharField(blank=True, max_length=500, verbose_name='یادداشت بررسی')),
                ('submitted_at', models.DateTimeField(auto_now_add=True, verbose_name='زمان ارسال')),
                ('reviewed_at', models.DateTimeField(blank=True, null=True, verbose_name='زمان بررسی')),
                ('reviewer', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='reviewed_transfer_receipts', to=settings.AUTH_USER_MODEL, verbose_name='بررسی‌کننده')),
                ('transfer', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='receipt_submissions', to='orders.manualtransfer', verbose_name='پرداخت کارت‌به‌کارت')),
            ],
            options={
                'verbose_name': 'رسید کارت‌به‌کارت',
                'verbose_name_plural': 'رسیدهای کارت‌به‌کارت',
                'ordering': ['-submitted_at'],
            },
        ),
        migrations.AddConstraint(
            model_name='transferreceiptsubmission',
            constraint=models.UniqueConstraint(condition=models.Q(('status', 'pending')), fields=('transfer',), name='one_pending_receipt_per_transfer'),
        ),
    ]
