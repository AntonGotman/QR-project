"""Verify the standalone QRTrail prototype in desktop and mobile Chromium viewports."""

import argparse
import re
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


TEST_URL = "https://qrtrail-prototype.test/"
PROTOTYPE = Path(__file__).resolve().parents[2] / "docs/prototypes/qrtrail.html"
VIEWPORTS = ((390, 844), (1366, 900))


def heading(page, text):
    expect(page.get_by_role("heading", level=1, name=text, exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth === document.documentElement.clientWidth")


def navigate_menu(page, mobile, target):
    if mobile:
        page.get_by_role("button", name="Меню", exact=True).click()
    page.get_by_role("navigation", name="Основная навигация").get_by_role("link", name=target, exact=True).click()


def check_catalog(page):
    heading(page, "Каталог")
    query = page.get_by_role("searchbox", name="Найти инструмент или место")
    query.fill("234")
    for text in ("00234618", "00012347", "Шуруповёрт МК-234"):
        expect(page.locator("#results").get_by_text(text, exact=False)).to_be_visible()
    expect(page.locator("#results").get_by_text("Найдено: 3")).to_be_visible()

    availability = page.get_by_role("button", name="Доступность Любая")
    availability.click()
    page.keyboard.press("Escape")
    expect(availability).to_be_focused()
    availability.click()
    page.get_by_role("button", name="Только доступные", exact=True).click()
    page.get_by_role("button", name="Место Все места").click()
    page.get_by_role("searchbox", name="Поиск места").fill("А-03")
    page.get_by_role("button", name=re.compile("Стеллаж А-03")).click()
    expect(page.locator("#results").get_by_text("Найдено: 1")).to_have_count(1)

    page.get_by_role("link", name=re.compile("Дрель аккумуляторная.*00234618")).click()
    heading(page, "Дрель аккумуляторная")
    page.get_by_role("link", name=re.compile("Открыть ведомость места")).click()
    heading(page, "Стеллаж А-03")
    expect(page.get_by_role("heading", name="Содержимое места")).to_be_visible()
    page.get_by_role("link", name="К карточке экземпляра").click()
    heading(page, "Дрель аккумуляторная")
    page.get_by_role("link", name="К результатам поиска").click()
    heading(page, "Каталог")
    expect(query).to_have_value("234")
    expect(page.get_by_role("button", name="Доступность Только доступные")).to_be_visible()
    expect(page.get_by_role("button", name="Место Стеллаж А-03")).to_be_visible()

    query.fill("нет результатов")
    expect(page.get_by_role("heading", name="Ничего не найдено")).to_be_visible()
    page.get_by_role("link", name="Пустой каталог").click()
    expect(page.get_by_role("heading", name="Каталог пуст")).to_be_visible()
    page.get_by_role("link", name="Открыть тестовый каталог").click()


def check_scanner_profile_and_return(page, mobile):
    navigate_menu(page, mobile, "Сканер")
    heading(page, "Сканер")
    page.get_by_role("button", name="Выбрать файл").click()
    page.get_by_role("button", name="Метка места").click()
    expect(page.get_by_role("alert")).to_contain_text("Это метка места")
    page.get_by_role("button", name="Фото метки дрели").click()
    heading(page, "Дрель аккумуляторная")
    navigate_menu(page, mobile, "Сканер")
    page.get_by_role("button", name="Включить камеру").click()
    expect(page.get_by_role("img", name=re.compile("видоискатель"))).to_be_visible()
    page.get_by_role("button", name="Фото", exact=True).click()
    page.get_by_role("button", name="Сделать снимок").click()
    heading(page, "Дрель аккумуляторная")

    navigate_menu(page, mobile, "Мои предметы")
    heading(page, "Мои предметы")
    page.get_by_role("link", name="Вернуть").click()
    heading(page, "Возврат предмета")
    expect(page.get_by_role("list", name="Порядок возврата").locator('[aria-current="step"]')).to_contain_text("Место")
    expect(page.get_by_role("button", name="Подтвердить возврат")).to_have_count(0)
    page.get_by_role("button", name="Считать метку шкафа Б-12").click()
    expect(page.get_by_role("list", name="Порядок возврата").locator('[aria-current="step"]')).to_contain_text("Предмет")
    page.get_by_role("button", name="Считать метку другого предмета").click()
    expect(page.get_by_role("alert")).to_contain_text("Это другой предмет")
    expect(page.get_by_role("button", name="Подтвердить возврат")).to_have_count(0)
    page.get_by_role("button", name="Считать метку № 00008266").click()
    expect(page.get_by_role("list", name="Порядок возврата").locator('[aria-current="step"]')).to_contain_text("Подтверждение")
    page.get_by_role("button", name="Подтвердить возврат").click()
    heading(page, "Возврат оформлен")
    page.get_by_role("link", name="Открыть ведомость").click()
    heading(page, "Шкаф Б-12")
    expect(page.get_by_role("link", name=re.compile("Рулетка 5 м"))).to_be_visible()
    navigate_menu(page, mobile, "Мои предметы")
    expect(page.get_by_role("heading", name="У вас пока нет предметов")).to_be_visible()

    navigate_menu(page, mobile, "Профиль")
    heading(page, "Профиль")
    page.get_by_role("link", name=re.compile("Настройки")).click()
    heading(page, "Настройки")
    page.get_by_role("button", name="Режим камеры Авто").click()
    page.get_by_role("button", name="Фото", exact=True).click()
    page.get_by_role("checkbox", name="Показывать подсказки камеры").uncheck()
    page.get_by_role("button", name="Сохранить настройки").click()
    expect(page.get_by_role("status")).to_have_text("Настройки сохранены")
    navigate_menu(page, mobile, "Сканер")
    page.get_by_role("button", name="Включить камеру").click()
    expect(page.get_by_role("button", name="Фото", exact=True)).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_text(re.compile("Поместите метку"))).to_have_count(0)


def check_registration_and_administration(page, mobile, base_url):
    page.get_by_role("link", name="Зарегистрироваться").click()
    heading(page, "Регистрация")
    page.get_by_role("button", name="Зарегистрироваться", exact=True).click()
    expect(page.get_by_role("alert")).to_have_text("Проверьте выделенные поля.")
    expect(page.get_by_role("textbox", name="Имя и фамилия")).to_have_attribute("aria-invalid", "true")
    page.get_by_role("button", name="Заполнить тестовыми данными").click()
    page.get_by_role("button", name="Зарегистрироваться", exact=True).click()
    heading(page, "Подтвердите электронную почту")
    page.goto(base_url + "#catalog")
    heading(page, "Нет доступа")
    page.get_by_role("link", name="К моему экрану").click()
    page.get_by_role("link", name="Открыть тестовое письмо").click()
    heading(page, "Подтверждение почты")
    expect(page.get_by_text(re.compile("учётной записи «daria»"))).to_be_visible()
    page.get_by_role("button", name="Подтвердить почту").click()
    heading(page, "Ожидается одобрение администратора")
    page.goto(base_url + "#scanner")
    heading(page, "Нет доступа")
    page.get_by_role("link", name="К моему экрану").click()
    page.get_by_role("button", name="Перейти к одобрению как администратор").click()
    heading(page, "Дарья Крылова")
    page.get_by_role("button", name="Одобрить доступ").click()
    expect(page.locator("main").get_by_text("Доступ открыт", exact=True)).to_be_visible()
    navigate_menu(page, mobile, "Пользователи")
    heading(page, "Пользователи")
    expect(page.get_by_role("link", name=re.compile("Дарья Крылова.*Доступ открыт"))).to_be_visible()
    navigate_menu(page, mobile, "Обращения")
    heading(page, "Обращения")
    page.get_by_role("link", name=re.compile("Повреждена этикетка")).click()
    heading(page, "Повреждена этикетка рулетки")
    page.get_by_role("button", name="Отметить решённым").click()
    expect(page.get_by_text("Решено", exact=True)).to_be_visible()
    page.get_by_role("link", name="К обращениям").click()
    expect(page.get_by_role("link", name=re.compile("Повреждена этикетка.*Решено"))).to_be_visible()
    navigate_menu(page, mobile, "Пользователи")
    page.get_by_role("link", name=re.compile("Дарья Крылова")).click()
    page.get_by_role("button", name="Продолжить как сотрудник").click()
    heading(page, "Каталог")
    page.goto(base_url + "#users")
    heading(page, "Нет доступа")


def check_error_states(page, mobile, base_url):
    heading(page, "Вход в систему")
    page.get_by_role("link", name="Состояния интерфейса").click()
    heading(page, "Состояния интерфейса")
    page.get_by_role("link", name="Ошибка формы", exact=True).click()
    page.get_by_role("button", name="Войти", exact=True).click()
    expect(page.get_by_role("alert")).to_have_text("Проверьте выделенные поля.")
    page.get_by_role("button", name="Войти как сотрудник").click()
    heading(page, "Каталог")
    navigate_menu(page, mobile, "Профиль")
    page.get_by_role("link", name="Состояния интерфейса").click()
    for title in ("Нет доступа", "Страница не найдена", "Конфликт операции", "Сбой сервера"):
        page.get_by_role("link", name=title, exact=True).click()
        heading(page, title)
        page.get_by_role("link", name="К состояниям").click()
    page.goto(base_url + "#item/99999999")
    heading(page, "Страница не найдена")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium")
    parser.add_argument("--url", help="Check a hosted copy instead of the standalone HTML fixture.")
    args = parser.parse_args()
    url = args.url or TEST_URL
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        for width, height in VIEWPORTS:
            mobile = width < 820
            for checks in (
                (check_error_states, check_catalog, check_scanner_profile_and_return),
                (check_registration_and_administration,),
            ):
                page = browser.new_page(viewport={"width": width, "height": height}, has_touch=mobile)
                js_errors = []
                page.on("pageerror", lambda error: js_errors.append(str(error)))
                if not args.url:
                    page.route(TEST_URL, lambda request: request.fulfill(path=PROTOTYPE, content_type="text/html; charset=utf-8"))
                page.goto(url)
                for check in checks:
                    if check is check_catalog:
                        navigate_menu(page, mobile, "Каталог")
                        check(page)
                    elif check is check_scanner_profile_and_return:
                        check(page, mobile)
                    else:
                        check(page, mobile, url)
                assert not js_errors, js_errors
                page.close()
            print(f"{width}×{height}: поиск, навигация, сканер, возврат, доступ, администрирование и ошибки прошли.")
        browser.close()


if __name__ == "__main__":
    main()
