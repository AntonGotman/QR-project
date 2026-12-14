"""Compare a restored MySQL copy before and after migrate, without exporting personal data."""

import argparse
import hashlib
import json
import os
from pathlib import Path

import django
from django.db import connection


def snapshot():
    tables = {}
    with connection.cursor() as cursor:
        for name in connection.introspection.table_names(cursor):
            if not name.startswith(("auth_user", "accounts_", "catalog_", "movements_", "django_session")):
                continue
            quote = connection.ops.quote_name
            columns = [c.name for c in connection.introspection.get_table_description(cursor, name)]
            if name == "accounts_accessprofile" and "number" in columns:
                columns.remove("number")
            fields = ", ".join(map(quote, columns))
            cursor.execute(f"SELECT {fields} FROM {quote(name)} ORDER BY 1")
            digest = hashlib.sha256()
            for row in cursor:
                digest.update(repr(row).encode())
            tables[name] = digest.hexdigest()
    return tables


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["before", "after"])
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django.setup()
    current = snapshot()
    if args.stage == "before":
        with args.snapshot.open("x") as target:
            json.dump(current, target)
        return

    from accounts.models import AccessProfile
    from identifiers.models import Reservation

    assert current == json.loads(args.snapshot.read_text()), "Existing records changed"
    profiles = AccessProfile.objects.all()
    assert profiles.exists(), "Run on a populated copy"
    assert not profiles.exclude(number__regex=r"^[0-9]{8}$").exists()
    assert Reservation.objects.filter(number__in=profiles.values("number")).count() == profiles.count()
    print(f"Matched {len(current)} tables and checked {profiles.count()} US numbers.")


if __name__ == "__main__":
    main()
