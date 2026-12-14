"""Check the real Indigo pages and account confirmation on Chromium, MySQL and Mailpit."""

import argparse
import json
import os
import re
from pathlib import Path
from secrets import token_hex
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

from employee_access import verification_link
from identify_drill import choose_file
from interface_preferences import check_preferences


PASSWORD = "Indigo-Mill-2401!"
CHANGED = "Verified-Access-9904!"
SEARCH_ITEM = "12345678"


def matching_mail(mail_url, recipient, subject):
    with urlopen(f"{mail_url}/api/v1/messages?limit=100", timeout=5) as response:
        messages = json.load(response)["messages"]
    return [message for message in messages if subject in message["Subject"]
            and any(address["Address"] == recipient for address in message["To"])]


def open_mail_body(mail_url, recipient, subject):
    match = matching_mail(mail_url, recipient, subject)[0]
    with urlopen(f"{mail_url}/api/v1/message/{match['ID']}", timeout=5) as response:
        return json.load(response)["Text"]


def login(page, url, username, password):
    page.goto(f"{url}/login/")
    page.get_by_label("Логин").fill(username)
    page.get_by_label("Пароль").fill(password)
    page.get_by_role("button", name="Войти", exact=True).click()


def navigation(page, name, mobile):
    if mobile:
        page.get_by_role("button", name="Меню", exact=True).click()
    page.get_by_role("navigation", name="Основная навигация").get_by_role("link", name=name, exact=True).click()


def register_and_approve(page, admin, url, mail_url, username, email):
    page.goto(f"{url}/login/")
    expect(page.get_by_text(re.compile("Тестовая почта|Демонстрационный вход|Состояния интерфейса"))).to_have_count(0)
    page.get_by_role("link", name="Зарегистрироваться").click()
    for name, value in (("username", username), ("email", email), ("password1", PASSWORD), ("password2", PASSWORD)):
        page.locator(f"[name={name}]").fill(value)
    page.get_by_role("button", name="Зарегистрироваться").click()
    expect(page.get_by_role("status")).to_have_text("Подтвердите электронную почту")
    confirmation = verification_link(mail_url, url, email)
    assert admin.goto(confirmation).status == 403
    page.goto(confirmation)
    page.get_by_role("button", name="Подтвердить почту").click()
    page.get_by_role("link", name="Проверить доступ").click()
    expect(page.get_by_role("status")).to_have_text("Ожидается одобрение администратора")
    admin.goto(f"{url}/users/")
    admin.get_by_role("link", name=re.compile(f"{username}.*Ожидает одобрения")).click()
    profile_url = admin.url
    admin.get_by_role("button", name="Одобрить доступ").click()
    expect(admin.locator("main").get_by_text("Доступ открыт", exact=True)).to_be_visible()
    page.reload()
    page.get_by_role("link", name="Открыть каталог").click()
    expect(page.get_by_role("heading", name="Каталог", exact=True)).to_be_visible()
    return profile_url


def check_catalog_layout(page, url, mobile):
    title = page.get_by_role("heading", name="Каталог", exact=True)
    expect(title).to_be_visible()
    query = page.get_by_label("Найти инструмент или место")
    query.fill("234")
    page.get_by_role("button", name="Найти", exact=True).click()
    expect(query).to_have_value("234")
    if mobile:
        page.get_by_role("button", name="Фильтры", exact=True).click()
    page.get_by_role("button", name=re.compile("^Доступность:")).click()
    page.get_by_role("button", name="Только доступные", exact=True).click()
    page.get_by_role("button", name=re.compile("^Сортировка:")).click()
    page.get_by_role("button", name="Номер: по возрастанию", exact=True).click()
    page.get_by_role("button", name="Сетка", exact=True).click()
    expect(page.get_by_role("button", name="Сетка", exact=True)).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("link", name=re.compile(f"Дрель Север · {SEARCH_ITEM}"))).to_be_visible()
    page.get_by_role("link", name=re.compile(f"Дрель Север · {SEARCH_ITEM}")).click()
    breadcrumbs = page.get_by_role("navigation", name="Путь к странице")
    if mobile:
        expect(breadcrumbs).to_be_hidden()
    else:
        expect(breadcrumbs).to_contain_text("Карточка предмета")
    page.locator("main dl").get_by_role("link", name="Стеллаж А").click()
    expect(page.get_by_role("region", name="Место хранения").get_by_role("heading", name="Стеллаж А")).to_be_visible()
    back = page.get_by_role("link", name="Назад", exact=True)
    back.click()
    expect(page.get_by_role("region", name="Экземпляр")).to_be_visible()
    back.click()
    expect(query).to_have_value("234")
    assert "view=grid" in page.url and "availability=available" in page.url and "sort=number" in page.url
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    if mobile:
        opener = page.get_by_role("button", name="Меню", exact=True)
        opener.click()
        expect(page.get_by_role("dialog", name="Меню QRTrail")).to_be_visible()
        page.keyboard.press("Escape")
        expect(opener).to_be_focused()
        opener.click()
    menu = page.get_by_role("navigation", name="Основная навигация")
    expect(menu.get_by_role("link")).to_have_text(["Сканер", "Каталог", "Мои предметы"])
    expect(page.get_by_role("link", name=re.compile("^Профиль:"))).to_be_visible()
    if mobile:
        page.keyboard.press("Escape")
    navigation(page, "Сканер", mobile)
    expect(page.get_by_role("button", name="Включить камеру")).to_be_visible()
    expect(page.get_by_role("button", name="Выбрать файл")).to_be_visible()
    expect(page.locator("main").get_by_text("Тестовые метки", exact=True)).to_have_count(0)


def check_credentials(page, admin, browser, url, mail_url, username, old_email, profile_url):
    new_email = f"{username}-new@example.test"
    admin.goto(profile_url)
    admin.get_by_role("link", name="Редактировать пользователя").click()
    edit_url = admin.url
    admin.get_by_role("link", name="Изменить почту").click()
    admin.get_by_label("Новый адрес электронной почты").fill(new_email)
    admin.get_by_role("button", name="Сохранить", exact=True).click()
    notice = open_mail_body(mail_url, old_email, "запрошена смена почты")
    assert new_email in notice and "/confirm/" not in notice
    email_change = open_mail_body(mail_url, new_email, "подтвердите новую почту")
    change_url = re.search(r"https?://\S+/profile/email/confirm/\S+", email_change).group()

    admin.goto(edit_url)
    admin.get_by_role("button", name="Отправить письмо для восстановления").click()
    previous_reset = open_mail_body(mail_url, old_email, "восстановление пароля")
    assert not matching_mail(mail_url, new_email, "восстановление пароля")
    previous_url = re.search(r"https?://\S+/password/reset/\S+", previous_reset).group()
    assert admin.goto(change_url).status == 403
    guest = browser.new_page()
    guest.goto(change_url)
    expect(guest.get_by_role("heading", name="Вход в систему")).to_be_visible()
    page.goto(change_url)
    page.get_by_label("Текущий пароль").fill("incorrect")
    page.get_by_role("button", name="Подтвердить почту").click()
    expect(page.get_by_text("Введите текущий пароль этой учётной записи.")).to_be_visible()
    page.get_by_label("Текущий пароль").fill(PASSWORD)
    page.get_by_role("button", name="Подтвердить почту").click()
    expect(page.get_by_role("heading", name="Мой профиль")).to_be_visible()
    expect(page.get_by_text(new_email, exact=True)).to_be_visible()
    expect(page.get_by_role("img", name="Персональный QR-код")).to_be_visible()
    page.get_by_role("img", name="Персональный QR-код").evaluate("(image) => image.decode()")
    assert page.goto(change_url).status == 400

    assert guest.goto(previous_url).status == 400
    admin.goto(edit_url)
    admin.get_by_role("button", name="Отправить письмо для восстановления").click()
    reset = open_mail_body(mail_url, new_email, "восстановление пароля")
    reset_url = re.search(r"https?://\S+/password/reset/\S+", reset).group()
    guest.goto(reset_url)
    guest.locator("[name=new_password1]").fill(CHANGED)
    guest.locator("[name=new_password2]").fill(CHANGED)
    guest.get_by_role("button", name="Сохранить", exact=True).click()
    login(guest, url, username, CHANGED)
    expect(guest.get_by_role("heading", name="Каталог", exact=True)).to_be_visible()
    assert guest.goto(reset_url).status == 400
    guest.close()
    login(page, url, username, CHANGED)


def check_appeals(page, admin, url, username, mobile):
    page.goto(f"{url}/profile/")
    page.get_by_role("link", name="Общие настройки").click()
    for theme, name in (("dark", "Тёмная"), ("light", "Светлая")):
        page.get_by_role("button", name="Тема оформления").click()
        page.get_by_role("button", name=name, exact=True).click()
        expect(page.locator("html")).to_have_attribute("data-theme", theme)
    if mobile:
        page.get_by_role("button", name="Меню", exact=True).click()
        page.get_by_role("link", name=re.compile("^Профиль:")).click()
    else:
        page.get_by_role("navigation", name="Путь к странице").get_by_role("link", name="Профиль").click()
    page.get_by_role("link", name="Мои обращения").click()
    page.get_by_role("link", name="Новое обращение").click()
    title = f"Повреждена метка — {username}"
    page.get_by_label("Тема").fill(title)
    page.get_by_label("Сообщение").fill("Номер экземпляра можно сверить в каталоге.")
    page.get_by_role("button", name="Отправить").click()
    admin.goto(f"{url}/appeals/")
    admin.get_by_role("link", name=re.compile(title)).click()
    admin.get_by_role("button", name="Отметить решённым").click()
    page.reload()
    expect(page.get_by_text("Решено", exact=True)).to_be_visible()


def check_return(page, url, labels, mobile):
    navigation(page, "Сканер", mobile)
    choose_file(page, labels / "drill-1.png")
    page.get_by_role("button", name="Взять", exact=True).click()
    page.goto(f"{url}/my-items/")
    page.get_by_role("button", name=re.compile("Вернуть Дрель")).click()
    progress = page.get_by_role("list", name="Порядок возврата").locator("[aria-current=step]")
    expect(progress).to_have_text("Место")
    choose_file(page, labels / "place-2.png")
    expect(progress).to_have_text("Предмет")
    choose_file(page, labels / "drill-1.png")
    expect(progress).to_have_text("Подтверждение")
    page.get_by_role("button", name="Подтвердить возврат").click()
    expect(page.locator("main dl").get_by_role("link", name="Стеллаж Б")).to_be_visible()
    expect(page.get_by_role("region", name="История").get_by_role("listitem").first).to_contain_text("Возврат")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8030")
    parser.add_argument("--mail-url", default="http://127.0.0.1:8034")
    parser.add_argument("--chromium")
    parser.add_argument("--labels", type=Path, required=True)
    args = parser.parse_args()
    test_id = token_hex(3)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        admin = browser.new_page()
        login(admin, args.url, "indigo-admin", os.environ["QRTRAIL_INDIGO_ADMIN_PASSWORD"])
        expect(admin.get_by_role("heading", name="Каталог", exact=True)).to_be_visible()
        for width, height in ((390, 844), (1366, 900)):
            mobile = width < 820
            page = browser.new_page(viewport={"width": width, "height": height}, has_touch=mobile)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            username = f"indigo-{width}-{test_id}"
            email = f"{username}@example.test"
            profile_url = register_and_approve(page, admin, args.url, args.mail_url, username, email)
            check_catalog_layout(page, args.url, mobile)
            check_credentials(page, admin, browser, args.url, args.mail_url, username, email, profile_url)
            check_preferences(page, args.url, args.labels)
            check_appeals(page, admin, args.url, username, mobile)
            check_return(page, args.url, args.labels, mobile)
            assert not errors, errors
            page.close()
            print(f"{width}×{height}: passed catalog, access, mail and password changes, appeals and two-scan return.")
        browser.close()


if __name__ == "__main__":
    main()
