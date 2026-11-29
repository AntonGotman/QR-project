"""Run the QRTrail demo on this computer with a temporary Cloudflare HTTPS URL."""

import argparse
import os
import re
import subprocess
import time
from pathlib import Path
from secrets import token_urlsafe
from urllib.parse import urlsplit

ROOT = Path.cwd()
STATE = ROOT / ".git" / "qrtrail-phone"
CONFIG = STATE / "compose.yaml"
CREDENTIALS = STATE / "settings.env"
KEYS = ("QR_PHONE_DB", "QR_PHONE_ROOT", "QR_PHONE_SECRET", "QR_PHONE_PASSWORD")
TUNNEL_URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com\b")

OVERRIDE = """
services:
  db:
    environment:
      MYSQL_PASSWORD: ${QR_PHONE_DB:?}
      MYSQL_ROOT_PASSWORD: ${QR_PHONE_ROOT:?}
  web:
    ports: !reset []
    environment:
      MYSQL_PASSWORD: ${QR_PHONE_DB:?}
      DJANGO_SECRET_KEY: ${QR_PHONE_SECRET:?}
      DJANGO_ALLOWED_HOSTS: localhost,127.0.0.1,${QR_PHONE_HOST:-field.invalid}
      QR_PHONE_PASSWORD: ${QR_PHONE_PASSWORD:?}
    configs:
      - source: phone_settings
        target: /srv/qrtrail/app/config/phone.py
      - source: phone_seed
        target: /srv/qrtrail/phone_seed.py
    command:
      - sh
      - -ec
      - |
        python app/manage.py migrate --noinput --settings=config.phone
        python app/manage.py shell --settings=config.phone -c 'exec(open("/srv/qrtrail/phone_seed.py").read())'
        exec python app/manage.py runserver 0.0.0.0:8021 --noreload --insecure --settings=config.phone
  tunnel:
    image: cloudflare/cloudflared:latest
    command: ["tunnel", "--no-autoupdate", "--protocol", "http2", "--url", "http://web:8021"]
configs:
  phone_settings:
    content: |
      from config.settings import *
      DEBUG = False
      SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
      SESSION_COOKIE_SECURE = True
      CSRF_COOKIE_SECURE = True
  phone_seed:
    content: |
      import os
      from django.contrib.auth import get_user_model
      from django.core.management import call_command
      users = get_user_model().objects
      username = "demo-employee"
      if not users.filter(username=username).exists():
          call_command("seed_demo")
      employee = users.get(username=username)
      password = os.environ["QR_PHONE_PASSWORD"]
      if not employee.check_password(password):
          employee.set_password(password)
          employee.save(update_fields=["password"])
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stop", action="store_true", help="Остановить стенд и сохранить базу")
    args = parser.parse_args()

    if not (ROOT / "app/catalog/management/commands/seed_demo.py").is_file():
        parser.exit(1, "Открой PowerShell в папке QRTrail из PR №1 и запусти файл снова.\n")

    STATE.mkdir(exist_ok=True)
    if args.stop and not CREDENTIALS.exists():
        return

    try:
        with CREDENTIALS.open("x", encoding="utf-8") as settings:
            settings.writelines(f"{key}={token_urlsafe(30)}\n" for key in KEYS)
    except FileExistsError:
        pass

    CONFIG.write_text(OVERRIDE, encoding="utf-8")
    env = {key: value for key, value in os.environ.items() if key not in (*KEYS, "QR_PHONE_HOST")}
    command = [
        "docker", "compose", "-p", "qrtrail-phone", "--env-file", str(CREDENTIALS),
        "-f", str(ROOT / "compose.yaml"), "-f", str(CONFIG),
    ]

    def compose(*parts, capture=False):
        result = subprocess.run(
            [*command, *parts], cwd=ROOT, env=env, check=True,
            encoding="utf-8", errors="replace",
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.STDOUT if capture else None,
        )
        return result.stdout

    try:
        if args.stop:
            compose("down")
            return

        compose("up", "-d", "tunnel")
        deadline = time.monotonic() + 100
        while time.monotonic() < deadline:
            addresses = TUNNEL_URL.findall(compose("logs", "--no-color", "tunnel", capture=True))
            if addresses:
                origin = addresses[-1]
                break
            time.sleep(2)
        else:
            parser.exit(1, "Cloudflare не выдал HTTPS-адрес. Посмотри сообщения выше.\n")

        env["QR_PHONE_HOST"] = urlsplit(origin).hostname
        compose("up", "-d", "--build", "--wait", "--wait-timeout", "180", "web")

        settings = dict(line.split("=", 1) for line in CREDENTIALS.read_text(encoding="utf-8").splitlines())
        print(f"Открой на телефоне: {origin}/login/")
        print("Логин: demo-employee")
        print("Пароль: " + settings["QR_PHONE_PASSWORD"])
    except subprocess.CalledProcessError as error:
        if error.output:
            print(error.output)
        parser.exit(1, "Docker Compose остановился. Подробности в сообщениях выше.\n")
    except FileNotFoundError:
        parser.exit(1, "Запусти Docker Desktop и проверь, доступна ли команда docker в PowerShell.\n")


if __name__ == "__main__":
    main()
