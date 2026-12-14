import secrets

from django.db import migrations, models, transaction


def assign_numbers(apps, schema_editor):
    db = schema_editor.connection.alias
    profiles = apps.get_model("accounts", "AccessProfile").objects.using(db)
    reservations = apps.get_model("identifiers", "Reservation").objects.using(db)
    with transaction.atomic(using=db):
        for pk in profiles.filter(number=None).values_list("pk", flat=True).iterator():
            for _ in range(12):
                number = f"{secrets.randbelow(100_000_000):08d}"
                _, reserved = reservations.get_or_create(number=number)
                if reserved:
                    profiles.filter(pk=pk).update(number=number)
                    break
            else:
                raise RuntimeError("Не удалось зарезервировать номер профиля. Повторите миграцию.")


class Migration(migrations.Migration):
    dependencies = [("accounts", "0003_accessprofile_number")]
    operations = [
        migrations.RunPython(assign_numbers),
        migrations.AlterField(
            model_name="accessprofile", name="number",
            field=models.CharField(editable=False, max_length=8, unique=True),
        ),
    ]
