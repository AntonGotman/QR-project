# Э3 «Завершение проверки». T10

30 ноября 2026 года. PR №7 влит merge commit `c42c43bcbf308932f1819c8b5c4bf0b390cbe871` со вторым родителем `a7820c71823a6bed8ff2d1b71682b7280a6d4e57`. Chromium 156 и чистая MySQL 8.4.13 использовали файлы приложения из итогового коммита PR. [Методика T10](../acceptance.md#t10)

| Проверка | Фактический результат |
| --- | --- |
| Успех с назначением места | Д1 со стола перенесена на М2. После сканирования одобренный сотрудник нажал «Взять». Карточка и MySQL показали держателя. История выдачи сохранила исходное М2. |
| Успех без назначения места | У Д2 снята привязка к столу, карточка показала «Освобождён после проверки». Серверный тест подтвердил состояние `released` при пустом месте. Сканирование и выдача в Chromium прошли, в истории выдачи исходное место пусто. |
| Неудовлетворительная проверка | Д3 осталась на столе в состоянии «Проверка не пройдена». В истории один итог с причиной «Перегревается под нагрузкой». Прямой POST выдачи с ключом действительного скана вернул `409`. |
| Новая карточка без места | У Д4 состояние «Ожидает первичного размещения». Прямой POST выдачи с ключом действительного скана вернул `409` с причиной о первичном размещении. |
| Права, повтор и откат | Прямой POST завершения от сотрудника с действительной формой получил `403` во всех трёх случаях. Повтор администратора вернул прежний `302`. Изменённая причина под тем же ключом получила `409`. Снимки учётных таблиц после отказов и повторов совпали. Серверные тесты проверили конфликт изменённого исхода и откат при ошибке записи события. |
| Регрессия | T09 повторён в Chromium. Администратор принял найденную Д1 и Д2 за сотрудника с закрытым доступом. Перед T09 прошли T03 и T08. На MySQL прошли 64 из 64 серверных тестов, включая T05. Django не выявил проблем или незаписанных миграций. |

Сканирование выполнялось через загрузку QR из каталога. Для прямых POST выдачи заблокированных предметов сценарий читал ключ только из собственной тестовой сессии Chromium после успешного скана. [Форма результата](../../app/movements/inspection_views.py) · [Транзакция](../../app/movements/inspection.py) · [Проверка выдачи](../../app/movements/take.py)

## Команды

Стенд `qrtrail-t10-final` поднят на новом томе. Облачный override использовал образ с теми же зависимостями и архив `app/` итогового коммита, смонтированный только для чтения. Пароли переданы через `QRTRAIL_T07_ADMIN_PASSWORD`, `QRTRAIL_T07_EMPLOYEE_PASSWORD` и `QRTRAIL_T08_OTHER_PASSWORD`.

```sh
export QRTRAIL_HTTP_PORT=8066 QRTRAIL_MAIL_PORT=8067 QRTRAIL_PUBLIC_ORIGIN=http://127.0.0.1:8066
docker compose -p qrtrail-t10-final up --no-build -d --wait
docker compose -p qrtrail-t10-final exec -T -e QRTRAIL_FIRST_ADMIN_PASSWORD="$QRTRAIL_T07_ADMIN_PASSWORD" web python app/manage.py bootstrap_admin --username t07-admin --email admin@example.test
docker compose -p qrtrail-t10-final exec -T web python app/manage.py check
docker compose -p qrtrail-t10-final exec -T web python app/manage.py makemigrations --check --dry-run
python tests/scenarios/finish_inspections.py --compose-project qrtrail-t10-final --url http://127.0.0.1:8066 --mail-url http://127.0.0.1:8067 --chromium /usr/bin/chromium
docker compose -p qrtrail-t10-final exec -T web python app/manage.py test accounts catalog scanning movements --noinput --verbosity 2
```

После браузерного прогона MySQL подтвердила двух выданных сотруднику экземпляров, Д3 на столе и Д4 в ожидании первичного размещения. Три операции завершения содержат три разных итога и по одному событию. [Браузерный сценарий](../../tests/scenarios/finish_inspections.py) · [Серверные проверки](../../app/movements/test_inspection.py)
