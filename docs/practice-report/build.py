"""Assemble the practice report from its template, Word XML parts and figures."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "source"
REPORT_NAME = "Отчёт-по-практике-QR-учёт"


def build_docx(destination):
    replacements = {
        path.relative_to(SOURCE / "parts").as_posix(): path
        for path in (SOURCE / "parts").rglob("*")
        if path.is_file()
    }
    images = json.loads((SOURCE / "images.json").read_text(encoding="utf-8"))
    for member, path in images.items():
        replacements[member] = ROOT / path

    with ZipFile(SOURCE / "template.docx") as template, ZipFile(destination, "w") as result:
        for member in sorted(set(template.namelist()) | replacements.keys()):
            if member in replacements:
                data = replacements[member].read_bytes()
                if member == "word/document.xml":
                    # Strip the paragraph separators added for readable source diffs.
                    data = data.replace(b"</w:p>\n", b"</w:p>")
            else:
                data = template.read(member)
            result.writestr(ZipInfo(member), data, compress_type=ZIP_DEFLATED)


def find_office():
    for name in ("soffice", "libreoffice"):
        executable = shutil.which(name)
        if executable:
            return executable
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        if base := os.environ.get(env):
            path = Path(base) / "LibreOffice" / "program" / "soffice.com"
            if path.is_file():
                return str(path)
    raise SystemExit("Для экспорта PDF установите LibreOffice или сохраните DOCX в PDF из Word.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", action="store_true", help="Создать также PDF через LibreOffice")
    options = parser.parse_args()
    office = find_office() if options.pdf else None
    output = ROOT / "build"
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        work = Path(temp)
        docx = work / f"{REPORT_NAME}.docx"
        build_docx(docx)
        files = [docx]
        if office:
            subprocess.run([
                office, "-env:UserInstallation=" + (work / "profile").as_uri(),
                "--headless", "--convert-to", "pdf", "--outdir", str(work), str(docx)
            ], check=True)
            pdf = docx.with_suffix(".pdf")
            if not pdf.is_file() or pdf.stat().st_size == 0:
                raise SystemExit("LibreOffice не создал PDF.")
            files.append(pdf)
        for path in files:
            target = output / path.name
            path.replace(target)
            print(target)


if __name__ == "__main__":
    main()
