import secrets

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Case, F, PositiveSmallIntegerField, Q, When
from django.utils import timezone

from .models import CoachInvite, CoachStudent
from .signals import student_attached

# No I, O, 0, or 1: codes are read off a screen and typed by hand.
CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
CODE_LENGTH = 8
MAX_STORED_INVITE_USES = 32767
PERSONAL_INVITE_LABEL = 'کد شخصی'


class InviteError(Exception):
	"""The code cannot be redeemed. The message is safe to show a student."""


def generate_code():
	"""A short, unambiguous code that no other invite already uses."""
	for _ in range(20):
		code = ''.join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
		if not CoachInvite.objects.filter(code=code).exists():
			return code
	raise InviteError('ساخت کد یکتا ممکن نشد. دوباره تلاش کنید.')


def ensure_personal_invite(profile):
	"""Give every coach one permanent code, so sharing never needs setup.

	Campaign codes stay optional; this one has no use limit and is created on
	approval (or lazily the first time a legacy coach opens a panel).
	"""
	invite = CoachInvite.objects.filter(coach=profile, label=PERSONAL_INVITE_LABEL).first()
	if invite is not None:
		return invite
	return CoachInvite.objects.create(
		coach=profile,
		code=generate_code(),
		label=PERSONAL_INVITE_LABEL,
		max_uses=0,
	)


class _AlreadyLinked(Exception):
	def __init__(self, original):
		self.original = original


def _invite_unavailable_message(invite):
	if not invite.is_active:
		return 'این کد دعوت غیرفعال شده است. کد تازه‌ای از مربی بگیرید.'
	if invite.is_expired:
		return 'این کد دعوت منقضی شده است. کد تازه‌ای از مربی بگیرید.'
	if invite.is_exhausted:
		return 'ظرفیت این کد دعوت پر شده است. کد تازه‌ای از مربی بگیرید.'
	return 'این کد دعوت دیگر قابل استفاده نیست. کد تازه‌ای از مربی بگیرید.'


def redeem(code, user):
	"""Attach only a student account, consuming one invite use exactly once.

	The capacity claim is a conditional SQL UPDATE. Unlike select_for_update(),
	this remains effective on SQLite, where row-level SELECT FOR UPDATE is not
	implemented. Link creation and the counter update share one transaction.
	"""
	user_model = get_user_model()
	if getattr(user, 'role', None) != user_model.Role.STUDENT:
		raise InviteError('فقط حساب هنرجو می‌تواند با کد دعوت به مربی متصل شود.')
	if not getattr(user, 'is_active', False):
		raise InviteError('حساب کاربری فعال نیست و امکان عضویت ندارد.')

	code = (code or '').strip()
	invite = (
		CoachInvite.objects.select_related('coach', 'coach__user')
		.filter(code__iexact=code)
		.first()
	)
	if invite is None:
		raise InviteError('این کد دعوت پیدا نشد. کد را دوباره بررسی کنید.')

	if invite.coach.user_id == user.id:
		raise InviteError('شما مربی این پروفایل هستید و نمی‌توانید هنرجوی خودتان شوید.')
	if not invite.is_active or invite.is_expired:
		raise InviteError(_invite_unavailable_message(invite))

	# Idempotent replay must not consume capacity, even when the code is now full.
	existing = CoachStudent.objects.filter(coach=invite.coach, student=user).first()
	if existing is not None:
		return existing, False
	if invite.is_exhausted:
		raise InviteError(_invite_unavailable_message(invite))

	try:
		with transaction.atomic():
			now = timezone.now()
			claimed = CoachInvite.objects.filter(
				pk=invite.pk,
				is_active=True,
			).filter(
				Q(expires_at__isnull=True) | Q(expires_at__gt=now)
			).filter(
				Q(max_uses=0) | Q(uses__lt=F('max_uses'))
			).update(uses=Case(
				When(uses__lt=MAX_STORED_INVITE_USES, then=F('uses') + 1),
				default=F('uses'),
				output_field=PositiveSmallIntegerField(),
			))

			if claimed != 1:
				current = CoachInvite.objects.get(pk=invite.pk)
				raise InviteError(_invite_unavailable_message(current))

			# Isolate uniqueness races in a savepoint. If another request has
			# already attached this student, the outer transaction rolls back
			# the provisional capacity increment before returning the existing link.
			try:
				with transaction.atomic():
					link = CoachStudent.objects.create(
						coach=invite.coach,
						student=user,
						invite=invite,
					)
			except IntegrityError as exc:
				raise _AlreadyLinked(exc) from exc

			# Receivers (including the idempotent gem ledger) run in this
			# transaction; a receiver failure rolls the relationship back too.
			student_attached.send(
				sender=CoachStudent,
				link=link,
				student=user,
				coach=invite.coach,
				invite=invite,
			)
	except _AlreadyLinked as duplicate:
		existing = CoachStudent.objects.filter(coach=invite.coach, student=user).first()
		if existing is not None:
			return existing, False
		raise duplicate.original

	return link, True
