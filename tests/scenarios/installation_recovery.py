"""Verify T12 on two live T11 installations and a fresh restoration target."""

import argparse
import hashlib
import json
import secrets
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from catalog_startup import checked_catalog_rows, create_catalog_record, download_label
from employee_access import login
from identify_drill import choose_file
from installation_isolation import NUMBER, check_topology, container_property, load_installation, prepare_installation

BACKUP_TOOL = Path(__file__).resolve().parents[2] / "ops/backup/installation.py"
SECOND = "00000002"
SECOND_ITEM = "Дрель А на месте"


def backup_command(action, env_file, project, directory):
    return [sys.executable, str(BACKUP_TOOL), action, "--env-file", str(env_file), "--project", project, str(directory)]


def scan_item(page, installation, label, name, number):
    page.goto(f"{installation.url}/scanner/")
    choose_file(page, label)
    expect(page).to_have_url(f"{installation.url}/items/{number}/")
    expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()
    expect(page.get_by_text(number, exact=True)).to_be_visible()
    return page.locator("dl.details")


def check_held_card(page, installation, labels):
    details = scan_item(page, installation, installation.label(labels, "item"), installation.item_name, NUMBER)
    expect(details.get_by_text(installation.employee, exact=True)).to_be_visible()
    expect(details.get_by_text("Держатель", exact=True)).to_be_visible()
    history = page.get_by_role("region", name="История")
    expect(history.get_by_role("listitem")).to_have_count(2)
    expect(history.get_by_text(f"Выдача · {installation.employee}", exact=False)).to_be_visible()
    expect(history.get_by_text(f"Первичное размещение · {installation.administrator}", exact=False)).to_be_visible()
    page.get_by_role("link", name="Мои предметы").click()
    expect(page.get_by_role("link", name=f"{installation.item_name} · {NUMBER}", exact=True)).to_have_count(1)


def add_item_at_place(administrator, a, labels):
    administrator.get_by_role("link", name="К карточке").click()
    administrator.get_by_role("navigation", name="Основная навигация").get_by_role("link", name="Каталог", exact=True).click()
    create_catalog_record(administrator, "Добавить предмет", SECOND_ITEM, SECOND)
    administrator.get_by_role("link", name="Первичное размещение").click()
    administrator.get_by_label("Место").select_option(label=f"{a.place_name} · {NUMBER}")
    administrator.get_by_role("button", name="Разместить", exact=True).click()
    download_label(administrator, "Этикетка предмета", labels / "second-item.png")


def check_t12(browser, args, a, b, recovered, labels):
    check_topology(a, b)
    assert recovered.qr_origin == a.qr_origin and recovered.url not in (a.url, b.url)
    assert recovered.django_secret not in (a.django_secret, b.django_secret)
    password_a = secrets.token_urlsafe(27)
    password_b = secrets.token_urlsafe(27)
    administrator_a, employee_a = prepare_installation(browser, a, labels, password_a)
    administrator_b, employee_b = prepare_installation(browser, b, labels, password_b)
    administrator_b.close()
    add_item_at_place(administrator_a, a, labels)
    check_held_card(employee_a, a, labels)
    check_held_card(employee_b, b, labels)
    assert employee_b.request.get(f"{b.url}/work/", max_redirects=0).status == 200
    before_a = checked_catalog_rows(a.compose)
    before_b = checked_catalog_rows(b.compose)
    assert before_a != before_b
    web_b = container_property(b, "web", "{{.Id}}")
    db_b = container_property(b, "db", "{{.Id}}")

    subprocess.run(backup_command("backup", args.settings / "a.env", args.a_project, args.backup), check=True)
    manifest = json.loads((args.backup / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["qr_origin"] == a.qr_origin
    assert manifest["web_image"]["id"] == container_property(a, "web", "{{.Image}}")
    assert {
        "auth_user", "accounts_accessprofile", "catalog_instance", "catalog_place",
        "movements_movementoperation", "movements_movementevent", "django_migrations",
    }.issubset(manifest["tables"])
    print(f"T12: backup manifest {json.dumps(manifest, ensure_ascii=False)}")
    subprocess.run(backup_command("restore", args.restore_env, args.restore_project, args.backup), check=True)
    assert container_property(recovered, "web", "{{.Image}}") == manifest["web_image"]["id"]
    volume = '{{range .Mounts}}{{if eq .Destination "/var/lib/mysql"}}{{.Name}}{{end}}{{end}}'
    assert container_property(recovered, "db", volume) not in (
        "", container_property(a, "db", volume), container_property(b, "db", volume),
    )
    assert checked_catalog_rows(recovered.compose) == before_a
    replay = subprocess.run(
        backup_command("restore", args.restore_env, args.restore_project, args.backup),
        capture_output=True, text=True,
    )
    assert replay.returncode != 0 and "new volume" in replay.stderr

    restored_employee = browser.new_page()
    login(restored_employee, recovered.url, a.employee, password_a)
    check_held_card(restored_employee, recovered, labels)
    details = scan_item(restored_employee, recovered, labels / "second-item.png", SECOND_ITEM, SECOND)
    expect(details.get_by_role("link", name=a.place_name)).to_be_visible()
    expect(details.get_by_text("Держатель", exact=True)).to_have_count(0)
    history = restored_employee.get_by_role("region", name="История")
    expect(history.get_by_role("listitem")).to_have_count(1)
    details.get_by_role("link", name=a.place_name).click()
    expect(restored_employee.get_by_role("region", name="Место хранения").get_by_text(NUMBER, exact=True)).to_be_visible()
    expect(restored_employee.get_by_role("link", name=f"{SECOND_ITEM} · {SECOND}")).to_be_visible()
    print("T12: recovered A accepted its original credentials and both original QR labels.")

    assert employee_b.request.get(f"{b.url}/work/", max_redirects=0).status == 200
    fresh_b = browser.new_page()
    login(fresh_b, b.url, b.employee, password_b)
    check_held_card(fresh_b, b, labels)
    assert container_property(b, "web", "{{.Id}}") == web_b
    assert container_property(b, "db", "{{.Id}}") == db_b
    assert checked_catalog_rows(b.compose) == before_b
    assert checked_catalog_rows(a.compose) == before_a
    assert checked_catalog_rows(recovered.compose) == before_a
    print(f"T12: A and restored A snapshots matched ({hashlib.sha256(before_a).hexdigest()}).")
    print(f"T12: B retained its containers, sessions and snapshot ({hashlib.sha256(before_b).hexdigest()}).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settings", type=Path, help="Directory holding the source a.env and b.env.")
    parser.add_argument("--restore-env", type=Path, required=True)
    parser.add_argument("--backup", type=Path, required=True, help="New directory for the backup bundle.")
    parser.add_argument("--a-project", default="qrtrail-t12-a")
    parser.add_argument("--b-project", default="qrtrail-t12-b")
    parser.add_argument("--restore-project", default="qrtrail-t12-restored")
    parser.add_argument("--chromium")
    args = parser.parse_args()
    a = load_installation("a", args.settings / "a.env", args.a_project)
    b = load_installation("b", args.settings / "b.env", args.b_project)
    recovered = load_installation("a", args.restore_env, args.restore_project)
    with sync_playwright() as playwright, TemporaryDirectory(prefix="qrtrail-t12-labels-") as directory:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            check_t12(browser, args, a, b, recovered, Path(directory))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
