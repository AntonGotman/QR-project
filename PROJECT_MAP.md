# Карта проекта QRTrail

Начните со строки своего сценария. Для реализованных шагов указаны вход, правило и проверка.

## Что лежит в ветке

```text
README.md                       вход для нового участника
AGENTS.md                       правила Astra и критерии ревью
PROJECT_MAP.md                  поиск по сценарию и правила размещения
compose.yaml                    стенд Django и MySQL
app/
  accounts/                     регистрация, проверка почты, роли и одобрение
  accounts/                     контроль доступа сотрудника
  catalog/                      номера, метки, модели и карточки
  config/                       настройки Django и маршруты
  movements/                    выдача, возврат, личный список и события
  scanning/                     камера, файл и проверка шага сканирования
ops/deploy/                     сборка стенда и настройка тестовой БД
tests/scenarios/                браузерная проверка Э1
docs/
  QRTrail_Development_Plan.md   этапы, зависимости и граница выпуска
  requirements.md               права, переходы, требования R01–R12
  glossary.md                   термины предметной области и разработки
  architecture.md               запись движения, данные и установка
  data-model.md                 словарь фактических данных
  acceptance.md                 методика T01–T13 и форма протокола
  operations.md                 команды запуска и проверок
  user-guide.md                 маршруты сотрудника и администратора
  testing/                      протоколы прогонов
  prototypes/                   самостоятельные макеты для согласования
  documents.md                  реестр документов и нормативных источников
  sources/
    QRTrail_Astra_Planning_Prompt.md
    QRTrail_Audit_and_Context.md
```

[Вход в проект](README.md) · [План](docs/QRTrail_Development_Plan.md) · [Глоссарий](docs/glossary.md) · [Реестр](docs/documents.md) · [Инструкция Astra](AGENTS.md)

## Поиск по сценарию

Общий вход в приложение — [страница входа](app/templates/registration/login.html). После входа [обработчик](app/accounts/profile_views.py) направляет одобренного сотрудника в каталог. [Проверка допуска и ролей](app/accounts/access.py) применяется на рабочих маршрутах. [Фокус полей входа и поиска](app/static/interface/indigo.css) использует общую рамку Indigo.

| Действие и пользовательский вход | Правило | Реализация или будущая область | Проверка |
| --- | --- | --- | --- |
| Открыть меню и перейти в каталог, сканер, «Мои предметы» или профиль | [R02](docs/requirements.md#r02) | [Маршруты и пункты по ролям](app/accounts/interface.py), [оболочка](app/templates/base.html), [профиль внизу меню](app/templates/interface/navigation.html), [выдвижное меню](app/static/interface/ui.js), [оформление Sites v20](app/static/interface/indigo.css) | [T15](docs/acceptance.md#t15), [парные снимки и протокол](docs/testing/sites-v20.md) |
| Создать первого администратора, зарегистрировать сотрудника и подтвердить его доступ | [R02](docs/requirements.md#r02), [роль и допуск](app/accounts/access.py) | [Первый администратор](app/accounts/management/commands/bootstrap_admin.py), [регистрация и статус](app/accounts/views.py), [экраны регистрации и допуска](app/accounts/templates/accounts/), [проверка почты](app/accounts/registration.py), [одобрение](app/accounts/approval.py) | [T06](docs/acceptance.md#t06), [Django](app/accounts/tests.py), [Chromium и Mailpit](tests/scenarios/employee_access.py) |
| Узнать дрель. [Открыть сканер](app/scanning/templates/scanning/scanner.html) по адресу `/scanner/`, включить камеру или выбрать файл | [R01, R03](docs/requirements.md#r01), [выбор единственного целого QR под прицелом](app/scanning/static/scanning/aim.js), [формат и установка](app/catalog/labels.py), [тип и поиск на шаге предмета](app/scanning/views.py) | [Состояния одного окна, остановка потока, объектив, фонарик и кадр](app/scanning/static/scanning/camera.js), [видоискатель 1:1, подсказка поверх кадра и кнопки](app/scanning/static/scanning/scanner.css) → [общая отправка QR из камеры и файла](app/scanning/static/scanning/scanner.js) → [маршрут карточки](app/catalog/urls.py) → [чтение экземпляра](app/catalog/views.py) и [карточка](app/catalog/templates/catalog/instance_card.html) | [T01, T02](docs/acceptance.md#t01), [Django](app/scanning/tests.py), [браузер](tests/scenarios/identify_drill.py), [прицел и управление камерой](tests/scenarios/aimed_scanner.py), [прогоны](docs/testing/) |
| Пройти макет интерфейса от входа до каталога, сканера, возврата и администрирования | [После первого выпуска](docs/QRTrail_Development_Plan.md#после-первого-выпуска) | [Самостоятельный HTML-макет](docs/prototypes/qrtrail.html) с вымышленными данными | [Chromium на узком и широком экране](tests/scenarios/prototype_navigation.py) |
| Открыть профили, подтвердить смену почты, сменить или восстановить пароль | [R13](docs/requirements.md#r13) | [Профили и ссылки](app/accounts/profile_views.py), [правила подтверждения](app/accounts/security.py), [профиль и настройки](app/accounts/templates/accounts/), [поля форм](app/templates/interface/form_fields.html) | [T15](docs/acceptance.md#t15), [сервер](app/accounts/test_profile_security.py), [Chromium и Mailpit](tests/scenarios/indigo_release.py) |
| Выбрать тему, звук, вибрацию и подсказки, установить приложение или проверить уведомление | [R01, R02](docs/requirements.md#r01) | [Общие настройки](app/accounts/templates/accounts/preferences.html), [выбор темы и параметров](app/static/interface/ui.js), [общий список темы и фильтров Indigo](app/static/interface/choices.js), [анимация переключателей](app/static/interface/indigo.css), [сигнал чтения](app/scanning/static/scanning/scanner.js), [установка и уведомление](app/static/interface/app-install.js), [офлайн-страница](app/static/interface/offline.html) | [Браузерные проверки](tests/scenarios/interface_preferences.py), [протокол v20](docs/testing/sites-v20.md) |
| Подать и обработать обращение | [R14](docs/requirements.md#r14) | [Мои обращения и администрирование](app/accounts/appeal_views.py), [список](app/accounts/templates/accounts/appeals.html) и [карточка обращения](app/accounts/templates/accounts/appeal_detail.html) | [T15](docs/acceptance.md#t15) |
| Увидеть отказ доступа, отсутствие страницы или конфликт возврата | [Проверка допусков](app/accounts/access.py), [отказ при возврате](app/movements/return_views.py) | [Шаблоны HTTP 400, 403, 404 и 500](app/templates/), [409 возврата](app/movements/templates/movements/return_error.html), [общее оформление ошибки](app/templates/interface/error.html) | [T04](docs/acceptance.md#t04), [T15](docs/acceptance.md#t15), [проверка экранов](docs/testing/sites-v20.md) |
| Запустить рабочую установку за HTTPS | [R11](docs/requirements.md#r11) | [Рабочий Compose](ops/deploy/compose.release.yaml), [настройки](ops/deploy/release.env.example), [порядок запуска и отката](docs/operations.md#рабочая-установка-за-https) | [Проверка варианта развёртывания](docs/testing/indigo-release.md) |
| Найти предмет или место, открыть карточку и ведомость, вернуться с запросом и фильтрами | [R01](docs/requirements.md#r01), [R02](docs/requirements.md#r02), [R04](docs/requirements.md#r04) | [Маршрут и допуск](app/catalog/urls.py) → [представления каталога и карточек](app/catalog/views.py) → [поиск, фильтры и возврат](app/catalog/search.py). [Общий шаблон каталога](app/catalog/templates/catalog/workspace_catalog.html), [карточка](app/catalog/templates/catalog/instance_card.html), [ведомость](app/catalog/templates/catalog/place_register.html), [выбор фильтров](app/static/interface/choices.js), [единое правило доступности](app/catalog/models.py) | [T14](docs/acceptance.md#t14), [Chromium и MySQL](tests/scenarios/catalog_search.py), [сервер](app/catalog/test_search.py) |
| Создать места и экземпляры, разместить впервые, найти карточку по номеру | [R01](docs/requirements.md#r01), [R04](docs/requirements.md#r04), [R08](docs/requirements.md#r08), [R11](docs/requirements.md#r11) | [Каталог администратора](app/catalog/administration.py), [формы](app/catalog/forms.py), [первичное размещение](app/movements/placement.py), [правило выдачи](app/movements/take.py) | [T07](docs/acceptance.md#t07), [Chromium и MySQL](tests/scenarios/catalog_startup.py), [сервер](app/catalog/tests.py) |
| Взять дрель из карточки после скана, сверить место, личный список и историю | [R04, R06, R12](docs/requirements.md#r04), [привязка к скану](app/movements/scan.py), [транзакция выдачи](app/movements/take.py), [общая запись движения и повтор](app/movements/commands.py) | [Карточка и подтверждение](app/catalog/templates/catalog/instance_card.html) → [POST выдачи и «Мои предметы»](app/movements/views.py), [ведомость и история карточки](app/catalog/views.py) | [Выдача в T03 и T05](docs/acceptance.md#t03-take), [Django/MySQL](app/movements/tests.py), [браузер](tests/scenarios/take_drill.py) |
| Вернуть дрель через «Мои предметы», затем открыть историю | [R05, R06, R12](docs/requirements.md#r05), [проверка двух сканов, держателя и транзакция возврата](app/movements/returns.py), [общая запись движения и повтор](app/movements/commands.py) | [Личный список](app/movements/templates/movements/my_items.html) → [старт, скан места и скан предмета](app/movements/return_views.py) → [порядок на экране](app/movements/templates/movements/return_heading.html) → [явное подтверждение](app/movements/templates/movements/return_confirm.html), [ведомость и история](app/catalog/views.py) | [T03, T04](docs/acceptance.md#t03-return), [Django/MySQL](app/movements/test_returns.py), [браузер](tests/scenarios/return_drill.py), [T15 через меню](tests/scenarios/indigo_release.py) |
| Повторить и оспорить движение при конкуренции, потере ответа и ошибке записи | [R06](docs/requirements.md#r06), [блокировки, поиск сохранённого итога и запись](app/movements/commands.py) | [Подтверждение выдачи](app/movements/views.py), [подтверждение возврата](app/movements/return_views.py) | [T05](docs/acceptance.md#t05-mysql), [прогон на MySQL](app/movements/test_t05.py) |
| Распечатать или скачать метку предмета и места | [R01](docs/requirements.md#r01), [R08](docs/requirements.md#r08), [формат](docs/architecture.md#paper-label) | [Кнопка карточки и ведомости](app/catalog/templates/catalog/print_button.html) → [права и генерация](app/catalog/administration.py) → [содержимое QR](app/catalog/labels.py), [общий SVG](app/catalog/templates/catalog/paper_label.svg), [предпросмотр](app/catalog/templates/catalog/label.html), [печать](app/catalog/static/catalog/label.css) | [T07 и T08](docs/acceptance.md#печать-в-t07-и-t08), [MySQL](app/catalog/tests.py), [протокол и PDF](docs/testing/labels.md) |
| Сообщить об утере из «Моих предметов» и перепечатать метку по полному номеру из «Каталога» | [R07](docs/requirements.md#r07), [R08](docs/requirements.md#r08), [R12](docs/requirements.md#r12) | [Подтверждение](app/movements/loss_views.py) → [право, держатель и повтор](app/movements/loss.py) → [запись отметки и истории](app/movements/commands.py). [Карточка с держателем](app/catalog/templates/catalog/instance_card.html), [поиск и печать](app/catalog/administration.py) | [T08](docs/acceptance.md#t08), [Chromium и MySQL](tests/scenarios/lost_drill.py), [сервер](app/movements/test_loss.py) |
| Зарегистрировать стол и принять доставленный предмет через «Приём на стол» в каталоге | [R09](docs/requirements.md#r09), [R12](docs/requirements.md#r12) | [Регистрация стола](app/catalog/administration.py), [скан и подтверждение](app/movements/intake_views.py) → [условия приёма и повтор](app/movements/intake.py) → [запись движения](app/movements/commands.py). [Карточка и история](app/catalog/templates/catalog/instance_card.html), [запрет выдачи](app/movements/take.py) | [T09](docs/acceptance.md#t09), [Chromium и MySQL](tests/scenarios/intake_drills.py), [сервер](app/movements/test_intake.py) |
| Завершить проверку предмета со стола из карточки администратора | [R04](docs/requirements.md#r04), [R10](docs/requirements.md#r10), [R12](docs/requirements.md#r12) | [Форма результата](app/movements/inspection_views.py) → [переход и повтор](app/movements/inspection.py) → [запись движения](app/movements/commands.py). [Положения и доступность](app/catalog/models.py), [серверная выдача](app/movements/take.py) | [T10](docs/acceptance.md#t10), [Chromium и MySQL](tests/scenarios/finish_inspections.py), [сервер](app/movements/test_inspection.py) |
| Развернуть стенд, начать с пустой БД и обновить каталог | [R11 и схема поставки](docs/architecture.md#чистый-запуск-обновление-и-восстановление) | [Compose](compose.yaml), [настройки](app/config/settings.py), миграции [доступа](app/accounts/migrations/), [каталога](app/catalog/migrations/) и [движений](app/movements/migrations/), [обновление в прежней папке](docs/operations.md#обновление-в-прежней-папке), [HTTPS для телефона](ops/deploy/qrtrail_phone.py) | [T06, T07](docs/acceptance.md#t06) |
| Поднять А и Б из одного образа и проверить границы установок | [R02](docs/requirements.md#r02), [R11](docs/requirements.md#r11) | [Два проекта Compose](ops/deploy/compose.installation.yaml), [настройки А и Б](ops/deploy/prepare_t11.py), [инструкция оператора](docs/operations.md#независимые-установки-и-t11). [Проверка QR](app/catalog/labels.py), [шаг возврата](app/movements/return_views.py) | [T11](docs/acceptance.md#t11), [Chromium и MySQL](tests/scenarios/installation_isolation.py) |
| Скопировать А, восстановить её в новый том и сверить Б | [R11](docs/requirements.md#r11), [R12](docs/requirements.md#r12) | [Копия и восстановление](ops/backup/installation.py), [Compose установки](ops/deploy/compose.installation.yaml), [инструкция оператора](docs/operations.md#резервная-копия-и-восстановление-t12) | [T12](docs/acceptance.md#t12), [Chromium и MySQL](tests/scenarios/installation_recovery.py) |
| Принять выпуск на устройстве владельца | [План Э4](docs/QRTrail_Development_Plan.md#этапы-и-условия-перехода) | [Руководство по ролям](docs/user-guide.md), [чек-лист телефона](docs/testing/rc1-phone-check.md), [лист этикеток](docs/testing/rc1-labels.pdf) | [T02](docs/acceptance.md#t02), [T13](docs/acceptance.md#t13), [сводка RC1](docs/testing/rc1-acceptance-2026-12-01.md) |

Для возврата T03 подтверждает перемещение, T04 проверяет причины отказа, T05 проверяет повтор после потери ответа. [Транзакция движения](docs/architecture.md#одна-запись-движения)

## Куда добавлять файлы при разработке

| Будущий путь от корня | Когда и что здесь появляется |
| --- | --- |
| `app/` | Работающее приложение. Внутри — предметные области из таблицы выше. Точки входа, правила, модели, миграции, локальные шаблоны, стили и тесты правила размещать в области владельца, с учётом соглашений Django. |
| `app/config/` | Настройки и подключение маршрутов приложения. Единственное место выбора параметров среды. Общие шаблоны или ресурсы заводить в `app/templates/` или `app/static/` при первом совместном использовании. |
| `tests/` | Сквозные и интеграционные проверки нескольких областей. Например, `tests/scenarios/` для браузерного цикла, `tests/installations/` для А/Б. В `tests/fixtures/` — только вымышленные данные, QR и образцы для повторяемых тестов. Тесты одного правила остаются при своей области. |
| `ops/` | Воспроизводимые материалы сборки, развёртывания и восстановления. Подкаталоги `deploy/` и `backup/` внутри него появляются с первой конфигурацией или процедурой. Образцы переменных содержат имена и безопасные примеры. |
| `docs/` | Поддерживаемая документация. Словарь данных и команды запуска появляются вместе с реализацией. Подробный перечень и имена файлов — в [реестре](docs/documents.md). |
| `docs/testing/` | Протоколы фактических проверок по версии и небольшие обезличенные свидетельства к ним. |
| `docs/sources/` | Присланные материалы с датой или версией в тексте. Новое решение отражается в требованиях или журнале решений. Исходный промпт и аудит читаются как исторические документы. |
| `.github/workflows/` | Автоматические проверки, когда та же команда уже воспроизводится локально. Обязательные для выбранных инструментов корневые файлы сборки, зависимостей и исключений добавлять с этими инструментами. |

**Вне Git.** Рабочая БД, копии, логи, загруженные фото и фотографии реальных этикеток живут в защищённом хранилище соответствующей установки. Секреты принадлежат окружению или менеджеру секретов. Образы публикуются в реестре, временные результаты и отчёты автоматизации — в хранилище артефактов прогона. Репозиторий хранит способы их воспроизведения и обезличенные свидетельства, необходимые для приёмки.

**Имена и навигация.** Для новых документов использовать короткие смысловые имена в нижнем регистре через дефис, для исходников — соглашения языка. Папку добавлять с первым содержательным файлом. В корне оставлять точки входа и файлы, которым этого требует инструмент. При переносе обновлять ссылки, при удалении сценария убирать его строку. Для поиска по тексту интерфейса использовать `rg -n`, для обзора путей — `rg --files`.
