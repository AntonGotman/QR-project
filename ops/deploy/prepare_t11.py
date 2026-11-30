"""Write independent local settings for the two T11 Compose installations."""

import argparse
import os
import re
import secrets
from pathlib import Path


def write_installation(path, *, image, suffix, host, app_port, mail_port):
    settings = {
        "QRTRAIL_IMAGE": image,
        "QRTRAIL_PUBLIC_ORIGIN": f"http://{host}:{app_port}",
        "QRTRAIL_QR_ORIGIN": f"https://qrtrail-{suffix}.example",
        "QRTRAIL_HTTP_PORT": app_port,
        "QRTRAIL_MAIL_PORT": mail_port,
        "DJANGO_ALLOWED_HOSTS": ",".join(dict.fromkeys((host, "127.0.0.1"))),
        "DJANGO_SECRET_KEY": secrets.token_urlsafe(48),
        "MYSQL_DATABASE": f"qrtrail_{suffix}",
        "MYSQL_USER": f"qrtrail_{suffix}_app",
        "MYSQL_PASSWORD": secrets.token_urlsafe(32),
        "MYSQL_ROOT_PASSWORD": secrets.token_urlsafe(32),
    }
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        for setting, value in settings.items():
            file.write(f"{setting}={value}\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New directory for the two env files.")
    parser.add_argument("--image", required=True, help="Versioned tag or digest of the common web image.")
    parser.add_argument("--base-port", type=int, default=8070, help="First of four consecutive local ports.")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/@-]*", args.image):
        parser.error("Use a Docker image name with a tag or digest.")
    if not 1024 <= args.base_port <= 65532:
        parser.error("The first port must be between 1024 and 65532.")

    args.directory.mkdir(mode=0o700)
    write_installation(
        args.directory / "a.env", image=args.image, suffix="a", host="localhost",
        app_port=args.base_port, mail_port=args.base_port + 2,
    )
    write_installation(
        args.directory / "b.env", image=args.image, suffix="b", host="127.0.0.1",
        app_port=args.base_port + 1, mail_port=args.base_port + 3,
    )
    print(f"Settings written to {args.directory}/a.env and {args.directory}/b.env")


if __name__ == "__main__":
    main()
