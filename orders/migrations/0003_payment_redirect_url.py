from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('orders', '0002_payment_metadata')]

    operations = [
        migrations.AddField(
            model_name='payment',
            name='redirect_url',
            field=models.CharField(blank=True, max_length=500, verbose_name='آدرس بازگشت به درگاه'),
        ),
    ]
