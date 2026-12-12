from django.shortcuts import get_object_or_404, render

from .models import Post


def post_list(request):
	"""Public index: only posts the team has published."""
	posts = Post.objects.filter(is_published=True).select_related('author')
	return render(request, 'blog/post_list.html', {'posts': posts})


def post_detail(request, slug=None, post_id=None):
    """Render a published article by stable ID or a backward-compatible slug.

    ID links are the canonical route for Preview cards. Existing slug URLs remain
    supported, including percent-encoded and common UTF-8/Latin-1 mojibake forms.
    """
    if post_id is not None:
        post = get_object_or_404(Post, pk=post_id, is_published=True)
    else:
        from urllib.parse import unquote

        slug_candidates = []
        if slug is not None:
            slug_candidates.append(slug)
            decoded_slug = unquote(slug)
            if decoded_slug not in slug_candidates:
                slug_candidates.append(decoded_slug)

        # Passenger/WSGI stacks can occasionally surface UTF-8 path bytes as
        # Latin-1 text. Try a reversible repair without altering valid slugs.
        for candidate in tuple(slug_candidates):
            try:
                repaired_slug = candidate.encode('latin-1').decode('utf-8')
            except (UnicodeEncodeError, UnicodeDecodeError):
                continue
            if repaired_slug not in slug_candidates:
                slug_candidates.append(repaired_slug)

        post = None
        for candidate in slug_candidates:
            post = Post.objects.filter(
                slug=candidate,
                is_published=True,
            ).first()
            if post is not None:
                break

        if post is None:
            from django.http import Http404
            raise Http404('Published article not found.')

    return render(request, 'blog/post_detail.html', {'post': post})
