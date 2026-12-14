"""Run T08 after the T07/T03 setup on a clean named MySQL stand."""

import argparse
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from catalog_startup import (
    ADMINISTRATOR, EMPLOYEE, SECOND_PLACE, check_t07, checked_catalog_rows, download_label,
    register_and_approve,
)
from employee_access import login
from identify_drill import check_card, choose_file, log_in
from return_drill import FIRST, SECOND, post_from_browser

OTHER_EMPLOYEE = "t08-other"
REPORT_LOSS = f"Сообщить об утере Дрель {FIRST}"
CONFIRM_LOSS = "Подтвердить утерю"


def check_held_drill(page):
    expect(page.get_by_text(FIRST, exact=True)).to_be_visible()
    holder = page.get_by_role("definition").filter(has_text=EMPLOYEE)
    badge = holder.get_by_text("Утерян", exact=True)
    expect(badge).to_be_visible()
    expect(badge).to_have_css("background-color", "rgb(52, 54, 66)")
    expect(badge).to_have_css("border-top-color", "rgb(85, 85, 85)")
    expect(holder).to_have_text(f"{EMPLOYEE} Утерян")
    event = page.get_by_role("region", name="История").get_by_role("listitem").filter(
        has_text=f"Сообщение об утере · {EMPLOYEE}",
    )
    expect(event).to_have_count(1)
    expect(event.locator("time")).to_have_attribute("datetime", re.compile(r"^\d{4}-\d{2}-\d{2}T"))


def report_loss_as_holder(holder, other, args, labels, compose):
    choose_file(holder, labels / "drill-1.png")
    check_card(holder, FIRST, SECOND_PLACE)
    holder.get_by_role("button", name="Взять", exact=True).click()
    expect(holder.get_by_text("Предмет у вас.", exact=True)).to_be_visible()
    holder.get_by_role("link", name="Мои предметы").click()

    before = checked_catalog_rows(compose)
    holder.get_by_role("link", name=REPORT_LOSS).click()
    expect(holder.get_by_role("heading", name="Сообщить об утере")).to_be_visible()
    expect(holder.get_by_text(f"Дрель · {FIRST}", exact=True)).to_be_visible()
    assert checked_catalog_rows(compose) == before

    form = {
        name: holder.locator(f"input[name={name}]").input_value()
        for name in ("key", "position_version")
    }
    confirmation_url = holder.url + "confirm/"
    refused = post_from_browser(other, confirmation_url, form)
    assert refused.status == 409 and "только текущий держатель" in refused.text()
    assert checked_catalog_rows(compose) == before

    holder.get_by_role("button", name=CONFIRM_LOSS).click()
    expect(holder.get_by_role("heading", name="Мои предметы")).to_be_visible()
    item = holder.get_by_role("listitem").filter(has_text=FIRST)
    expect(item.get_by_text("Утерян", exact=True)).to_be_visible()
    expect(item.get_by_role("button", name="Вернуть", exact=False)).to_have_count(0)
    expect(item.get_by_role("link", name="Сообщить об утере", exact=False)).to_have_count(0)

    marked = checked_catalog_rows(compose)
    assert marked != before
    replay = post_from_browser(holder, confirmation_url, form)
    assert replay.status == 302 and replay.headers["location"].endswith("/my-items/")
    blocked_return = post_from_browser(holder, f"{args.url}/my-items/{FIRST}/return/", {})
    assert blocked_return.status == 409
    assert checked_catalog_rows(compose) == marked
    item.get_by_role("link", name=f"Дрель · {FIRST}").click()
    check_held_drill(holder)
    print("T08: direct POST from another employee refused (409), holder report recorded once, replay left the ledger intact.")


def reprint_and_scan(administrator, holder, args, labels, compose):
    marked = checked_catalog_rows(compose)
    administrator.get_by_label("Найти инструмент или место").fill(FIRST)
    administrator.get_by_role("button", name="Найти").click()
    expect(administrator.get_by_role("link", name=f"Дрель · {SECOND}", exact=True)).to_have_count(0)
    administrator.get_by_role("link", name=f"Дрель · {FIRST}", exact=True).click()
    check_held_drill(administrator)
    download_label(administrator, "Этикетка предмета", labels / "lost-reprint.png", print_preview=True)

    for extension in ("png", "svg"):
        assert (labels / f"drill-1.{extension}").read_bytes() == (labels / f"lost-reprint.{extension}").read_bytes()
    assert checked_catalog_rows(compose) == marked
    for filename in ("drill-1.png", "lost-reprint.png"):
        holder.goto(f"{args.url}/scanner/")
        choose_file(holder, labels / filename)
        expect(holder).to_have_url(f"{args.url}/items/{FIRST}/")
        check_held_drill(holder)
    assert checked_catalog_rows(compose) == marked
    print("T08: full-number search and Chromium print reproduced the original QR; both files opened D1 without ledger changes.")


def check_t08(browser, args, admin_password, holder_password, other_password, labels):
    check_t07(browser, args, admin_password, holder_password, labels)
    compose = ["docker", "compose", "-p", args.compose_project]
    administrator = browser.new_page()
    holder = browser.new_page()
    other = browser.new_page()
    login(administrator, args.url, ADMINISTRATOR, admin_password)
    register_and_approve(
        administrator, other, args.url, args.mail_url, other_password,
        username=OTHER_EMPLOYEE, email=f"{OTHER_EMPLOYEE}@example.test",
    )
    log_in(holder, args.url, username=EMPLOYEE, password=holder_password)
    report_loss_as_holder(holder, other, args, labels, compose)
    reprint_and_scan(administrator, holder, args, labels, compose)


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

    with sync_playwright() as playwright, TemporaryDirectory(prefix="qrtrail-t08-labels-") as labels:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            check_t08(browser, args, *passwords, Path(labels))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
