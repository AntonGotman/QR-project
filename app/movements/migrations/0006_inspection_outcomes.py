from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0007_inspection_outcomes"),
        ("movements", "0005_intake"),
    ]

    operations = [
        migrations.AlterField(
            model_name="movementoperation", name="action",
            field=models.CharField(
                choices=[
                    ("initial_place", "Первичное размещение"), ("take", "Выдача"),
                    ("return", "Возврат"), ("report_loss", "Сообщение об утере"), ("intake", "Приём на стол"),
                    ("finish_check", "Завершение проверки"),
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
                    ("passed_placed", "Успешно с назначением места"),
                    ("passed_released", "Успешно без назначения места"), ("check_failed", "Неудовлетворительно"),
                ],
                max_length=16,
            ),
        ),
    ]
