# База данных QR-учёта

Приложение хранит данные в MySQL 8.4. Карта ниже соответствует схеме после миграций `accounts.0004_deleted_status` и `inventory.0007_public_numbers`. В чистой базе на MySQL 8.4.13 после этих миграций получились 29 таблиц, включая связующие и служебные таблицы Django. [Настройки подключения](../../app/config/settings.py) · [Карта кода](code-map.md)

## Связи между основными таблицами

На диаграммах показаны имена моделей. Точные SQL-имена и поля приведены ниже. Круг у связи означает, что она может отсутствовать, а разветвление показывает сторону со множеством записей.

```mermaid
erDiagram
    CATEGORY o|--o{ CATEGORY : "родитель"
    CATEGORY o|--o{ ITEM : "категория"
    PLACETYPE ||--o{ PLACE : "тип"
    PLACE o|--o{ ITEM : "текущее место"
    USER o|--o{ ITEM : "текущий держатель"
    ITEM ||--o{ USEPERIOD : "периоды выдачи"
    PLACE ||--o{ USEPERIOD : "место выдачи"
    USEPERIOD o|--o| ITEM : "текущий период"
    USER ||--o{ EVENT : "исполнитель"
    ITEM o|--o{ EVENT : "история предмета"
    USEPERIOD o|--o{ EVENT : "период выдачи"
```

```mermaid
erDiagram
    USER ||--o{ TRANSFER : "отправитель или получатель"
    TRANSFER ||--o{ TRANSFERLINE : "состав"
    ITEM ||--o{ TRANSFERLINE : "предмет"
    TRANSFER o|--o{ EVENT : "движения группы"
    EVENT ||--o| INCIDENT : "исходное событие"
    EVENT o|--o{ INCIDENT : "событие решения"
    EVENT o|--o{ NOTICE : "событие уведомления"
    USER ||--o{ NOTICE : "отправитель или получатель"
    USER ||--o{ STOCKTAKE : "проверяющий"
    STOCKTAKE ||--o{ OBSERVATION : "результаты обхода"
    PLACE ||--o{ OBSERVATION : "проверенное место"
    ITEM ||--o{ OBSERVATION : "проверенный предмет"
    EVENT o|--o{ OBSERVATION : "событие исправления"
```

Одна и та же связь на диаграмме может объединять разные роли. Например, отправитель и получатель передачи хранятся в двух отдельных FK. Связи «многие ко многим» приведены в таблицах ниже.

## Справочник таблиц и полей

Если первичный ключ отдельно не указан, это столбец `id`. Имена с `_id` в таблицах ниже — SQL-столбцы внешних ключей. В моделях Django соответствующее поле обычно называется без суффикса. UUID в MySQL хранится как `char(32)`, снимки и параметры операций — в столбцах `json`, фото и PDF — в `longblob`.

### Сотрудники и регистрация

Определения полей находятся в [`accounts/models.py`](../../app/accounts/models.py). Действия сотрудников и администраторов разобраны в [карте кода](code-map.md#от-экрана-к-коду-и-данным).

| Модель и SQL-таблица | Поля, ключи и назначение |
|---|---|
| `User` · `accounts_user` | Уникальные `username`, `email` и `us`. Профиль хранит `full_name`, `birth_date`, `position`. Поля `status`, `block_reason`, `finish_required`, `is_staff`, `is_superuser`, `is_active` управляют доступом. `pending_email`, `email_nonce`, `reset_nonce` обслуживают подтверждение адреса и восстановление. Унаследованные поля включают `password` с хешем, `last_login`, `date_joined`, `first_name` и `last_name`. |
| `Avatar` · `accounts_avatar` | `user_id` одновременно PK и FK на `User`. Один аватар на сотрудника, JPEG в `image`. |
| `Registration` · `accounts_registration` | PK `id` — UUID заявки, который хранится в сессии до подтверждения. В строке лежат `username`, `email`, `full_name`, `birth_date`, `position`, хеш `password`, хеш кода `code_digest`, `sent_at`, `attempts`, индексированное `created_at`. При успешном подтверждении создаётся `User`, заявка удаляется. |
| `RateLimit` · `accounts_ratelimit` | PK `key` — хеш ключа лимита. `starts_at` и `hits` задают окно и счётчик для входа, регистрации и отправки кода. |
| `AuditEvent` · `accounts_auditevent` | `actor_id` и `subject_id` ссылаются на `User` в ролях исполнителя и участника. `action`, `detail` и `created_at` описывают административное действие. |

### Каталог, текущее положение и история

| Модель и SQL-таблица | Поля, ключи и назначение |
|---|---|
| `Category` · `inventory_category` | `name` и необязательный `parent_id` на ту же таблицу образуют дерево категорий. |
| `PlaceType` · `inventory_placetype` | Уникальное `name` типа места. |
| `Place` · `inventory_place` | `name`, `description`, необязательное `photo`, признак зоны сдачи `is_zone`, `kind_id` → `PlaceType`, уникальный `public_number`. |
| `Item` · `inventory_item` | `name` индексируется. `kind` отличает экземпляр от комплекта, `description` включает состав комплекта. `photo`, `category_id` → `Category` и `unrestricted` описывают карточку и правила. `place_id` → `Place`, `holder_id` → `User`, уникальный `period_id` → `UsePeriod` описывают текущее положение. `technical`, `archived`, `missing` фиксируют состояние. `version` отслеживает изменения положения, `catalog_revision` — редакцию правил размещения и актуальность форм каталога. `public_number` уникален. |
| `inventory_item_allowed_places` | Связь `Item.allowed_places`. Уникальная пара `item_id` → `Item` и `place_id` → `Place`. |
| `inventory_item_allowed_types` | Связь `Item.allowed_types`. Уникальная пара `item_id` → `Item` и `placetype_id` → `PlaceType`. |
| `UsePeriod` · `inventory_useperiod` | `item_id` → `Item`, `source_id` → исходное `Place`, `started_at`, `ended_at`. Период открывается при получении, продолжается при передаче и закрывается при возврате или другом действии, снимающем закрепление. |
| `Event` · `inventory_event` | `actor_id` → `User`. Необязательные связи `item_id` → `Item`, `period_id` → `UsePeriod`, `transfer_id` → `Transfer`. Общие поля — `action`, `subject`, `created_at`, `reason`, снимки `before` и `after`, параметры `arguments`, ключ `request_key`, порядковый `sequence`. |
| `CatalogClock` · `inventory_catalogclock` | Строка `id=1` создаётся по необходимости. `sequence` — текущий номер последовательности событий, используемой при сверке. Строка блокируется в транзакциях, которые согласуют изменения учёта с открытием и закрытием сверок. |

### Передачи, обращения и уведомления

| Модель и SQL-таблица | Поля, ключи и назначение |
|---|---|
| `Transfer` · `inventory_transfer` | PK `id` — UUID группы. `sender_id` и `receiver_id` → `User`. Хранит `state`, `screen` (UUID экрана отправителя), `live_until`, `reason`, `created_at`, `finished_at`. |
| `TransferLine` · `inventory_transferline` | Уникальная пара `transfer_id` → `Transfer` и `item_id` → `Item`. `version` и `name` фиксируются при создании группы. |
| `Incident` · `inventory_incident` | `kind` различает отсутствие, находку, техническую проверку и архивную находку. Уникальный `event_id` → исходный `Event`, необязательные `resolution_id` → событие решения и `observed_place_id` → `Place`. `read_at` хранит отметку ознакомления. |
| `Notice` · `inventory_notice` | `sender_id`, `recipient_id`, необязательный `released_by_id` → `User`. `kind`, `text`, `created_at`, `acknowledged_at`, `released_at` описывают уведомление. `event_id` может ссылаться на действие учёта, `request_key` уникален при наличии. |

### Инвентаризация

| Модель и SQL-таблица | Поля, ключи и назначение |
|---|---|
| `Stocktake` · `inventory_stocktake` | `title`, `note`, `inspector_id` → `User`, даты `opened` и `closed`. `scope` хранит подписи мест, `baseline` — начальные размещения, `start_sequence` — стартовый номер журнала, `snapshot` — сохранённый итог. `pdf` содержит созданный файл. |
| `inventory_stocktake_places` | Связь `Stocktake.places`. Уникальная пара `stocktake_id` → `Stocktake` и `place_id` → `Place`. Используется для проверки пересечений открытых сверок. |
| `Observation` · `inventory_observation` | `stocktake_id` → `Stocktake`, `actor_id` → `User`, `item_id` → `Item`, `place_id` → `Place`. `version` и `expected` фиксируют проверяемое размещение. `method`, `result`, `note`, `created`, уникальный `request_key` описывают наблюдение. `correction_id` связывает его с событием исправления. |

Предметные модели со связями, индексами, допустимыми значениями и признаками `null` описаны в [`inventory/models.py`](../../app/inventory/models.py).

### Служебные таблицы Django

| SQL-таблица | Назначение |
|---|---|
| `django_migrations` | `app`, `name`, `applied` фиксируют применённые миграции. |
| `django_session` | PK `session_key`, содержимое `session_data` и срок `expire_date` для сессий Django. |
| `django_content_type` | Пары `app_label` и `model` для типов моделей. |
| `auth_group` | Группы Django, уникальное `name`. |
| `auth_permission` | Права Django. `content_type_id` → `django_content_type`, `codename`, `name`. |
| `auth_group_permissions` | Связь `group_id` → `auth_group` и `permission_id` → `auth_permission`. |
| `accounts_user_groups` | Связь `user_id` → `accounts_user` и `group_id` → `auth_group`. |
| `accounts_user_user_permissions` | Связь `user_id` → `accounts_user` и `permission_id` → `auth_permission`. |

Бизнес-права приложения проверяются по статусу, признакам администратора и текущим ограничениям доступа. [Где проверяются права](code-map.md#где-проверяются-права)

## Как сохраняется целостность

- **Внутренние ключи и номера для людей.** Внешние ключи хранят внутренние `id`. Для сотрудника QR использует восьмизначный строковый `us`, для предмета и места — `public_number`, отображаемый десятью цифрами с ведущими нулями. Диапазоны предметов и мест не пересекаются: 0–4 999 999 999 и 5 000 000 000–9 999 999 999. Это обеспечивают `item_number_range` и `place_number_range` вместе с уникальностью поля в каждой таблице. Старые метки с внутренними ключами поддерживаются. [Модели каталога](../../app/inventory/models.py) · [Разбор QR](../../app/inventory/labels.py)
- **Положение предмета.** `inventory_valid_custody` допускает предмет без держателя и открытого периода либо предмет с держателем и периодом при пустом `place_id`. При обычном размещении допустим конкретный пункт или его тип, либо включён режим `unrestricted`. Зона сдачи обслуживается отдельными сценариями. `record_movement` обновляет карточку, период и журнал в одной транзакции. [Правила и транзакция движения](../../app/inventory/services.py)
- **Повторы и параллельные действия.** У записи `Event` пара `actor_id` + `request_key` уникальна. Для движения с тем же ключом и параметрами сервис возвращает прежнюю запись. У наблюдений и уведомлений свои уникальные ключи. `CatalogClock` и блокировки строк согласуют одновременные изменения. `Event.sequence` уникален при наличии, а часть событий без перемещения хранится без порядкового номера. [Движение](../../app/inventory/services.py) · [Передача](../../app/inventory/transfers.py) · [Сверка](../../app/inventory/stocktakes.py)
- **Передача группы.** У группы может быть много строк `TransferLine`, но каждый предмет входит в неё один раз. При подтверждении сервис проверяет весь состав и версии, меняет держателей и пишет по событию на предмет в одной транзакции. `UsePeriod` остаётся тем же. [Сервис передачи](../../app/inventory/transfers.py)
- **Сверка.** `reconcile` сопоставляет начальный список, упорядоченные события и наблюдения по паре «предмет, версия размещения». После закрытия `snapshot` служит источником для итогового просмотра и PDF. PDF формируется при первом успешном скачивании и записывается в `Stocktake.pdf`. [Сведение результатов](../../app/inventory/stocktakes.py) · [Формирование PDF](../../app/inventory/stocktake_views.py)
- **История после списания или удаления.** Списание меняет `Item.archived`, удаление профиля меняет статус и отключает вход. Строки остаются для ссылок журнала, передач и сверок. Для предметных связей модели используют `on_delete=PROTECT`. У аватара связь с профилем определена через `CASCADE`. [Модели учёта](../../app/inventory/models.py) · [Удаление профиля](../../app/accounts/administration.py)

## Миграции

Django создаёт таблицы из миграций при запуске стенда. Старые миграции могут содержать поля прежней версии. Действующее состояние получается применением всей цепочки.

| Приложение | Порядок изменений |
|---|---|
| [`accounts`](../../app/accounts/migrations/) | `0001` создаёт пользователей, заявки, ограничения частоты и аудит. `0002` добавляет аватары. `0003` присваивает существующим сотрудникам US и требует уникальный US у каждого пользователя. `0004` добавляет состояние удалённого профиля. |
| [`inventory`](../../app/inventory/migrations/) | `0001` создаёт каталог, периоды и журнал. `0002` добавляет передачу групп. `0003` — обращения и уведомления. `0004` — сверки и наблюдения. `0005` — описание и фото места. `0006` после добавления US очищает сохранённые PDF для повторной сборки из снимков. `0007` заполняет публичные номера предметов и мест и закрепляет диапазоны. |

На запущенном локальном стенде из корня репозитория можно проверить применённые миграции и посмотреть SQL конкретной миграции:

```sh
docker compose exec web python manage.py showmigrations accounts inventory
docker compose exec web python manage.py makemigrations --check --dry-run
docker compose exec web python manage.py sqlmigrate inventory 0007
```

Фактические столбцы, индексы и ограничения видны через клиент MySQL. Для входа используйте пароль `MYSQL_PASSWORD` локального стенда. Эти запросы читают только метаданные.

```sh
docker compose exec db mysql --protocol=tcp -h 127.0.0.1 -u qr -p qr
```

```sql
SHOW TABLES;
SHOW CREATE TABLE inventory_item;
SHOW INDEX FROM inventory_event;
```

## База приложения и учебные данные

- `qr` — база приложения в томе `mysql_data` выбранного проекта Compose. Таблицы хранят текущие данные, историю, фото, снимки и PDF. Для копирования используется [`scripts/database.py`](../../scripts/database.py). [Инструкция по восстановлению](../guides/operations.md#резервная-копия-и-пробное-восстановление)
- `test_qr` — база тестов Django. Локальный образ MySQL выдаёт права на неё в [`docker/test-db.sql`](../../docker/test-db.sql). Тесты создают свою схему из миграций.
- `qr_practice` — учебная база, которую [`lab_check.py`](../practice-report/practice/lab_check.py) создаёт в одноразовом MySQL-контейнере. Скрипты из [`practice/sql/`](../practice-report/practice/sql/) демонстрируют изменение поля, заполнение, уникальность и права. Проверка восстановления в [`restore_check.py`](../practice-report/practice/restore_check.py) использует отдельный проект Compose.
- [Словарь полей отчёта](../practice-report/source/schema.tsv), [его список внешних ключей](../practice-report/source/foreign-keys.tsv) и [диаграмма Graphviz](../practice-report/source/figures/database.dot) фиксируют версию, проверенную во время практики. Для текущего состояния используйте модели, миграции и метаданные запущенной базы. [Материалы отчёта](../practice-report/README.md)
