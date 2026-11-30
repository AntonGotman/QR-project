from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0005_instance_loss"),
    ]

    operations = [
        migrations.AddField(
            model_name="place", name="inspection_desk",
            field=models.BooleanField(editable=False, null=True, unique=True),
        ),
        migrations.AddConstraint(
            model_name="place",
            constraint=models.CheckConstraint(
                condition=models.Q(inspection_desk__isnull=True) | models.Q(inspection_desk=True),
                name="inspection_desk_marker",
            ),
        ),
        migrations.AlterField(
            model_name="instance", name="position",
            field=models.CharField(
                choices=[
                    ("awaiting_place", "Ожидает первичного размещения"), ("at_place", "На месте"),
                    ("with_holder", "У держателя"), ("under_inspection", "Проверяется"),
                ],
                default="at_place", max_length=16,
            ),
        ),
        migrations.AddConstraint(
            model_name="instance",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(position="awaiting_place", place__isnull=True, holder__isnull=True)
                    | models.Q(position="at_place", place__isnull=False, holder__isnull=True)
                    | models.Q(position="with_holder", place__isnull=True, holder__isnull=False)
                    | models.Q(position="under_inspection", place__isnull=False, holder__isnull=True)
                ),
                name="instance_position_matches_place_and_holder",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="instance", name="instance_position_matches_location",
        ),
    ]
