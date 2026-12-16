import hashlib
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone
from django.utils.module_loading import import_string

from .models import OTPCode, User
from .sms import SMSDeliveryError
from .otp_rate_limit import RateLimitExceeded as RateLimitStorageExceeded, claim_otp_send


class OTPError(Exception):
	pass


class OTPRateLimitExceeded(OTPError):
	pass


class OTPInvalid(OTPError):
	pass


def _claim_send_rate(phone, ip_address):
	try:
		claim_otp_send(phone, ip_address)
	except RateLimitStorageExceeded:
		raise OTPRateLimitExceeded from None

def send_otp(phone, ip_address=None):
	backend_path = settings.SMS_BACKEND
	if not backend_path:
		raise ImproperlyConfigured('Configure SMS_BACKEND before enabling OTP outside development.')
	backend_class = import_string(backend_path)

	# Validate local configuration before consuming a rate-limit slot. Provider
	# failures still consume the slot so retries cannot bypass send throttling.
	_claim_send_rate(phone, ip_address)
	code = f'{secrets.randbelow(1_000_000):06d}'
	# Do not hold a database transaction while waiting on the external gateway.
	# MeliPayamak returns the exact generated code; other backends may return None.
	backend = backend_class()
	delivered_code = backend.send_otp(phone, code)
	if delivered_code is not None:
		code = str(delivered_code).strip()
		if not re.fullmatch(r'[0-9]{6}', code):
			raise SMSDeliveryError('SMS backend returned an OTP with an unsupported format.')

	# Invalidate the previous code only after the provider accepted this send.
	# Keep database writes atomic, but outside the network request.
	with transaction.atomic():
		OTPCode.objects.filter(phone=phone, is_used=False).update(is_used=True)
		return OTPCode.objects.create(
			phone=phone,
			code_hash=OTPCode.digest(phone, code),
			ip_address=ip_address,
			expires_at=timezone.now() + timedelta(seconds=120),
		)


def consume_otp(phone, code):
	"""Check and burn a code without creating a user.

	Used by password reset, where an unknown phone must never become an
	account. `verify_otp` keeps its signup behaviour on top of this.
	"""
	if not isinstance(code, str) or not re.fullmatch(r'[0-9]{6}', code):
		raise OTPInvalid
	valid = _check_otp(phone, code)
	if not valid:
		raise OTPInvalid
	return True


def create_user_after_otp_verification(phone, role, on_new_user=None):
	"""Create the account after phone verification, optionally in the same
	database transaction as a required first-signup relationship.
	"""
	with transaction.atomic():
		user, created = User.objects.get_or_create(
			phone=phone,
			defaults={
				'username': phone,
				'password': make_password(None),
				'role': role,
				'is_profile_complete': False,
			},
		)
		if created and on_new_user is not None:
			on_new_user(user)
	return user, created


def verify_otp(phone, code, role, on_new_user=None):
	# Commit OTP consumption independently so signup failure cannot roll back
	# attempt accounting or make an accepted OTP reusable.
	consume_otp(phone, code)
	return create_user_after_otp_verification(phone, role, on_new_user=on_new_user)


def _check_otp(phone, code):
	"""Consume a code with one conditional UPDATE, including on SQLite.

	SQLite ignores select_for_update(). The conditional update makes the
	one-time transition and attempt counter atomic at the database level.
	"""
	otp = OTPCode.objects.filter(
		phone=phone,
		is_used=False,
	).order_by('-created_at').first()
	if otp is None:
		return False

	now = timezone.now()
	if otp.expires_at <= now or otp.attempts >= 5:
		OTPCode.objects.filter(pk=otp.pk, is_used=False).update(is_used=True)
		return False

	from django.db.models import BooleanField, Case, F, Value, When

	active_code = OTPCode.objects.filter(
		pk=otp.pk,
		is_used=False,
		attempts__lt=5,
		expires_at__gt=now,
	)
	expected_hash = OTPCode.digest(phone, code)
	if otp.verify(code):
		# The stored digest must still match in the update, and only one
		# concurrent request can change is_used=False to True.
		updated = active_code.filter(code_hash=expected_hash).update(
			attempts=F('attempts') + 1,
			is_used=True,
		)
		return updated == 1

	# Count every invalid concurrent attempt atomically. The fifth one burns
	# the code in the same SQL statement rather than in a later read/write.
	active_code.update(
		attempts=F('attempts') + 1,
		is_used=Case(
			When(attempts__gte=4, then=Value(True)),
			default=Value(False),
			output_field=BooleanField(),
		),
	)
	return False
