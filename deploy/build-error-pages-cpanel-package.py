from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_NAME = "TatamiPlus-Error-Pages-cPanel-v1.0.0"
OUT = ROOT / PACKAGE_NAME
ARCHIVE = ROOT / f"{PACKAGE_NAME}.zip"

SOURCE_COMPONENTS = ROOT / "shared/src/js/shared/components.js"
SOURCE_CSS = ROOT / "shared/src/css/error-pages.css"
SOURCE_TEMPLATES = ROOT / "django/templates"
INSTALLER = ROOT / "deploy/error-pages-cpanel-installer.py"

PWA_BASELINES = {
    "preview/index.html": "8556ce3def6182ed1a2f6834039d64c86724d7aee2e79b3823ac04590237294b",
    "student/index.html": "5153bf63a649e3d91d19848a1d3b3699ba7a069a54b33026f8777e2fedc8b3ac",
    "coach/index.html": "bf728d66de742fa244036ccab3866008d3bc7e4e79c07caa6144d906785322d2",
    "club/index.html": "12f49e158732312694b82a5bc6458fd2a7783806d8543ea188b694dd0092c89d",
}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_file(relative: str, data: bytes) -> None:
    target = OUT / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    if ARCHIVE.exists():
        ARCHIVE.unlink()
    OUT.mkdir(parents=True)

    source = SOURCE_COMPONENTS.read_text(encoding="utf-8")
    start = source.find("const tpErrorEscape=")
    end = source.find("let tpScrollRevealObserver", start)
    if start < 0 or end < 0 or end <= start:
        raise SystemExit("Unable to isolate the shared 404 function from components.js.")
    component = source[start:end].rstrip() + "\n"
    if not component.startswith("const tpErrorEscape=") or "const nfp=" not in component:
        raise SystemExit("Extracted 404 component does not match the installer contract.")

    css = SOURCE_CSS.read_bytes()
    if b".tp-error-page" not in css or b"</style" in css.lower():
        raise SystemExit("Error page stylesheet is invalid or contains a style-closing tag.")

    payload: dict[str, bytes] = {
        "preview/error-component.js": component.encode("utf-8"),
        "preview/error-pages.css": css,
        "templates/errors/base.html": (SOURCE_TEMPLATES / "errors/base.html").read_bytes(),
        "templates/400.html": (SOURCE_TEMPLATES / "400.html").read_bytes(),
        "templates/403.html": (SOURCE_TEMPLATES / "403.html").read_bytes(),
        "templates/403_csrf.html": (SOURCE_TEMPLATES / "403_csrf.html").read_bytes(),
        "templates/404.html": (SOURCE_TEMPLATES / "404.html").read_bytes(),
        "templates/500.html": (SOURCE_TEMPLATES / "500.html").read_bytes(),
        "static/app/css/error-pages.css": css,
        "static/public/css/error-pages.css": css,
    }
    for relative, data in payload.items():
        write_file("payload/" + relative, data)

    write_file("install.py", INSTALLER.read_bytes())

    readme = """# بسته صفحات خطای تاتامی پلاس v1.0.0

این بسته یک هویت بصری واحد برای صفحات خطای HTTP در Django و ۴۰۴ مسیریابی چهار برنامه Preview، Student، Coach و Club ایجاد می‌کند.

## محتویات و محدوده

- قالب مستقل Django برای ۴۰۰، ۴۰۳، ۴۰۳_csrf، ۴۰۴ و ۵۰۰؛ از جمله خطاهای CSRF
- CSS اختصاصی صفحات خطا در static برنامه و آینه عمومی
- قالب 403_csrf.html برای صفحهٔ رد درخواست‌های CSRF در Django
- وصله محدود تابع ۴۰۴ و CSS داخلی در چهار فایل preview/index.html، student/index.html، coach/index.html و club/index.html
- نصب‌کننده با کنترل SHA-256، پیش‌بررسی، پشتیبان، Verify و Rollback

قالب خطا مستقل است و از templates/base.html، هدر، فوتر، نشست یا داده کاربر استفاده نمی‌کند. فایل‌های Python، URLconf، Design System عمومی، پرداخت، احراز هویت، منطق دسترسی و .htaccess تغییر نمی‌کنند.

صفحه ۵۰۰ جزئیات فنی یا traceback نمایش نمی‌دهد. صفحه ۴۰۴ داخل SPA، رابط مسیریابی نامعتبر است و به‌تنهایی کد HTTP صفحه را به ۴۰۴ تبدیل نمی‌کند. خطاهای مستقل Apache و وب‌سرور خارج از محدوده‌اند.

## مسیر استخراج

ZIP را در مسیر زیر آپلود و همان‌جا استخراج کنید:

    /home/pvchubir/tatamiplus_app/

پس از استخراج باید پوشه زیر وجود داشته باشد:

    /home/pvchubir/tatamiplus_app/TatamiPlus-Error-Pages-cPanel-v1.0.0/

هیچ‌کدام از فایل‌های payload را دستی کپی نکنید؛ نصب‌کننده مقصدها را با فهرست مجاز مدیریت می‌کند.

## کنترل‌های پیش از نصب

    cd /home/pvchubir/tatamiplus_app/TatamiPlus-Error-Pages-cPanel-v1.0.0 || exit 1

    PY=/home/pvchubir/virtualenv/tatamiplus_app/3.13/bin/python

    sha256sum -c SHA256SUMS.txt
    "$PY" install.py --self-test
    "$PY" install.py --check
    "$PY" install.py --preflight

همه مراحل باید موفق شوند. preflight هیچ فایل زنده‌ای را تغییر نمی‌دهد. Baseline چهار فایل PWA به SHA-256هایی متصل است که در ممیزی هاست ثبت شدند؛ هر اختلافی نصب را متوقف می‌کند.

## نصب و تأیید

فقط پس از موفقیت همه کنترل‌های بالا:

    "$PY" install.py --apply

مسیر پشتیبان در خروجی نمایش داده می‌شود. آن را نگه دارید. سپس Verify را با مسیر واقعی پشتیبان اجرا کنید:

    "$PY" install.py --verify --backup /home/pvchubir/tatami_backups/error_pages_v1_0_0_YYYYMMDD_HHMMSS

Verify هش تمام مقصدها، یکسان‌بودن دو نسخه CSS، رندر شش قالب Django (شامل 403_csrf.html) و manage.py check را کنترل می‌کند.

پس از موفقیت Verify، برنامه را Reload کنید:

    cd /home/pvchubir/tatamiplus_app || exit 1
    mkdir -p tmp
    touch tmp/restart.txt

سپس صفحات خطا را در Preview/PWA و Django آزمایش کنید.

## بازگشت

در صورت نیاز مسیر دقیق پشتیبان چاپ‌شده هنگام نصب را استفاده کنید:

    "$PY" install.py --rollback --backup /home/pvchubir/tatami_backups/error_pages_v1_0_0_YYYYMMDD_HHMMSS

Rollback ابتدا هش همه مقصدها را کنترل می‌کند. اگر فایلی پس از نصب به‌صورت مستقل تغییر کرده باشد، بازگشت متوقف می‌شود تا تغییر جدید حذف نشود.

## هشدار محدوده

این بسته بر اساس هش فایل‌های PWA در خروجی ممیزی هاست ساخته شده است. Baseline را دستی تغییر ندهید. اگر هاست پس از ممیزی تغییر کرده باشد، ابتدا اختلاف فایل باید بررسی و بسته با baseline جدید ساخته شود.
"""
    write_file("README_FA.md", readme.encode("utf-8"))

    file_entries = []
    for relative, data in sorted(payload.items()):
        file_entries.append({
            "path": relative,
            "size": len(data),
            "sha256": digest(data),
        })

    manifest = {
        "schema_version": 1,
        "package_version": "1.0.0",
        "project": "Tatami Plus",
        "source_commit": os.environ.get("GITHUB_SHA", "local-build"),
        "baseline_audit_date": "2026-12-06",
        "pwa_baselines": PWA_BASELINES,
        "files": file_entries,
    }
    write_file("manifest.json", (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    checksum_files = [
        "README_FA.md",
        "install.py",
        "manifest.json",
        *("payload/" + key for key in sorted(payload)),
    ]
    checksum_text = "".join(
        f"{digest((OUT / relative).read_bytes())}  {relative}\n"
        for relative in checksum_files
    )
    write_file("SHA256SUMS.txt", checksum_text.encode("utf-8"))

    compile((OUT / "install.py").read_text(encoding="utf-8"), "install.py", "exec")
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node.js is required to validate the extracted 404 component.")
    component_check = OUT / "component-syntax-check.js"
    component_check.write_text(component, encoding="utf-8")
    check = subprocess.run([node, "--check", str(component_check)], capture_output=True, text=True)
    component_check.unlink()
    if check.returncode:
        raise SystemExit("Extracted 404 JavaScript syntax failed:\n" + check.stderr)

    with zipfile.ZipFile(ARCHIVE, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(OUT.rglob("*")):
            if path.is_file():
                bundle.write(path, (Path(PACKAGE_NAME) / path.relative_to(OUT)).as_posix())

    with zipfile.ZipFile(ARCHIVE) as bundle:
        bad = bundle.testzip()
        if bad:
            raise SystemExit(f"ZIP integrity failed: {bad}")
        names = set(bundle.namelist())
        expected = {f"{PACKAGE_NAME}/{relative}" for relative in checksum_files} | {f"{PACKAGE_NAME}/SHA256SUMS.txt"}
        if names != expected:
            raise SystemExit(f"Archive file list mismatch. Missing={expected - names}, extra={names - expected}")

    archive_hash = digest(ARCHIVE.read_bytes())
    (ROOT / (ARCHIVE.name + ".sha256")).write_text(
        f"{archive_hash}  {ARCHIVE.name}\n", encoding="utf-8"
    )
    print(
        f"ERROR_PAGES_CPANEL_PACKAGE_OK | payload={len(payload)} | "
        f"archive_bytes={ARCHIVE.stat().st_size} | sha256={archive_hash}"
    )


if __name__ == "__main__":
    main()
