"""
Include in the project root urls.py, *without* a prefix, so the files
live at the domain root (required for a conventional RSS URL):

    # config/urls.py
    from django.urls import include, path

    urlpatterns = [
        path("", include("tatami_rss.urls")),
        # ... existing patterns ...
    ]

Routes are registered with re_path so APPEND_SLASH does not 301
/rss.xml to /rss.xml/. Both /rss.xml and /blog/rss.xml serve the
same blog feed.
"""
from django.urls import re_path

from .feeds import blog_rss, tatamipedia_rss

urlpatterns = [
    re_path(r"^rss\.xml$", blog_rss, name="tatami_blog_rss"),
    re_path(r"^blog/rss\.xml$", blog_rss, name="tatami_blog_rss_alias"),
    re_path(r"^tatamipedia/rss\.xml$", tatamipedia_rss, name="tatami_tatamipedia_rss"),
]
