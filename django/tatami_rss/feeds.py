"""
Plain Django view plus an optional django.contrib.syndication Feed.

Prefer rss_response() / urls.py — they do not depend on knowing your model
class. The Feed subclass is here if you already use Syndication and want to
point it at the same adapter.
"""
from __future__ import annotations

from email.utils import format_datetime
from xml.sax.saxutils import escape, quoteattr
from datetime import datetime, timezone

from django.http import HttpResponse
from django.utils.timezone import is_aware, make_aware
from django.views.decorators.cache import cache_page
from django.views.decorators.http import require_GET

from .adapters import get_published_articles

ORIGIN = "https://tatamiplus.ir"
TTL = 60

CHANNEL = {
    "blog": {
        "title": "اخبار دنیای جودو | تاتامی پلاس",
        "link": f"{ORIGIN}/blog/",
        "self": f"{ORIGIN}/rss.xml",
        "description": "خبرها و مطالب منتشرشده دربارهٔ دنیای جودو از تاتامی پلاس.",
        "collection": "blog",
        "path_prefix": "/blog/",
    },
    "tatamipedia": {
        "title": "تاتامی‌پدیا",
        "link": f"{ORIGIN}/tatamipedia/",
        "self": f"{ORIGIN}/tatamipedia/rss.xml",
        "description": "دانشنامهٔ جودوی تاتامی پلاس.",
        "collection": "tatamipedia",
        "path_prefix": "/tatamipedia/",
    },
}


def _aware(value):
    if value is None:
        return None
    if isinstance(value, str):
        raw = value.replace("Z", "+00:00")
        try:
            value = datetime.fromisoformat(raw)
        except ValueError:
            return None
    if isinstance(value, datetime):
        if not is_aware(value):
            try:
                value = make_aware(value)
            except Exception:
                value = value.replace(tzinfo=timezone.utc)
        return value
    return None


def _rfc822(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return format_datetime(value)


def _item_link(article: dict, prefix: str) -> str:
    if article.get("link"):
        return str(article["link"])
    slug = article.get("slug") or article.get("id") or ""
    return f"{ORIGIN}{prefix}{slug}/"


def _cdata(text: str) -> str:
    return "<![CDATA[" + str(text).replace("]]>", "]]]]><![CDATA[>") + "]]>"


def build_rss_xml(articles, kind: str = "blog") -> str:
    meta = CHANNEL[kind]
    now = datetime.now(timezone.utc)
    dated = []
    for article in articles:
        published = _aware(article.get("published_at") or article.get("pubDate") or article.get("date"))
        dated.append((published, article))
    dated.sort(key=lambda row: row[0] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    latest = next((row[0] for row in dated if row[0]), now)

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0"',
        '  xmlns:atom="http://www.w3.org/2005/Atom"',
        '  xmlns:content="http://purl.org/rss/1.0/modules/content/"',
        '  xmlns:dc="http://purl.org/dc/elements/1.1/"',
        '  xmlns:media="http://search.yahoo.com/mrss/">',
        "  <channel>",
        f"    <title>{escape(meta['title'])}</title>",
        f"    <link>{escape(meta['link'])}</link>",
        f"    <description>{escape(meta['description'])}</description>",
        "    <language>fa-IR</language>",
        f"    <lastBuildDate>{_rfc822(now)}</lastBuildDate>",
        f"    <pubDate>{_rfc822(latest)}</pubDate>",
        f"    <ttl>{TTL}</ttl>",
        "    <generator>Tatami Plus Django RSS</generator>",
        "    <docs>https://www.rssboard.org/rss-specification</docs>",
        f'    <atom:link href="{escape(meta["self"])}" rel="self" type="application/rss+xml" />',
    ]
    for published, article in dated:
        link = _item_link(article, meta["path_prefix"])
        title = article.get("title") or article.get("slug") or link
        excerpt = article.get("excerpt") or article.get("description") or ""
        html = article.get("body_html") or article.get("html") or ""
        author = article.get("author_name") or article.get("author") or ""
        category = article.get("category") or ""
        if isinstance(category, dict):
            category = category.get("name") or ""
        image = article.get("cover_image_url") or article.get("image") or ""
        lines.append("    <item>")
        lines.append(f"      <title>{escape(str(title))}</title>")
        lines.append(f"      <link>{escape(link)}</link>")
        lines.append(f'      <guid isPermaLink="true">{escape(link)}</guid>')
        if published:
            lines.append(f"      <pubDate>{_rfc822(published)}</pubDate>")
        if author:
            lines.append(f"      <dc:creator>{escape(str(author))}</dc:creator>")
        if category:
            lines.append(f"      <category>{escape(str(category))}</category>")
        for tag in article.get("tags") or []:
            label = tag.get("name") if isinstance(tag, dict) else tag
            if label and str(label) != str(category):
                lines.append(f"      <category>{escape(str(label))}</category>")
        if excerpt:
            lines.append(f"      <description>{escape(str(excerpt))}</description>")
        if html:
            lines.append(f"      <content:encoded>{_cdata(str(html))}</content:encoded>")
        if image:
            lines.append(f'      <media:content url={quoteattr(str(image))} medium="image" />')
            lines.append(f"      <media:thumbnail url={quoteattr(str(image))} />")
        lines.append("    </item>")
    lines.append("  </channel>")
    lines.append("</rss>")
    lines.append("")
    return "\n".join(lines)


def rss_response(kind: str = "blog") -> HttpResponse:
    articles = list(get_published_articles(CHANNEL[kind]["collection"]))
    xml = build_rss_xml(articles, kind)
    response = HttpResponse(xml, content_type="application/rss+xml; charset=utf-8")
    response["Cache-Control"] = "public, max-age=600"
    return response


@cache_page(600)
@require_GET
def blog_rss(request):
    return rss_response("blog")


@cache_page(600)
@require_GET
def tatamipedia_rss(request):
    return rss_response("tatamipedia")


try:
    from django.contrib.syndication.views import Feed
    from django.utils.feedgenerator import Rss201rev2Feed

    class _Rss20WithAtom(Rss201rev2Feed):
        content_type = "application/rss+xml; charset=utf-8"

        def add_root_elements(self, handler):
            super().add_root_elements(handler)
            handler.addQuickElement(
                "atom:link",
                "",
                {"rel": "self", "href": self.feed["feed_url"], "type": "application/rss+xml"},
            )
            handler.addQuickElement("language", "fa-IR")

        def root_attributes(self):
            attrs = super().root_attributes()
            attrs["xmlns:atom"] = "http://www.w3.org/2005/Atom"
            attrs["xmlns:content"] = "http://purl.org/rss/1.0/modules/content/"
            attrs["xmlns:dc"] = "http://purl.org/dc/elements/1.1/"
            attrs["xmlns:media"] = "http://search.yahoo.com/mrss/"
            return attrs

        def add_item_elements(self, handler, item):
            super().add_item_elements(handler, item)
            if item.get("content_encoded"):
                handler.addQuickElement("content:encoded", item["content_encoded"])
            if item.get("dc_creator"):
                handler.addQuickElement("dc:creator", item["dc_creator"])
            if item.get("media_url"):
                handler.addQuickElement("media:content", "", {"url": item["media_url"], "medium": "image"})

    class BlogFeed(Feed):
        feed_type = _Rss20WithAtom
        title = CHANNEL["blog"]["title"]
        link = CHANNEL["blog"]["link"]
        description = CHANNEL["blog"]["description"]
        language = "fa-IR"

        def feed_url(self):
            return CHANNEL["blog"]["self"]

        def items(self):
            return list(get_published_articles("blog"))

        def item_title(self, item):
            return item.get("title") or item.get("slug") or ""

        def item_description(self, item):
            return item.get("excerpt") or ""

        def item_link(self, item):
            return _item_link(item, "/blog/")

        def item_guid(self, item):
            return _item_link(item, "/blog/")

        def item_guid_is_permalink(self, item):
            return True

        def item_pubdate(self, item):
            return _aware(item.get("published_at"))

        def item_category(self, item):
            category = item.get("category") or ""
            if isinstance(category, dict):
                category = category.get("name") or ""
            return category or None

        def item_extra_kwargs(self, item):
            return {
                "content_encoded": item.get("body_html") or "",
                "dc_creator": item.get("author_name") or item.get("author") or "",
                "media_url": item.get("cover_image_url") or "",
            }

except Exception:  # Django might be unavailable when this file is only packaged
    Feed = None
    BlogFeed = None
