from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('orders', '0005_manual_transfer_hardening'),
    ]

    operations = [
        migrations.AlterField(
            model_name='transferreceiptsubmission',
            name='status',
            field=models.CharField(
                choices=[
                    ('pending', 'در انتظار بررسی'),
                    ('reviewing', 'در حال بررسی'),
                    ('approved', 'تأیید شده'),
                    ('rejected', 'رد شده'),
                    ('needs_resolution', 'نیازمند رسیدگی دستی'),
                    ('late_submitted', 'رسید دیرهنگام، در انتظار بررسی دستی'),
                    ('refunded', 'وجه بازپرداخت شده'),
                    ('closed_unpaid', 'سفارش به‌عنوان پرداخت‌نشده بسته شده'),
                ],
                default='pending',
                max_length=24,
                verbose_name='وضعیت رسید',
            ),
        ),
        migrations.AlterField(
            model_name='manualtransferauditevent',
            name='action',
            field=models.CharField(
                choices=[
                    ('started', 'ایجاد پرداخت کارت‌به‌کارت'),
                    ('receipt_submitted', 'ارسال رسید'),
                    ('late_receipt_submitted', 'ارسال دیرهنگام رسید'),
                    ('receipt_upload_invalid', 'تلاش نامعتبر برای بارگذاری رسید'),
                    ('approved', 'تأیید پرداخت'),
                    ('rejected', 'رد رسید'),
                    ('needs_resolution', 'ارجاع به رسیدگی دستی'),
                    ('restock_approved', 'تکمیل پس از تأمین موجودی'),
                    ('refunded', 'ثبت بازپرداخت'),
                    ('escalated', 'ارجاع پرونده منقضی'),
                    ('cancelled', 'لغو توسط مشتری'),
                    ('closed_unpaid', 'بستن سفارش پس از تأیید عدم دریافت وجه'),
                    ('expired', 'پایان مهلت پرداخت'),
                ],
                max_length=32,
                verbose_name='عملیات',
            ),
        ),
    ]
