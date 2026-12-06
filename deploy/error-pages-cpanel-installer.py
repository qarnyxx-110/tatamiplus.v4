from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

PACKAGE_ROOT = Path(__file__).resolve().parent
PAYLOAD_ROOT = PACKAGE_ROOT / "payload"
MANIFEST_PATH = PACKAGE_ROOT / "manifest.json"
CHECKSUM_PATH = PACKAGE_ROOT / "SHA256SUMS.txt"

CPANEL_HOME = Path("/home/pvchubir")
APP_ROOT = CPANEL_HOME / "tatamiplus_app"
PUBLIC_ROOT = CPANEL_HOME / "tatamiplus.ir"
TEMPLATE_ROOT = APP_ROOT / "templates"
APP_STATIC_ROOT = APP_ROOT / "static"
PUBLIC_STATIC_ROOT = PUBLIC_ROOT / "static"
BACKUP_ROOT = CPANEL_HOME / "tatami_backups"
PYTHON = CPANEL_HOME / "virtualenv/tatamiplus_app/3.13/bin/python"

PWA_BASELINES = {
    "preview/index.html": "8556ce3def6182ed1a2f6834039d64c86724d7aee2e79b3823ac04590237294b",
    "student/index.html": "5153bf63a649e3d91d19848a1d3b3699ba7a069a54b33026f8777e2fedc8b3ac",
    "coach/index.html": "bf728d66de742fa244036ccab3866008d3bc7e4e79c07caa6144d906785322d2",
    "club/index.html": "12f49e158732312694b82a5bc6458fd2a7783806d8543ea188b694dd0092c89d",
}

NEW_FILES = (
    ("templates/errors/base.html", TEMPLATE_ROOT / "errors/base.html"),
    ("templates/400.html", TEMPLATE_ROOT / "400.html"),
    ("templates/403.html", TEMPLATE_ROOT / "403.html"),
    ("templates/403_csrf.html", TEMPLATE_ROOT / "403_csrf.html"),
    ("templates/404.html", TEMPLATE_ROOT / "404.html"),
    ("templates/500.html", TEMPLATE_ROOT / "500.html"),
    ("static/app/css/error-pages.css", APP_STATIC_ROOT / "css/error-pages.css"),
    ("static/public/css/error-pages.css", PUBLIC_STATIC_ROOT / "css/error-pages.css"),
)
PWA_NAMES = tuple(PWA_BASELINES)
PACKAGE_PAYLOAD_FILES = {
    "preview/error-component.js", "preview/error-pages.css",
    "templates/errors/base.html", "templates/400.html", "templates/403.html",
    "templates/403_csrf.html", "templates/404.html", "templates/500.html",
    "static/app/css/error-pages.css", "static/public/css/error-pages.css",
}


class InstallError(RuntimeError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_relative(value: str) -> Path:
    path = Path(value)
    if not value or path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise InstallError(f"مسیر نسبی نامعتبر است: {value!r}")
    return path


def ensure_no_symlinks(path: Path) -> None:
    if path.is_symlink():
        raise InstallError(f"مسیر نباید symlink باشد: {path}")
    if path.exists() and path.is_dir():
        for child in path.iterdir():
            if child.is_symlink():
                raise InstallError(f"symlink در مسیر مجاز نیست: {child}")
            if child.is_dir():
                ensure_no_symlinks(child)


def ensure_path_chain_safe(path: Path, stop: Path) -> None:
    try:
        relative = path.relative_to(stop)
    except ValueError as exc:
        raise InstallError(f"مقصد خارج از مسیر مجاز است: {path}") from exc
    current = stop
    if current.is_symlink():
        raise InstallError(f"ریشه نباید symlink باشد: {current}")
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise InstallError(f"symlink در مسیر مقصد مجاز نیست: {current}")


def verify_checksums() -> None:
    if not CHECKSUM_PATH.is_file() or CHECKSUM_PATH.is_symlink():
        raise InstallError("SHA256SUMS.txt پیدا نشد.")
    seen: set[str] = set()
    for line_number, line in enumerate(CHECKSUM_PATH.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            expected, relative_text = line.split("  ", 1)
        except ValueError as exc:
            raise InstallError(f"ساختار SHA256SUMS.txt در خط {line_number} نامعتبر است.") from exc
        relative = safe_relative(relative_text)
        key = relative.as_posix()
        if key in seen:
            raise InstallError(f"مسیر تکراری در SHA256SUMS.txt: {key}")
        seen.add(key)
        path = PACKAGE_ROOT / relative
        if not path.is_file() or path.is_symlink():
            raise InstallError(f"فایل checksum پیدا نشد: {key}")
        if sha256_file(path) != expected:
            raise InstallError(f"SHA256 ناموفق: {key}")
    if not seen:
        raise InstallError("SHA256SUMS.txt خالی است.")


def load_manifest() -> dict[str, Any]:
    if not MANIFEST_PATH.is_file() or MANIFEST_PATH.is_symlink():
        raise InstallError("manifest.json پیدا نشد یا فایل معتبری نیست.")
    try:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        raise InstallError(f"خواندن manifest.json ناموفق بود: {exc}") from exc
    if manifest.get("schema_version") != 1 or manifest.get("package_version") != "1.0.0":
        raise InstallError("نسخهٔ ساختار یا بسته پشتیبانی نمی‌شود.")
    files = manifest.get("files")
    if not isinstance(files, list):
        raise InstallError("فهرست فایل‌های payload نامعتبر است.")
    found: dict[str, str] = {}
    for entry in files:
        relative = safe_relative(str(entry.get("path", "")))
        key = relative.as_posix()
        if key in found:
            raise InstallError(f"مسیر تکراری در manifest: {key}")
        source = PAYLOAD_ROOT / relative
        if not source.is_file() or source.is_symlink():
            raise InstallError(f"فایل payload موجود نیست یا symlink است: {key}")
        data = source.read_bytes()
        if len(data) != int(entry.get("size", -1)):
            raise InstallError(f"اندازهٔ فایل با manifest سازگار نیست: {key}")
        digest = sha256_bytes(data)
        if digest != entry.get("sha256"):
            raise InstallError(f"هش فایل payload نامعتبر است: {key}")
        found[key] = digest
    if set(found) != PACKAGE_PAYLOAD_FILES:
        missing = sorted(PACKAGE_PAYLOAD_FILES - set(found))
        extra = sorted(set(found) - PACKAGE_PAYLOAD_FILES)
        raise InstallError(f"فهرست payload دقیق نیست؛ missing={missing}, extra={extra}")
    ensure_no_symlinks(PAYLOAD_ROOT)
    verify_checksums()
    return manifest


def load_patch_assets() -> tuple[str, str]:
    component = (PAYLOAD_ROOT / "preview/error-component.js").read_text(encoding="utf-8")
    css = (PAYLOAD_ROOT / "preview/error-pages.css").read_text(encoding="utf-8")
    if not component.startswith("const tpErrorEscape=") or "const nfp=" not in component:
        raise InstallError("قرارداد تابع ۴۰۴ در payload معتبر نیست.")
    if "let tpScrollRevealObserver" in component:
        raise InstallError("payload تابع ۴۰۴ شامل مرز بعدی کد است.")
    if ".tp-error-page" not in css or "</style" in css.lower():
        raise InstallError("فایل CSS صفحات خطا نامعتبر است.")
    return component, css


def patch_preview_html(source: str, component: str, css: str) -> str:
    if source.count("const nfp=") != 1:
        raise InstallError("مرز تابع ۴۰۴ در فایل PWA یکتا نیست.")
    if source.count("<style>") != 1 or source.count("</style>") != 1:
        raise InstallError("ساختار استایل داخلی صفحه مطابق baseline نیست.")
    if "const tpErrorEscape=" in source or 'data-error-code="404"' in source:
        raise InstallError("صفحه قبلاً وصله شده یا وضعیت آن با baseline سازگار نیست.")
    start = source.index("const nfp=")
    candidates = [
        position for marker in ("let tpScrollRevealObserver", "const crumb=")
        if (position := source.find(marker, start + len("const nfp="))) >= 0
    ]
    if not candidates:
        raise InstallError("مرز بعد از تابع ۴۰۴ پیدا نشد.")
    end = min(candidates)
    patched = source[:start] + component.rstrip() + "\n" + source[end:]
    close_style = patched.find("</style>")
    if close_style < 0:
        raise InstallError("مرز انتهایی style پیدا نشد.")
    if ".tp-error-page" in patched[:close_style]:
        raise InstallError("CSS صفحات خطا از قبل در صفحه وجود دارد.")
    patched = patched[:close_style] + "\n" + css + "\n" + patched[close_style:]
    if patched.count("const tpErrorEscape=") != 1 or patched.count("const nfp=") != 1:
        raise InstallError("تابع‌های ۴۰۴ پس از وصله یکتا نیستند.")
    if 'data-error-code="404"' not in patched or ".tp-error-page" not in patched:
        raise InstallError("نشانه‌های صفحهٔ ۴۰۴ پس از وصله پیدا نشد.")
    return patched


def check_environment() -> None:
    if Path.home().resolve() != CPANEL_HOME:
        raise InstallError(f"این بسته برای cPanel کاربر {CPANEL_HOME} ساخته شده؛ خانهٔ جاری {Path.home().resolve()} است.")
    for directory in (APP_ROOT, PUBLIC_ROOT, TEMPLATE_ROOT, APP_STATIC_ROOT, PUBLIC_STATIC_ROOT):
        if not directory.is_dir() or directory.is_symlink():
            raise InstallError(f"پوشهٔ لازم پیدا نشد یا معتبر نیست: {directory}")
        if not os.access(directory, os.W_OK | os.X_OK):
            raise InstallError(f"دسترسی نوشتن در مسیر وجود ندارد: {directory}")
    if not (APP_ROOT / "manage.py").is_file():
        raise InstallError("manage.py پیدا نشد.")
    if not PYTHON.is_file() or not os.access(PYTHON, os.X_OK):
        raise InstallError(f"Python محیط مجازی پیدا نشد: {PYTHON}")
    ensure_path_chain_safe(TEMPLATE_ROOT, APP_ROOT)
    ensure_path_chain_safe(APP_STATIC_ROOT, APP_ROOT)
    ensure_path_chain_safe(PUBLIC_STATIC_ROOT, PUBLIC_ROOT)


def check_preview_baselines() -> None:
    component, css = load_patch_assets()
    for relative, expected in PWA_BASELINES.items():
        path = PUBLIC_ROOT / relative
        ensure_path_chain_safe(path, PUBLIC_ROOT)
        if not path.is_file():
            raise InstallError(f"صفحهٔ PWA پیدا نشد: {path}")
        actual = sha256_file(path)
        if actual != expected:
            raise InstallError(f"هش {relative} با baseline ممیزی مطابقت ندارد؛ expected={expected} actual={actual}")
        patch_preview_html(path.read_text(encoding="utf-8"), component, css)


def check_new_destinations_absent() -> None:
    for _, destination in NEW_FILES:
        root = APP_ROOT if destination.is_relative_to(APP_ROOT) else PUBLIC_ROOT
        ensure_path_chain_safe(destination, root)
        if destination.exists():
            raise InstallError(f"مقصد جدید از قبل وجود دارد؛ برای جلوگیری از overwrite نصب متوقف شد: {destination}")


def run_django_check() -> None:
    result = subprocess.run(
        [str(PYTHON), "manage.py", "check"], cwd=APP_ROOT, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
    )
    print(result.stdout.rstrip())
    if result.returncode:
        raise InstallError("manage.py check ناموفق بود.")


def compile_payload_templates() -> None:
    code = (
        "from django.template import Engine; "
        f"e=Engine(dirs={[str(PAYLOAD_ROOT / 'templates')]!r}); "
        "[e.get_template(n) for n in ('400.html','403.html','403_csrf.html','404.html','500.html')]; "
        "print('ERROR_TEMPLATES_COMPILE_OK')"
    )
    result = subprocess.run(
        [str(PYTHON), "-c", code], cwd=APP_ROOT, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
    )
    print(result.stdout.rstrip())
    if result.returncode:
        raise InstallError("کامپایل قالب‌های خطا در محیط ایزوله ناموفق بود.")


def preflight() -> None:
    load_manifest()
    check_environment()
    check_preview_baselines()
    check_new_destinations_absent()
    compile_payload_templates()
    run_django_check()
    print("PREFLIGHT PASSED: four PWA baselines, eight new destinations, isolated template compilation and Django checks. No live file modified.")


def atomic_write(path: Path, data: bytes, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=path.name + ".stage-", dir=str(path.parent))
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "wb") as target:
            target.write(data)
            target.flush()
            os.fsync(target.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def destination_payloads() -> list[tuple[str, Path, bytes]]:
    return [
        (relative, destination, (PAYLOAD_ROOT / relative).read_bytes())
        for relative, destination in NEW_FILES
    ]


def apply_install() -> None:
    preflight()
    component, css = load_patch_assets()
    install_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
    backup = BACKUP_ROOT / f"error_pages_v1_0_0_{install_id}"
    backup.mkdir(parents=True, exist_ok=False)
    os.chmod(backup, 0o700)

    originals: dict[str, str] = {}
    installed_hashes: dict[str, str] = {}
    created_paths: list[str] = []
    try:
        backup_pages = backup / "pwa-originals"
        backup_pages.mkdir()
        for relative in PWA_NAMES:
            source = PUBLIC_ROOT / relative
            copy = backup_pages / relative
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, copy)
            originals[relative] = sha256_file(source)

        patched_pages = {}
        for relative in PWA_NAMES:
            source_path = PUBLIC_ROOT / relative
            patched_pages[relative] = patch_preview_html(
                source_path.read_text(encoding="utf-8"), component, css
            ).encode("utf-8")

        for relative, destination, data in destination_payloads():
            if destination.exists():
                raise InstallError(f"مقصد هنگام نصب ایجاد شده است؛ نصب متوقف شد: {destination}")
            ensure_path_chain_safe(destination, APP_ROOT if destination.is_relative_to(APP_ROOT) else PUBLIC_ROOT)
            atomic_write(destination, data)
            created_paths.append(str(destination))
            installed_hashes[str(destination)] = sha256_file(destination)

        for relative, data in patched_pages.items():
            destination = PUBLIC_ROOT / relative
            mode = destination.stat().st_mode & 0o777
            atomic_write(destination, data, mode=mode)
            installed_hashes[str(destination)] = sha256_file(destination)

        state = {
            "schema_version": 1, "package_version": "1.0.0", "install_id": install_id,
            "installed_at": datetime.now().isoformat(timespec="seconds"),
            "backup_root": str(backup), "original_pwa_hashes": originals,
            "installed_hashes": installed_hashes, "created_paths": created_paths,
            "rolled_back": False,
        }
        (backup / "install-state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        verify_installed(backup, state)
    except Exception:
        for relative in PWA_NAMES:
            saved = backup / "pwa-originals" / relative
            target = PUBLIC_ROOT / relative
            if saved.is_file():
                atomic_write(target, saved.read_bytes(), mode=saved.stat().st_mode & 0o777)
        for value in created_paths:
            target = Path(value)
            if target.is_file() and (target.is_relative_to(APP_ROOT) or target.is_relative_to(PUBLIC_ROOT)):
                target.unlink()
        raise

    print("\nINSTALL APPLIED AND VERIFIED.")
    print(f"Backup: {backup}")
    print("Next: run install.py --verify --backup " + str(backup))
    print("Do not restart the application before verify passes.")


def verify_installed(backup: Path, state: dict[str, Any] | None = None) -> None:
    if state is None:
        state_path = backup / "install-state.json"
        if not state_path.is_file():
            raise InstallError("install-state.json در مسیر پشتیبان پیدا نشد.")
        state = json.loads(state_path.read_text(encoding="utf-8"))
    if state.get("rolled_back"):
        raise InstallError("این نصب قبلاً بازگردانی شده است.")
    for value, expected in state["installed_hashes"].items():
        target = Path(value)
        if target.is_symlink() or not target.is_file() or sha256_file(target) != expected:
            raise InstallError(f"هش مقصد نصب‌شده با نسخهٔ نصب‌شده مطابقت ندارد: {target}")
    app_css = APP_STATIC_ROOT / "css/error-pages.css"
    public_css = PUBLIC_STATIC_ROOT / "css/error-pages.css"
    if sha256_file(app_css) != sha256_file(public_css):
        raise InstallError("دو نسخهٔ CSS عمومی و برنامه یکسان نیستند.")
    code = (
        "from django.template.loader import get_template; "
        "names=('errors/base.html','400.html','403.html','403_csrf.html','404.html','500.html'); "
        "rendered={n:get_template(n).render({}) for n in names}; "
        "assert '۴۰۰' in rendered['400.html'] and '۴۰۳' in rendered['403.html'] "
        "and '۴۰۳' in rendered['403_csrf.html'] and '۴۰۴' in rendered['404.html'] "
        "and '۵۰۰' in rendered['500.html']; "
        "assert 'Traceback' not in rendered['500.html']; "
        "print('ERROR_TEMPLATES_RENDER_OK')"
    )
    result = subprocess.run(
        [str(PYTHON), "manage.py", "shell", "-c", code], cwd=APP_ROOT, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
    )
    print(result.stdout.rstrip())
    if result.returncode:
        raise InstallError("رندر قالب‌های نصب‌شده در Django ناموفق بود.")
    run_django_check()
    print("VERIFY PASSED: installed hashes, matching CSS mirrors, six rendered Django error templates and manage.py check.")


def rollback(backup: Path) -> None:
    try:
        backup = backup.resolve(strict=True)
    except Exception as exc:
        raise InstallError(f"مسیر پشتیبان معتبر نیست: {exc}") from exc
    if not backup.is_relative_to(BACKUP_ROOT) or backup.is_symlink():
        raise InstallError("مسیر بازگشت باید در tatami_backups باشد.")
    state_path = backup / "install-state.json"
    if not state_path.is_file() or state_path.is_symlink():
        raise InstallError("install-state.json در مسیر پشتیبان پیدا نشد.")
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if state.get("rolled_back"):
        raise InstallError("این نصب قبلاً بازگردانی شده است.")

    for value, expected in state["installed_hashes"].items():
        target = Path(value)
        if target.is_symlink() or not target.is_file() or sha256_file(target) != expected:
            raise InstallError(f"فایل پس از نصب تغییر کرده یا موجود نیست؛ rollback متوقف شد: {target}")

    for relative in PWA_NAMES:
        saved = backup / "pwa-originals" / relative
        if not saved.is_file() or sha256_file(saved) != state["original_pwa_hashes"][relative]:
            raise InstallError(f"نسخهٔ اصلی PWA در پشتیبان معتبر نیست: {relative}")

    for relative in PWA_NAMES:
        saved = backup / "pwa-originals" / relative
        target = PUBLIC_ROOT / relative
        atomic_write(target, saved.read_bytes(), mode=saved.stat().st_mode & 0o777)

    for value in state["created_paths"]:
        target = Path(value)
        if not target.is_file():
            raise InstallError(f"فایل ایجادشده توسط نصب پیدا نشد: {target}")
        target.unlink()

    state["rolled_back"] = True
    state["rolled_back_at"] = datetime.now().isoformat(timespec="seconds")
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("ROLLBACK COMPLETED: original four PWA files restored; seven new files removed.")


def self_test() -> None:
    load_manifest()
    component, css = load_patch_assets()
    fixture = (
        "<!doctype html><html><head><style>body{margin:0}</style></head><body>"
        "<main id='app'></main><script>"
        "const nfp=(t,h='#/',l='بازگشت به صفحه اصلی')=>'<div class=\"w nf\">'+t+'</div>';"
        "let tpScrollRevealObserver=null;"
        "</script></body></html>"
    )
    patched = patch_preview_html(fixture, component, css)
    assert patched.count("const tpErrorEscape=") == 1
    assert patched.count("const nfp=") == 1
    assert ".tp-error-page" in patched and 'data-error-code="404"' in patched
    student_fixture = fixture.replace("let tpScrollRevealObserver=null;", "const crumb=()=>'<nav></nav>';")
    patched_student = patch_preview_html(student_fixture, component, css)
    assert "const crumb=()=>'<nav></nav>';" in patched_student
    try:
        patch_preview_html(fixture.replace("let tpScrollRevealObserver=null;", ""), component, css)
    except InstallError:
        pass
    else:
        raise InstallError("self-test: مرز ناقص باید رد شود.")
    print("SELF-TEST PASSED: payload hashes, Preview and PWA patch anchors, CSS injection and failure guard.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Tatami Plus error-pages cPanel installer")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--rollback", action="store_true")
    parser.add_argument("--backup", type=Path)
    args = parser.parse_args()
    try:
        if args.self_test:
            self_test()
        elif args.check:
            load_manifest()
            print("CHECK PASSED: package payload and checksums are valid. No live file modified.")
        elif args.preflight:
            preflight()
        elif args.apply:
            apply_install()
        elif args.verify:
            if not args.backup:
                raise InstallError("--verify به --backup نیاز دارد.")
            verify_installed(args.backup)
        elif args.rollback:
            if not args.backup:
                raise InstallError("--rollback به --backup نیاز دارد.")
            rollback(args.backup)
        else:
            parser.print_help()
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
