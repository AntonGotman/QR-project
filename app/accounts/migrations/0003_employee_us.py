import secrets

from django.db import migrations, models


def assign_numbers(apps, schema_editor):
    users = apps.get_model("accounts", "User").objects.using(schema_editor.connection.alias)
    for pk in users.filter(us__isnull=True).values_list("pk", flat=True).iterator():
        while True:
            number = f"{secrets.randbelow(100_000_000):08d}"
            if not users.filter(us=number).exists():
                users.filter(pk=pk).update(us=number)
                break


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_profile_avatar")]
    operations = [
        migrations.AddField("user", "us", models.CharField(max_length=8, null=True, unique=True, editable=False)),
        migrations.RunPython(assign_numbers, migrations.RunPython.noop),
        migrations.AlterField("user", "us", models.CharField(max_length=8, unique=True, editable=False)),
    ]
