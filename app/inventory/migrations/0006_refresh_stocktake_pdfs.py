from django.db import migrations


def refresh_pdfs(apps, schema_editor):
    # Regenerate printable reports from their preserved snapshots with public US labels.
    reports = apps.get_model("inventory", "Stocktake").objects.using(schema_editor.connection.alias)
    reports.filter(pdf__isnull=False).update(pdf=None)


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_employee_us"),
        ("inventory", "0005_place_description_photo"),
    ]
    operations = [migrations.RunPython(refresh_pdfs, migrations.RunPython.noop)]
