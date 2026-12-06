# Индивидуальный профиль и рабочий интерфейс Indigo

Источник оформления — [макет после доработок владельца](https://qrtrail-catalog-mockup.supplearmadillo32.chatgpt.site), версия Sites 20, коммит исходника `5872ecfed2ab5bb00e2f844f8dbc1f968b413519`. В приложение перенесены экраны и реальные маршруты Django. Письма идут через SMTP. Состояния проверяются на сервере.

## Воспроизведение

Тестовый проект использует MySQL 8.4.13 и Mailpit. В тестах нет рабочих адресов и паролей.

```sh
docker compose -p qrtrail-indigo-check up -d --build --wait
docker compose -p qrtrail-indigo-check exec -T web python app/manage.py check
docker compose -p qrtrail-indigo-check exec -T web python app/manage.py makemigrations --check --dry-run
docker compose -p qrtrail-indigo-check exec -T web python app/manage.py test accounts catalog scanning movements --noinput
```

Для браузерного T15 подготовьте вымышленные данные. Передайте тестовый пароль администратора в переменных `QRTRAIL_FIRST_ADMIN_PASSWORD` и `QRTRAIL_INDIGO_ADMIN_PASSWORD`.

```sh
docker compose -p qrtrail-indigo-check exec -T -e QRTRAIL_FIRST_ADMIN_PASSWORD web python app/manage.py bootstrap_admin --username indigo-admin --email indigo-admin@example.test
docker compose -p qrtrail-indigo-check exec -T web python app/manage.py seed_demo --labels-dir /tmp/indigo-labels
docker compose -p qrtrail-indigo-check exec -T web python app/manage.py shell -c 'from catalog.models import Instance, Place; place = Place.objects.get(number="00000001"); Instance.objects.get_or_create(number="12345678", defaults={"name": "Дрель Север", "place": place})'
docker compose -p qrtrail-indigo-check cp web:/tmp/indigo-labels /tmp/indigo-labels
python tests/scenarios/indigo_release.py --chromium /usr/bin/chromium --labels /tmp/indigo-labels
```

Для рабочей установки используйте образ `release` за Caddy. Нужны домен, сервер и секреты выбранного SMTP. [Инструкция оператора](../operations.md#рабочая-установка-за-https)
