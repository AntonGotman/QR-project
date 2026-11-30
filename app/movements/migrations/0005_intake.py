import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0006_inspection_desk"),
        ("movements", "0004_report_loss"),
    ]

    operations = [
        migrations.AddField(
            model_name="movementoperation", name="reason",
            field=models.CharField(blank=True, default="", max_length=240),
        ),
        migrations.AddField(
            model_name="movementevent", name="previous_holder",
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="movementoperation", name="action",
            field=models.CharField(
                choices=[
                    ("initial_place", "Первичное размещение"), ("take", "Выдача"),
                    ("return", "Возврат"), ("report_loss", "Сообщение об утере"), ("intake", "Приём на стол"),
                ],
                max_length=16,
            ),
        ),
        migrations.AlterField(
            model_name="movementoperation", name="outcome",
            field=models.CharField(
                choices=[
                    ("placed", "Предмет размещён"), ("taken", "Предмет выдан"),
                    ("already_held", "Предмет уже выдан"), ("returned", "Предмет возвращён"),
                    ("loss_reported", "Утеря отмечена"), ("accepted", "Предмет принят на стол"),
                ],
                max_length=16,
            ),
        ),
    ]
