"""Back up the Compose MySQL service or restore a dump into an empty database."""

import argparse
import gzip
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

DB = ["docker", "compose", "exec", "-T", "db", "sh", "-ec"]
MYSQL = 'export MYSQL_PWD="$MYSQL_PASSWORD"; exec mysql --protocol=tcp -h 127.0.0.1 -u "$MYSQL_USER" "$MYSQL_DATABASE"'
DUMP = (
    'export MYSQL_PWD="$MYSQL_PASSWORD"; exec mysqldump --protocol=tcp -h 127.0.0.1 '
    '-u "$MYSQL_USER" --single-transaction --quick --hex-blob --no-tablespaces '
    '--set-gtid-purged=OFF --skip-add-drop-table "$MYSQL_DATABASE"'
)


def backup(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise ValueError("Файл уже существует. Укажите новое имя копии.")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        staging = Path(temp.name)
    try:
        with (
            gzip.open(staging, "wb") as out,
            subprocess.Popen([*DB, DUMP], stdout=subprocess.PIPE) as process,
        ):
            shutil.copyfileobj(process.stdout, out)
            if process.wait():
                raise ValueError("MySQL не завершил создание копии.")
        # Publish only a complete stream, without replacing another writer's file.
        os.link(staging, path)
    finally:
        staging.unlink(missing_ok=True)


def restore(path):
    query = (
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()"
    )
    count = subprocess.check_output(
        [*DB, MYSQL + ' -NBe "$1"', "mysql", query], text=True
    ).strip()
    if count != "0":
        raise ValueError(
            "Целевая база уже содержит таблицы. Выберите отдельный пустой проект Compose."
        )
    # Validate the gzip checksum and the whole stream before importing the first table.
    with gzip.open(path, "rb") as source:
        if not source.read(1):
            raise ValueError("Файл копии пуст.")
        while source.read(1024 * 1024):
            pass
    with (
        gzip.open(path, "rb") as source,
        subprocess.Popen([*DB, MYSQL], stdin=subprocess.PIPE) as process,
    ):
        with process.stdin as target:
            shutil.copyfileobj(source, target)
        if process.wait():
            raise ValueError(
                "Импорт прерван. Повторите восстановление в новой пустой базе."
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["backup", "restore"])
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        if args.operation == "backup":
            backup(args.file)
        else:
            restore(args.file)
    except (OSError, ValueError, EOFError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
    print(
        "Копия готова." if args.operation == "backup" else "Восстановление завершено."
    )
