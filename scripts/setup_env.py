"""Create local Compose settings once, without printing or replacing credentials."""

from pathlib import Path
from secrets import token_urlsafe

path = Path(__file__).resolve().parents[1] / ".env"
try:
    with path.open("x", encoding="utf-8") as stream:
        path.chmod(0o600)
        for name in (
            "DJANGO_SECRET_KEY",
            "MYSQL_PASSWORD",
            "MYSQL_ROOT_PASSWORD",
            "ADMIN_PASSWORD",
        ):
            stream.write(f"{name}={token_urlsafe(48)}\n")
        stream.write("ADMIN_EMAIL=admin@workshop.test\n")
except FileExistsError:
    print("Файл .env уже существует.")
else:
    print("Настройки созданы в .env. Пароль первого входа находится в ADMIN_PASSWORD.")
