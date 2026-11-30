from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0006_inspection_desk"),
    ]

    operations = [
        migrations.AlterField(
            model_name="instance", name="position",
            field=models.CharField(
                choices=[
                    ("awaiting_place", "Ожидает первичного размещения"), ("at_place", "На месте"),
                    ("with_holder", "У держателя"), ("under_inspection", "Проверяется"),
                    ("released", "Освобождён после проверки"), ("check_failed", "Проверка не пройдена"),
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
                    | models.Q(position="released", place__isnull=True, holder__isnull=True)
                    | models.Q(position="check_failed", place__isnull=False, holder__isnull=True)
                ),
                name="instance_inspection_position_consistent",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="instance", name="instance_position_matches_place_and_holder",
        ),
    ]
