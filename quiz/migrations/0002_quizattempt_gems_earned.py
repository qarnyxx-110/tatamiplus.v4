from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('quiz', '0001_initial')]

    operations = [
        migrations.AddField(
            model_name='quizattempt',
            name='gems_earned',
            field=models.PositiveIntegerField(default=0, verbose_name='جم دریافتی'),
        ),
    ]
