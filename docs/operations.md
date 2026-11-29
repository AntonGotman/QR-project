# Стенд Э1 и проверки

Сценарий «Узнать дрель» использует Python 3.12.12, Django 5.2.19 и MySQL 8.4.13. Нужны Docker и Docker Compose v2 с поддержкой `up --wait`. Compose публикует веб-стенд на `127.0.0.1:8021` и хранит MySQL в именованном томе. Веб-контейнер при запуске применяет миграции, а тестовые записи добавляются отдельной командой.

## Запуск из корня проекта

```sh
docker compose up --build -d --wait
docker compose exec -T web python app/manage.py seed_demo --labels-dir /tmp/qrtrail-labels
mkdir -p .demo-labels
docker compose cp web:/tmp/qrtrail-labels/. .demo-labels
```

Откройте `http://127.0.0.1:8021/`. Для входа используйте `demo-employee` и `qrtrail-demo-only`. Команда добавляет вымышленного сотрудника с правом просмотра и повторно выдаёт те же образцы. Это локальные реквизиты стенда. `docker compose down` останавливает стенд и сохраняет том с данными.

| Файл из `.demo-labels/` | Ожидаемый результат в сканере предмета |
| --- | --- |
| `drill-1.png`, `drill-1-copy.png` | «Дрель», `00000001`, «Стеллаж А» |
| `drill-2.png` | «Дрель», `00000002`, «Стеллаж Б» |
| `place-1.png`, `place-2.png` | Подсказка отсканировать предмет |
| `foreign-drill-1.png` | Подсказка о другой установке при совпадающем номере |
| `no-qr.png` | Подсказка выбрать другой снимок или запустить серверное распознавание. Сервер сообщает, что QR-код не найден |

`QRTRAIL_QR_ORIGIN` задаёт идентичность установки для меток. Для стенда это `https://qrtrail-a.example`. Параметр отделён от адреса браузера. `QRTRAIL_DEMO=1` включает локальный режим и разрешает `seed_demo`. Django читает секрет сессии из `DJANGO_SECRET_KEY`, имена веб-хостов из `DJANGO_ALLOWED_HOSTS`, а подключение к базе из `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_DATABASE`, `MYSQL_USER` и `MYSQL_PASSWORD`. [Настройки](../app/config/settings.py) · [Формат метки](architecture.md#формат-метки-э1-и-граница-установки)

## Проверки

```sh
docker compose config -q
docker compose exec -T web python app/manage.py check
docker compose exec -T web python app/manage.py makemigrations --check --dry-run
docker compose exec -T web python app/manage.py test scanning --noinput
```

Django создаёт отдельную MySQL-базу `qrtrailtest` и удаляет её после прогона. Права на неё выдаются при создании тома стенда. [Права тестовой БД](../ops/deploy/mysql-init.sql) · [Серверные проверки](../app/scanning/tests.py)

Для браузерной проверки нужны Python, FFmpeg и Chromium. Подготовьте метки и запустите проверку.

```sh
python -m venv .venv
.venv/bin/python -m pip install -r tests/scenarios/requirements.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python tests/scenarios/identify_drill.py
```

Для установленного Chromium можно передать `--chromium /usr/bin/chromium` и пропустить загрузку браузера. Скрипт входит через форму, использует кнопки сканера, проверяет выбор PNG и подаёт синтетический видеопоток в API камеры Chromium. Системный диалог телефона и физическая камера проверяются отдельно через HTTPS. [Браузерный сценарий](../tests/scenarios/identify_drill.py) · [Протоколы](testing/)

Окно камеры открывается в режиме «Авто». В режиме «Фото» наведите объектив на метку и нажмите «Сделать снимок». При нечитаемом кадре можно повторить снимок в том же окне. Список объективов появляется, когда браузер сообщает о нескольких видеоустройствах. Последний явно выбранный и успешно открытый объектив запоминается в браузере. Браузерный сценарий проверяет переключение потока на двух виртуальных камерах, повторное открытие и оба режима чтения. [Окно камеры](../app/scanning/static/scanning/camera.js)

## Зависимости и лицензии

- Для камеры и файла используется локальная копия Nimiq QR Scanner 1.4.2 из `develop`, включая worker и уведомление MIT. Браузер загружает её со стенда. [Файлы и лицензия](../app/scanning/static/scanning/vendor/qr-scanner/) · [Снимок develop](https://github.com/AntonGotman/QR-project/tree/2f4ba17f8b87ea13b248efc84a4d3df83240d274/app/static/vendor/qr-scanner)
- Для явного серверного распознавания файла используются Pillow (MIT-CMU), pillow-heif (BSD-3-Clause) и ZXing-C++ (Apache-2.0). Снимок обрабатывается в запросе. При локальном распознавании браузер передаёт строку QR.
- Django распространяется под BSD-3-Clause, mysqlclient — GPL-2.0-or-later, qrcode — BSD. Версии зависимостей зафиксированы в списке для сборки. [Зависимости](../requirements.txt)
