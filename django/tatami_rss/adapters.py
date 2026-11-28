"""
Map the project's published-article queryset to the RSS dict shape.

The live Preview SPA expects this public JSON shape (from blogItem()):

    {
      "id": 1,
      "slug": "ukemi-first-lesson",
      "title": "...",
      "category": {"name": "آموزش"} | "آموزش",
      "author_name": "...",          # or "author"
      "published_at": "2026-09-19T08:00:00Z",
      "excerpt": "...",
      "body_html": "<p>...</p>",
      "cover_image_url": "https://...",
      "tags": [{"name": "جودو"}] | ["جودو"]
    }

Wire your model in Django settings:

    TATAMI_RSS_GET_ARTICLES = "blog.services.get_published_articles_for_rss"

That callable must return an iterable of dicts or model instances. If you
return model instances, this module looks up the field names above (and a
few common aliases). If the setting is missing, an empty feed is served
rather than guessing a private schema.
"""
from __future__ import annotations

from typing import Any, Iterable


def get_attr(obj: Any, *names: str, default=""):
    for name in names:
        if isinstance(obj, dict) and name in obj and obj[name] not in (None, ""):
            return obj[name]
        if hasattr(obj, name):
            value = getattr(obj, name)
            if callable(value):
                try:
                    value = value()
                except TypeError:
                    continue
            if value not in (None, ""):
                return value
    return default


def category_name(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return str(get_attr(value, "name", "title", "slug", default="") or "")


def tag_names(value: Any) -> list[str]:
    if not value:
        return []
    if callable(value):
        try:
            value = value.all()
        except Exception:
            return []
    names = []
    for tag in value:
        if isinstance(tag, str):
            names.append(tag)
        else:
            label = category_name(tag)
            if label:
                names.append(label)
    return names


def image_url(obj: Any) -> str:
    raw = get_attr(
        obj,
        "cover_image_url",
        "cover_image",
        "image_url",
        "image",
        "thumbnail",
        default="",
    )
    if not raw:
        return ""
    if hasattr(raw, "url"):
        try:
            return raw.url
        except Exception:
            return str(raw)
    return str(raw)


def article_to_dict(obj: Any, collection: str = "blog") -> dict:
    if isinstance(obj, dict) and ("slug" in obj or "title" in obj or "t" in obj):
        data = dict(obj)
        data.setdefault("collection", collection)
        return data
    return {
        "id": get_attr(obj, "id", "pk"),
        "slug": get_attr(obj, "slug", "id"),
        "title": get_attr(obj, "title", "name"),
        "category": category_name(get_attr(obj, "category", "section", "topic", default=None)),
        "author_name": get_attr(obj, "author_name", "author", "creator", "written_by"),
        "published_at": get_attr(obj, "published_at", "pub_date", "published", "created_at"),
        "excerpt": get_attr(obj, "excerpt", "summary", "description", "lede"),
        "body_html": get_attr(obj, "body_html", "content_html", "body", "content", "html"),
        "cover_image_url": image_url(obj),
        "tags": tag_names(get_attr(obj, "tags", "keywords", default=[])),
        "collection": collection,
    }


def example_empty() -> list:
    """Default source used when TATAMI_RSS_GET_ARTICLES is not configured."""
    return []


def load_callable(dotted: str):
    module_name, attr = dotted.rsplit(".", 1)
    parts = module_name.split(".")
    import importlib
    module = importlib.import_module(module_name)
    return getattr(module, attr)


def get_published_articles(collection: str = "blog") -> Iterable[dict]:
    try:
        from django.conf import settings
    except Exception:
        return []

    setting_name = (
        "TATAMI_RSS_GET_TATAMIPEDIA" if collection == "tatamipedia" else "TATAMI_RSS_GET_ARTICLES"
    )
    dotted = getattr(settings, setting_name, "") or ""
    if not dotted:
        return []
    getter = load_callable(dotted)
    rows = getter()
    return [article_to_dict(row, collection) for row in rows]
