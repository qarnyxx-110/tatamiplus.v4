import os
import sys
import mimetypes
from pathlib import Path
from urllib.parse import unquote
from wsgiref.util import FileWrapper

BASE = Path(__file__).resolve().parent
DOCROOT = Path("/home/pvchubir/tatamiplus.ir").resolve()

sys.path.insert(0, str(BASE))
os.chdir(BASE)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from django.conf import settings
from django.core.wsgi import get_wsgi_application

django_app = get_wsgi_application()

ROUTES = {
    "/preview": DOCROOT / "preview",
    "/static": Path(settings.STATIC_ROOT or "/home/pvchubir/tatamiplus.ir/static"),
    "/media": Path(settings.MEDIA_ROOT),
}


def response(start, status, body=b"", headers=None):
    headers = headers or []
    headers.append(("Content-Length", str(len(body))))
    headers.append(("X-Content-Type-Options", "nosniff"))
    start(status, headers)
    return [body]


def serve(environ, start, prefix, root):
    path = environ.get("PATH_INFO", "")
    method = environ.get("REQUEST_METHOD", "GET").upper()

    if path == prefix:
        return response(
            start, "301 Moved Permanently", b"",
            [("Location", prefix + "/")]
        )

    if not path.startswith(prefix + "/"):
        return None

    if method not in ("GET", "HEAD"):
        return response(
            start, "405 Method Not Allowed", b"",
            [("Allow", "GET, HEAD")]
        )

    relative = unquote(path[len(prefix):]).lstrip("/")

    if "\x00" in relative or "\\" in relative:
        return response(start, "404 Not Found")

    root = root.resolve()

    try:
        target = (root / relative).resolve(strict=True)
        target.relative_to(root)
        if target.is_dir():
            target = (target / "index.html").resolve(strict=True)
            target.relative_to(root)
        if not target.is_file():
            raise FileNotFoundError()
    except (OSError, ValueError):
        if prefix == "/preview" and not Path(relative).suffix:
            target = root / "index.html"
        else:
            return response(start, "404 Not Found")

    content_type = mimetypes.guess_type(target.name)[0]
    content_type = content_type or "application/octet-stream"

    if content_type.startswith("text/") or content_type in (
        "application/javascript",
        "application/json",
        "image/svg+xml",
    ):
        content_type += "; charset=utf-8"

    size = target.stat().st_size
    cache = "no-cache" if target.name == "index.html" else "public, max-age=300"

    start("200 OK", [
        ("Content-Type", content_type),
        ("Content-Length", str(size)),
        ("Cache-Control", cache),
        ("X-Content-Type-Options", "nosniff"),
    ])

    if method == "HEAD":
        return []

    file = open(target, "rb")
    return FileWrapper(file, 65536)


def application(environ, start_response):
    path = environ.get("PATH_INFO", "")
    for prefix, root in ROUTES.items():
        if path == prefix or path.startswith(prefix + "/"):
            return serve(environ, start_response, prefix, root)
    return django_app(environ, start_response)
