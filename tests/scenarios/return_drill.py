"""Run T03 and T04 with two employees and the QRTrail demonstration labels."""

import argparse
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from identify_drill import check_card, choose_file, log_in

FIRST = "00000001"
SECOND = "00000002"
ITEM_STEP = "Сканировать предмет для возврата"
PLACE_STEP = "Сканировать место возврата"
CONFIRM = "Подтвердить возврат"


def post_from_browser(page, url, fields):
    token = next(cookie["value"] for cookie in page.context.cookies() if cookie["name"] == "csrftoken")
    return page.request.post(
        url, form=fields, headers={"X-CSRFToken": token, "Referer": page.url},
        max_redirects=0,
    )


def reject_direct_confirmation(page, url, place, hint):
    result = post_from_browser(page, url, {"place": place})
    assert result.status == 409 and hint in result.text(), (result.status, result.url)


def reject_label(page, path, hint, step):
    choose_file(page, path)
    expect(page.get_by_role("alert")).to_contain_text(hint)
    expect(page.get_by_role("heading", name=step)).to_be_visible()
    expect(page.get_by_role("button", name=CONFIRM)).to_have_count(0)


def check_return(browser, url, labels, other_username, other_password):
    page = browser.new_context().new_page()
    other = browser.new_page()
    log_in(page, url)
    log_in(other, url, username=other_username, password=other_password)

    choose_file(page, labels / "drill-1.png")
    check_card(page, FIRST, "Стеллаж А")
    page.get_by_role("button", name="Взять", exact=True).click()
    expect(page.get_by_text("Предмет у вас.")).to_be_visible()
    page.get_by_role("link", name="Мои предметы").click()
    page.get_by_role("link", name=f"Дрель · {FIRST}").click()
    expect(page.get_by_text("Предмет у вас.")).to_be_visible()
    expect(page.get_by_role("button", name=CONFIRM)).to_have_count(0)
    page.get_by_role("link", name="Мои предметы").click()
    page.get_by_role("button", name=f"Вернуть Дрель {FIRST}").click()
    expect(page.get_by_role("heading", name=PLACE_STEP)).to_be_visible()
    expect(page.get_by_text(f"Дрель · {FIRST}")).to_be_visible()
    confirmation_url = page.url + "confirm/"

    reject_direct_confirmation(page, confirmation_url, SECOND, "Сначала отсканируйте метку места")
    reject_label(page, labels / "drill-1.png", "Это метка предмета.", PLACE_STEP)
    reject_label(page, labels / "foreign-place-2.png", "Метка другой установки.", PLACE_STEP)

    choose_file(page, labels / "place-2.png")
    expect(page.get_by_role("heading", name=ITEM_STEP)).to_be_visible()
    reject_direct_confirmation(page, confirmation_url, SECOND, "Теперь отсканируйте метку возвращаемого предмета")
    reject_label(page, labels / "place-2.png", "Это метка места.", ITEM_STEP)
    reject_label(page, labels / "drill-2.png", "Это другой предмет.", ITEM_STEP)
    reject_label(page, labels / "foreign-drill-1.png", "Метка другой установки.", ITEM_STEP)

    other.get_by_role("link", name="Мои предметы").click()
    expect(other.get_by_text("У вас пока нет предметов.")).to_be_visible()
    foreign_start = post_from_browser(other, f"{url}/my-items/{FIRST}/return/", {})
    assert foreign_start.status == 409 and "только текущему держателю" in foreign_start.text()
    reject_direct_confirmation(other, confirmation_url, SECOND, "Начните возврат этого предмета")

    check = page.context.new_page()
    check.goto(f"{url}/items/{FIRST}/")
    expect(check.get_by_text("Предмет у вас.")).to_be_visible()
    expect(check.get_by_role("region", name="История").get_by_role("listitem")).to_have_count(1)
    check.close()
    print("T04: both missing scans, wrong item, wrong types, foreign installation on either step, and another employee refused without movement.")

    choose_file(page, labels / "drill-1.png")
    expect(page.get_by_role("heading", name=CONFIRM)).to_be_visible()
    expect(page.get_by_text(f"Стеллаж Б · {SECOND}")).to_be_visible()
    reject_direct_confirmation(page, confirmation_url, FIRST, "не совпадает с отсканированной меткой")

    page.get_by_role("button", name=CONFIRM).click()
    check_card(page, FIRST, "Стеллаж Б")
    replay = post_from_browser(page, confirmation_url, {"place": SECOND})
    assert replay.status == 302 and replay.headers["location"].endswith(f"/items/{FIRST}/")
    reject_direct_confirmation(page, confirmation_url, FIRST, "уже использован с другими параметрами")

    page.reload()
    history = page.get_by_role("region", name="История")
    expect(history.get_by_role("listitem")).to_have_count(2)
    expect(history.get_by_text("Выдача · demo-employee", exact=False)).to_have_count(1)
    expect(history.get_by_text("Возврат · demo-employee", exact=False)).to_have_count(1)
    page.get_by_role("link", name="Стеллаж Б").first.click()
    expect(page.get_by_role("link", name=f"Дрель · {FIRST}")).to_have_count(1)
    expect(page.get_by_role("link", name=f"Дрель · {SECOND}")).to_have_count(1)
    page.get_by_role("link", name="Мои предметы").click()
    page.reload()
    expect(page.get_by_text("У вас пока нет предметов.")).to_be_visible()
    print("T03: D1 was issued from M1, returned exactly once to M2 next to D2, left My items, and has one issue and one return. Replay and payload conflict checked.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8030")
    parser.add_argument("--labels", type=Path, default=Path(".demo-labels"))
    parser.add_argument("--chromium", help="Use an installed Chromium executable.")
    parser.add_argument("--other-username", default="t04-employee")
    args = parser.parse_args()
    other_password = os.environ.get("QRTRAIL_T04_OTHER_PASSWORD")
    if not other_password:
        parser.error("Set QRTRAIL_T04_OTHER_PASSWORD for the second employee.")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            check_return(browser, args.url, args.labels, args.other_username, other_password)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
