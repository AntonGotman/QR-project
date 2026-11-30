from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0004_initial_placement"),
    ]

    operations = [
        migrations.AddField(
            model_name="instance", name="is_lost", field=models.BooleanField(default=False),
        ),
        migrations.AddConstraint(
            model_name="instance",
            constraint=models.CheckConstraint(
                condition=models.Q(is_lost=False) | models.Q(position="with_holder"),
                name="lost_instance_requires_holder",
            ),
        ),
    ]
