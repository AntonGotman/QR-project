# Стенд QRTrail и проверки

Стенд использует Python 3.12.12, Django 5.2.19, MySQL 8.4.13 и тестовую почту Mailpit. Нужны Docker и Docker Compose v2 с поддержкой `up --wait`. По умолчанию QRTrail доступен на `http://127.0.0.1:8030`, Mailpit — на `http://127.0.0.1:8034`. Compose хранит MySQL в отдельном именованном томе. Django применяет миграции при запуске.

## Рабочая установка за HTTPS

Вариант для Linux-сервера с Docker Compose, доменом и внешним SMTP. DNS домена должен указывать на сервер. Caddy принимает входящие подключения на 80 и 443, получает и обновляет сертификат. Gunicorn запускает Django с выключенным демонстрационным режимом, WhiteNoise раздаёт собранные статические файлы. MySQL и Django доступны только внутри сети проекта Compose.

Сохраните прежние секрет Django, идентификатор QR, реквизиты MySQL, имя проекта Compose и том при обновлении существующей установки. При смене схемы развёртывания сначала проверьте восстановление копии и запуск на копии. На чистой установке создайте новые случайные секрет Django, пароль пользователя MySQL и пароль root. Подготовьте отдельный файл настроек вне репозитория с правами `0600`. Возьмите поля из [образца](../ops/deploy/release.env.example).

```sh
release_commit="$(git rev-parse HEAD)"
docker build --target release -f ops/deploy/Dockerfile -t "qrtrail-release:$release_commit" .
release_env=/path/to/qrtrail-release.env
project=qrtrail
docker compose -p "$project" --env-file "$release_env" -f ops/deploy/compose.release.yaml config -q
docker compose -p "$project" --env-file "$release_env" -f ops/deploy/compose.release.yaml up -d --wait
```

Укажите построенный тег в `QRTRAIL_RELEASE_IMAGE`. Для переноса на другой сервер передайте образ через реестр или `docker image save` и `docker image load`. При первом запуске заведите администратора командой `bootstrap_admin` как в разделе T06, используя тот же проект и файл настроек. Секрет SMTP передавайте через файл настроек, отдельно от образа и Git.

После запуска проверьте `https://домен/login/`, вход, скан существующей метки и выдачу с возвратом на тестовом предмете. Для учётной записи, подготовленной к проверке, получите письмо регистрации, уведомление о смене адреса и письмо восстановления во внешнем ящике. Сохраните рабочий образ и резервную копию. [Обновление и откат](#обновление-и-откат-установки-из-образа)

## Обновление в прежней папке

Перед переходом на автоматическую нумерацию сохраните резервную копию по T12. На копии пройдите [проверку миграций](testing/public-numbers.md). Остановите запись, сохраните имя проекта Compose, том, QR-домен и настройки. Обычный запуск применит миграции. Убедитесь, что прежние метки читаются и у профилей появились номера US. Повторять seed_demo на заполненной базе для обновления не требуется. После появления десятизначных номеров прежний код их не распознаёт. Для отката используйте соответствующую версию кода и резервную копию до перехода. Сначала отдельно сохраните новые операции.

После обновления кода запустите Compose из той же папки, в которой поднимали стенд Э1. Если при первом запуске использовали `-p` или `COMPOSE_PROJECT_NAME`, сохраните прежнее значение. Compose подключит существующий том MySQL, а Django применит недостающие миграции. Та же команда подходит для повторного запуска.

```sh
docker compose up --build -d --wait
```

Если том уже создан предыдущей версией Э2 с именем проекта `qrtrail-e2-access`, запустите его командой `docker compose -p qrtrail-e2-access up --build -d --wait`.

## Обновление и откат установки из образа

Перед обновлением запишите версию образа и SHA, адрес приложения, QR-адрес, имя проекта и том MySQL. Сохраните прежний образ в реестре или в архиве `docker image save`. Согласуйте окно без записи, выполните контрольную копию и проверьте восстановление в отдельном проекте. Сохраните рабочий файл настроек и секреты в хранилище установки. [Резервная копия и восстановление](#резервная-копия-и-восстановление-t12)

Для локальной конфигурации независимой установки ниже `project` означает её постоянное имя Compose, а `next_env` — файл с прежними настройками установки и новым `QRTRAIL_IMAGE`. Укажите версию образа, привязанную к коммиту или digest.

```sh
docker compose -f ops/deploy/compose.installation.yaml --env-file "$next_env" -p "$project" config -q
docker compose -f ops/deploy/compose.installation.yaml --env-file "$next_env" -p "$project" up -d --wait
```

На контрольной копии и после обновления проверьте вход, исходный QR, полные номера, положение и историю. Откройте ведомость места и личный список сотрудника. Запишите итог и версию образа.

Если на копии подтверждена совместимость прежней версии со схемой после обновления, верните сохранённый файл `previous_env` с прежним `QRTRAIL_IMAGE`. Используйте то же имя проекта и том MySQL.

```sh
docker compose -f ops/deploy/compose.installation.yaml --env-file "$previous_env" -p "$project" config -q
docker compose -f ops/deploy/compose.installation.yaml --env-file "$previous_env" -p "$project" up -d --wait
```

Сверьте версию запущенного образа и том, повторите вход, чтение QR и проверку учёта. Если схема несовместима или совместимость ещё предстоит проверить, восстановите копию до обновления в новом проекте с прежним образом и QR-идентификатором. Согласуйте судьбу записей, созданных после копии, до переключения рабочего адреса. Время остановки, целевое время восстановления и предел допустимой потери данных определяет оператор пилота. [Восстановление в новый том](#резервная-копия-и-восстановление-t12)

## Запуск чистого демонстрационного стенда

Выберите новое имя проекта через `-p` для отдельной MySQL. Далее команды используют имя `qrtrail-demo`.

```sh
docker compose -p qrtrail-demo up --build -d --wait
docker compose -p qrtrail-demo exec -T web python app/manage.py seed_demo --legacy --labels-dir /tmp/qrtrail-labels
mkdir -p .demo-labels
docker compose -p qrtrail-demo cp web:/tmp/qrtrail-labels/. .demo-labels
```

Для сценариев с заранее известными кодами флаг `--legacy` загружает прежние тестовые пары. На чистой базе без этого флага создаются четыре случайных десятизначных номера. Сверяйте их по выводу команды, используйте файлы из того же запуска. Для повторного заполнения сохраните служебные описания демонстрационных мест и инвентарные номера демонстрационных дрелей. В реальной установке заполнение отключено.

Откройте `http://127.0.0.1:8030/`. Для входа используйте `demo-employee` и `qrtrail-demo-only`. Команда добавляет вымышленного сотрудника с подтверждённым профилем и правами просмотра и выдачи. На копии старого демонстрационного стенда повторите `seed_demo` после миграции, чтобы обновить доступ этого сотрудника и получить те же тестовые метки. Повторное заполнение сохраняет выданные дрели у держателя. `docker compose -p qrtrail-demo down` останавливает стенд и сохраняет том с данными.

| Файл из `.demo-labels/` | Ожидаемая проверка |
| --- | --- |
| `drill-1.png`, `drill-1-copy.png` | «Дрель», `00000001`, «Стеллаж А» |
| `drill-2.png` | «Дрель», `00000002`, «Стеллаж Б» |
| `place-1.png`, `place-2.png` | Подсказка отсканировать предмет |
| `foreign-drill-1.png` | Подсказка о другой установке при совпадающем номере |
| `foreign-place-2.png` | Подсказка о другой установке на шаге места возврата |
| `no-qr.png` | Подсказка выбрать другой снимок или запустить серверное распознавание. Сервер сообщает, что QR-код не найден |

`QRTRAIL_QR_ORIGIN` задаёт идентичность установки для меток. Для стенда это `https://qrtrail-a.example`. Параметр отделён от адреса браузера. `QRTRAIL_DEMO=1` включает локальный режим и разрешает `seed_demo`. Django читает секрет сессии из `DJANGO_SECRET_KEY`, имена веб-хостов из `DJANGO_ALLOWED_HOSTS`, а подключение к базе из `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_DATABASE`, `MYSQL_USER` и `MYSQL_PASSWORD`. [Настройки](../app/config/settings.py) · [Формат метки](architecture.md#формат-метки-э1-и-граница-установки)

## Временный HTTPS-стенд на телефоне

Из корня QRTrail при запущенном Docker Desktop выполни в PowerShell. На ПК нужны Python 3 и актуальный Docker Compose.

```powershell
py .\ops\deploy\qrtrail_phone.py
```

Открой напечатанную HTTPS-ссылку на телефоне и войди с выданными логином и паролем. Строка «Тестовая почта на этом ПК» содержит адрес Mailpit. Открой его в браузере компьютера. Если после перезапуска письмо отсутствует или его ссылка ведёт на прежний адрес, на странице «Мой доступ» нажми «Отправить письмо снова». Стенд использует Cloudflare Quick Tunnel и отдельный том MySQL с демонстрационными данными. Настройки и пароль хранятся локально в `.git/qrtrail-phone/settings.env`. Команда остановки сохраняет данные.

```powershell
py .\ops\deploy\qrtrail_phone.py --stop
```

### Обновление существующего телефонного стенда

Используйте прежнюю папку с `.git/qrtrail-phone/settings.env`, тот же Docker Desktop и тот же контекст Docker. Убедитесь, что рабочая копия чистая и том проекта существует. Сначала получите нужную ветку и проверьте SHA по сообщению о приёмке. Затем остановите стенд командой выше, переключите рабочую копию на проверенный SHA и запустите тот же скрипт повторно. Он пересоберёт приложение, применит миграции и напечатает временную HTTPS-ссылку. При смене адреса браузер может заново запросить вход и разрешение камеры.

Не удаляйте том MySQL и локальные настройки. Если папка или том отсутствуют, проверьте расположение стенда до запуска. [Проверка обновления со столом](testing/scanner-desk.md).

### Запуск кандидата RC1 в отдельном проекте

Откройте PowerShell в папке, где можно создать новый каталог `QRTrail-RC1`. При запущенном Docker Desktop выполните команды. Временная копия скрипта задаёт отдельное имя проекта Compose, чтобы тест получил свой том MySQL.

```powershell
git clone --branch QRTrail https://github.com/AntonGotman/QR-project.git QRTrail-RC1
if ($LASTEXITCODE -ne 0) { throw 'Не удалось скачать репозиторий' }
Set-Location -LiteralPath '.\QRTrail-RC1'
git switch --detach 8db962533904441879d6181faf816eef90cb296d
if ($LASTEXITCODE -ne 0) { throw 'Не удалось открыть RC1' }
$launcher = Join-Path $env:TEMP 'qrtrail-rc1-phone.py'
(Get-Content -Raw '.\ops\deploy\qrtrail_phone.py').Replace('"-p", "qrtrail-phone"', '"-p", "qrtrail-phone-rc1"') |
    Set-Content -LiteralPath $launcher -Encoding UTF8
py $launcher
```

Откройте адрес из строки «Открой на телефоне». Войдите как `demo-employee` с паролем из терминала. Для остановки из папки `QRTrail-RC1` выполните `py "$env:TEMP\qrtrail-rc1-phone.py" --stop`. [Чек-лист](testing/rc1-phone-check.md) · [Четыре этикетки](testing/rc1-labels.pdf)

Для проверки маршрута администратора создайте тестового администратора в запущенном стенде. Команда запрашивает пароль дважды.

```powershell
docker compose -p qrtrail-phone-rc1 --env-file .git\qrtrail-phone\settings.env -f compose.yaml -f .git\qrtrail-phone\compose.yaml exec web python app/manage.py bootstrap_admin --username demo-admin --email demo-admin@example.test
```

## Первый администратор и T06

На отдельном стенде создайте первого администратора. Для чистого прогона используйте новое имя проекта. Команда интерактивно запрашивает пароль. Для автоматизации передайте `QRTRAIL_FIRST_ADMIN_PASSWORD` в окружение команды. Повтор с тем же логином и адресом сохраняет созданного администратора.

```sh
docker compose -p qrtrail-t06 up --build -d --wait
docker compose -p qrtrail-t06 exec web python app/manage.py bootstrap_admin --username t06-admin --email admin@example.test
```

Зарегистрируйте сотрудника, откройте письмо в Mailpit и подтвердите адрес. В отдельном сеансе войдите как администратор и одобрите заявку. Страница «Мой доступ» меняется после каждого подтверждения. Для автоматизированного прогона задайте `QRTRAIL_T06_ADMIN_PASSWORD` и `QRTRAIL_T06_EMPLOYEE_PASSWORD`. Параметр `--with-e1` проверяет сканер и прямой POST выдачи. В этой копии стенда нужна свободная Д1 с номером `00000001`. Сценарий оставляет её выданной.

```sh
docker compose -p qrtrail-t06 exec -T web python app/manage.py seed_demo --legacy
python tests/scenarios/employee_access.py --with-e1 --chromium /usr/bin/chromium
```

Параметры `QRTRAIL_HTTP_PORT` и `QRTRAIL_MAIL_PORT` меняют порты. При смене порта Django задайте соответствующий `QRTRAIL_PUBLIC_ORIGIN`. Для реальной доставки задайте HTTPS-адрес установки и отдельный `DJANGO_SECRET_KEY`. Передайте параметры согласованного провайдера в окружение сервиса `web` через дополнение к Compose. Это `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, настройка шифрования `EMAIL_USE_TLS` или `EMAIL_USE_SSL` и `DEFAULT_FROM_EMAIL`. Тестовые Compose-конфигурации используют Mailpit. [Настройки](../app/config/settings.py)

## Чистый каталог и T07

Возьмите новое имя проекта Compose. Запустите стенд и создайте первого администратора. Для этого сценария используйте пустую MySQL.

```sh
docker compose -p qrtrail-t07 up --build -d --wait
docker compose -p qrtrail-t07 exec web python app/manage.py bootstrap_admin --username t07-admin --email admin@example.test
```

1. Войдите как администратор и откройте «Мой доступ» → «Каталог». Через «Новое место» заведите «Стеллаж А» и «Стеллаж Б» и запишите назначенные номера.
2. Через «Новый предмет» заведите две карточки «Дрель» и сверьте два новых номера. В каждой карточке выберите «Первичное размещение» и укажите один из стеллажей. Д1 разместите на М1, Д2 на М2.
3. Откройте «Этикетка предмета» или «Этикетка места» и нажмите «Печать». По кнопке «Скачать PNG» можно сохранить QR, например для сканирования через «Выбрать файл». Для повторной печати найдите запись по полному номеру в каталоге и откройте её этикетку.
4. Зарегистрируйтесь как сотрудник в отдельном сеансе, подтвердите адрес через Mailpit и одобрите сотрудника из аккаунта администратора. Сотрудник сканирует QR Д1 и нажимает «Взять». В «Моих предметах» начинает возврат и сканирует метку М2, затем метку Д1.

Для проверки обоих поколений меток используйте отдельную установку с демонстрационными данными и [сценарий публичных номеров](testing/public-numbers.md). Старые сценарии, использующие ручной ввод и совпадающие номера при создании, воспроизводятся на соответствующих исторических версиях.

[Методика T07](acceptance.md#t07)

## Независимые установки и T11

Локальный стенд T11 использует loopback-адреса и два экземпляра Mailpit. Один образ Django запускается в двух проектах Compose. Для каждой установки создаются отдельные сеть, том MySQL, схема, пользователь и секреты.

```sh
image="qrtrail-t11:$(git rev-parse --short HEAD)"
docker build --target web -t "$image" -f ops/deploy/Dockerfile .
settings="$(mktemp -d)/installations"
python ops/deploy/prepare_t11.py "$settings" --image "$image"

docker compose -f ops/deploy/compose.installation.yaml --env-file "$settings/a.env" -p qrtrail-t11-a up -d --wait
docker compose -f ops/deploy/compose.installation.yaml --env-file "$settings/b.env" -p qrtrail-t11-b up -d --wait
```

Файлы создаются вне рабочей копии с правами `0600`. Для перезапуска укажите те же файлы и имена проектов. MySQL создаёт схему и пользователя при первом запуске с пустым томом. Переменные, уже экспортированные в оболочке, имеют приоритет над `--env-file`. Для независимых параметров используйте чистую оболочку.

| Установка | Приложение | QR | MySQL | Mailpit |
| --- | --- | --- | --- | --- |
| А | `http://localhost:8070` | `https://qrtrail-a.example` | `qrtrail_a`, `qrtrail_a_app`, `qrtrail-t11-a_mysql-data` | `http://127.0.0.1:8072` |
| Б | `http://127.0.0.1:8071` | `https://qrtrail-b.example` | `qrtrail_b`, `qrtrail_b_app`, `qrtrail-t11-b_mysql-data` | `http://127.0.0.1:8073` |

Укажите `--base-port` при подготовке файлов, если четыре локальных порта заняты. Для рабочих установок закрепите отдельные постоянные HTTPS-адреса приложения и QR, настройте рабочую доставку и сохраните секреты в хранилище установки. [Схема поставки](architecture.md#чистый-запуск-обновление-и-восстановление)

Сценарий запускается на двух пустых каталогах. Он создаёт администраторов и сотрудников, подтверждает почту в Mailpit, выдаёт по одному предмету и проверяет три границы. В «Моих предметах» останутся выданные экземпляры. Для повторного прогона задайте новые имена проектов при запуске и передайте их через `--a-project` и `--b-project`.

```sh
python tests/scenarios/installation_isolation.py "$settings" --chromium /usr/bin/chromium
```

Остановка сохраняет оба тома.

```sh
docker compose -f ops/deploy/compose.installation.yaml --env-file "$settings/a.env" -p qrtrail-t11-a down
docker compose -f ops/deploy/compose.installation.yaml --env-file "$settings/b.env" -p qrtrail-t11-b down
```

[Методика T11](acceptance.md#t11)

## Резервная копия и восстановление T12

Снимки карточек и миниатюры входят в дамп MySQL с `--hex-blob`. Отдельного каталога файлов нет. При восстановлении используется `mysql --binary-mode`. На установках с миграцией 0010 перед копированием и после восстановления сравните строки следующего запроса и откройте снимки с правами сотрудника. Для копии до 0010 после миграции таблица будет пустой.

```sql
SELECT id, instance_id, place_id, SHA2(image, 256), SHA2(thumbnail, 256)
FROM catalog_cardphoto ORDER BY id;
```

Подготовьте образ из инструкции T11 и запишите его версию. При сборке передайте полный SHA меткой `--label "org.opencontainers.image.revision=$(git rev-parse HEAD)"`. Скопируйте установку с уже совершённым движением. Снимите контрольные данные А и Б перед копированием. На время дампа согласуйте с оператором остановку миграций и других изменений схемы.

```sh
backup="$(mktemp -d)/backup-a"
python ops/backup/installation.py backup --env-file "$settings/a.env" --project qrtrail-t11-a "$backup"
```

В каталоге копии лежат `database.sql.gz` со схемой и строками базы А и `manifest.json` с идентификатором образа, SHA сборки, версиями, таблицами, QR-адресом и SHA-256 дампа. Данные включают пользователей, подтверждения доступа, сессии, каталог, операции и историю. MySQL создаёт служебных пользователей и права из конфигурации целевой установки. QR воспроизводится из номера и QR-адреса, загруженные в сканер файлы обрабатываются во время запроса. Храните копию вместе с ссылкой на версию образа в закрытом хранилище установки. Настройки и секреты храните отдельно.

Для контрольного восстановления возьмите новое имя проекта и новые локальные порты. Сохраните `QRTRAIL_QR_ORIGIN` исходной А, даже если адрес приложения для проверки другой. Пример использует настройки А из T11.

```sh
recovery="$(mktemp -d)/recovery"
python ops/deploy/prepare_t11.py "$recovery" --image "$image" --base-port 8074
python ops/backup/installation.py restore --env-file "$recovery/a.env" --project qrtrail-t12-restored "$backup"
```

Команда сверяет контрольную сумму, QR-адрес и идентификатор образа. Затем проверяет отсутствие целевых контейнеров и тома, запускает MySQL, сверяет её версию и пустую схему, импортирует дамп и дожидается готовности Django. Вывод фиксирует время начала, готовности и длительность импорта. Если импорт прервался, сохраните его диагностику и повторите под новым именем проекта с пустым томом.

Откройте восстановленную А в отдельном сеансе браузера. Выполните вход исходным аккаунтом, считайте исходную метку и сверяйте полный номер, место или держателя и историю. В Б проверьте доступность и свежий вход, затем сопоставьте контрольные данные с прежними. Перенос рабочего адреса на восстановленный экземпляр выполняет оператор после проверки.

Автоматический прогон использует пустые А и Б, запускаемые по инструкции T11. Ниже предполагаются проекты `qrtrail-t12-a` и `qrtrail-t12-b`, а `$backup` указывает на ещё не созданный каталог. Сценарий сам проводит выдачу, создаёт копию и восстанавливает её через ту же команду оператора. При других именах передайте `--a-project`, `--b-project` и `--restore-project`.

```sh
python tests/scenarios/installation_recovery.py "$settings" \
  --restore-env "$recovery/a.env" --backup "$backup" --chromium /usr/bin/chromium
```

[Методика T12](acceptance.md#t12)

## Проверки

```sh
docker compose -p qrtrail-demo config -q
docker compose -p qrtrail-demo exec -T web python app/manage.py check
docker compose -p qrtrail-demo exec -T web python app/manage.py makemigrations --check --dry-run
docker compose -p qrtrail-demo exec -T web python app/manage.py test identifiers accounts catalog scanning movements --noinput
```

Django создаёт отдельную MySQL-базу `qrtrailtest` и удаляет её после прогона. Права на неё выдаются при создании тома стенда. [Права тестовой БД](../ops/deploy/mysql-init.sql) · [Проверки сканера](../app/scanning/tests.py) · [Проверки выдачи](../app/movements/tests.py)

Отдельный прогон T05 в тестовой базе MySQL показывает номера соединений и результат каждого случая. [Методика T05](acceptance.md#t05-mysql)

```sh
docker compose -p qrtrail-demo exec -T web python app/manage.py test movements.test_t05 --noinput --verbosity 2
```

Для браузерной проверки нужны Python, FFmpeg и Chromium. Подготовьте метки и запустите проверку.

```sh
python -m venv .venv
.venv/bin/python -m pip install -r tests/scenarios/requirements.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python tests/scenarios/identify_drill.py
.venv/bin/python tests/scenarios/aimed_scanner.py
```

Проверка выдачи требует отдельной демонстрационной базы или копии стенда с Д1 на М1. Сценарий оставляет выданную Д1 в базе. Запустите его после проверок сканирования. [Выдача в T03](acceptance.md#t03-take)

```sh
.venv/bin/python tests/scenarios/take_drill.py
```

Для сквозного T03 с проверками T04 возьмите отдельную копию стенда, где обе дрели на исходных местах и история пуста. Подготовьте метки через `seed_demo --legacy --labels-dir` и добавьте второго тестового сотрудника с правом чтения. Команды ниже рассчитаны на первый запуск в этой копии. Сценарий оставляет Д1 на М2 с двумя событиями.

```sh
export QRTRAIL_T04_OTHER_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(18))')"
docker compose -p qrtrail-demo exec -T -e QRTRAIL_T04_OTHER_PASSWORD web python app/manage.py shell -c 'import os; from django.contrib.auth import get_user_model; from django.contrib.auth.models import Permission; from accounts.testing import create_approved_profile; user = get_user_model().objects.create_user(username="t04-employee", password=os.environ["QRTRAIL_T04_OTHER_PASSWORD"]); create_approved_profile(user); user.user_permissions.add(Permission.objects.get(content_type__app_label="catalog", codename="view_instance"))'
.venv/bin/python tests/scenarios/return_drill.py
unset QRTRAIL_T04_OTHER_PASSWORD
```

Для установленного Chromium можно передать `--chromium /usr/bin/chromium` и пропустить загрузку браузера. Скрипт входит через форму, использует кнопки сканера, проверяет выбор PNG и подаёт синтетический видеопоток в API камеры Chromium. Системный диалог телефона и физическая камера проверяются отдельно через HTTPS. [Браузерный сценарий](../tests/scenarios/identify_drill.py) · [Протоколы](testing/)

Окно камеры открывается в режиме «Авто». Поместите весь QR внутрь рамки и наведите прицел на метку. «Авто» подтверждает метку на двух последовательных кадрах. В режиме «Фото» нажмите «Сделать снимок» и при необходимости повторите. Список объективов появляется, когда браузер сообщает о нескольких видеоустройствах. Последний явно выбранный и успешно открытый объектив запоминается в браузере. До ручного выбора сканер предпочитает однозначно определённую заднюю Camera 0, затем явно определённую основную заднюю камеру. В остальных случаях заднюю камеру выбирает браузер. [Окно камеры](../app/scanning/static/scanning/camera.js)

«Авто» и «Фото» находятся вверху. Подсказка появляется поверх изображения над рамкой прицела, кнопки при этом остаются на месте. Под видоискателем находятся фонарик и список объективов. В режиме «Фото» сразу под ними появляется кнопка «Сделать снимок». Фонарик активен, когда браузер сообщает о его поддержке текущим объективом. При выборе файла из открытой камеры видеопоток останавливается. [Разметка и кнопки](../app/scanning/templates/scanning/scanner.html)

Видоискатель показывает центральную квадратную часть видеопотока. Декодер получает ту же обрезку 1:1, а рамка занимает две трети стороны квадрата. Из распознанных QR учитываются только метки, все углы которых внутри рамки. Для открытия карточки нужна одна целая метка под прицелом. Браузерный сценарий проверяет оба режима, выбор объектива, смену ориентации, разные размеры видеопотоков и файл с двумя QR. [Правило выбора метки](../app/scanning/static/scanning/aim.js) · [Проверка прицельного чтения](../tests/scenarios/aimed_scanner.py)

## Зависимости и лицензии

- Камера и выбор файла используют локальный браузерный модуль чтения ZXing WASM 3.1.8. Worker загружает WASM с того же стенда. В каталоге модуля лежат MIT для обвязки и Apache 2.0 для ZXing-C++ и его привязок. [Файлы и лицензии](../app/scanning/static/scanning/vendor/zxing-wasm/) · [Пакет ZXing WASM](https://www.npmjs.com/package/zxing-wasm/v/3.1.8)
- Для явного серверного распознавания файла используются Pillow (MIT-CMU), pillow-heif (BSD-3-Clause) и ZXing-C++ (Apache-2.0). Снимок обрабатывается в запросе. При локальном распознавании браузер передаёт строку QR.
- Django распространяется под BSD-3-Clause, mysqlclient — GPL-2.0-or-later, qrcode — BSD. Версии зависимостей зафиксированы в списке для сборки. [Зависимости](../requirements.txt)
