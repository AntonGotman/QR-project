"""Rehearse a local MySQL restore to an independent Compose project."""
import argparse
import datetime
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid

def run(args, env, cwd, data=None, capture=False):
    result = subprocess.run(args, cwd=cwd, env=env, input=data,
                            stdout=subprocess.PIPE if capture else None, check=True)
    return result.stdout.decode("utf-8") if capture else ""

def snapshot(env, cwd, script):
    output = run(["docker", "compose", "exec", "-T", "web", "python", "manage.py",
                  "shell", "--verbosity", "0"], env, cwd, script, True)
    rows = [line for line in output.splitlines()
            if line.split() and line.split()[0] in {"events", "items", "places", "reports_with_pdf"}]
    if len(rows) != 4:
        raise RuntimeError("Expected four snapshot checks")
    return "\n".join(rows) + "\n"

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path.home() / "Documents" / "QR-evidence")
    parser.add_argument("--port", type=int, default=18080)
    opts = parser.parse_args()
    project = opts.project.resolve()
    pack = Path(__file__).resolve().parent
    name = "qr-practice-restore-" + uuid.uuid4().hex[:10]
    evidence = opts.out.resolve() / name
    evidence.mkdir(parents=True)
    print("Evidence:", evidence, flush=True)
    source = os.environ.copy()
    for key in ("COMPOSE_PROJECT_NAME", "COMPOSE_PROFILES"):
        source.pop(key, None)
    source.update(COMPOSE_FILE=str(project / "compose.yaml"), COMPOSE_ENV_FILES=str(project / ".env"))
    target = dict(source, COMPOSE_FILE=str(pack / "restore-compose.yaml"), COMPOSE_PROJECT_NAME=name,
                  QR_DEMO_PORT=str(opts.port))
    cli = [sys.executable, str(project / "scripts" / "database.py")]
    script = (pack / "snapshot.py").read_bytes()
    start = time.monotonic()
    before = snapshot(source, project, script)
    (evidence / "before.txt").write_text(before, encoding="utf-8")
    private_base = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()))
    with tempfile.TemporaryDirectory(prefix="qr-practice-backup-", dir=private_base) as temp:
        backup = Path(temp) / "workshop.sql.gz"
        run(cli + ["backup", str(backup)], source, project)
        with backup.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest() if hasattr(hashlib,"file_digest") else None
        if digest is None:
            h = hashlib.sha256()
            with backup.open("rb") as handle:
                for block in iter(lambda: handle.read(1048576), b""):
                    h.update(block)
            digest = h.hexdigest()
        (evidence / "dump-check.txt").write_text(f"bytes={backup.stat().st_size}\nsha256={digest}\n")
        began_restore = time.monotonic()
        print("Separate Compose project:", name, flush=True)
        print("To stop preview (keeps the volume):", f'docker compose -p {name} --env-file "{project / ".env"}" -f "{pack / "restore-compose.yaml"}" down', flush=True)
        run(["docker","compose","up","-d","--wait","db"], target, project)
        run(cli + ["restore", str(backup)], target, project)
        run(["docker","compose","up","-d","web"], target, project)
    url = f"http://127.0.0.1:{opts.port}/login/"
    for attempt in range(45):
        try:
            with urllib.request.urlopen(url, timeout=3) as response:
                if response.status == 200:
                    break
        except OSError:
            pass
        time.sleep(1)
    else:
        raise RuntimeError("Restored login page did not respond")
    after = snapshot(target, project, script)
    (evidence / "after.txt").write_text(after, encoding="utf-8")
    if before != after:
        raise RuntimeError("Snapshots differ. Check source activity and inspect both results.")
    status = (f"PASS. Compared 4 groups of records.\n{after}"
              f"Run: {datetime.datetime.now().astimezone().isoformat(timespec='seconds')}\n"
              f"Restore to verified snapshot: {time.monotonic()-began_restore:.1f} s\n"
              f"Full rehearsal: {time.monotonic()-start:.1f} s\nPreview: {url}\n"
              f"Project: {name}\n")
    (evidence / "result.txt").write_text(status, encoding="utf-8")
    print(status)

if __name__ == "__main__":
    main()
