# Профиль и рабочий интерфейс Indigo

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

## Результаты прогона

Код проверен на `b1f037afe9128656da6169cc9c61aa64b17c8ef6`. Образ Django `sha256:71a86379337cddf1bf35bd17a89f8b655e42ed4858aa46863de404c9cdf77a2d`.

- Django/MySQL 8.4.13 прошли 83 теста из 83. `check` и `makemigrations --check --dry-run` прошли. Есть прямые проверки чужой учётной записи, неправильного пароля, срока и повторного открытия ссылки, сбоя SMTP, отказа старого ящика с рабочей ссылкой для нового и приватности обращений. [Тесты доступа](../../app/accounts/test_profile_security.py)
- T15 прошёл в Chromium 390×844 и 1366×900 с Mailpit. Администратор инициировал смену, письмо со ссылкой пришло на новый адрес, уведомление — на старый. Подтверждение чужой сессией отклонено. Владелец подтвердил новым письмом и текущим паролем. Старый адрес оставался адресом восстановления до подтверждения. Прежняя ссылка восстановления после подтверждения стала недействительной. Пароль восстановлен по письму на новый адрес. [Сценарий](../../tests/scenarios/indigo_release.py)
- T01 и браузерная часть T02 прошли на предыдущем коммите `ddfe8e5`. Последующая правка меняла доступное имя ссылки места в каталоге. Код сканера в этих коммитах совпадает.
- T03, T07–T10 прошли в Chromium на `7056a7b` с обновлённой проверкой цвета статуса. Проверены выдача и возврат, создание каталога и печать меток, утеря, приём на стол и завершение проверки. Последующее изменение касается только SMTP и запуска прокси.
- Проверен переход с PR №13 `e90c952` с выданной дрелью. Compose переподключил тот же том `qrt-indigo-upgrade_mysql-data`. Поля исходного профиля, позиции, места, держатели, операции и события совпали, SHA-256 снимков `7bc71a954ae51c3b5a23ea5b3ad688f1952fbfade60109a1e0467ab197c3126a`.
- Gunicorn 27.0.1 и Caddy 2.10.2 приняли HTTPS с локальным доверенным сертификатом. Страница входа, авторизованный каталог, CSS и WASM дали 200, вход перенаправил в каталог, отсутствующая страница дала стилизованный 404. Проверены защищённый CSRF cookie и заголовок HSTS.

Для выпуска остаются фактический DNS и публичный сертификат, доставка в реальный почтовый ящик и приёмка на физическом телефоне. Push-уведомления и установка как PWA в этот перенос не входят.
