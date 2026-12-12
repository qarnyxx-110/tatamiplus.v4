import uuid

from django.contrib import messages
from django.db.models import Q
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import ContactRequestForm
from .models import Provider, ServiceCategory, ServiceRequest
from .services import send_request_notification

MAX_QUERY_LENGTH = 100


def directory(request):
	"""Public list of providers; `is_active` is the only visibility gate.

	The category filter is a plain query parameter (`?category=<slug>`)
	so an unknown or deactivated category degrades to an empty list
	instead of a 404 — the taxonomy lives in the database and changes
	without a deploy.
	"""
	categories = ServiceCategory.objects.filter(is_active=True)
	providers = Provider.objects.filter(is_active=True).select_related('category')

	active_category = (request.GET.get('category') or '').strip()
	if active_category:
		# Keep inactive categories out of public results.
		providers = providers.filter(
			category__slug=active_category,
			category__is_active=True,
		)

	query = (request.GET.get('q') or '').strip()
	if len(query) > MAX_QUERY_LENGTH:
		query = ''
	if query:
		# Only public descriptive fields are searchable; contact phone is excluded.
		providers = providers.filter(
			Q(name__icontains=query)
			| Q(specialty__icontains=query)
			| Q(short_description__icontains=query)
			| Q(description__icontains=query)
			| Q(address__icontains=query)
			| Q(category__name__icontains=query)
		)

	return render(request, 'providers/directory.html', {
		'categories': categories,
		'active_category': active_category,
		'query': query,
		'providers': providers,
	})


def _detail_context(provider, form=None):
	"""Shared render context, so an invalid POST re-renders the exact page
	the GET shows, with the bound form and its errors attached."""
	return {
		'provider': provider,
		'form': form or ContactRequestForm(),
	}


def detail(request, provider_id):
	"""One active provider with its full information and the request form."""
	provider = get_object_or_404(Provider, pk=provider_id, is_active=True)
	return render(request, 'providers/detail.html', _detail_context(provider))


@login_required
@require_POST
def request_contact(request, provider_id):
	"""Record a contact request and text the provider.

	The request row is written first and never rolled back for a delivery
	problem: `services.send_request_notification` reports success or
	failure, the result is stored on `ServiceRequest.notified`, and the
	visitor always gets a confirmation that their request is on file.
	An invalid form re-renders the detail page with field errors and
	creates nothing.
	"""
	provider = get_object_or_404(Provider, pk=provider_id, is_active=True)
	form = ContactRequestForm(
		request.POST,
		instance=ServiceRequest(provider=provider, requester=request.user),
	)
	if not form.is_valid():
		messages.error(request, 'درخواست ارسال نشد؛ شمارهٔ تماس معتبر وارد کنید.')
		return render(request, 'providers/detail.html', _detail_context(provider, form))

	# Legacy frontend posts no key and keeps its exact existing behavior.
	# New frontend versions may send a UUID to gain server-side idempotency.
	raw_key = (request.POST.get('idempotency_key') or '').strip()
	idempotency_key = None
	if raw_key:
		try:
			idempotency_key = uuid.UUID(raw_key)
		except (ValueError, TypeError, AttributeError):
			form.add_error(None, 'کلید یکتای درخواست معتبر نیست؛ صفحه را تازه کنید.')
			messages.error(request, 'درخواست ارسال نشد؛ صفحه را تازه کنید و دوباره تلاش کنید.')
			return render(request, 'providers/detail.html', _detail_context(provider, form))

	if idempotency_key is None:
		# Compatibility path for the existing form: it has not yet been
		# changed to render or submit the new UUID field.
		service_request = form.save()
		created = True
	else:
		service_request, created = ServiceRequest.objects.get_or_create(
			idempotency_key=idempotency_key,
			defaults={
				'provider': provider,
				'requester': request.user,
				'phone': form.cleaned_data['phone'],
				'message': form.cleaned_data['message'],
			},
		)
		if not created:
			# A token belongs to one exact submission. Never disclose, reuse,
			# or silently suppress a changed payload under the same token.
			same_request = (
				service_request.provider_id == provider.pk
				and service_request.requester_id == request.user.pk
				and service_request.phone == form.cleaned_data['phone']
				and service_request.message == form.cleaned_data['message']
			)
			if not same_request:
				messages.error(request, 'این کلید قبلاً برای درخواست دیگری استفاده شده است؛ صفحه را تازه کنید.')
				return redirect('providers:detail', provider_id=provider.pk)

	if created:
		service_request.notified = send_request_notification(service_request)
		service_request.save(update_fields=['notified'])

	messages.success(
		request,
		'درخواست شما ثبت شد؛ تاتامی پلاس به‌زودی برای هماهنگی با شما تماس می‌گیرد.',
	)
	return redirect('providers:detail', provider_id=provider.pk)
