# Additive profile data migration for the deployed accounts migration graph.
import django.db.models.deletion
import django_jalali.db.models
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0007_alter_user_role'),
    ]

    operations = [
        migrations.CreateModel(
            name='StudentProfile',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('discipline', models.CharField(blank=True, max_length=100, verbose_name='رشته')),
                ('level', models.CharField(blank=True, max_length=100, verbose_name='سطح')),
                ('belt', models.CharField(blank=True, max_length=100, verbose_name='کمربند')),
                ('created_at', django_jalali.db.models.jDateTimeField(auto_now_add=True, verbose_name='زمان ایجاد')),
                ('updated_at', django_jalali.db.models.jDateTimeField(auto_now=True, verbose_name='زمان ویرایش')),
                ('user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='student_profile', to=settings.AUTH_USER_MODEL, verbose_name='هنرجو')),
            ],
            options={
                'verbose_name': 'پروفایل هنرجو',
                'verbose_name_plural': 'پروفایل‌های هنرجوها',
                'ordering': ['-updated_at'],
            },
        ),
    ]
