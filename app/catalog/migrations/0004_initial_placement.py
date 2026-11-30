import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0003_instance_position_version"),
    ]

    operations = [
        migrations.AlterField(
            model_name="instance",
            name="position",
            field=models.CharField(
                choices=[
                    ("awaiting_place", "Ожидает первичного размещения"),
                    ("at_place", "На месте"),
                    ("with_holder", "У держателя"),
                ],
                default="at_place", max_length=16,
            ),
        ),
        migrations.AlterField(
            model_name="instance",
            name="place",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to="catalog.place",
            ),
        ),
        migrations.AlterField(
            model_name="instance",
            name="holder",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddConstraint(
            model_name="instance",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(position="awaiting_place", place__isnull=True, holder__isnull=True)
                    | models.Q(position="at_place", place__isnull=False, holder__isnull=True)
                    | models.Q(position="with_holder", place__isnull=True, holder__isnull=False)
                ),
                name="instance_position_matches_location",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="instance", name="instance_position_matches_place_or_holder",
        ),
    ]
