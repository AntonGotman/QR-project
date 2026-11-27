"""Start or stop the isolated field trial with a temporary HTTPS address."""

import argparse
import os
from pathlib import Path
import re
from secrets import token_urlsafe
import subprocess
import time
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ROOT / ".env.field-test"
COMPOSE = [
    "docker", "compose", "-p", "qr-camera-lab-field", "--env-file", str(SETTINGS),
    "-f", "compose.field.yaml",
]
CREDENTIALS = ("DJANGO_SECRET_KEY", "MYSQL_PASSWORD", "MYSQL_ROOT_PASSWORD", "ADMIN_PASSWORD")
TUNNEL_URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com\b")


def create_settings():
    try:
        with SETTINGS.open("x", encoding="utf-8") as stream:
            SETTINGS.chmod(0o600)
            for name in CREDENTIALS:
                stream.write(f"{name}={token_urlsafe(48)}\n")
            stream.write("ADMIN_EMAIL=admin@workshop.test\n")
    except FileExistsError:
        pass


def compose(*args, env, capture=False):
    result = subprocess.run(
        [*COMPOSE, *args], cwd=ROOT, env=env, check=True,
        encoding="utf-8", errors="replace",
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
    )
    return result.stdout if capture else None


def tunnel_address(env):
    if not compose("ps", "-q", "--status", "running", "tunnel", env=env, capture=True).strip():
        compose("up", "-d", "--force-recreate", "tunnel", env=env)
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        logs = compose("logs", "--no-color", "tunnel", env=env, capture=True)
        addresses = TUNNEL_URL.findall(logs)
        if addresses:
            return addresses[-1]
        time.sleep(2)
    raise RuntimeError("Cloudflare не выдал HTTPS-адрес. Журнал туннеля:\n" + logs)


def wait_for_login(origin):
    deadline = time.monotonic() + 120
    login = origin + "/login/"
    last_error = ""
    while time.monotonic() < deadline:
        try:
            with urlopen(login, timeout=8) as response:
                if response.url == login and "Вход в систему" in response.read().decode("utf-8"):
                    return
                last_error = f"Ответ {response.status} от {response.url}"
        except (URLError, OSError) as error:
            last_error = str(error)
        time.sleep(2)
    raise RuntimeError(f"Страница входа пока недоступна по адресу {login}. {last_error}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stop", action="store_true", help="Остановить стенд и сохранить его базу")
    args = parser.parse_args()
    env = os.environ.copy()
    for name in (*CREDENTIALS, "ADMIN_EMAIL", "QR_FIELD_ORIGIN", "QR_FIELD_HOST"):
        env.pop(name, None)

    try:
        if args.stop:
            if SETTINGS.exists():
                compose("down", env=env)
            return

        create_settings()
        try:
            compose("config", "--quiet", env=env)
        except subprocess.CalledProcessError as error:
            raise RuntimeError(
                "Docker Compose не принял compose.field.yaml. "
                "Проверьте сообщение выше и распакуйте свежий архив стенда."
            ) from error
        origin = tunnel_address(env)
        env["QR_FIELD_ORIGIN"] = origin
        env["QR_FIELD_HOST"] = urlsplit(origin).hostname
        compose("up", "-d", "--build", "web", env=env)
        wait_for_login(origin)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        if isinstance(error, subprocess.CalledProcessError) and error.output:
            print(error.output)
        parser.exit(1, f"{error}\n")

    print(f"Стенд готов: {origin}/login/")
    print(f"Логин admin. Пароль первого входа в ADMIN_PASSWORD файла {SETTINGS.name}.")
    print("Письма тестовой регистрации на ПК: http://127.0.0.1:18027")
    print("Остановить стенд: python scripts/field_trial.py --stop")


if __name__ == "__main__":
    main()
