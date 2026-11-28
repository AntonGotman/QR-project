# AGENTS.md — QR-учёт

QR-учёт — приложение Django для поэкземплярного учёта инструментов и оборудования. Данные хранятся в MySQL. Интерфейс построен на шаблонах Django, CSS и JavaScript. Локальный стенд запускается через Docker Compose.

## С чего начать

1. Проверь корень репозитория и состояние рабочей копии командами `git rev-parse --show-toplevel` и `git status --short`. Сохраняй пользовательские изменения.
2. Для задачи по экрану или операции найди соответствующую строку в [карте кода](docs/project/code-map.md). Если известен только адрес или текст на экране, начни с `rg` по маршрутам, обработчикам и шаблонам. Читай файлы и тесты затронутого сценария.
3. Для изменений данных сначала открой [карту БД](docs/project/database.md), затем проверь модели и миграции. Для развёртывания и восстановления используй [руководство по эксплуатации](docs/guides/operations.md).

## Где искать

| Задача | Точка входа |
|---|---|
| Маршруты и настройки Django | [app/config/urls.py](app/config/urls.py), [app/inventory/urls.py](app/inventory/urls.py), [app/config/settings.py](app/config/settings.py) |
| Регистрация, вход, профиль, роли и сотрудники | [app/accounts/](app/accounts/) |
| Каталог, карточки, выдача и возврат | [app/inventory/views.py](app/inventory/views.py), [app/inventory/catalog.py](app/inventory/catalog.py), [app/inventory/services.py](app/inventory/services.py) |
| QR-метки, камера и распознавание по фото | [app/inventory/labels.py](app/inventory/labels.py), [app/templates/inventory/camera.html](app/templates/inventory/camera.html), [app/static/scanner.js](app/static/scanner.js), [app/inventory/scan_photos.py](app/inventory/scan_photos.py) |
| Передачи, сверки, обращения и уведомления | [app/inventory/](app/inventory/). Обработчики `*_views.py` принимают запросы, правила операций лежат в `transfers.py`, `stocktakes.py` и `issues.py`. |
| Разметка и стили | [app/templates/](app/templates/), [app/static/workshop.css](app/static/workshop.css) |
| Модели и миграции БД | `models.py` и `migrations/` в [app/accounts/](app/accounts/) и [app/inventory/](app/inventory/) |
| Документация, отчёт по практике и архив материалов | [docs/README.md](docs/README.md), [docs/practice-report/](docs/practice-report/), [docs/archive/](docs/archive/) |

## Запуск и проверка

Команды выполняй из корня репозитория. На Windows запусти Docker Desktop перед запуском Compose. При первой настройке скрипт создаёт `.env` и сохраняет его при повторном вызове.

```powershell
python .\scripts\setup_env.py
docker compose up -d --build
docker compose ps
docker compose exec web python manage.py check
docker compose exec web python manage.py test accounts inventory --noinput
```

В стандартной локальной конфигурации сайт доступен по `http://localhost:8000`, Mailpit — по `http://localhost:8025`. Тесты Django работают с отдельной БД `test_qr`. Для узкой проверки укажи нужный модуль, например `inventory.test_scan_photos`. Ручные сценарии лежат в [docs/testing/](docs/testing/).

Для полевых испытаний с телефона запускай `python .\scripts\field_trial.py`. Этот скрипт использует отдельную БД и `.env.field`, выводит временный HTTPS-адрес и пересобирает приложение. Печатай метки для текущего адреса стенда, поскольку сервер сверяет их с `PUBLIC_ORIGIN`. Остановка стенда с сохранением базы — `python .\scripts\field_trial.py --stop`.

При работе в Codex Cloud проверяй адрес фактически запущенного стенда. Команды облачного терминала выполняются в облаке. Для выполнения команд и доступа к Docker Desktop на Windows открой репозиторий в локальном чате Codex.

## Правила изменений

- Сохраняй действующие проверки прав, CSRF, транзакции и защиту от повторных операций. Изменения моделей оформляй миграциями Django. Обновляй карту кода и карту БД, если изменилась описанная в них структура.
- После изменения интерфейса проверь затронутый сценарий на узком и широком экране. Для QR учти автосканирование и фото. Отдельно укажи, какая проверка выполнена на реальном устройстве.
- Храни `.env`, `.env.field`, пароли, сертификатные ключи и дампы БД вне коммитов. Сохраняй существующие настройки и тома MySQL. Перед сбросом базы или удалением томов получи явное согласие пользователя.
- В финальном ответе кратко перечисли изменения и фактически выполненные проверки. Если пользователю нужна команда для Windows, дай готовую команду PowerShell.
