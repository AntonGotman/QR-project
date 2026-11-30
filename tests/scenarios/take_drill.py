"""Run the issue portion of T03 against two placed drills on the demonstration stand."""

import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from identify_drill import SCANNER, check_card, choose_file, log_in

FIRST = "00000001"
SECOND = "00000002"


def scan_first_drill(page, label):
    expect(page).to_have_url(SCANNER)
    choose_file(page, label)
    check_card(page, FIRST, "Стеллаж А")
    take = page.get_by_role("button", name="Взять", exact=True)
    expect(take).to_be_enabled()
    return take


def check_issue(browser, url, labels):
    page = browser.new_page()
    competing_page = browser.new_page()
    log_in(page, url)
    log_in(competing_page, url)

    page.goto(f"{url}/items/{FIRST}/")
    check_card(page, FIRST, "Стеллаж А")
    expect(page.get_by_role("button", name="Взять", exact=True)).to_have_count(0)
    page.get_by_role("link", name="Стеллаж А").click()
    expect(page.get_by_role("link", name=f"Дрель · {FIRST}")).to_be_visible()
    page.get_by_role("link", name="Мои предметы").click()
    expect(page.get_by_text("У вас пока нет предметов.")).to_be_visible()
    page.get_by_role("link", name="Сканировать предмет").click()

    take = scan_first_drill(page, labels / "drill-1.png")
    competing_take = scan_first_drill(competing_page, labels / "drill-1-copy.png")
    with page.expect_request(lambda request: request.url.endswith(f"/items/{FIRST}/take/")) as confirmation:
        take.click()

    expect(page.get_by_text("Предмет у вас.")).to_be_visible()
    expect(page.get_by_role("heading", name="Дрель")).to_be_visible()
    expect(page.get_by_text(FIRST, exact=True)).to_be_visible()
    history = page.get_by_role("region", name="История")
    expect(history.get_by_role("listitem")).to_have_count(1)
    expect(history.get_by_role("listitem")).to_contain_text("Выдача · demo-employee")

    request = confirmation.value
    response = page.request.post(
        request.url, data=request.post_data_buffer,
        headers={name: request.headers[name] for name in ("content-type", "referer")},
        max_redirects=0,
    )
    assert response.status == 302 and response.headers["location"].endswith(f"/items/{FIRST}/")
    competing_take.click()
    expect(competing_page.get_by_role("alert")).to_have_text("Этот предмет уже выдан.")

    page.reload()
    expect(history.get_by_role("listitem")).to_have_count(1)
    history.get_by_role("link", name="Стеллаж А").click()
    expect(page.get_by_text("На этом месте нет предметов.")).to_be_visible()
    page.get_by_role("link", name="Мои предметы").click()
    page.reload()
    expect(page.get_by_role("link", name=f"Дрель · {FIRST}")).to_be_visible()
    expect(page.get_by_role("link", name=f"Дрель · {SECOND}")).to_have_count(0)
    page.get_by_role("link", name="Сканировать предмет").click()
    choose_file(page, labels / "drill-2.png")
    check_card(page, SECOND, "Стеллаж Б")
    expect(page.get_by_text("Пока нет событий.")).to_be_visible()
    page.get_by_role("link", name="Стеллаж Б").click()
    expect(page.get_by_role("link", name=f"Дрель · {SECOND}")).to_be_visible()
    print("T03 issue: old labels opened both cards, one issue changed the register and My items, identical retry and stale confirmation added no event.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8030")
    parser.add_argument("--labels", type=Path, default=Path(".demo-labels"))
    parser.add_argument("--chromium", help="Use an installed Chromium executable.")
    args = parser.parse_args()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            check_issue(browser, args.url, args.labels)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
