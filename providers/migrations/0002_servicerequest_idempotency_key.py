from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('providers', '0001_initial')]

    operations = [
        migrations.AddField(
            model_name='servicerequest',
            name='idempotency_key',
            field=models.UUIDField(blank=True, null=True, unique=True, verbose_name='کلید یکتای درخواست'),
        ),
    ]
