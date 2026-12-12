import uuid

import django.db.models.deletion
import django_jalali.db.models
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('orders', '0004_manual_transfer'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='manualtransfer',
            name='checkout_token',
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True, verbose_name='شناسهٔ یکتای شروع پرداخت'),
        ),
        migrations.AddField(
            model_name='payment',
            name='refunded_at',
            field=django_jalali.db.models.jDateTimeField(blank=True, null=True, verbose_name='زمان ثبت بازپرداخت'),
        ),
        migrations.AlterField(
            model_name='payment',
            name='status',
            field=models.CharField(
                choices=[('pending', 'در انتظار پرداخت'), ('succeeded', 'موفق'), ('failed', 'ناموفق'), ('cancelled', 'لغوشده'), ('refunded', 'بازپرداخت‌شده')],
                default='pending', max_length=20, verbose_name='وضعیت',
            ),
        ),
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
                ],
                default='pending', max_length=24, verbose_name='وضعیت رسید',
            ),
        ),
        migrations.RemoveConstraint(
            model_name='transferreceiptsubmission',
            name='one_pending_receipt_per_transfer',
        ),
        migrations.AddConstraint(
            model_name='transferreceiptsubmission',
            constraint=models.UniqueConstraint(
                condition=models.Q(status__in=['pending', 'late_submitted', 'reviewing', 'needs_resolution']),
                fields=('transfer',),
                name='one_open_receipt_per_transfer',
            ),
        ),
        migrations.AlterModelOptions(
            name='transferreceiptsubmission',
            options={
                'ordering': ['-submitted_at'],
                'permissions': [('refund_manual_transfer', 'Can record an already completed manual-transfer refund')],
                'verbose_name': 'رسید کارت‌به‌کارت',
                'verbose_name_plural': 'رسیدهای کارت‌به‌کارت',
            },
        ),
        migrations.CreateModel(
            name='ManualTransferAuditEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('action', models.CharField(choices=[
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
                    ('expired', 'پایان مهلت پرداخت'),
                ], max_length=32, verbose_name='عملیات')),
                ('note', models.CharField(blank=True, max_length=500, verbose_name='توضیح')),
                ('metadata', models.JSONField(blank=True, default=dict, verbose_name='اطلاعات تکمیلی')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='زمان ثبت')),
                ('actor', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='manual_transfer_audit_events', to=settings.AUTH_USER_MODEL, verbose_name='انجام‌دهنده')),
                ('submission', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='audit_events', to='orders.transferreceiptsubmission', verbose_name='رسید')),
                ('transfer', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='audit_events', to='orders.manualtransfer', verbose_name='پرداخت کارت‌به‌کارت')),
            ],
            options={
                'ordering': ['-created_at'],
                'verbose_name': 'رویداد حسابرسی کارت‌به‌کارت',
                'verbose_name_plural': 'سوابق حسابرسی کارت‌به‌کارت',
            },
        ),
        migrations.AddIndex(
            model_name='manualtransferauditevent',
            index=models.Index(fields=['actor', 'action', 'created_at'], name='mta_actor_action_time_idx'),
        ),
    ]
