"""Run the report's SQL exercise in a disposable local MySQL 8.4 container."""
import argparse
from datetime import datetime
from pathlib import Path
import subprocess
import time
import uuid

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path.home() / "Documents" / "QR-evidence")
    args = parser.parse_args()
    name = "qr-practice-sql-" + uuid.uuid4().hex[:10]
    evidence = args.out.resolve() / name
    evidence.mkdir(parents=True)
    files = sorted((Path(__file__).resolve().parent / "sql").glob("[0-9][0-9]_*.sql"))
    if len(files) != 8:
        raise RuntimeError("Expected eight SQL files")
    subprocess.run(["docker", "run", "-d", "--rm", "--name", name, "--network", "none",
                    "--tmpfs", "/var/lib/mysql:rw,size=1g", "-e", "MYSQL_ALLOW_EMPTY_PASSWORD=yes",
                    "mysql:8.4"], check=True)
    try:
        for attempt in range(120):
            result = subprocess.run(["docker","exec",name,"mysql","--protocol=tcp","-h","127.0.0.1",
                                     "-uroot","-NBe","SELECT 1"], capture_output=True)
            if result.returncode == 0:
                break
            time.sleep(2)
        else:
            raise RuntimeError("MySQL startup timeout")
        for file in files:
            mysql = ["docker","exec","-i",name,"mysql","--default-character-set=utf8mb4","--table","-uroot"]
            if not file.name.startswith("01_"):
                mysql.append("qr_practice")
            result = subprocess.run(mysql, input=file.read_bytes(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            body = result.stdout.decode("utf-8", errors="replace")
            log = f"{datetime.now().astimezone().isoformat(timespec='seconds')}  {file.name}\n{body}"
            (evidence / (file.stem + ".txt")).write_text(log, encoding="utf-8-sig")
            print(log)
            if file.name.startswith("08_"):
                if result.returncode == 0 or "ERROR 1062" not in body:
                    raise RuntimeError("Expected duplicate error 1062")
            elif result.returncode:
                raise RuntimeError("SQL failed: " + file.name)
        print("PASS. Eight scripts checked. Evidence:", evidence)
    finally:
        subprocess.run(["docker", "stop", name], check=True)
if __name__ == "__main__":
    main()
