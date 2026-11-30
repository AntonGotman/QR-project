from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0004_initial_placement"),
        ("movements", "0002_return"),
    ]

    operations = [
        migrations.AlterField(
            model_name="movementoperation",
            name="action",
            field=models.CharField(
                choices=[
                    ("initial_place", "Первичное размещение"), ("take", "Выдача"), ("return", "Возврат"),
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
                ],
                max_length=16,
            ),
        ),
    ]
