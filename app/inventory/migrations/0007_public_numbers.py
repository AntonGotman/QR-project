import secrets

from django.db import migrations, models


def assign_numbers(apps, schema_editor):
    for model_name, start in (("Item", 0), ("Place", 5_000_000_000)):
        rows = apps.get_model("inventory", model_name).objects.using(schema_editor.connection.alias)
        for pk in rows.filter(public_number=None).values_list("pk", flat=True).iterator():
            while True:
                number = start + secrets.randbelow(5_000_000_000)
                if not rows.filter(public_number=number).exists():
                    rows.filter(pk=pk).update(public_number=number)
                    break


class Migration(migrations.Migration):
    dependencies = [("inventory", "0006_refresh_stocktake_pdfs")]
    operations = [
        migrations.AddField(name="public_number", model_name=model,
                            field=models.PositiveBigIntegerField(unique=True, editable=False, null=True))
        for model in ("item", "place")
    ] + [migrations.RunPython(assign_numbers, migrations.RunPython.noop)] + [
        migrations.AlterField(name="public_number", model_name=model,
                              field=models.PositiveBigIntegerField(unique=True, editable=False))
        for model in ("item", "place")
    ] + [
        migrations.AddConstraint(model_name=model, constraint=models.CheckConstraint(
            name=model + "_number_range", condition=models.Q(public_number__range=bounds)))
        for model, bounds in (("item", (0, 4_999_999_999)), ("place", (5_000_000_000, 9_999_999_999)))
    ]
