# Запуск стенда доступа Э2

Compose создаёт отдельный проект `qrtrail-e2-access` со своим томом MySQL 8.4.13. Django применяет миграции при старте. Стенд запускается с пустым каталогом и без учётных записей. Mailpit принимает тестовые письма по SMTP внутри сети Compose. Его интерфейс и Django доступны с компьютера, на котором запущен стенд.

```sh
docker compose up -d --build --wait
docker compose exec web python app/manage.py bootstrap_admin --username t06-admin --email admin@example.test
```

Введите пароль в интерактивном запросе. Для автоматизированного запуска передайте `QRTRAIL_FIRST_ADMIN_PASSWORD` в окружение команды. Повтор с тем же логином и адресом сохраняет созданного администратора. [Команда создания](../app/accounts/management/commands/bootstrap_admin.py)

Откройте QRTrail по адресу `http://127.0.0.1:8030/`, а тестовый ящик — по `http://127.0.0.1:8034/`. Зарегистрируйте сотрудника с тестовым адресом, откройте письмо в Mailpit и нажмите «Подтвердить почту» на открывшейся странице. В отдельном браузерном сеансе войдите как администратор и одобрите заявку. Возвращайтесь к странице «Мой доступ» сотрудника для проверки каждого состояния.

Параметры `QRTRAIL_HTTP_PORT` и `QRTRAIL_MAIL_PORT` меняют локальные порты. При смене порта Django укажите соответствующий адрес в `QRTRAIL_PUBLIC_ORIGIN`. Адрес в письме берётся из этой настройки. Для установки с настоящими письмами нужны её HTTPS-адрес, отдельный `DJANGO_SECRET_KEY` и настройки SMTP `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` или `EMAIL_USE_SSL` и `DEFAULT_FROM_EMAIL`. Mailpit служит для проверки стенда. [Настройки](../app/config/settings.py)

## Проверки

```sh
docker compose exec -T web python app/manage.py check
docker compose exec -T web python app/manage.py makemigrations --check --dry-run
docker compose exec -T web python app/manage.py test accounts --noinput
```

Для браузерного прогона используйте свежий стенд, созданного выше администратора и его пароль в `QRTRAIL_T06_ADMIN_PASSWORD`. Задайте временный пароль тестового сотрудника в `QRTRAIL_T06_EMPLOYEE_PASSWORD`. Прогон создаёт сотрудника `employee-t06` и проводит его до одобрения.

```sh
python -m venv .venv
.venv/bin/python -m pip install -r tests/scenarios/requirements.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python tests/scenarios/employee_access.py
```

Для уже установленного Chromium добавьте `--chromium /usr/bin/chromium`. Параметр `--with-e1` проверяет также реальные маршруты сканера и выдачи на отдельной проверочной сборке с модулями Э1 и размещённой Д1. [Методика T06](acceptance.md#t06)

`docker compose down` останавливает стенд с сохранением тома MySQL.
