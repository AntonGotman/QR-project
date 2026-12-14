"""Verify T11 on two clean, independently configured Compose installations."""

import argparse
import json
import os
import re
import secrets
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from catalog_startup import checked_catalog_rows, create_catalog_record, download_label, register_and_approve
from employee_access import login
from identify_drill import choose_file
from return_drill import CONFIRM, ITEM_STEP, PLACE_STEP, post_from_browser

NUMBER = "00000001"
COMPOSE_FILE = Path(__file__).resolve().parents[2] / "ops/deploy/compose.installation.yaml"


@dataclass(frozen=True)
class Installation:
    suffix: str
    compose: list[str]
    url: str
    mail_url: str
    qr_origin: str
    django_secret: str = field(repr=False)
    mysql: dict = field(repr=False)

    @property
    def administrator(self):
        return f"t11-admin-{self.suffix}"

    @property
    def employee(self):
        return f"t11-employee-{self.suffix}"

    @property
    def item_name(self):
        return "Дрель А" if self.suffix == "a" else "Дрель Б"

    @property
    def place_name(self):
        return "Стеллаж А" if self.suffix == "a" else "Стеллаж Б"

    def label(self, directory, kind):
        return directory / f"{self.suffix}-{kind}.png"


def load_installation(suffix, env_file, project):
    compose = ["docker", "compose", "-f", str(COMPOSE_FILE), "--env-file", str(env_file), "-p", project]
    config = json.loads(subprocess.check_output([*compose, "config", "--format", "json"]))
    services = config["services"]
    app = services["web"]["environment"]
    mysql = services["db"]["environment"]
    assert all(app[key] == mysql[key] for key in ("MYSQL_DATABASE", "MYSQL_USER", "MYSQL_PASSWORD"))
    assert re.fullmatch(r"[a-z0-9_]+", mysql["MYSQL_DATABASE"])
    mail_port = services["mail"]["ports"][0]["published"]
    return Installation(
        suffix, compose, app["QRTRAIL_PUBLIC_ORIGIN"], f"http://127.0.0.1:{mail_port}",
        app["QRTRAIL_QR_ORIGIN"], app["DJANGO_SECRET_KEY"], mysql,
    )


def container_property(installation, service, template):
    container = subprocess.check_output([*installation.compose, "ps", "-q", service], text=True).strip()
    assert container, f"{installation.suffix}: {service} is not running"
    return subprocess.check_output(["docker", "inspect", "--format", template, container], text=True).strip()


def check_topology(a, b):
    assert urlsplit(a.url).hostname != urlsplit(b.url).hostname
    assert a.mail_url != b.mail_url and a.qr_origin != b.qr_origin
    assert a.django_secret != b.django_secret
    for key in ("MYSQL_DATABASE", "MYSQL_USER", "MYSQL_PASSWORD", "MYSQL_ROOT_PASSWORD"):
        assert a.mysql[key] != b.mysql[key], f"{key} must differ"
    image_a = container_property(a, "web", "{{.Image}}")
    image_b = container_property(b, "web", "{{.Image}}")
    assert image_a == image_b
    volume_template = '{{range .Mounts}}{{if eq .Destination "/var/lib/mysql"}}{{.Name}}{{end}}{{end}}'
    source_a = container_property(a, "db", volume_template)
    source_b = container_property(b, "db", volume_template)
    assert source_a and source_b and source_a != source_b
    network_template = "{{range $name, $network := .NetworkSettings.Networks}}{{println $name}}{{end}}"
    networks_a = container_property(a, "db", network_template).splitlines()
    networks_b = container_property(b, "db", network_template).splitlines()
    assert networks_a and networks_b and not set(networks_a).intersection(networks_b)
    for installation in (a, b):
        variables = json.loads(container_property(installation, "web", "{{json .Config.Env}}"))
        environment = dict(variable.split("=", 1) for variable in variables)
        assert environment["DJANGO_SECRET_KEY"] == installation.django_secret
        assert environment["QRTRAIL_PUBLIC_ORIGIN"] == installation.url
        assert environment["QRTRAIL_QR_ORIGIN"] == installation.qr_origin
    print(f"T11: common image {image_a}; separate MySQL volumes {source_a}, {source_b}.")


def bootstrap_administrator(installation):
    password = secrets.token_urlsafe(27)
    subprocess.run([
        *installation.compose, "exec", "-T", "-e", "QRTRAIL_FIRST_ADMIN_PASSWORD",
        "web", "python", "app/manage.py", "bootstrap_admin",
        "--username", installation.administrator, "--email", f"{installation.administrator}@example.test",
    ], env={**os.environ, "QRTRAIL_FIRST_ADMIN_PASSWORD": password}, check=True)
    return password


def prepare_installation(browser, installation, labels, employee_password):
    assert not checked_catalog_rows(installation.compose), f"Use an empty {installation.suffix} catalog"
    administrator = browser.new_page()
    employee = browser.new_page()
    login(administrator, installation.url, installation.administrator, bootstrap_administrator(installation))
    register_and_approve(
        administrator, employee, installation.url, installation.mail_url, employee_password,
        username=installation.employee, email=f"{installation.employee}@example.test",
    )
    create_catalog_record(administrator, "Новое место", installation.place_name, NUMBER)
    download_label(administrator, "Этикетка места", installation.label(labels, "place"))
    administrator.get_by_role("link", name="К ведомости места").click()
    administrator.get_by_role("navigation", name="Основная навигация").get_by_role("link", name="Каталог", exact=True).click()
    create_catalog_record(administrator, "Добавить предмет", installation.item_name, NUMBER)
    administrator.get_by_role("link", name="Первичное размещение").click()
    administrator.get_by_label("Место").select_option(label=f"{installation.place_name} · {NUMBER}")
    administrator.get_by_role("button", name="Разместить", exact=True).click()
    download_label(administrator, "Этикетка предмета", installation.label(labels, "item"))
    employee.goto(f"{installation.url}/scanner/")
    choose_file(employee, installation.label(labels, "item"))
    expect(employee).to_have_url(f"{installation.url}/items/{NUMBER}/")
    expect(employee.get_by_role("heading", name=installation.item_name)).to_be_visible()
    expect(employee.get_by_text(NUMBER, exact=True)).to_be_visible()
    expect(employee.locator("dl").get_by_role("link", name=installation.place_name)).to_be_visible()
    employee.get_by_role("button", name="Взять", exact=True).click()
    expect(employee.get_by_text("Предмет у вас.", exact=True)).to_be_visible()
    expect(employee.locator("dl").get_by_text(installation.employee, exact=True)).to_be_visible()
    return administrator, employee


def check_foreign_login_and_session(browser, a, b, employee_a, password_a):
    outsider = browser.new_page()
    outsider.goto(f"{b.url}/login/")
    outsider.locator("[name=username]").fill(a.employee)
    outsider.locator("[name=password]").fill(password_a)
    outsider.get_by_role("button", name="Войти", exact=True).click()
    expect(outsider.get_by_role("heading", name="Вход", exact=True)).to_be_visible()
    expect(outsider.locator("form .errorlist")).to_be_visible()
    assert employee_a.request.get(f"{a.url}/work/", max_redirects=0).status == 200
    session = next(cookie["value"] for cookie in employee_a.context.cookies(a.url) if cookie["name"] == "sessionid")
    denial = outsider.request.get(
        f"{b.url}/work/", headers={"Cookie": f"sessionid={session}"}, max_redirects=0,
    )
    assert denial.status == 302 and denial.headers["location"].startswith("/login/")
    outsider.close()
    print("T11: B refused A credentials and redirected a request carrying A’s valid session to login.")


def start_return(employee, installation):
    employee.get_by_role("link", name="Мои предметы").click()
    employee.get_by_role("button", name=f"Вернуть {installation.item_name} {NUMBER}").click()
    expect(employee.get_by_role("heading", name=PLACE_STEP)).to_be_visible()


def check_place_labels(a, b, employee_a, employee_b, labels):
    start_return(employee_b, b)
    choose_file(employee_b, b.label(labels, "place"))
    expect(employee_b.get_by_role("heading", name=ITEM_STEP)).to_be_visible()
    choose_file(employee_b, b.label(labels, "item"))
    expect(employee_b.get_by_role("button", name=CONFIRM)).to_be_visible()

    start_return(employee_a, a)
    confirm_url = employee_a.url + "confirm/"
    choose_file(employee_a, b.label(labels, "place"))
    expect(employee_a.get_by_role("alert")).to_contain_text("Метка другой установки")
    expect(employee_a.get_by_role("heading", name=PLACE_STEP)).to_be_visible()
    expect(employee_a.get_by_role("button", name=CONFIRM)).to_have_count(0)
    assert post_from_browser(employee_a, confirm_url, {"place": NUMBER}).status == 409
    choose_file(employee_a, a.label(labels, "place"))
    expect(employee_a.get_by_role("heading", name=ITEM_STEP)).to_be_visible()
    choose_file(employee_a, a.label(labels, "item"))
    expect(employee_a.get_by_role("button", name=CONFIRM)).to_be_visible()
    print("T11: A refused B’s place QR with the same number; each own place QR opened confirmation.")


def mysql_query(server, credentials, query):
    return subprocess.run([
        *server.compose, "exec", "-T", "-e", "QRTRAIL_T11_DB_USER", "-e", "QRTRAIL_T11_DB_PASSWORD",
        "db", "sh", "-c",
        'MYSQL_PWD="$QRTRAIL_T11_DB_PASSWORD" mysql --protocol=TCP -h 127.0.0.1 '
        '-u"$QRTRAIL_T11_DB_USER" --batch --skip-column-names --default-character-set=utf8mb4',
    ], input=query, text=True, capture_output=True, env={
        **os.environ,
        "QRTRAIL_T11_DB_USER": credentials.mysql["MYSQL_USER"],
        "QRTRAIL_T11_DB_PASSWORD": credentials.mysql["MYSQL_PASSWORD"],
    })


def check_mysql_access(a, b):
    for installation in (a, b):
        database = installation.mysql["MYSQL_DATABASE"]
        rows = mysql_query(installation, installation, f"""
            SELECT username FROM `{database}`.auth_user ORDER BY username;
            SELECT i.number, i.name, u.username
            FROM `{database}`.catalog_instance i JOIN `{database}`.auth_user u ON u.id = i.holder_id;
        """)
        assert rows.returncode == 0
        assert rows.stdout.splitlines() == [
            installation.administrator, installation.employee,
            f"{NUMBER}\t{installation.item_name}\t{installation.employee}",
        ]
    foreign_query = f"SELECT number FROM `{b.mysql['MYSQL_DATABASE']}`.catalog_instance;"
    denied = mysql_query(b, a, foreign_query)
    assert denied.returncode != 0 and "ERROR 1045" in denied.stderr
    denied_schema = mysql_query(a, a, foreign_query)
    assert denied_schema.returncode != 0 and "ERROR 1142" in denied_schema.stderr
    print("T11: both MySQL users read their own rows; A credentials refused at B (1045), foreign SELECT on A refused (1142).")


def check_t11(browser, a, b, labels):
    check_topology(a, b)
    password_a = secrets.token_urlsafe(27)
    administrator_a, employee_a = prepare_installation(browser, a, labels, password_a)
    administrator_b, employee_b = prepare_installation(browser, b, labels, secrets.token_urlsafe(27))
    administrator_a.close()
    administrator_b.close()
    assert a.label(labels, "place").read_bytes() != b.label(labels, "place").read_bytes()
    before_a = checked_catalog_rows(a.compose)
    before_b = checked_catalog_rows(b.compose)
    assert before_a != before_b

    for installation, own, foreign in ((a, employee_a, b), (b, employee_b, a)):
        response = own.goto(f"{installation.url}/work/catalog/?q={NUMBER[-4:]}")
        assert response.status == 200
        expect(own.get_by_role("link", name=f"{installation.item_name} · {NUMBER}")).to_be_visible()
        expect(own.get_by_role("link", name=installation.place_name)).to_be_visible()
        expect(own.get_by_role("link", name=foreign.item_name)).to_have_count(0)
        expect(own.get_by_role("link", name=foreign.place_name)).to_have_count(0)
    print("T11: employee search returned only the matching item and place in each installation.")

    check_foreign_login_and_session(browser, a, b, employee_a, password_a)
    check_place_labels(a, b, employee_a, employee_b, labels)
    check_mysql_access(a, b)
    assert checked_catalog_rows(a.compose) == before_a
    assert checked_catalog_rows(b.compose) == before_b
    print("T11: complete catalog and movement snapshots on A and B were unchanged.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settings", type=Path, help="Directory holding a.env and b.env.")
    parser.add_argument("--a-project", default="qrtrail-t11-a")
    parser.add_argument("--b-project", default="qrtrail-t11-b")
    parser.add_argument("--chromium")
    args = parser.parse_args()
    a = load_installation("a", args.settings / "a.env", args.a_project)
    b = load_installation("b", args.settings / "b.env", args.b_project)
    with sync_playwright() as playwright, TemporaryDirectory(prefix="qrtrail-t11-labels-") as directory:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            check_t11(browser, a, b, Path(directory))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
