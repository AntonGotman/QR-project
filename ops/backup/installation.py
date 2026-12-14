"""Back up a QRTrail Compose installation or restore it in a fresh project."""

import argparse
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

COMPOSE_FILE = Path(__file__).resolve().parents[1] / "deploy/compose.installation.yaml"
DUMP_FILE = "database.sql.gz"
MANIFEST_FILE = "manifest.json"
MYSQL = 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot'


def compose_settings(compose):
    return json.loads(subprocess.check_output([*compose, "config", "--format", "json"]))


def inspect_image(ref):
    result = subprocess.check_output(["docker", "image", "inspect", ref])
    image, = json.loads(result)
    labels = image["Config"].get("Labels") or {}
    return {"id": image["Id"], "revision": labels.get("org.opencontainers.image.revision")}


def running_container(compose, service):
    container = subprocess.check_output([*compose, "ps", "-q", service], text=True).strip()
    if not container:
        raise ValueError(f"{service} is not running.")
    return container


def mysql_query(compose, query):
    return subprocess.check_output([
        *compose, "exec", "-T", "db", "sh", "-c",
        MYSQL + ' --batch --skip-column-names "$MYSQL_DATABASE"',
    ], input=query, text=True).splitlines()


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def backup(compose, config, directory):
    web = running_container(compose, "web")
    image_id = subprocess.check_output(["docker", "inspect", "--format", "{{.Image}}", web], text=True).strip()
    qr_origin = subprocess.check_output(
        [*compose, "exec", "-T", "web", "printenv", "QRTRAIL_QR_ORIGIN"], text=True,
    ).strip()
    version, = mysql_query(compose, "SELECT VERSION();")
    tables = mysql_query(compose, "SHOW TABLES;")
    if not tables:
        raise ValueError("The source schema has no tables.")

    directory.mkdir(mode=0o700)
    try:
        payload = directory / DUMP_FILE
        dump = [
            *compose, "exec", "-T", "db", "sh", "-c",
            'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysqldump -uroot --single-transaction --quick --hex-blob '
            '--set-gtid-purged=OFF --no-tablespaces --skip-add-drop-table "$MYSQL_DATABASE"',
        ]
        with subprocess.Popen(dump, stdout=subprocess.PIPE) as process, gzip.open(payload, "wb") as compressed:
            shutil.copyfileobj(process.stdout, compressed)
            if process.wait():
                raise ValueError("mysqldump failed.")
        payload.chmod(0o600)
        manifest = {
            "format": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_project": config["name"],
            "qr_origin": qr_origin,
            "web_image": inspect_image(image_id),
            "mysql_version": version,
            "tables": tables,
            "dump": {"file": DUMP_FILE, "bytes": payload.stat().st_size, "sha256": sha256(payload)},
        }
        manifest_path = directory / MANIFEST_FILE
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        manifest_path.chmod(0o600)
    except Exception:
        shutil.rmtree(directory)
        raise
    print(f"Backup created in {directory} ({len(tables)} tables, {manifest['dump']['bytes']} compressed bytes).")


def restore(compose, config, directory):
    manifest = json.loads((directory / MANIFEST_FILE).read_text(encoding="utf-8"))
    payload = directory / DUMP_FILE
    if manifest["format"] != 1 or manifest["dump"]["sha256"] != sha256(payload):
        raise ValueError("The backup format or dump checksum is invalid.")
    project = config["name"]
    if project == manifest["source_project"]:
        raise ValueError("Choose a new Compose project for restoration.")
    web = config["services"]["web"]
    if web["environment"]["QRTRAIL_QR_ORIGIN"] != manifest["qr_origin"]:
        raise ValueError("The destination QR origin must match the backup.")
    if inspect_image(web["image"])["id"] != manifest["web_image"]["id"]:
        raise ValueError("Load the web image recorded in the backup before restoring.")
    volume = config["volumes"]["mysql-data"]["name"]
    volumes = subprocess.check_output(["docker", "volume", "ls", "--format", "{{.Name}}"], text=True).splitlines()
    containers = subprocess.check_output([*compose, "ps", "-a", "-q"], text=True).strip()
    if volume in volumes or containers:
        raise ValueError("The destination must have a new volume and no containers.")

    started_at = datetime.now(timezone.utc)
    started = time.monotonic()
    subprocess.run([*compose, "up", "-d", "--wait", "db"], check=True)
    version, = mysql_query(compose, "SELECT VERSION();")
    if version != manifest["mysql_version"] or mysql_query(compose, "SHOW TABLES;"):
        raise ValueError("Restore requires an empty schema and the recorded MySQL version.")
    import_started = time.monotonic()
    load = [*compose, "exec", "-T", "db", "sh", "-c", MYSQL + ' --binary-mode "$MYSQL_DATABASE"']
    with gzip.open(payload, "rb") as compressed, subprocess.Popen(load, stdin=subprocess.PIPE) as process:
        shutil.copyfileobj(compressed, process.stdin)
        process.stdin.close()
        if process.wait():
            raise ValueError("MySQL import failed.")
    import_seconds = time.monotonic() - import_started
    if mysql_query(compose, "SHOW TABLES;") != manifest["tables"]:
        raise ValueError("The restored schema does not match the backup manifest.")
    subprocess.run([*compose, "up", "-d", "--wait"], check=True)
    report = {
        "destination_project": project,
        "volume": volume,
        "started_at": started_at.isoformat(),
        "ready_at": datetime.now(timezone.utc).isoformat(),
        "restore_seconds": round(time.monotonic() - started, 2),
        "import_seconds": round(import_seconds, 2),
    }
    print(json.dumps(report))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("backup", "restore"))
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    compose = [
        "docker", "compose", "-f", str(COMPOSE_FILE), "--env-file", str(args.env_file), "-p", args.project,
    ]
    os.umask(0o077)
    try:
        operation = backup if args.action == "backup" else restore
        operation(compose, compose_settings(compose), args.directory)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
