"""Run T07 and the T03 issue/return cycle on a catalog created in Chromium."""

import argparse
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from employee_access import login, verification_link
from identify_drill import check_card, choose_file
from return_drill import CONFIRM, FIRST, ITEM_STEP, PLACE_STEP, SECOND, post_from_browser

ADMINISTRATOR = "t07-admin"
EMPLOYEE = "t07-employee"
EMPLOYEE_EMAIL = "t07-employee@example.test"
FIRST_PLACE = "Стеллаж А"
SECOND_PLACE = "Стеллаж Б"


def checked_catalog_rows(compose):
    return subprocess.check_output(
        [*compose, "exec", "-T", "db", "sh", "-c",
         'MYSQL_PWD="$MYSQL_PASSWORD" mysql --batch --skip-column-names --default-character-set=utf8mb4 '
         '-u"$MYSQL_USER" "$MYSQL_DATABASE"'],
        input=b"""
            SELECT * FROM catalog_place ORDER BY id;
            SELECT * FROM catalog_instance ORDER BY id;
            SELECT * FROM movements_movementoperation ORDER BY id;
            SELECT * FROM movements_movementevent ORDER BY id;
        """,
    )


def register_and_approve(
    administrator, employee, url, mail_url, password, *, username=EMPLOYEE, email=EMPLOYEE_EMAIL,
):
    employee.goto(f"{url}/login/")
    employee.get_by_role("link", name="Зарегистрироваться").click()
    for field, value in (
        ("username", username), ("email", email),
        ("password1", password), ("password2", password),
    ):
        employee.locator(f"[name={field}]").fill(value)
    employee.get_by_role("button", name="Зарегистрироваться").click()
    employee.goto(verification_link(mail_url, url, email))
    employee.get_by_role("button", name="Подтвердить почту").click()
    employee.get_by_role("link", name="Проверить доступ").click()
    expect(employee.get_by_role("status")).to_have_text("Ожидается одобрение администратора")

    administrator.get_by_role("link", name="Заявки сотрудников").click()
    administrator.get_by_role("button", name=f"Одобрить {username}").click()
    employee.reload()
    expect(employee.get_by_role("status")).to_have_text("Доступ сотрудника открыт")
    assert employee.request.get(f"{url}/catalog/").status == 403
    administrator.goto(f"{url}/access/")
    administrator.locator("main").get_by_role("link", name="Каталог").click()


def create_catalog_record(page, action, name, number):
    page.get_by_role("button", name="Добавить", exact=True).click()
    option = {"Новое место": "Место хранения", "Добавить предмет": "Предмет"}[action]
    page.get_by_role("link", name=option, exact=True).click()
    page.get_by_label("Название").fill(name)
    page.get_by_label("Полный номер").fill(number)
    page.get_by_role("button", name="Создать", exact=True).click()
    expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()
    expect(page.get_by_text(number, exact=False).first).to_be_visible()


def download_label(page, label_name, destination, *, print_preview=False):
    page.get_by_role("link", name="Распечатать метку").click()
    image = page.get_by_role("img", name=label_name)
    expect(image).to_be_visible()
    with page.expect_download() as label:
        page.get_by_role("link", name="Скачать этикетку").click()
    label.value.save_as(destination.with_suffix(".svg"))
    with page.expect_download() as saved:
        page.get_by_role("link", name="Скачать QR в PNG").click()
    saved.value.save_as(destination)

    if print_preview:
        page.evaluate("window.print = () => { window.printRequested = true; }")
        page.get_by_role("button", name="Печать", exact=True).click()
        assert page.evaluate("window.printRequested")
        page.emulate_media(media="print")
        expect(image).to_be_visible()
        expect(page.get_by_role("button", name="Печать", exact=True)).to_be_hidden()
        size = image.bounding_box()
        for dimension, mm in (("width", 59), ("height", 50)):
            assert abs(size[dimension] * 25.4 / 96 - mm) < 0.01
        for paper in ({"format": "A4"}, {"width": "59mm", "height": "50mm"}):
            assert page.pdf(**paper).startswith(b"%PDF-")
        page.emulate_media(media="screen")


def check_catalog_numbers(page):
    for name, number in (
        (FIRST_PLACE, FIRST), (SECOND_PLACE, SECOND), ("Дрель", FIRST), ("Дрель", SECOND),
    ):
        expect(page.get_by_role("link", name=f"{name} · {number}", exact=True)).to_have_count(1)


def check_unplaced_issue_gate(employee, url, labels):
    employee.get_by_role("link", name="Открыть каталог").click()
    employee.get_by_role("link", name="Сканер", exact=True).click()
    result = post_from_browser(employee, f"{url}/items/{FIRST}/take/", {"key": str(uuid4())})
    assert result.status == 409
    choose_file(employee, labels / "drill-1.png")
    expect(employee.get_by_text(FIRST, exact=True)).to_be_visible()
    expect(employee.get_by_text("Не размещено")).to_be_visible()
    expect(employee.get_by_role("button", name="Взять", exact=True)).to_be_visible()


def set_first_place(page, number, name):
    page.get_by_role("link", name=f"Дрель · {number}", exact=True).click()
    page.get_by_role("link", name="Первичное размещение").click()
    page.get_by_label("Место").select_option(label=f"{name} · {number}")
    page.get_by_role("button", name="Разместить", exact=True).click()
    expect(page.locator("dl").get_by_role("link", name=name)).to_be_visible()
    expect(page.get_by_role("region", name="История").get_by_role("listitem")).to_have_count(1)
    page.get_by_role("navigation", name="Основная навигация").get_by_role("link", name="Каталог", exact=True).click()


def check_t03(employee, url, labels):
    employee.goto(f"{url}/scanner/")
    choose_file(employee, labels / "drill-1.png")
    check_card(employee, FIRST, FIRST_PLACE)
    employee.get_by_role("button", name="Взять", exact=True).click()
    expect(employee.get_by_text("Предмет у вас.", exact=True)).to_be_visible()

    employee.goto(f"{url}/places/{FIRST}/")
    expect(employee.get_by_text("На этом месте нет предметов.")).to_be_visible()
    employee.goto(f"{url}/places/{SECOND}/")
    expect(employee.get_by_role("link", name=f"Дрель · {SECOND}")).to_have_count(1)
    expect(employee.get_by_role("link", name=f"Дрель · {FIRST}")).to_have_count(0)

    employee.get_by_role("link", name="Мои предметы").click()
    expect(employee.get_by_role("link", name=f"Дрель · {FIRST}")).to_have_count(1)
    employee.get_by_role("button", name=f"Вернуть Дрель {FIRST}").click()
    expect(employee.get_by_role("heading", name=PLACE_STEP)).to_be_visible()
    choose_file(employee, labels / "place-2.png")
    expect(employee.get_by_role("heading", name=ITEM_STEP)).to_be_visible()
    choose_file(employee, labels / "drill-1.png")
    expect(employee.get_by_text(f"{SECOND_PLACE} · {SECOND}")).to_be_visible()
    employee.get_by_role("button", name=CONFIRM).click()

    check_card(employee, FIRST, SECOND_PLACE)
    history = employee.get_by_role("region", name="История")
    expect(history.get_by_role("listitem")).to_have_count(3)
    for event, actor in (
        ("Первичное размещение", ADMINISTRATOR), ("Выдача", EMPLOYEE), ("Возврат", EMPLOYEE),
    ):
        expect(history.get_by_text(f"{event} · {actor}", exact=False)).to_have_count(1)
    employee.locator("dl").get_by_role("link", name=SECOND_PLACE).click()
    for number in (FIRST, SECOND):
        expect(employee.get_by_role("link", name=f"Дрель · {number}")).to_have_count(1)
    employee.get_by_role("link", name=f"Дрель · {SECOND}").click()
    expect(employee.get_by_role("region", name="История").get_by_role("listitem")).to_have_count(1)
    employee.get_by_role("link", name="Мои предметы").click()
    expect(employee.get_by_text("У вас пока нет предметов")).to_be_visible()
    print("T03: D1 issued from M1 and returned to M2 with D2; one issue and one return in D1 history.")


def check_t07(browser, args, admin_password, employee_password, labels):
    compose = ["docker", "compose", "-p", args.compose_project]
    administrator = browser.new_page()
    employee = browser.new_page()
    login(administrator, args.url, ADMINISTRATOR, admin_password)
    administrator.locator("main").get_by_role("link", name="Каталог").click()
    expect(administrator.get_by_text("Мест пока нет.")).to_be_visible()
    expect(administrator.get_by_text("Предметов пока нет.")).to_be_visible()
    assert not checked_catalog_rows(compose)

    for name, number in ((FIRST_PLACE, FIRST), (SECOND_PLACE, SECOND)):
        create_catalog_record(administrator, "Новое место", name, number)
        administrator.get_by_role("navigation", name="Основная навигация").get_by_role("link", name="Каталог", exact=True).click()
    for number in (FIRST, SECOND):
        create_catalog_record(administrator, "Добавить предмет", "Дрель", number)
        expect(administrator.get_by_text("Не размещено")).to_be_visible()
        administrator.get_by_role("navigation", name="Основная навигация").get_by_role("link", name="Каталог", exact=True).click()
    check_catalog_numbers(administrator)

    administrator.get_by_role("link", name=f"Дрель · {FIRST}").click()
    download_label(administrator, "Этикетка предмета", labels / "drill-1.png")
    administrator.goto(f"{args.url}/access/")
    register_and_approve(administrator, employee, args.url, args.mail_url, employee_password)
    before_refusal = checked_catalog_rows(compose)
    check_unplaced_issue_gate(employee, args.url, labels)
    assert checked_catalog_rows(compose) == before_refusal

    for number, name in ((FIRST, FIRST_PLACE), (SECOND, SECOND_PLACE)):
        set_first_place(administrator, number, name)
    placed_rows = checked_catalog_rows(compose)
    label_links = (
        ("Дрель", FIRST, "Этикетка предмета", "drill-1"),
        ("Дрель", SECOND, "Этикетка предмета", "drill-2"),
        (FIRST_PLACE, FIRST, "Этикетка места", "place-1"),
        (SECOND_PLACE, SECOND, "Этикетка места", "place-2"),
    )
    for name, number, label_name, filename in label_links:
        path = labels / f"{filename}.png"
        original = path.read_bytes() if path.exists() else None
        administrator.get_by_role("link", name=f"{name} · {number}").click()
        download_label(administrator, label_name, path, print_preview=filename == "drill-1")
        if original is not None:
            assert path.read_bytes() == original
        administrator.goto(f"{args.url}/catalog/")
    assert checked_catalog_rows(compose) == placed_rows

    subprocess.run([*compose, "stop", "web", "db"], check=True)
    subprocess.run([*compose, "up", "-d", "--wait"], check=True)
    assert checked_catalog_rows(compose) == placed_rows
    administrator.reload()
    check_catalog_numbers(administrator)

    administrator.get_by_label("Найти инструмент или место").fill(FIRST)
    administrator.get_by_role("button", name="Найти").click()
    expect(administrator.get_by_role("link", name=f"Дрель · {SECOND}")).to_have_count(0)
    administrator.get_by_role("link", name=f"Дрель · {FIRST}").click()
    download_label(administrator, "Этикетка предмета", labels / "reprint.png")
    for extension in ("png", "svg"):
        assert (labels / f"reprint.{extension}").read_bytes() == (labels / f"drill-1.{extension}").read_bytes()
    assert checked_catalog_rows(compose) == placed_rows
    print("T07: four records created through forms, unplaced issue requires scan and confirmation, print and restart kept all rows and QR.")
    check_t03(employee, args.url, labels)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compose-project", required=True, help="Name of the dedicated, clean Compose stand.")
    parser.add_argument("--url", default="http://127.0.0.1:8030")
    parser.add_argument("--mail-url", default="http://127.0.0.1:8034")
    parser.add_argument("--chromium")
    args = parser.parse_args()
    admin_password = os.environ.get("QRTRAIL_T07_ADMIN_PASSWORD")
    employee_password = os.environ.get("QRTRAIL_T07_EMPLOYEE_PASSWORD")
    if not admin_password or not employee_password:
        parser.error("Set QRTRAIL_T07_ADMIN_PASSWORD and QRTRAIL_T07_EMPLOYEE_PASSWORD.")

    with sync_playwright() as playwright, TemporaryDirectory(prefix="qrtrail-t07-labels-") as labels:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            check_t07(browser, args, admin_password, employee_password, Path(labels))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
