#!/usr/bin/env bash
# Narrow, fail-closed cPanel installer for the Tatami Plus auth/OTP frontend.
# Usage:
#   APP=/home/pvchubir/tatamiplus_app \
#   PY=/home/pvchubir/virtualenv/tatamiplus_app/3.13/bin/python \
#   SITE_ORIGIN=https://tatamiplus.ir \
#   bash install-auth-ui-cpanel.sh /path/to/extracted/django-handoff
set -Eeuo pipefail

STAGE="${1:-}"
APP="${APP:-/home/pvchubir/tatamiplus_app}"
PY="${PY:-/home/pvchubir/virtualenv/tatamiplus_app/3.13/bin/python}"
SITE_ORIGIN="${SITE_ORIGIN:-https://tatamiplus.ir}"
PUBLIC_ROOT="${PUBLIC_ROOT:-/home/pvchubir/tatamiplus.ir}"
BACKUP_ROOT="${BACKUP_ROOT:-/home/pvchubir/tatami_backups}"

if [[ -z "$STAGE" || ! -d "$STAGE" ]]; then
  echo "ERROR: Pass the extracted Django frontend handoff directory." >&2
  exit 2
fi
if [[ ! -x "$PY" || ! -f "$APP/manage.py" ]]; then
  echo "ERROR: APP/PY does not point to the running Django application." >&2
  exit 2
fi
for command in sha256sum curl cmp readlink awk grep; do
  command -v "$command" >/dev/null || { echo "ERROR: Required command missing: $command" >&2; exit 2; }
done

APP="$(cd "$APP" && pwd -P)"
STAGE="$(cd "$STAGE" && pwd -P)"
SITE_ORIGIN="${SITE_ORIGIN%/}"
PUBLIC_ROOT="$(cd "$PUBLIC_ROOT" && pwd -P)"
STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP=""
TMP="$(mktemp -d)"
MUTATION_STARTED=0

APP_FILES=(
  "templates/accounts/login.html"
  "templates/accounts/otp_verify.html"
  "templates/layouts/auth.html"
  "static/css/auth-flow.css"
  "static/css/otp-verify.css"
  "static/js/otp-verify.js"
)
STATIC_FILES=(
  "css/auth-flow.css"
  "css/otp-verify.css"
  "js/otp-verify.js"
)

cleanup() { rm -rf "$TMP"; }
abort_install() {
  local message="$1"
  echo "ERROR: $message" >&2
  if [[ "$MUTATION_STARTED" == "1" ]]; then
    rollback || true
    MUTATION_STARTED=0
  fi
  exit 1
}
rollback() {
  set +e
  local rollback_failed=0
  echo "ERROR: Installation verification failed. Restoring previous files..." >&2

  while IFS= read -r rel; do
    [[ -z "$rel" ]] && continue
    rm -f "$APP/$rel" || rollback_failed=1
    if [[ -e "$APP/$rel" || -L "$APP/$rel" ]]; then rollback_failed=1; fi
  done < "$BACKUP/app-absent.txt"

  for rel in "${APP_FILES[@]}"; do
    if [[ -e "$BACKUP/app/$rel" || -L "$BACKUP/app/$rel" ]]; then
      mkdir -p "$APP/$(dirname "$rel")" || rollback_failed=1
      rm -f "$APP/$rel" || rollback_failed=1
      cp -a "$BACKUP/app/$rel" "$APP/$rel" || rollback_failed=1
      cmp -s "$BACKUP/app/$rel" "$APP/$rel" || rollback_failed=1
    fi
  done

  while IFS= read -r rel; do
    [[ -z "$rel" ]] && continue
    rm -f "$STATIC_ROOT/$rel" || rollback_failed=1
    if [[ -e "$STATIC_ROOT/$rel" || -L "$STATIC_ROOT/$rel" ]]; then rollback_failed=1; fi
  done < "$BACKUP/static-absent.txt"

  for rel in "${STATIC_FILES[@]}"; do
    if [[ -e "$BACKUP/static-root/$rel" || -L "$BACKUP/static-root/$rel" ]]; then
      mkdir -p "$STATIC_ROOT/$(dirname "$rel")" || rollback_failed=1
      rm -f "$STATIC_ROOT/$rel" || rollback_failed=1
      cp -a "$BACKUP/static-root/$rel" "$STATIC_ROOT/$rel" || rollback_failed=1
      cmp -s "$BACKUP/static-root/$rel" "$STATIC_ROOT/$rel" || rollback_failed=1
    fi
  done

  if [[ "$rollback_failed" -eq 0 ]]; then
    echo "ROLLBACK_FILES_RESTORED"
  else
    echo "ROLLBACK_INCOMPLETE: at least one previous file could not be restored; use the backup path printed below." >&2
  fi
  echo "Backup: $BACKUP"
  echo "Restart Passenger after this rollback to reactivate the previous templates."
  return "$rollback_failed"
}
on_error() {
  local status=$?
  trap - ERR INT TERM HUP
  if [[ "$MUTATION_STARTED" == "1" ]]; then rollback || true; fi
  exit "$status"
}
on_signal() {
  local status="$1"
  trap - ERR INT TERM HUP
  if [[ "$MUTATION_STARTED" == "1" ]]; then rollback || true; fi
  exit "$status"
}
trap on_error ERR
trap 'on_signal 129' HUP
trap 'on_signal 130' INT
trap 'on_signal 143' TERM
trap cleanup EXIT

# Read actual Django paths. Do not guess STATIC_ROOT or the template destination.
mapfile -t DJANGO_PATHS < <("$PY" - "$APP" <<'PY'
import os
import re
import sys
from pathlib import Path

app = Path(sys.argv[1]).resolve()
manage = (app / "manage.py").read_text(encoding="utf-8")
match = re.search(
    r"setdefault\(\s*['\"]DJANGO_SETTINGS_MODULE['\"]\s*,\s*['\"]([^'\"]+)['\"]",
    manage,
)
if not match:
    raise SystemExit("Cannot identify DJANGO_SETTINGS_MODULE from manage.py")
sys.path.insert(0, str(app))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", match.group(1))
import django
django.setup()
from django.conf import settings

base = Path(settings.BASE_DIR).resolve()
template_dirs = [Path(p).resolve() for p in settings.TEMPLATES[0]["DIRS"]]
static_dirs = [Path(p).resolve() for p in settings.STATICFILES_DIRS]
static_root = Path(settings.STATIC_ROOT).resolve() if settings.STATIC_ROOT else None
static_url = settings.STATIC_URL

if base != app:
    raise SystemExit(f"Unexpected BASE_DIR: {base}")
expected_templates = (app / "templates").resolve()
expected_static_source = (app / "static").resolve()
if expected_templates not in template_dirs:
    raise SystemExit(f"Template root is not configured: {expected_templates}")
if expected_static_source not in static_dirs:
    raise SystemExit(f"Static source is not configured: {expected_static_source}")
if not static_root:
    raise SystemExit("STATIC_ROOT is empty; refusing to guess the public static destination")
if not static_url.startswith("/") or not static_url.endswith("/"):
    raise SystemExit(f"Unexpected STATIC_URL: {static_url}")

print(expected_templates)
print(expected_static_source)
print(static_root)
print(static_url)
PY
)

if [[ "${#DJANGO_PATHS[@]}" -ne 4 ]]; then
  echo "ERROR: Could not read the four expected Django paths." >&2
  exit 2
fi
TEMPLATE_ROOT="${DJANGO_PATHS[0]}"
STATIC_SOURCE="${DJANGO_PATHS[1]}"
STATIC_ROOT="${DJANGO_PATHS[2]}"
STATIC_URL="${DJANGO_PATHS[3]}"

EXPECTED_STATIC_ROOT="$(readlink -f "$PUBLIC_ROOT/static" 2>/dev/null || printf '%s' "$PUBLIC_ROOT/static")"
if [[ "$STATIC_ROOT" != "$EXPECTED_STATIC_ROOT" ]]; then
  echo "ERROR: Django STATIC_ROOT ($STATIC_ROOT) is not the expected cPanel public path ($EXPECTED_STATIC_ROOT)." >&2
  exit 2
fi
if [[ "$STATIC_ROOT" == "$STATIC_SOURCE" ]]; then
  echo "ERROR: STATIC_ROOT must not be the source directory." >&2
  exit 2
fi
if [[ "$STATIC_URL" != "/static/" ]]; then
  echo "ERROR: This cPanel deployment expects STATIC_URL=/static/; got $STATIC_URL" >&2
  exit 2
fi
if [[ ! -d "$TEMPLATE_ROOT" || ! -d "$STATIC_SOURCE" ]]; then
  echo "ERROR: Configured template/static source directories do not exist; refusing to create or guess them." >&2
  exit 2
fi

# The six allow-listed auth files are checked against the handoff manifest; no unrelated frontend files are installed.
"$PY" - "$STAGE" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

stage = Path(sys.argv[1])
manifest_path = stage / "DEPLOYMENT.json"
if not manifest_path.is_file():
    raise SystemExit("Missing DEPLOYMENT.json; use the manifest-approved Django frontend handoff")

manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
entries = {item["path"]: item for item in manifest.get("files", [])}
expected = {
    "templates/accounts/login.html",
    "templates/accounts/otp_verify.html",
    "templates/layouts/auth.html",
    "static/css/auth-flow.css",
    "static/css/otp-verify.css",
    "static/js/otp-verify.js",
}
missing = expected - entries.keys()
if missing:
    raise SystemExit(f"Missing files in DEPLOYMENT.json: {sorted(missing)}")

for relative in sorted(expected):
    path = stage / relative
    if not path.is_file() or path.is_symlink():
        raise SystemExit(f"Missing or unsafe handoff file: {relative}")
    data = path.read_bytes()
    item = entries[relative]
    if len(data) != item["size"]:
        raise SystemExit(f"Size mismatch: {relative}")
    if hashlib.sha256(data).hexdigest() != item["sha256"]:
        raise SystemExit(f"SHA-256 mismatch: {relative}")

print("HANDOFF_MANIFEST_OK | 6 auth files")
PY

# Fail closed unless the deployed backend enforces exactly six digits end-to-end.
"$PY" - "$APP" <<'PY'
import ast
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])
forms_path = root / "accounts/forms.py"
services_path = root / "accounts/auth_services.py"
if not forms_path.is_file() or not services_path.is_file():
    raise SystemExit("OTP_BACKEND_NOT_SIX_DIGIT_READY: accounts/forms.py or accounts/auth_services.py is missing")

forms_text = forms_path.read_text(encoding="utf-8")
services_text = services_path.read_text(encoding="utf-8")

def function_source(source, filename, function_name):
    tree = ast.parse(source, filename=filename)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == function_name:
            return ast.get_source_segment(source, node) or ""
    raise SystemExit(f"OTP_BACKEND_NOT_SIX_DIGIT_READY: missing {filename}.{function_name}")

forms_tree = ast.parse(forms_text, filename=str(forms_path))
otp_class = next((node for node in forms_tree.body
                  if isinstance(node, ast.ClassDef) and node.name == "OTPVerifyForm"), None)
if otp_class is None:
    raise SystemExit("OTP_BACKEND_NOT_SIX_DIGIT_READY: OTPVerifyForm missing")

code_field = None
clean_code = None
for node in otp_class.body:
    if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "code" for t in node.targets):
        code_field = node.value
    if isinstance(node, ast.FunctionDef) and node.name == "clean_code":
        clean_code = ast.get_source_segment(forms_text, node) or ""

max_length = None
if isinstance(code_field, ast.Call):
    max_length = next((kw.value.value for kw in code_field.keywords
                       if kw.arg == "max_length" and isinstance(kw.value, ast.Constant)), None)

def has_six_digit_regex(source, argument="code"):
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        if isinstance(node.func, ast.Attribute) and node.func.attr == "fullmatch":
            try:
                pattern = ast.literal_eval(node.args[0])
            except Exception:
                continue
            if pattern == r"[0-9]{6}" and len(node.args) > 1:
                second = node.args[1]
                if isinstance(second, ast.Name) and second.id == argument:
                    return True
    return False

send_source = function_source(services_text, "accounts/auth_services.py", "send_otp")
consume_source = function_source(services_text, "accounts/auth_services.py", "consume_otp")
verify_source = function_source(services_text, "accounts/auth_services.py", "verify_otp")

missing = []
if max_length != 6:
    missing.append("OTPVerifyForm max_length=6")
if (
    not clean_code
    or "translate(" not in clean_code
    or "۰۱۲۳۴۵۶۷۸۹" not in clean_code
    or "٠١٢٣٤٥٦٧٨٩" not in clean_code
    or clean_code.find("translate(") > clean_code.find("fullmatch")
    or not has_six_digit_regex(clean_code)
):
    missing.append("OTPVerifyForm.clean_code normalizes both Persian and Arabic digits before exact [0-9]{6} validation")
if "consume_otp(" not in verify_source:
    missing.append("verify_otp routes through the exact-six consume_otp guard")
if not re.search(r"secrets\.randbelow\(\s*1_000_000\s*\)", send_source) or not re.search(r":0?6d", send_source):
    missing.append("send_otp fallback generator creates six digits")
if not has_six_digit_regex(send_source):
    missing.append("send_otp rejects provider results other than six ASCII digits")
if not has_six_digit_regex(consume_source):
    missing.append("consume_otp independently rejects non-six-digit input")

if missing:
    print("OTP_BACKEND_NOT_SIX_DIGIT_READY")
    for item in missing:
        print(" - " + item)
    raise SystemExit(1)

print("OTP_BACKEND_SIX_DIGIT_CONTRACT_OK")
PY

cd "$APP"
"$PY" manage.py check

mkdir -p "$STATIC_ROOT" "$BACKUP_ROOT"
BACKUP="$(mktemp -d "$BACKUP_ROOT/auth-ui-$STAMP-XXXXXX")"
mkdir -p "$BACKUP/app" "$BACKUP/static-root"
: > "$BACKUP/app-absent.txt"
: > "$BACKUP/static-absent.txt"

for rel in "${APP_FILES[@]}"; do
  if [[ -f "$APP/$rel" || -L "$APP/$rel" ]]; then
    mkdir -p "$BACKUP/app/$(dirname "$rel")"
    cp -a "$APP/$rel" "$BACKUP/app/$rel"
  else
    printf '%s\n' "$rel" >> "$BACKUP/app-absent.txt"
  fi
done

for rel in "${STATIC_FILES[@]}"; do
  if [[ -f "$STATIC_ROOT/$rel" || -L "$STATIC_ROOT/$rel" ]]; then
    mkdir -p "$BACKUP/static-root/$(dirname "$rel")"
    cp -a "$STATIC_ROOT/$rel" "$BACKUP/static-root/$rel"
  else
    printf '%s\n' "$rel" >> "$BACKUP/static-absent.txt"
  fi
done

MUTATION_STARTED=1
for rel in "${APP_FILES[@]}"; do
  install -D -m 0644 "$STAGE/$rel" "$APP/$rel"
done

# Verify that Django's staticfiles finder sees the source files before publishing them.
for rel in "${STATIC_FILES[@]}"; do
  finder_output="$( "$PY" manage.py findstatic "$rel" --first --verbosity 1 )"
  if ! grep -Fq "$STATIC_SOURCE/$rel" <<< "$finder_output"; then
    abort_install "Django staticfiles finder did not resolve the expected source for $rel: $finder_output"
  fi
  install -D -m 0644 "$STATIC_SOURCE/$rel" "$STATIC_ROOT/$rel"
done

"$PY" manage.py check

# Verify exact source-to-public bytes before testing the public HTTP route.
for rel in "${STATIC_FILES[@]}"; do
  public_rel="${rel#static/}"
  cmp -s "$APP/static/$public_rel" "$STATIC_ROOT/$public_rel"
  source_hash="$(sha256sum "$APP/static/$public_rel" | awk '{print $1}')"
  public_hash="$(sha256sum "$STATIC_ROOT/$public_rel" | awk '{print $1}')"
  [[ "$source_hash" == "$public_hash" ]]
  printf 'STATIC_SHA256_OK %s %s\n' "$public_rel" "$public_hash"
done

# These are hard dependencies of the current auth page; require them in the configured public root.
test -s "$STATIC_SOURCE/css/tatami.css"
test -s "$STATIC_ROOT/css/tatami.css"
if ! cmp -s "$STATIC_SOURCE/css/tatami.css" "$STATIC_ROOT/css/tatami.css"; then
  abort_install "Existing public tatami.css differs from Django's configured static source; refusing a partial auth deployment."
fi
test -s "$STATIC_SOURCE/images/judo/judo-home-hero.jpg"
test -s "$STATIC_ROOT/images/judo/judo-home-hero.jpg"
if ! cmp -s "$STATIC_SOURCE/images/judo/judo-home-hero.jpg" "$STATIC_ROOT/images/judo/judo-home-hero.jpg"; then
  abort_install "Public auth background image differs from the configured static source."
fi
if ! grep -Fq '.tp-auth-layout{display:grid' "$STATIC_ROOT/css/tatami.css"; then
  abort_install "The public tatami.css does not contain the auth layout base selector."
fi

# Verify the files through the actual domain and STATIC_URL, not just on disk.
for rel in "css/tatami.css" "css/auth-flow.css" "css/otp-verify.css" "js/otp-verify.js" "images/judo/judo-home-hero.jpg"; do
  output="$TMP/$(printf '%s' "$rel" | tr '/' '_')"
  url="$SITE_ORIGIN$STATIC_URL$rel?auth_ui_check=$STAMP"
  status="$(curl --silent --show-error --location --connect-timeout 10 --max-time 30 --output "$output" --write-out '%{http_code}' "$url")"
  if [[ "$status" != "200" ]]; then
    abort_install "HTTP $status for $url"
  fi
  if [[ ! -s "$output" ]]; then
    abort_install "Empty HTTP response: $url"
  fi

  case "$rel" in
    css/tatami.css|css/auth-flow.css|css/otp-verify.css|js/otp-verify.js|images/judo/judo-home-hero.jpg)
      if ! cmp -s "$output" "$STATIC_ROOT/$rel"; then
        abort_install "Public HTTP bytes differ from STATIC_ROOT: $rel"
      fi
      ;;

  esac
  printf 'PUBLIC_HTTP_OK %s %s\n' "$status" "$rel"
done

echo
echo "AUTH_UI_INSTALL_FILES_OK"
echo "Django templates: $TEMPLATE_ROOT"
echo "Static source:    $STATIC_SOURCE"
echo "Static root:      $STATIC_ROOT"
echo "Backup retained:  $BACKUP"
echo
echo "NEXT: Restart the tatamiplus_app Passenger application in cPanel."
echo "THEN: Verify /auth/login/sms/ and the OTP flow in a browser."
echo "No database, Python, SMS-provider, global CSS, or unrelated files were changed."

MUTATION_STARTED=0
trap - ERR
