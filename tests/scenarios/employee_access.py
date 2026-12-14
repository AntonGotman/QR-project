"""Exercise R02/T06 through Chromium, Mailpit and optional E1 HTTP routes."""

import argparse
import json
import os
import re
import time
from urllib.parse import urlsplit
from urllib.request import urlopen
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

USERNAME = "employee-t06"
EMAIL = "employee-t06@example.test"
D1 = "00000001"
DEMO_QR_ORIGIN = "https://qrtrail-a.example"


def login(page, url, username, password):
    page.goto(f"{url}/login/?next=/access/")
    page.locator("[name=username]").fill(username)
    page.locator("[name=password]").fill(password)
    page.get_by_role("button", name="Войти", exact=True).click()
    expect(page.get_by_role("heading", name="Мой доступ")).to_be_visible()


def verification_link(mail_url, public_url, email=EMAIL):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        with urlopen(f"{mail_url}/api/v1/messages", timeout=3) as response:
            messages = json.load(response)["messages"]
        for message in messages:
            if not any(recipient["Address"] == email for recipient in message["To"]):
                continue
            with urlopen(f"{mail_url}/api/v1/message/{message['ID']}", timeout=3) as response:
                body = json.load(response)["Text"]
            link = re.search(r"https?://[^\s]+/access/verify/[^\s]+", body).group()
            assert urlsplit(link).netloc == urlsplit(public_url).netloc
            return link
        time.sleep(0.25)
    raise AssertionError("Mailpit received no confirmation email.")


def confirm_issue(page, url, key):
    csrf = next(cookie["value"] for cookie in page.context.cookies() if cookie["name"] == "csrftoken")
    return page.request.post(
        f"{url}/items/{D1}/take/", form={"key": str(key)},
        headers={"X-CSRFToken": csrf}, max_redirects=0,
    )


def check_stage(page, url, status, *, with_e1, approved):
    expect(page.get_by_role("status")).to_have_text(status)
    expect(page.get_by_role("link", name="Открыть каталог")).to_have_count(int(approved))
    assert page.request.get(f"{url}/work/").status == (200 if approved else 403)
    assert page.request.get(f"{url}/access/approvals/").status == 403
    if not with_e1:
        return
    assert page.request.get(f"{url}/scanner/").status == (200 if approved else 403)
    if not approved:
        assert confirm_issue(page, url, uuid4()).status == 403
        return

    page.get_by_role("link", name="Открыть каталог").click()
    page.get_by_role("link", name="Сканер", exact=True).click()
    csrf = next(cookie["value"] for cookie in page.context.cookies() if cookie["name"] == "csrftoken")
    scan = page.request.post(
        f"{url}/scanner/", form={"code": f"{DEMO_QR_ORIGIN}/q/item/{D1}/"},
        headers={"X-CSRFToken": csrf}, max_redirects=0,
    )
    assert scan.status == 302 and scan.headers["location"] == f"/items/{D1}/"
    page.goto(f"{url}/items/{D1}/")
    expect(page.get_by_role("button", name="Взять", exact=True)).to_be_visible()
    issue = confirm_issue(page, url, page.locator("input[name=key]").input_value())
    assert issue.status == 302 and issue.headers["location"] == f"/items/{D1}/"
    page.reload()
    expect(page.get_by_text("Предмет у вас.")).to_be_visible()


def check_access(browser, url, mail_url, admin_password, employee_password, with_e1):
    employee = browser.new_page()
    administrator = browser.new_page()
    login(administrator, url, "t06-admin", admin_password)
    expect(administrator.get_by_role("status")).to_have_text("Доступ администратора открыт")
    administrator.get_by_role("link", name="Заявки сотрудников").click()
    expect(administrator.get_by_text("Нет заявок с подтверждённой почтой.")).to_be_visible()
    assert administrator.request.get(f"{url}/work/").status == 403

    employee.goto(f"{url}/login/")
    employee.get_by_role("link", name="Зарегистрироваться").click()
    employee.locator("[name=username]").fill(USERNAME)
    employee.locator("[name=email]").fill(EMAIL)
    employee.locator("[name=password1]").fill(employee_password)
    employee.locator("[name=password2]").fill(employee_password)
    employee.get_by_role("button", name="Зарегистрироваться").click()
    check_stage(employee, url, "Подтвердите электронную почту", with_e1=with_e1, approved=False)
    administrator.reload()
    expect(administrator.get_by_text("Нет заявок с подтверждённой почтой.")).to_be_visible()
    print("T06 before email: pending status; work HTTP 403." + (" E1 scan and direct take HTTP 403." if with_e1 else ""))

    employee.goto(verification_link(mail_url, url))
    employee.get_by_role("button", name="Подтвердить почту").click()
    employee.get_by_role("link", name="Проверить доступ").click()
    check_stage(employee, url, "Ожидается одобрение администратора", with_e1=with_e1, approved=False)
    print("T06 after email: awaiting approval; work HTTP 403." + (" E1 scan and direct take HTTP 403." if with_e1 else ""))

    administrator.reload()
    expect(administrator.get_by_text(EMAIL, exact=True)).to_be_visible()
    administrator.get_by_role("button", name=f"Одобрить {USERNAME}").click()
    expect(administrator.get_by_text("Нет заявок с подтверждённой почтой.")).to_be_visible()
    employee.reload()
    check_stage(employee, url, "Доступ сотрудника открыт", with_e1=with_e1, approved=True)
    if not with_e1:
        employee.get_by_role("link", name="Открыть каталог").click()
        expect(employee.get_by_role("heading", name="Каталог", exact=True)).to_be_visible()
    print("T06 after approval: work HTTP 200; employee cannot open approvals." + (" E1 scan and direct take HTTP 302; card shows the holder." if with_e1 else ""))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8030")
    parser.add_argument("--mail-url", default="http://127.0.0.1:8034")
    parser.add_argument("--chromium")
    parser.add_argument("--with-e1", action="store_true")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            check_access(
                browser, args.url, args.mail_url, os.environ["QRTRAIL_T06_ADMIN_PASSWORD"],
                os.environ["QRTRAIL_T06_EMPLOYEE_PASSWORD"], args.with_e1,
            )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
