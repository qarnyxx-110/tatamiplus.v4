# Generated specifically for the live Tatami Plus migration history.
# IMPORTANT: do not remove or rename CoachPortfolio.club; existing values
# are preserved as legacy text until a human verifies a real Gym record.
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("coaches", "0002_alter_coachportfolio_years_experience"),
        ("gyms", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="coachportfolio",
            name="gym",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="coaches",
                to="gyms.gym",
                verbose_name="باشگاه محل فعالیت",
            ),
        ),
    ]
