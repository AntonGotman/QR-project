"""Run T09 in Chromium after the T07, T03 and T08 scenarios."""

import argparse
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from catalog_startup import ADMINISTRATOR, EMPLOYEE, SECOND_PLACE, checked_catalog_rows
from employee_access import login
from identify_drill import check_card, choose_file, log_in
from lost_drill import OTHER_EMPLOYEE, check_t08
from return_drill import FIRST, SECOND, post_from_browser

DESK = "00000003"
DESK_NAME = "Стол администратора"
FOUND = "Д1 найдена после утери"
CLOSED_ACCESS = "Д2 доставлена после закрытия доступа"


def register_desk(administrator):
    administrator.get_by_role("navigation", name="Основная навигация").get_by_role("link", name="Каталог", exact=True).click()
    administrator.get_by_role("link", name="Приём на стол").click()
    expect(administrator.get_by_role("alert")).to_contain_text("Зарегистрируйте стол администратора")
    administrator.get_by_role("link", name="Зарегистрировать стол администратора").click()
    administrator.get_by_label("Полный номер").fill(DESK)
    administrator.get_by_role("button", name="Создать", exact=True).click()
    expect(administrator.get_by_role("heading", name=DESK_NAME)).to_be_visible()
    administrator.get_by_role("navigation", name="Основная навигация").get_by_role("link", name="Каталог", exact=True).click()
    administrator.get_by_role("link", name="Приём на стол").click()


def check_intake(administrator, employee, image, number, holder, reason, compose):
    before = checked_catalog_rows(compose)
    choose_file(administrator, image)
    expect(administrator.get_by_role("heading", name="Подтвердить приём")).to_be_visible()
    expect(administrator.get_by_text(f"Дрель · {number}", exact=True)).to_be_visible()
    expect(administrator.get_by_text(f"{DESK_NAME} · {DESK}", exact=True)).to_be_visible()
    expect(administrator.locator("dl").get_by_text(holder, exact=True)).to_be_visible()
    assert checked_catalog_rows(compose) == before

    form = {"desk_number": DESK, "reason": reason}
    confirmation = administrator.url
    assert post_from_browser(employee, confirmation, form).status == 403
    assert checked_catalog_rows(compose) == before
    administrator.get_by_label("Причина").fill(reason)
    administrator.get_by_role("button", name="Подтвердить приём").click()

    expect(administrator.get_by_text(number, exact=True)).to_be_visible()
    details = administrator.locator("dl.details")
    expect(details.get_by_text("Проверяется", exact=True)).to_be_visible()
    expect(details.get_by_role("link", name=DESK_NAME)).to_be_visible()
    expect(details.get_by_text("Держатель", exact=True)).to_have_count(0)
    expect(details.get_by_text("Утерян", exact=True)).to_have_count(0)
    event = administrator.get_by_role("region", name="История").get_by_role("listitem").filter(
        has_text=f"Приём на стол · {ADMINISTRATOR}",
    )
    expect(event).to_have_count(1)
    expect(event.get_by_text(holder, exact=True)).to_be_visible()
    expect(event.get_by_text(reason, exact=True)).to_be_visible()

    committed = checked_catalog_rows(compose)
    replay = post_from_browser(administrator, confirmation, form)
    assert replay.status == 302 and replay.headers["location"].endswith(f"/catalog/items/{number}/")
    assert post_from_browser(administrator, confirmation, {**form, "reason": reason + "."}).status == 409
    assert checked_catalog_rows(compose) == committed


def close_holder_access(holder, url, compose):
    before = checked_catalog_rows(compose)
    subprocess.run([
        *compose, "exec", "-T", "web", "python", "app/manage.py", "shell", "-c",
        "from django.contrib.auth import get_user_model; "
        f"assert get_user_model().objects.filter(username={OTHER_EMPLOYEE!r}, is_active=True)"
        ".update(is_active=False) == 1",
    ], check=True)
    assert checked_catalog_rows(compose) == before
    work = holder.request.get(f"{url}/work/", max_redirects=0)
    assert work.status == 302 and "/login/" in work.headers["location"]


def check_t09(browser, args, admin_password, employee_password, other_password, labels):
    check_t08(browser, args, admin_password, employee_password, other_password, labels)
    compose = ["docker", "compose", "-p", args.compose_project]
    administrator = browser.new_page()
    employee = browser.new_page()
    other = browser.new_page()
    login(administrator, args.url, ADMINISTRATOR, admin_password)
    log_in(employee, args.url, username=EMPLOYEE, password=employee_password)
    log_in(other, args.url, username=OTHER_EMPLOYEE, password=other_password)
    register_desk(administrator)

    before = checked_catalog_rows(compose)
    direct_url = f"{args.url}/intake/{FIRST}/{uuid4()}/"
    direct = post_from_browser(administrator, direct_url, {"desk_number": DESK, "reason": FOUND})
    assert direct.status == 409 and "Сначала отсканируйте" in direct.text()
    choose_file(administrator, labels / "place-2.png")
    expect(administrator.get_by_role("alert")).to_contain_text("Это метка места")
    assert checked_catalog_rows(compose) == before

    check_intake(administrator, employee, labels / "lost-reprint.png", FIRST, EMPLOYEE, FOUND, compose)
    employee.get_by_role("link", name="Мои предметы").click()
    expect(employee.get_by_text("У вас пока нет предметов.")).to_be_visible()
    employee.get_by_role("link", name="Сканировать предмет").click()
    choose_file(employee, labels / "drill-1.png")
    expect(employee.get_by_text("Проверяется", exact=True)).to_be_visible()
    expect(employee.get_by_role("button", name="Взять", exact=True)).to_have_count(0)
    assert post_from_browser(employee, f"{args.url}/items/{FIRST}/take/", {"key": str(uuid4())}).status == 409
    print("T09: found D1 taken into inspection, loss cleared, replay kept one event; unscanned and employee requests refused.")

    choose_file(other, labels / "drill-2.png")
    check_card(other, SECOND, SECOND_PLACE)
    other.get_by_role("button", name="Взять", exact=True).click()
    expect(other.get_by_text("Предмет у вас.", exact=True)).to_be_visible()
    close_holder_access(other, args.url, compose)

    administrator.get_by_role("navigation", name="Основная навигация").get_by_role("link", name="Каталог", exact=True).click()
    administrator.get_by_role("link", name="Приём на стол").click()
    check_intake(administrator, employee, labels / "drill-2.png", SECOND, OTHER_EMPLOYEE, CLOSED_ACCESS, compose)
    administrator.locator("dl.details").get_by_role("link", name=DESK_NAME).click()
    for number in (FIRST, SECOND):
        row = administrator.get_by_role("listitem").filter(has_text=f"Дрель · {number}")
        expect(row.get_by_text("Проверяется", exact=True)).to_be_visible()
    print("T09: blocking D2 holder kept the assignment until intake; both drills shown under inspection at the registered desk.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compose-project", required=True, help="Name of the dedicated, clean Compose stand.")
    parser.add_argument("--url", default="http://127.0.0.1:8030")
    parser.add_argument("--mail-url", default="http://127.0.0.1:8034")
    parser.add_argument("--chromium")
    args = parser.parse_args()
    names = ("QRTRAIL_T07_ADMIN_PASSWORD", "QRTRAIL_T07_EMPLOYEE_PASSWORD", "QRTRAIL_T08_OTHER_PASSWORD")
    passwords = [os.environ.get(name) for name in names]
    if not all(passwords):
        parser.error(f"Set {', '.join(names)}.")

    with sync_playwright() as playwright, TemporaryDirectory(prefix="qrtrail-t09-labels-") as labels:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            check_t09(browser, args, *passwords, Path(labels))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
