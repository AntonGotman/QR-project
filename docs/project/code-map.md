# Карта кода QR-учёта

QR-учёт — Django-приложение для поэкземплярного учёта в мастерской. Django обслуживает страницы и формы, MySQL хранит состояние и историю, JavaScript управляет камерой и интерактивными элементами. Начните с таблицы сценариев, если известен экран или адрес. Для связей и ограничений таблиц откройте [карту базы данных](database.md).

## Что лежит в корне

| Путь | Назначение |
|---|---|
| [`app/`](../../app/) | Приложение Django. `config/` задаёт окружение, `accounts/` отвечает за сотрудников, `inventory/` — за учёт. Общие шаблоны и статика лежат в `templates/` и `static/`. |
| [`compose.yaml`](../../compose.yaml), [`compose.https.yaml`](../../compose.https.yaml) | Локальный стенд и самостоятельная конфигурация для запуска по HTTPS. |
| [`Dockerfile`](../../Dockerfile), [`requirements.txt`](../../requirements.txt), [`.dockerignore`](../../.dockerignore) | Сборка образа Django на Python 3.12, версии библиотек и исключения из контекста сборки. |
| [`docker/`](../../docker/) | Dockerfile для MySQL 8.4 и SQL, который при инициализации локального тома даёт пользователю `qr` права на тестовую базу `test_qr`. |
| [`scripts/`](../../scripts/) | Настройка окружения, операции с резервной копией и браузерный сценарий передачи. |
| [`docs/`](../README.md) | Карты кода и БД, ТЗ, эксплуатация, тестирование, практика, конкурс и архив. |
| [`.gitignore`](../../.gitignore) | Исключения Git для локальных настроек, резервных копий, кэшей и результатов `collectstatic`. |

## Как проходит запрос

```mermaid
flowchart LR
    Browser["Браузер: HTML, формы, камера"] --> Django["Django: config/urls.py"]
    Django --> Accounts["accounts: вход и сотрудники"]
    Django --> Inventory["inventory/urls.py: учёт"]
    Accounts --> DB[("MySQL: qr")]
    Inventory --> DB
    Accounts --> SMTP["SMTP: Mailpit или почтовый сервер"]
    Inventory --> PDF["WeasyPrint: PDF сверки"]
    PDF --> DB
```

| Файл | За что отвечает |
|---|---|
| [`app/manage.py`](../../app/manage.py), [`config/wsgi.py`](../../app/config/wsgi.py) | Точки входа команд Django и Gunicorn соответственно. |
| [`config/settings.py`](../../app/config/settings.py) | Приложения Django, MySQL, пользователь `accounts.User`, шаблоны, сессии, SMTP и настройки HTTPS. |
| [`config/urls.py`](../../app/config/urls.py), [`inventory/urls.py`](../../app/inventory/urls.py) | Корневые маршруты профиля и сотрудников. Корневой файл подключает маршруты учёта без префикса. |
| [`config/images.py`](../../app/config/images.py), [`config/logging.py`](../../app/config/logging.py) | Общая обработка загруженных изображений в JPEG и фильтрация журнала запросов сервера Django. |

Обработчик маршрута проверяет сессию и права, принимает форму или параметры запроса и возвращает шаблон, перенаправление, файл либо JSON. При изменении состояния обработчик обычно вызывает код предметной области. Исключения, которые удобно искать прямо в обработчиках, — правки справочника в `catalog.py` и профиля сотрудника в `administration.py`. Модели описывают поля и ограничения MySQL. [Модели сотрудников](../../app/accounts/models.py) · [Модели учёта](../../app/inventory/models.py)

## От экрана к коду и данным

| Сценарий и адрес | Обработчик и правила | Где смотреть результат |
|---|---|---|
| Регистрация, код из письма, вход и профиль. `/registration/`, `/registration/code/`, `/login/`, `/` | [`accounts/views.py`](../../app/accounts/views.py) — `register`, `verify`, `sign_in`, `profile`. [`accounts/forms.py`](../../app/accounts/forms.py) валидирует поля. [`accounts/services.py`](../../app/accounts/services.py) отправляет письмо и ведёт лимиты. | `Registration`, `RateLimit`, `User`, `Avatar`. [Форма](../../app/templates/form.html) · [Профиль](../../app/templates/profile.html) |
| Сотрудники, активация, блокировка, удаление, смена почты и восстановление. `/people/`, `/people/<pk>/`, `/confirm/<kind>/`, `/employees/<us>/` | [`accounts/administration.py`](../../app/accounts/administration.py) — `people`, `account`, `send_link`, `link`. [`accounts/views.py`](../../app/accounts/views.py) — `employee_status` и выдача аватара. | `User`, `AuditEvent`. Изменение доступа может затрагивать `Transfer`. [Карточка сотрудника](../../app/templates/account.html) · [Форма по ссылке](../../app/templates/account_link.html) |
| Поиск, карточки и журнал. `/workspace/`, `/items/<pk>/`, `/places/<pk>/`, `/my-items/`, `/in-use/`, `/journal/` | [`inventory/views.py`](../../app/inventory/views.py) — `search`, `item_view`, `place_view`, `mine`, `in_use`, `journal`. [`templatetags/history.py`](../../app/inventory/templatetags/history.py) форматирует различия и ссылки US в истории. | `Item` и его текущее место или держатель, `Event` для истории. [Поиск](../../app/templates/inventory/search.html) · [Карточка](../../app/templates/inventory/item.html) · [Ведомость места](../../app/templates/inventory/place.html) |
| Ведение каталога и массовые правила размещения. `/directory/` | [`catalog.py`](../../app/inventory/catalog.py) — `directory`, `edit`, `bulk_rules`. [`forms.py`](../../app/inventory/forms.py) валидирует карточки и правила. [`services.py`](../../app/inventory/services.py) содержит выборку подкатегорий и снимки правил. | `Category`, `PlaceType`, `Place`, `Item`, таблицы допустимых мест и типов, `Event`. [Справочник](../../app/templates/inventory/directory.html) · [Редактирование](../../app/templates/inventory/edit.html) · [Массовая правка](../../app/templates/inventory/bulk.html) |
| Сканер, этикетки и ссылки с QR. `/scanner/`, `/labels/…`, `/profile/qr.svg`, `/people/<pk>/label/`, `/q/…` | [`inventory/labels.py`](../../app/inventory/labels.py) строит SVG и распознаёт публичные и старые номера. Маршрут сканера и каталоговые этикетки в [`inventory/views.py`](../../app/inventory/views.py), персональные метки в [`accounts/views.py`](../../app/accounts/views.py) и [`accounts/administration.py`](../../app/accounts/administration.py). | Метка разрешается в `Item`, `Place` или `User`. [Экран сканера](../../app/templates/scanner.html) · [Этикетка предмета или места](../../app/templates/inventory/label.html) · [Этикетка сотрудника](../../app/templates/employee_label.html) |
| Размещение, получение, перемещение, возврат. `/items/<pk>/action/`, `/movement/confirm/`, `/movement/<key>/` | [`inventory/views.py`](../../app/inventory/views.py) — `prepare`, `confirmation`, `receipt`. [`inventory/services.py`](../../app/inventory/services.py) — `available_actions`, `record_movement`. | `Item`, `UsePeriod`, `Event`, счётчик `CatalogClock`. [Подтверждение](../../app/templates/inventory/confirm.html) · [Квитанция](../../app/templates/inventory/receipt.html) |
| Передача группы. `/transfers/`, `/transfers/new/`, `/transfers/<uuid>/` | [`transfer_views.py`](../../app/inventory/transfer_views.py) — форма, встречный скан и запросы состояния. [`transfers.py`](../../app/inventory/transfers.py) — состав группы, срок связи и завершение или отмена. | `Transfer`, `TransferLine`, текущие держатели `Item` и события передачи. [Начало передачи](../../app/templates/inventory/transfer_start.html) · [Статус передачи](../../app/templates/inventory/transfer.html) |
| Отсутствие, находки, ремонт, списание и восстановление. `/problems/`, `/archive/`, `/items/<pk>/problem/<action>/` | [`problem_views.py`](../../app/inventory/problem_views.py) принимает сообщение или решение. [`issues.py`](../../app/inventory/issues.py) — `apply_issue`, запись решения и связанные уведомления. | `Incident`, `Event`, `Item`, иногда `UsePeriod` и `Notice`. [Проблемы](../../app/templates/inventory/problems.html) · [Экран решения](../../app/templates/inventory/problem_action.html) · [Архив предметов](../../app/templates/inventory/archive.html) |
| Уведомления, отметка о прочтении и требование завершить работу. `/notices/`, `/notices/state/`, `/people/<pk>/notices/` | [`notice_views.py`](../../app/inventory/notice_views.py) — список, опрос состояния, отправка, подтверждение и снятие. [`issues.py`](../../app/inventory/issues.py) — `send_notice` и системная рассылка `notify`. | `Notice`, флаг `User.finish_required` и при соответствующих действиях `Transfer`. [Уведомления](../../app/templates/inventory/notices.html) · [Форма администратора](../../app/templates/inventory/send_notice.html) |
| Сверка мест, исправление расхождений и PDF. `/stocktakes/`, `/stocktakes/<pk>/summary/`, `/stocktakes/<pk>/report.pdf` | [`stocktake_views.py`](../../app/inventory/stocktake_views.py) — страницы обхода, предпросмотр, закрытие и выдача PDF. [`stocktakes.py`](../../app/inventory/stocktakes.py) — `open_stocktake`, `observe`, `reconcile`, `close_stocktake`. | `Stocktake`, `Observation`, история `Event`. [Обход](../../app/templates/inventory/stocktake.html) · [Общий шаблон результата](../../app/templates/inventory/stocktake_report.html) · [Обёртка PDF](../../app/templates/inventory/stocktake_pdf.html) |

Для поиска малоизвестной страницы найдите её адрес или имя маршрута в `urls.py`, затем в обработчике — вызов `render`, `redirect` или сервиса. В HTML имена маршрутов используются в тегах `{% url %}`.

### Пример. Выдача предмета

1. Сотрудник открывает `/scanner/`. При автосканировании браузер читает QR из видеопотока. Для снимка или файла браузер отправляет фото в `POST /scanner/photo/`, где [scan_photos.py](../../app/inventory/scan_photos.py) распознаёт QR через ZXing-C++. В обоих случаях `scanner.js` передаёт строку в форму текущего действия. На странице сканера `inventory.views.scanner` вызывает `parse_label` и открывает карточку по метке.
2. Действие на карточке ведёт к `prepare`, который создаёт подписанные параметры операции. `confirmation` проверяет их и передаёт в `record_movement`.
3. `record_movement` в одной транзакции проверяет права и версию предмета, открывает `UsePeriod`, записывает держателя в `Item` и сохраняет `Event`. Повтор той же команды возвращает прежнее событие.
4. Квитанция читается из события, а список «Мои предметы» — из текущих записей `Item`. [Путь в ручной проверке](../testing/manual-testing.md#4-сканирование-первое-размещение-и-выдача)

### Где проверяются права

- `User.status` задаёт состояние профиля (`waiting`, `active`, `blocked`, `deleted`). `can_work` требует активного статуса и отсутствия требования завершить работу. `can_manage` дополнительно требует `is_staff`. Для отдельных действий, включая удаление сотрудника, проверяется `is_superuser`. [Модель](../../app/accounts/models.py) · [Администрирование](../../app/accounts/administration.py)
- `worker_only` проверяет `can_work`, `active_only` — активный статус, `manager_only` — `can_manage`. Это позволяет оставить ограниченному сотруднику предусмотренный путь возврата. Сервисы изменений повторно проверяют состояние в транзакции, когда оно могло измениться после открытия формы. [Декораторы учёта](../../app/inventory/views.py) · [Правила движения](../../app/inventory/services.py)

## Шаблоны и JavaScript

[Базовый шаблон](../../app/templates/base.html) содержит навигацию и подключает [общие стили](../../app/static/workshop.css). Страницы и частичные шаблоны учёта находятся в [`templates/inventory/`](../../app/templates/inventory/). Профиль, сотрудники, регистрация и общие шаблоны расположены в [`templates/`](../../app/templates/).

| Скрипты | Назначение |
|---|---|
| [`camera.html`](../../app/templates/inventory/camera.html), [`scanner.js`](../../app/static/scanner.js), [`vendor/qr-scanner/`](../../app/static/vendor/qr-scanner/) | Общий блок для сканера, передачи, сверки и регистрации проблем. Управляет автосканированием, выбором камеры, съёмкой кадра и загрузкой фото на сервер. В `vendor/` лежат библиотека распознавания, worker и лицензия. |
| [`movement.js`](../../app/static/movement.js), [`transfer.js`](../../app/static/transfer.js) | Поведение формы подтверждения движения и обмен сигналами состояния передачи. |
| [`notices.js`](../../app/static/notices.js) | Периодическая проверка новых уведомлений и изменений доступа. |
| [`registration.js`](../../app/static/registration.js), [`confirm.js`](../../app/static/confirm.js) | Подсказки регистрации и обработка ссылки восстановления или смены почты. |
| [`avatar.js`](../../app/static/avatar.js), [`block-dialog.js`](../../app/static/block-dialog.js), [`print.js`](../../app/static/print.js) | Предпросмотр аватара, диалог блокировки, вызов печати. |

## Запуск, данные и инструменты

- Локальный Compose поднимает `web` с Django, `db` с MySQL и `mail` с Mailpit. При запуске `web` применяет миграции, вызывает `bootstrap_admin` и стартует на порту 8000. Mailpit показывает письма на порту 8025. Исходники `app/` подключаются в контейнер. [Локальный запуск](../../README.md#локальный-запуск-в-vs-code) · [Создание первого администратора](../../app/accounts/management/commands/bootstrap_admin.py)
- HTTPS-конфигурация использует Gunicorn с TLS, `collectstatic`, WhiteNoise и заданный SMTP. `PUBLIC_ORIGIN` задаёт адрес в QR и почтовых ссылках. При смене адреса проверьте уже напечатанные метки, поскольку сервер сверяет начало QR-ссылки с `PUBLIC_ORIGIN`. [Настройка HTTPS](../guides/operations.md#https-и-почта) · [Разбор QR](../../app/inventory/labels.py)
- `mysql_data` хранит MySQL. Пользовательские аватары, фото предметов и мест, снимки сверок и итоговые PDF находятся в БД. [Карта базы данных](database.md)
- [`scripts/setup_env.py`](../../scripts/setup_env.py) создаёт локальный `.env`. [`scripts/database.py`](../../scripts/database.py) делает сжатую копию MySQL и восстанавливает её в пустую БД. [`scripts/check_transfer_browser.py`](../../scripts/check_transfer_browser.py) проверяет передачу между двумя сессиями Chromium на демонстрационном стенде через Playwright. [Инструкция оператора](../guides/operations.md)
- [`docs/practice-report/`](../practice-report/README.md) содержит редакции отчёта, сборщик DOCX/PDF, шаблон, рисунки и снимки. В `practice/` учебные SQL-скрипты и проверка восстановления запускаются отдельно от кода Django. Отчёт содержит выгрузку схемы на дату практики. [Предметная база и учебные данные](database.md#база-приложения-и-учебные-данные)

## Где проверять изменения

| Область | Автотесты |
|---|---|
| Регистрация, доступ, профиль, восстановление | [`accounts/tests.py`](../../app/accounts/tests.py) |
| Справочник, метки, движение, версии и повтор запроса | [`inventory/tests.py`](../../app/inventory/tests.py) |
| Состав, отмена и подтверждение передачи | [`test_transfers.py`](../../app/inventory/test_transfers.py) |
| Обращения, архив и уведомления | [`test_issues.py`](../../app/inventory/test_issues.py) |
| Параллельные сверки, наблюдения, снимок и PDF | [`test_stocktakes.py`](../../app/inventory/test_stocktakes.py) |

На локальном стенде тесты запускаются командой `docker compose exec web python manage.py test accounts inventory --noinput` в отдельной БД `test_qr`. Ручные сценарии и протокол приёмки перечислены в [оглавлении документации](../README.md#тестирование).
