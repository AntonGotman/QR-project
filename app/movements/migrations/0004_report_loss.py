from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0005_instance_loss"),
        ("movements", "0003_initial_placement"),
    ]

    operations = [
        migrations.AlterField(
            model_name="movementoperation",
            name="action",
            field=models.CharField(
                choices=[
                    ("initial_place", "Первичное размещение"), ("take", "Выдача"),
                    ("return", "Возврат"), ("report_loss", "Сообщение об утере"),
                ],
                max_length=16,
            ),
        ),
        migrations.AlterField(
            model_name="movementoperation",
            name="outcome",
            field=models.CharField(
                choices=[
                    ("placed", "Предмет размещён"), ("taken", "Предмет выдан"),
                    ("already_held", "Предмет уже выдан"), ("returned", "Предмет возвращён"),
                    ("loss_reported", "Утеря отмечена"),
                ],
                max_length=16,
            ),
        ),
    ]
