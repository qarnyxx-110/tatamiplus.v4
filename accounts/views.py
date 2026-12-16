from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from .auth_services import (
    OTPInvalid,
    OTPRateLimitExceeded,
    create_user_after_otp_verification,
    send_otp,
    verify_otp,
)
from .forms import OTPVerifyForm, PhoneLoginForm, ProfileCompletionForm
from .models import User
from .signals import notify_coach_signup
from .sms import SMSDeliveryError


def register(request):
	query = {'role': request.GET.get('role', User.Role.STUDENT)}
	next_url = _safe_next(request, request.GET.get('next'))
	if next_url:
		query['next'] = next_url
	return redirect(f"{reverse('phone_auth:sms_login')}?{urlencode(query)}")


def legacy_login_redirect(request):
        if request.user.is_authenticated:
                return redirect('account')
        query = {}
        next_url = _safe_next(request, request.GET.get('next'))
        if next_url:
                query['next'] = next_url
        return redirect(f"{reverse('phone_auth:login')}?{urlencode(query)}" if query else 'phone_auth:login')

def _safe_next(request, value):
	if value and url_has_allowed_host_and_scheme(value, {request.get_host()}, require_https=request.is_secure()):
		return value
	return ''


def password_login(request):
        """Legacy endpoint; member authentication is OTP-only."""
        return legacy_login_redirect(request)

def phone_login(request):
	"""SMS path: first-time signup, or an account with no password yet."""
	if request.user.is_authenticated:
		return redirect('account')

	if request.method == 'POST':
		form_data = request.POST.copy()
		if not form_data.get('role'):
			form_data['role'] = User.Role.STUDENT
		form = PhoneLoginForm(form_data)
		if form.is_valid():
			phone = form.cleaned_data['phone']
			role = form.cleaned_data['role']
			try:
				send_otp(phone, request.META.get('REMOTE_ADDR'))
			except OTPRateLimitExceeded:
				form.add_error('phone', 'برای ارسال دوبارهٔ کد کمی صبر کنید.')
			except ImproperlyConfigured:
				form.add_error(None, 'ارسال پیامک در این محیط پیکربندی نشده است.')
			except SMSDeliveryError:
				form.add_error(None, 'ارسال پیامک با خطا مواجه شد. کمی بعد دوباره تلاش کنید.')
			else:
				request.session['otp_phone'] = phone
				request.session['otp_role'] = role
				request.session['otp_next'] = _safe_next(request, form.cleaned_data.get('next_url'))
				request.session['otp_invite_code'] = form.cleaned_data.get('invite_code', '') if role == User.Role.STUDENT else ''
				request.session.pop('otp_signup_verified', None)
				request.session.pop('otp_signup_verified_at', None)
				request.session.pop('otp_invite_attempts', None)
				return redirect('phone_auth:verify_otp')
	else:
		requested_role = request.GET.get('role', User.Role.STUDENT)
		form = PhoneLoginForm(initial={
			'role': requested_role if requested_role in User.Role.values else User.Role.STUDENT,
			'next_url': _safe_next(request, request.GET.get('next')),
		})

	return render(request, 'accounts/login.html', {'form': form, 'mode': 'sms'})


def send_otp_view(request):
	if request.method != 'POST':
		return HttpResponseNotAllowed(['POST'])
	phone = request.session.get('otp_phone')
	if not phone:
		return redirect('phone_auth:login')
	if request.session.get('otp_signup_verified'):
		return redirect('phone_auth:verify_otp')
	try:
		send_otp(phone, request.META.get('REMOTE_ADDR'))
	except OTPRateLimitExceeded:
		return render(request, 'accounts/otp_verify.html', {
			'form': OTPVerifyForm(),
			'phone_hint': f'****{phone[-4:]}',
			'error': 'برای ارسال دوبارهٔ کد کمی صبر کنید.',
		})
	except ImproperlyConfigured:
		return render(request, 'accounts/otp_verify.html', {
			'form': OTPVerifyForm(),
			'phone_hint': f'****{phone[-4:]}',
			'error': 'ارسال پیامک در این محیط پیکربندی نشده است.',
		})
	except SMSDeliveryError:
		return render(request, 'accounts/otp_verify.html', {
			'form': OTPVerifyForm(),
			'phone_hint': f'****{phone[-4:]}',
			'error': 'ارسال پیامک با خطا مواجه شد. کمی بعد دوباره تلاش کنید.',
		})
	return redirect('phone_auth:verify_otp')


def _clear_otp_signup_state(request):
    for key in ('otp_phone', 'otp_role', 'otp_next', 'otp_invite_code', 'otp_signup_verified', 'otp_signup_verified_at', 'otp_invite_attempts'):
        request.session.pop(key, None)


def _student_invite_callback(code):
    from coaches.invites import InviteError, redeem
    def attach(user):
        if user.role != User.Role.STUDENT:
            return
        if not code:
            raise InviteError('برای تکمیل ثبت‌نام هنرجو، کد دعوت مربی را وارد کنید.')
        redeem(code, user)
    return attach


def _complete_otp_login(request, user, created, phone):
    if not user.is_active:
        _clear_otp_signup_state(request)
        return render(request, 'accounts.otp_verify.html', {
            'form': OTPVerifyForm(), 'phone_hint': f'****{phone[-4:]}',
            'error': 'این حساب کاربری در حال حاضر غیرفعال است.',
        })
    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    if created:
        notify_coach_signup(user)
    next_url = _safe_next(request, request.session.get('otp_next', ''))
    _clear_otp_signup_state(request)
    return redirect(next_url or 'account')


def verify_otp_view(request):
    phone = request.session.get('otp_phone')
    role = request.session.get('otp_role')
    if not phone or role not in User.Role.values:
        _clear_otp_signup_state(request)
        return redirect('phone_auth:login')

    # OTP is already consumed in this short second stage; only a new student
    # without a usable invite must complete this step.
    if request.session.get('otp_signup_verified'):
        verified_at = request.session.get('otp_signup_verified_at')
        try:
            age = timezone.now().timestamp() - float(verified_at)
        except (TypeError, ValueError):
            age = 999999
        if role != User.Role.STUDENT or age < 0 or age > 300:
            _clear_otp_signup_state(request)
            messages.error(request, 'مهلت تکمیل ثبت‌نام پایان یافته است. لطفاً دوباره شمارهٔ همراهتان را تأیید کنید.')
            return redirect('phone_auth:login')

        from coaches.forms import InviteCodeEntryForm
        from coaches.invites import InviteError
        form = InviteCodeEntryForm(request.POST or None)
        if request.method == 'POST':
            attempts = int(request.session.get('otp_invite_attempts', 0)) + 1
            request.session['otp_invite_attempts'] = attempts
            if form.is_valid():
                try:
                    user, created = create_user_after_otp_verification(
                        phone, role,
                        on_new_user=_student_invite_callback(form.cleaned_data['code']),
                    )
                except InviteError as exc:
                    form.add_error('code', str(exc))
                else:
                    return _complete_otp_login(request, user, created, phone)
            if attempts >= 5:
                _clear_otp_signup_state(request)
                messages.error(request, 'تعداد تلاش برای کد دعوت بیش از حد مجاز بود. لطفاً فرایند ثبت‌نام را دوباره آغاز کنید.')
                return redirect('phone_auth:login')
        return render(request, 'accounts/otp_verify.html', {
            'form': form, 'phone_hint': f'****{phone[-4:]}',
            'signup_invite_required': True,
        })

    if request.method == 'POST':
        form = OTPVerifyForm(request.POST)
        if form.is_valid():
            from coaches.invites import InviteError
            invite_code = request.session.get('otp_invite_code', '')
            try:
                user, created = verify_otp(
                    phone, form.cleaned_data['code'], role,
                    on_new_user=_student_invite_callback(invite_code),
                )
            except OTPInvalid:
                form.add_error('code', 'کد نامعتبر یا منقضی شده است. دوباره درخواست کد کنید.')
            except InviteError as exc:
                request.session['otp_signup_verified'] = True
                request.session['otp_signup_verified_at'] = timezone.now().timestamp()
                request.session['otp_invite_attempts'] = 0
                request.session.pop('otp_invite_code', None)
                from coaches.forms import InviteCodeEntryForm
                invite_form = InviteCodeEntryForm()
                invite_form.add_error('code', str(exc))
                return render(request, 'accounts/otp_verify.html', {
                    'form': invite_form, 'phone_hint': f'****{phone[-4:]}',
                    'signup_invite_required': True,
                })
            else:
                return _complete_otp_login(request, user, created, phone)
    else:
        form = OTPVerifyForm()
    return render(request, 'accounts/otp_verify.html', {'form': form, 'phone_hint': f'****{phone[-4:]}'})

@login_required
def complete_profile(request):
        if request.user.is_profile_complete:
                return redirect('account')
        if request.method == 'POST':
                form = ProfileCompletionForm(request.POST)
                if form.is_valid():
                        form.save(request.user)
                        return redirect('account')
        else:
                form = ProfileCompletionForm()
        return render(request, 'accounts/complete_profile.html', {'form': form})

def set_password(request):
        """Retired member endpoint. Members sign in with OTP and never set a password."""
        return legacy_login_redirect(request)

def password_reset(request):
        """Retired member endpoint; direct users to OTP sign-in."""
        return legacy_login_redirect(request)

def password_reset_confirm(request):
        """Retired member endpoint; direct users to OTP sign-in."""
        return legacy_login_redirect(request)

def account(request):
    from django.urls import reverse

    # Progress is derived from persisted completions. If this deployed schema
    # has a valid last_episode FK, preserve that resume target; otherwise use
    # the first uncompleted episode (or the final episode for course review).
    portfolio = None
    if request.user.is_authenticated and request.user.role == User.Role.COACH:
        portfolio = getattr(request.user, 'portfolio', None)

    owned_gym = None
    if request.user.is_authenticated and request.user.role == User.Role.GYM:
        owned_gym = request.user.owned_gyms.first()

    coach_course_count = 0
    coach_student_count = 0
    coach_invite_count = 0
    coach_recent_courses = []
    if portfolio is not None and portfolio.status in ('approved', 'published'):
        coach_course_count = portfolio.courses.count()
        coach_student_count = portfolio.students.count()
        coach_invite_count = portfolio.invites.count()
        coach_recent_courses = list(portfolio.courses.order_by('-created_at')[:3])

    student_enrollments = []
    student_course_count = 0
    student_completed_episodes = 0
    student_completed_courses = 0
    student_resume_enrollment = None
    student_coach_links = []
    student_gym_memberships = []

    if request.user.is_authenticated and request.user.role == User.Role.STUDENT:
        from club.models import Course, Enrollment, Episode, EpisodeCompletion

        # These are existing read-only relationship records. Accounts does not
        # import coaches/gyms; it follows the User reverse relations.
        student_coach_links = list(
            request.user.coach_links.select_related('coach', 'coach__user').order_by('-created_at')
        )
        student_gym_memberships = list(
            request.user.gym_memberships.select_related('gym').order_by('-created_at')
        )

        last_episode_field = next(
            (field for field in Enrollment._meta.get_fields() if field.name == 'last_episode'),
            None,
        )
        has_saved_episode_field = bool(
            last_episode_field is not None
            and (getattr(last_episode_field, 'many_to_one', False) or getattr(last_episode_field, 'one_to_one', False))
            and getattr(getattr(last_episode_field, 'remote_field', None), 'model', None) is Episode
        )
        enrollment_query = Enrollment.objects.filter(
            user=request.user,
            course__status=Course.Status.PUBLISHED,
        ).select_related(
            'course', 'course__coach', 'course__coach__user'
        ).prefetch_related(
            'course__episodes'
        ).order_by('-created_at')
        if has_saved_episode_field:
            enrollment_query = enrollment_query.select_related('last_episode')
        student_enrollments = list(enrollment_query)
        course_ids = [enrollment.course_id for enrollment in student_enrollments]
        completed_by_course = {}
        if course_ids:
            completion_rows = EpisodeCompletion.objects.filter(
                user=request.user,
                episode__course_id__in=course_ids,
            ).values_list('episode__course_id', 'episode_id')
            for course_id, episode_id in completion_rows:
                completed_by_course.setdefault(course_id, set()).add(episode_id)

        for enrollment in student_enrollments:
            episodes = list(enrollment.course.episodes.all())
            completed_ids = completed_by_course.get(enrollment.course_id, set())
            completed_count = sum(1 for episode in episodes if episode.pk in completed_ids)
            next_episode = next(
                (episode for episode in episodes if episode.pk not in completed_ids),
                None,
            )
            saved_episode = getattr(enrollment, 'last_episode', None) if has_saved_episode_field else None
            if saved_episode is not None and saved_episode.course_id != enrollment.course_id:
                saved_episode = None
            resume_episode = saved_episode or next_episode or (episodes[-1] if episodes else None)

            enrollment.dashboard_episode_count = len(episodes)
            enrollment.dashboard_completed_count = completed_count
            enrollment.dashboard_progress = (
                round((completed_count / len(episodes)) * 100)
                if episodes else 0
            )
            enrollment.dashboard_has_unfinished = next_episode is not None
            enrollment.dashboard_has_saved_resume = saved_episode is not None
            enrollment.dashboard_resume_episode = resume_episode
            enrollment.dashboard_resume_url = (
                reverse('club:episode_play', args=[resume_episode.pk])
                if resume_episode is not None
                else reverse('club:course_detail', args=[enrollment.course.slug])
            )

        student_course_count = len(student_enrollments)
        student_completed_episodes = sum(
            enrollment.dashboard_completed_count for enrollment in student_enrollments
        )
        student_completed_courses = sum(
            1 for enrollment in student_enrollments
            if enrollment.dashboard_episode_count > 0
            and enrollment.dashboard_completed_count == enrollment.dashboard_episode_count
        )
        student_resume_enrollment = next(
            (enrollment for enrollment in student_enrollments if enrollment.dashboard_has_saved_resume),
            None,
        ) or next(
            (enrollment for enrollment in student_enrollments if enrollment.dashboard_has_unfinished),
            None,
        )
        if student_resume_enrollment is None:
            # Prefer a completed course to review over a newer empty course.
            student_resume_enrollment = next(
                (enrollment for enrollment in student_enrollments if enrollment.dashboard_episode_count > 0),
                student_enrollments[0] if student_enrollments else None,
            )

    return render(request, 'pages/account.html', {
        'coach_portfolio': portfolio,
        'owned_gym': owned_gym,
        'coach_course_count': coach_course_count,
        'coach_student_count': coach_student_count,
        'coach_invite_count': coach_invite_count,
        'coach_recent_courses': coach_recent_courses,
        'student_enrollments': student_enrollments,
        'student_course_count': student_course_count,
        'student_completed_episodes': student_completed_episodes,
        'student_completed_courses': student_completed_courses,
        'student_resume_enrollment': student_resume_enrollment,
        'student_coach_links': student_coach_links,
        'student_gym_memberships': student_gym_memberships,
    })
