"""
Example getter you can copy into your Django app (e.g. blog/services.py)
and point TATAMI_RSS_GET_ARTICLES at.

This file is a template only — field names must match *your* model.
The names below follow the public JSON shape already used in Preview:
slug, title, category, author_name, published_at, excerpt, body_html,
cover_image_url, tags.
"""

# from django.utils import timezone
# from .models import Article
#
# def get_published_articles_for_rss():
#     return (
#         Article.objects
#         .filter(is_published=True, published_at__isnull=False)
#         .select_related("category", "author")
#         .prefetch_related("tags")
#         .order_by("-published_at")[:200]
#     )


def get_published_articles_for_rss():
    """Placeholder so the dotted path in the README is valid out of the box."""
    return []
