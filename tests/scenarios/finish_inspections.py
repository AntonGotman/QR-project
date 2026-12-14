"""Exercise the three T10 outcomes after repeating T09 on the same MySQL stand."""

import argparse
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

from playwright.sync_api import expect, sync_playwright

from catalog_startup import (
    ADMINISTRATOR, EMPLOYEE, FIRST_PLACE, SECOND_PLACE, checked_catalog_rows, create_catalog_record,
    download_label,
)
from employee_access import login
from identify_drill import check_card, choose_file, log_in
from intake_drills import DESK_NAME, check_intake, check_t09
from return_drill import FIRST, SECOND, post_from_browser

THIRD = "00000003"
FOURTH = "00000004"
PLACED = "Успешно с назначением места"
RELEASED = "Успешно без назначения места"
FAILED = "Неудовлетворительно"
FAILURE_REASON = "Перегревается под нагрузкой"


def create_extra_drill(administrator, number, label):
    administrator.get_by_role("navigation", name="Основная навигация").get_by_role("link", name="Каталог", exact=True).click()
    create_catalog_record(administrator, "Добавить предмет", "Дрель", number)
    download_label(administrator, "Этикетка предмета", label)
    administrator.get_by_role("link", name="К карточке").click()


def prepare_independent_checks(administrator, employee, labels, compose):
    create_extra_drill(administrator, FOURTH, labels / "new-drill.png")
    expect(administrator.get_by_text("Не размещено", exact=True)).to_be_visible()
    create_extra_drill(administrator, THIRD, labels / "drill-3.png")
    administrator.get_by_role("link", name="Первичное размещение").click()
    administrator.get_by_label("Место").select_option(label=f"{FIRST_PLACE} · {FIRST}")
    administrator.get_by_role("button", name="Разместить", exact=True).click()
    administrator.get_by_role("navigation", name="Основная навигация").get_by_role("link", name="Каталог", exact=True).click()
    administrator.get_by_role("link", name="Приём на стол").click()
    check_intake(
        administrator, employee, labels / "drill-3.png", THIRD, "Без держателя",
        "Д3 доставлена для проверки", compose,
    )


def save_result(administrator, employee, url, number, result, compose, *, place=None, reason=""):
    administrator.goto(f"{url}/catalog/items/{number}/")
    administrator.get_by_role("link", name="Завершить проверку").click()
    expect(administrator.get_by_role("heading", name="Завершить проверку")).to_be_visible()
    expect(administrator.get_by_text(f"Дрель · {number}", exact=True)).to_be_visible()
    administrator.get_by_label("Результат").select_option(label=result)
    if place:
        administrator.get_by_label("Место назначения").select_option(label=place)
    administrator.get_by_label("Причина").fill(reason)
    form = {
        name: administrator.locator(f"[name={name}]").input_value()
        for name in ("key", "position_version", "outcome", "place", "reason")
    }
    before = checked_catalog_rows(compose)
    confirm_url = administrator.url
    assert post_from_browser(employee, confirm_url, form).status == 403
    assert checked_catalog_rows(compose) == before
    administrator.get_by_role("button", name="Сохранить результат").click()
    expect(administrator).to_have_url(f"{url}/catalog/items/{number}/")
    event = administrator.get_by_role("region", name="История").get_by_role("listitem").filter(
        has_text=f"Завершение проверки · {ADMINISTRATOR}",
    )
    expect(event).to_have_count(1)
    expect(event.get_by_text(result, exact=True)).to_be_visible()
    if reason:
        expect(event.get_by_text(reason, exact=True)).to_be_visible()
    committed = checked_catalog_rows(compose)
    replay = post_from_browser(administrator, confirm_url, form)
    assert replay.status == 302 and replay.headers["location"].endswith(f"/catalog/items/{number}/")
    assert post_from_browser(administrator, confirm_url, {**form, "reason": reason + " Изменено"}).status == 409
    assert checked_catalog_rows(compose) == committed


def take_key_from_test_session(page, compose):
    session_cookie = next(cookie["value"] for cookie in page.context.cookies() if cookie["name"] == "sessionid")
    source = (
        "import os; from django.contrib.sessions.models import Session; "
        "from movements.scan import TAKE_SCAN; "
        "print(Session.objects.get(session_key=os.environ['QRTRAIL_TEST_SESSION']).get_decoded()[TAKE_SCAN]['key'])"
    )
    output = subprocess.check_output([
        *compose, "exec", "-T", "-e", "QRTRAIL_TEST_SESSION", "web", "python", "app/manage.py", "shell", "-c", source,
    ], env={**os.environ, "QRTRAIL_TEST_SESSION": session_cookie}, text=True)
    # Blocked cards intentionally have no form carrying the valid scan key.
    return str(UUID(output.strip().splitlines()[-1]))


def check_blocked_issue(employee, url, number, image, status, hint, compose):
    before = checked_catalog_rows(compose)
    employee.goto(f"{url}/scanner/")
    choose_file(employee, image)
    expect(employee).to_have_url(f"{url}/items/{number}/")
    expect(employee.get_by_text(status, exact=True)).to_be_visible()
    expect(employee.get_by_role("button", name="Взять", exact=True)).to_have_count(0)
    key = take_key_from_test_session(employee, compose)
    result = post_from_browser(employee, f"{url}/items/{number}/take/", {"key": key})
    assert result.status == 409 and hint in result.text()
    assert checked_catalog_rows(compose) == before


def check_t10(browser, args, admin_password, employee_password, other_password, labels):
    check_t09(browser, args, admin_password, employee_password, other_password, labels)
    compose = ["docker", "compose", "-p", args.compose_project]
    administrator = browser.new_page()
    employee = browser.new_page()
    login(administrator, args.url, ADMINISTRATOR, admin_password)
    log_in(employee, args.url, username=EMPLOYEE, password=employee_password)
    prepare_independent_checks(administrator, employee, labels, compose)

    save_result(administrator, employee, args.url, FIRST, PLACED, compose, place=f"{SECOND_PLACE} · {SECOND}")
    expect(administrator.locator("dl.details").get_by_role("link", name=SECOND_PLACE)).to_be_visible()
    choose_file(employee, labels / "drill-1.png")
    check_card(employee, FIRST, SECOND_PLACE)
    employee.get_by_role("button", name="Взять", exact=True).click()
    expect(employee.get_by_text("Предмет у вас.", exact=True)).to_be_visible()

    save_result(administrator, employee, args.url, SECOND, RELEASED, compose)
    details = administrator.locator("dl.details")
    expect(details.get_by_text("Не размещено", exact=True)).to_be_visible()
    expect(details.get_by_text("Место", exact=True)).to_have_count(0)
    employee.goto(f"{args.url}/scanner/")
    choose_file(employee, labels / "drill-2.png")
    expect(employee.get_by_text("Не размещено", exact=True)).to_be_visible()
    employee.get_by_role("button", name="Взять", exact=True).click()
    expect(employee.get_by_text("Предмет у вас.", exact=True)).to_be_visible()
    employee.get_by_role("link", name="Мои предметы").click()
    for number in (FIRST, SECOND):
        expect(employee.get_by_role("link", name=f"Дрель · {number}")).to_have_count(1)
    print("T10: both successful outcomes allowed issue to the approved employee.")

    save_result(administrator, employee, args.url, THIRD, FAILED, compose, reason=FAILURE_REASON)
    expect(administrator.locator("dl.details").get_by_role("link", name=DESK_NAME)).to_be_visible()
    expect(administrator.get_by_text("Проверка не пройдена", exact=True)).to_be_visible()
    check_blocked_issue(
        employee, args.url, THIRD, labels / "drill-3.png", "Проверка не пройдена", "Предмет не прошёл проверку",
        compose,
    )
    before = checked_catalog_rows(compose)
    assert post_from_browser(employee, f"{args.url}/items/{FOURTH}/take/", {"key": str(uuid4())}).status == 409
    assert checked_catalog_rows(compose) == before
    employee.goto(f"{args.url}/scanner/")
    choose_file(employee, labels / "new-drill.png")
    expect(employee.get_by_text("Не размещено", exact=True)).to_be_visible()
    employee.get_by_role("button", name="Взять", exact=True).click()
    expect(employee.get_by_text("Предмет у вас.", exact=True)).to_be_visible()
    history = employee.get_by_role("region", name="История")
    expect(history.get_by_role("listitem")).to_have_count(1)
    expect(history.get_by_text(f"Выдача · {EMPLOYEE}", exact=False)).to_be_visible()
    print("T10: failed item refused a valid scan; employee could not finish inspection; new item issued after scan.")
    print("T10: all three result replays returned the previous outcome; changed reason conflicted without ledger changes.")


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

    with sync_playwright() as playwright, TemporaryDirectory(prefix="qrtrail-t10-labels-") as labels:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            check_t10(browser, args, *passwords, Path(labels))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
