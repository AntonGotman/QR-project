# QRTrail · Разделение рабочего сканера и административного приёма

15.12.2026 · Основа `QRTrail` и `v1.0.0` — `3853b9ee95ae78e9adec68d7f43a6ed35d70d1b9`.
[Права и R03](../requirements.md#r03) · [R09](../requirements.md#r09) · [Маршруты](../architecture.md#контекст-сканирования) · [Методика](../acceptance.md#scanner-desk)

В релизе меню и пустой список «Мои предметы» заменяли для администратора ссылку «Сканер» на `/intake/`. Прямой запрос администратора к `/scanner/` возвращал 403. Без стола приём возвращал 409. Оба ответа воспроизведены на отдельной установке релиза.

## Проверки

Chromium 156.0.8078.79 через Playwright, MySQL 8.4.13, тестовая база `qrtrailtest`. Для каждой комбинации ширины и темы использованы заново созданные данные. Из карточек установки получены PNG с настоящими QR предмета и места. Их читали через «Выбрать файл». Для контроля остановки видеопотока использовалась виртуальная камера Chromium.

| Задача | Результат | Свидетельство |
| --- | --- | --- |
| 1, 2, 4 · Общая идентификация | Администратор до и после регистрации по QR дрели и шкафа открывает соответствующие административные карточки с правкой, печатью и историей. Дрель остаётся в шкафу. | [Маршрут](../../app/scanning/views.py), [проверки сессии, держателя и событий](../../app/movements/test_intake.py) |
| 3 · Приём и проверка | Регистрация возвращает на стол. Закрытие и отмена оставляют список пустым. После подтверждения с причиной «Проверка крепления» видны один экземпляр и запись в истории. После результата «Успешно без назначения места» стол пуст. | [Приём](../../app/movements/intake.py), [результаты проверки](../../app/movements/test_inspection.py) |
| 5 · Сотрудник | Выдача по скану, «Мои предметы», возврат в шкаф по двум QR в порядке «место → предмет» и явное подтверждение. Кнопки администратора отсутствуют. GET и POST пяти административных маршрутов отклонены с 403. | [Права](../../app/accounts/access.py), [возврат](../../app/movements/test_returns.py), [запросы без прав](../../app/movements/test_intake.py) |
| 6 · Каталог | Из поиска «Дре» с доступностью «Только доступные» и сеткой открыты создание предмета, создание места и категории. При возврате все условия сохранены. На узком экране проверены касание, клавиатура, Escape, возврат фокуса и нажатие снаружи. | [Меню](../../app/catalog/templates/catalog/workspace_catalog.html), [размещение панели](../../app/static/interface/choices.js) |
| 7 · Камера | У общего сканера и приёма один открытый диалог. У возврата встроенный видоискатель. После одного нажатия на крестик видеодорожка во всех трёх случаях перешла из `live` в `ended`. Приём вернул на стол, возврат остался на текущем шаге. | [Общее окно](../../app/scanning/templates/scanning/scanner.html), [управление потоком](../../app/scanning/static/scanning/camera.js) |
| 8 · Обновление | На коде релиза зарегистрирован стол №9433118616, принята дрель. На той же базе запущен кандидат. Регистрация не потребовалась. Совпали семь упорядоченных выгрузок данных, включая резервации номеров, места, предметы, категории, таблицу фото, события и операции. | [Стол после обновления](screenshots/scanner-desk/existing.png) |

## Серверные команды

```sh
python app/manage.py test scanning movements.test_intake movements.test_inspection movements.test_returns --noinput
python app/manage.py test identifiers accounts catalog scanning movements --noinput
python app/manage.py check
python app/manage.py makemigrations --check --dry-run
```

Первый целевой прогон — 39 тестов, все прошли. После уточнения проверок навигации и добавления скана QR самого стола полный набор прошёл 135 из 135 за 65,608 с. T05 дал одну выдачу при конкуренции и один возврат при повторе. Django check не выявил проблем, незаписанных миграций нет. Проверки синтаксиса трёх изменённых скриптов JavaScript и двух сценариев Playwright прошли.

Физический телефон, объективы и фонарик, перезапуск пользовательского PowerShell-стенда и полный исторический прогон Compose T07–T10 не проверялись. На стенде владельца команды не выполнялись.

## Уточнение компоновки каталога

В обеих темах проверены ширины 320, 355, 356, 360, 375, 390, 440, 441, 768, 820, 821 и 1366 px. «Добавить» находится слева на одной линии со «Список / Сетка». На 320 px зазор 31 px, на 390 px — 57 px. До 355 px включительно в переключателе администратора остаются текстовые подписи без иконок. На 390 и 1366 px проверены все три перехода из общего меню и возврат с запросом «Дре», доступностью «Только доступные» и сеткой. У сотрудника меню отсутствует. После этой правки прошли все 59 тестов `python app/manage.py test catalog movements.test_intake --noinput` на MySQL.

## Снимки Chromium

В каждой ячейке оригинальные PNG. В разных прогонах номера отличаются из-за независимых тестовых данных.

| Экран | 390 × 844 | 1366 × 900 |
| --- | --- | --- |
| Каталог | [Светлая](screenshots/scanner-desk/catalog-390-light.png) · [Тёмная](screenshots/scanner-desk/catalog-390-dark.png) | [Светлая](screenshots/scanner-desk/catalog-1366-light.png) · [Тёмная](screenshots/scanner-desk/catalog-1366-dark.png) |
| Меню «Добавить» | [Светлая](screenshots/scanner-desk/add-390-light.png) · [Тёмная](screenshots/scanner-desk/add-390-dark.png) | [Светлая](screenshots/scanner-desk/add-1366-light.png) · [Тёмная](screenshots/scanner-desk/add-1366-dark.png) |
| Меню администратора | [Светлая](screenshots/scanner-desk/menu-390-light.png) · [Тёмная](screenshots/scanner-desk/menu-390-dark.png) | [Светлая](screenshots/scanner-desk/navigation-1366-light.png) · [Тёмная](screenshots/scanner-desk/navigation-1366-dark.png) |
| До регистрации | [Светлая](screenshots/scanner-desk/new-390-light.png) · [Тёмная](screenshots/scanner-desk/new-390-dark.png) | [Светлая](screenshots/scanner-desk/new-1366-light.png) · [Тёмная](screenshots/scanner-desk/new-1366-dark.png) |
| После регистрации | [Светлая](screenshots/scanner-desk/empty-390-light.png) · [Тёмная](screenshots/scanner-desk/empty-390-dark.png) | [Светлая](screenshots/scanner-desk/empty-1366-light.png) · [Тёмная](screenshots/scanner-desk/empty-1366-dark.png) |
| Дрель на проверке | [Светлая](screenshots/scanner-desk/desk-390-light.png) · [Тёмная](screenshots/scanner-desk/desk-390-dark.png) | [Светлая](screenshots/scanner-desk/desk-1366-light.png) · [Тёмная](screenshots/scanner-desk/desk-1366-dark.png) |
| Общий сканер | [Светлая](screenshots/scanner-desk/scanner-390-light.png) · [Тёмная](screenshots/scanner-desk/scanner-390-dark.png) | [Светлая](screenshots/scanner-desk/scanner-1366-light.png) · [Тёмная](screenshots/scanner-desk/scanner-1366-dark.png) |
| Принять предмет на стол | [Светлая](screenshots/scanner-desk/intake-390-light.png) · [Тёмная](screenshots/scanner-desk/intake-390-dark.png) | [Светлая](screenshots/scanner-desk/intake-1366-light.png) · [Тёмная](screenshots/scanner-desk/intake-1366-dark.png) |
| Подтверждение приёма | [Светлая](screenshots/scanner-desk/confirm-390-light.png) · [Тёмная](screenshots/scanner-desk/confirm-390-dark.png) | [Светлая](screenshots/scanner-desk/confirm-1366-light.png) · [Тёмная](screenshots/scanner-desk/confirm-1366-dark.png) |

Дополнительно при 320 px проверены заголовок стола ([Светлая](screenshots/scanner-desk/fixed-320-light.png) · [Тёмная](screenshots/scanner-desk/fixed-320-dark.png)) и фокус в меню ([Светлая](screenshots/scanner-desk/key-320-light.png) · [Тёмная](screenshots/scanner-desk/key-320-dark.png)). На 768 px проверено положение меню у правой границы ([Светлая](screenshots/scanner-desk/key-768-light.png) · [Тёмная](screenshots/scanner-desk/key-768-dark.png)).
