from datetime import timedelta
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import authenticate, get_user_model
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.contrib.auth.models import Group
from django.test import SimpleTestCase, TestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
import jdatetime

from coaches.models import CoachInvite, CoachPortfolio, CoachStudent

from .models import OTPCode, SignupLead
from .otp_rate_limit import RateLimitExceeded, claim_otp_send
from .phone import normalize_iranian_phone
from .sms import FakeSMSBackend


class UserRoleTests(TestCase):
	def test_new_user_defaults_to_student(self):
		user = get_user_model().objects.create_user(username='new-student', password='test-password')
		user.refresh_from_db()

		self.assertEqual(user.role, get_user_model().Role.STUDENT)
		self.assertIsInstance(user.date_joined, jdatetime.datetime)

	def test_coach_role_can_be_assigned(self):
		user = get_user_model().objects.create_user(
			username='new-coach',
			password='test-password',
			role=get_user_model().Role.COACH,
		)

		self.assertEqual(user.role, get_user_model().Role.COACH)


@override_settings(SMS_BACKEND='accounts.sms.FakeSMSBackend')
class AuthenticationFlowTests(TestCase):
	phone = '09123456789'

	def setUp(self):
		cache.clear()
		FakeSMSBackend.messages.clear()
		self.inviter_user = get_user_model().objects.create_user(phone='09120000991', role=get_user_model().Role.COACH)
		self.inviter_profile = CoachPortfolio.objects.create(
			user=self.inviter_user, display_name='مربی دعوت‌کننده',
			status=CoachPortfolio.Status.APPROVED,
		)
		self.invite = CoachInvite.objects.get(coach=self.inviter_profile, label='کد شخصی')

	def request_code(self, phone=None, role='student', next_url='', invite_code=None):
		payload = {'phone': phone or self.phone, 'role': role, 'next_url': next_url}
		if role == 'student' and invite_code is None:
			invite_code = self.invite.code
		if invite_code is not None:
			payload['invite_code'] = invite_code
		return self.client.post(reverse('phone_auth:sms_login'), payload)

	def verify_latest_code(self):
		phone, code = FakeSMSBackend.messages[-1]
		return self.client.post(reverse('phone_auth:verify_otp'), {'code': code})

	def test_phone_normalization_accepts_iranian_dialing_formats(self):
		self.assertEqual(normalize_iranian_phone('+98 912 345 6789'), self.phone)
		self.assertEqual(normalize_iranian_phone('۰۹۱۲۳۴۵۶۷۸۹'), self.phone)

	def test_login_page_renders_and_keeps_a_safe_next_target(self):
		response = self.client.get(reverse('phone_auth:login'), {'next': '/store/cart/'})

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'name="next_url"')
		self.assertContains(response, 'value="/store/cart/"')
		self.assertContains(response, 'name="invite_code"')

	def test_new_phone_is_created_only_after_valid_otp(self):
		response = self.request_code(role='coach')
		self.assertRedirects(response, reverse('phone_auth:verify_otp'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

		otp = OTPCode.objects.get(phone=self.phone)
		code_phone, code = FakeSMSBackend.messages[-1]
		self.assertEqual(code_phone, self.phone)
		self.assertRegex(code, r'^[0-9]{6}$')
		self.assertNotEqual(otp.code_hash, code)
		self.assertTrue(otp.verify(code))

		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(user.username, self.phone)
		self.assertEqual(user.role, get_user_model().Role.COACH)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

	def test_otp_verification_template_supports_four_to_eight_digits(self):
		self.request_code(role='coach')
		response = self.client.get(reverse('phone_auth:verify_otp'))

		self.assertContains(response, 'maxlength="8"')
		self.assertContains(response, 'pattern="[0-9۰-۹٠-٩]{4,8}"')
		self.assertContains(response, 'data-tp-otp-slot="7"')
		self.assertContains(response, 'کد یک‌بارمصرف ارسال‌شده')

	def test_new_student_signup_redeems_invite_after_phone_verification(self):
		self.request_code(role='student')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(student.role, get_user_model().Role.STUDENT)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student, invite=self.invite).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 1)
		self.assertNotIn('otp_invite_code', self.client.session)

	def test_missing_invite_prompts_after_phone_verification_without_orphan_user(self):
		self.request_code(role='student', invite_code='')
		response = self.verify_latest_code()
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'کد دعوت مربی را وارد کنید')
		self.assertTrue(self.client.session.get('otp_signup_verified'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_invalid_invite_can_be_corrected_without_reusing_otp(self):
		self.request_code(role='student', invite_code='bad code !')
		self.assertEqual(self.verify_latest_code().status_code, 200)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'این کد دعوت پیدا نشد')
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_existing_student_login_does_not_require_or_redeem_an_invite(self):
		student = get_user_model().objects.create_user(phone=self.phone)
		self.request_code(role='student', invite_code='stale autofill !')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		self.assertEqual(int(self.client.session['_auth_user_id']), student.pk)
		self.assertFalse(CoachStudent.objects.filter(student=student).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 0)

	def test_verified_signup_invite_step_expires_after_five_minutes(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		session = self.client.session
		session['otp_signup_verified_at'] = (timezone.now() - timedelta(minutes=6)).timestamp()
		session.save()

		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})

		self.assertRedirects(response, reverse('phone_auth:login'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_verified_signup_invite_step_stops_after_five_invalid_attempts(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		for attempt in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
			if attempt < 4:
				self.assertEqual(response.status_code, 200)
			else:
				self.assertRedirects(response, reverse('phone_auth:login'))

		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_otp_does_not_sign_in_an_inactive_existing_account(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_active=False,
		)
		self.request_code()

		response = self.verify_latest_code()

		self.assertEqual(response.status_code, 200)
		self.assertNotIn('_auth_user_id', self.client.session)
		self.assertNotIn('otp_phone', self.client.session)
		user.refresh_from_db()
		self.assertFalse(user.is_active)

	def test_invalid_code_attempts_are_persisted_and_code_is_consumed(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)

		for _ in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': '00000'})
			self.assertEqual(response.status_code, 200)

		otp.refresh_from_db()
		self.assertEqual(otp.attempts, 5)
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_expired_code_is_consumed_without_creating_user(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)
		otp.expires_at = timezone.now() - timedelta(seconds=1)
		otp.save(update_fields=['expires_at'])

		self.verify_latest_code()

		otp.refresh_from_db()
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_phone_cooldown_limits_resend(self):
		self.request_code()
		response = self.client.post(reverse('phone_auth:send_otp'))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(OTPCode.objects.filter(phone=self.phone).count(), 1)

	def test_otp_login_preserves_safe_next_for_incomplete_profile(self):
		self.request_code(next_url='/store/')
		response = self.verify_latest_code()

		self.assertRedirects(response, '/store/')
		user = get_user_model().objects.get(phone=self.phone)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)


	def test_completing_the_profile_later_keeps_the_user_signed_in(self):
		self.request_code()
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))

		response = self.client.post(reverse('phone_auth:complete_profile'), {
			'name': 'هنرجوی آزمایشی',
			'city': 'کرج',
		})

		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(user.is_profile_complete)
		self.assertEqual(user.city, 'کرج')
		self.assertFalse(user.has_usable_password())
		response = self.client.get(reverse('account'))
		self.assertTrue(response.wsgi_request.user.is_authenticated)


	def test_legacy_set_password_endpoint_redirects_to_otp_login(self):
		user = get_user_model().objects.create_user(phone=self.phone)
		self.client.force_login(user)

		response = self.client.get(reverse('phone_auth:set_password'))

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertFalse(user.has_usable_password())


	def test_existing_phone_account_keeps_its_role_and_password_hash(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_profile_complete=True,
			password='Existing-Password-914!',
		)
		original_password_hash = user.password
		self.request_code(role='coach')

		response = self.verify_latest_code()

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertEqual(user.pk, int(self.client.session['_auth_user_id']))
		self.assertEqual(user.role, get_user_model().Role.STUDENT)
		self.assertEqual(user.password, original_password_hash)


	def test_legacy_phone_less_staff_can_still_authenticate_by_username(self):
		staff = get_user_model().objects.create_user(
			username='legacy-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)

		self.assertIsNone(staff.phone)
		self.assertEqual(
			authenticate(username='legacy-staff', password='Existing-Admin-Password-914!'),
			staff,
		)

	def test_logout_remains_post_only_and_clears_session(self):
		self.request_code()
		self.verify_latest_code()
		response = self.client.post('/accounts/logout/')

		self.assertRedirects(response, '/')
		self.assertNotIn('_auth_user_id', self.client.session)


@override_settings(SMS_BACKEND='accounts.sms.FakeSMSBackend')
class OTPOnlyLoginTests(TestCase):
        phone = '09123456780'

        def setUp(self):
                cache.clear()
                FakeSMSBackend.messages.clear()

        def test_login_page_defaults_to_otp_and_has_no_password_field(self):
                response = self.client.get(reverse('phone_auth:login'), {'next': '/store/cart/'})

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'tp-sms-login-form')
                self.assertContains(response, 'name="next_url"')
                self.assertContains(response, 'value="/store/cart/"')
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'ورود با رمز')

        def test_posting_a_password_to_login_starts_otp_instead_of_authenticating(self):
                response = self.client.post(reverse('phone_auth:login'), {
                        'phone': self.phone,
                        'password': 'Ignored-Password-914!',
                })

                self.assertRedirects(response, reverse('phone_auth:verify_otp'))
                self.assertNotIn('_auth_user_id', self.client.session)
                self.assertEqual(len(FakeSMSBackend.messages), 1)

        def test_legacy_password_reset_endpoints_redirect_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:password_reset'))
                self.assertRedirects(response, reverse('phone_auth:login'))

                response = self.client.get(reverse('phone_auth:password_reset_confirm'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_legacy_set_password_endpoint_redirects_logged_out_users_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:set_password'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_profile_completion_form_does_not_ask_for_or_change_password(self):
                user = get_user_model().objects.create_user(
                        phone=self.phone,
                        is_profile_complete=False,
                )
                self.client.force_login(user)
                response = self.client.get(reverse('phone_auth:complete_profile'))

                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'name="password_confirm"')
                self.assertNotContains(response, 'name="role"')

                response = self.client.post(reverse('phone_auth:complete_profile'), {
                        'name': 'بدون رمز',
                        'city': 'تهران',
                        'role': 'coach',  # untrusted extra input must not change the stored role
                })

                self.assertRedirects(response, reverse('account'))
                user.refresh_from_db()
                self.assertTrue(user.is_profile_complete)
                self.assertEqual(user.role, get_user_model().Role.STUDENT)
                self.assertFalse(user.has_usable_password())


class CoachSignupLeadTests(TestCase):
	def test_new_coach_account_creates_one_open_lead(self):
		user = get_user_model().objects.create_user(
			phone='09120000001',
			is_profile_complete=False,
			role=get_user_model().Role.COACH,
		)

		lead = SignupLead.objects.get(user=user)

		self.assertEqual(lead.status, SignupLead.Status.NEW)
		self.assertEqual(lead.assigned_to, None)
		self.assertEqual(SignupLead.objects.filter(user=user).count(), 1)

	def test_student_account_does_not_create_call_center_lead(self):
		user = get_user_model().objects.create_user(phone='09120000002')

		self.assertFalse(SignupLead.objects.filter(user=user).exists())

	def test_lead_admin_is_hidden_from_non_call_center_user(self):
		staff = get_user_model().objects.create_user(
			username='unassigned-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		self.client.force_login(staff)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 403)

	def test_call_center_member_can_manage_leads_and_see_new_count(self):
		coach = get_user_model().objects.create_user(
			phone='09120000003',
			role=get_user_model().Role.COACH,
		)
		operator = get_user_model().objects.create_user(
			username='call-agent',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'سرنخ‌های جدید مربی: 1')
		self.assertContains(response, coach.phone)


class UserDeletionTests(TestCase):
	def test_admin_can_delete_a_coach_together_with_its_lead(self):
		# Regression: the lead admin used to refuse every delete, and Django
		# checks that permission for each cascaded object too — which made
		# coach accounts impossible to delete from the admin.
		staff = get_user_model().objects.create_superuser(
			phone='09120000180',
			password='Safe-Training-Password-914!',
		)
		coach = get_user_model().objects.create_user(
			phone='09120000181',
			role=get_user_model().Role.COACH,
		)
		self.assertTrue(SignupLead.objects.filter(user=coach).exists())
		self.client.force_login(staff)

		url = reverse('admin:accounts_user_delete', args=[coach.pk])
		self.assertEqual(self.client.get(url).status_code, 200)

		response = self.client.post(url, {'post': 'yes'})

		self.assertRedirects(response, reverse('admin:accounts_user_changelist'))
		self.assertFalse(get_user_model().objects.filter(phone='09120000181').exists())
		self.assertFalse(SignupLead.objects.filter(user__phone='09120000181').exists())

	def test_a_call_center_member_without_user_delete_rights_cannot_delete_a_lead(self):
		# Leads follow user deletion: the permission mirrors deleting the
		# account the lead belongs to, nothing more.
		coach = get_user_model().objects.create_user(
			phone='09120000182',
			role=get_user_model().Role.COACH,
		)
		lead = SignupLead.objects.get(user=coach)
		operator = get_user_model().objects.create_user(
			phone='09120000183',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_delete', args=[lead.pk]))

		self.assertEqual(response.status_code, 403)


class AccountPageTests(TestCase):
	def test_guest_still_sees_the_role_chooser(self):
		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'مسیرت را انتخاب کن')

	def test_student_page_renders_the_quick_links(self):
		user = get_user_model().objects.create_user(
			phone='09120000010',
			first_name='هنرجوی آزمایشی',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'هنرجوی آزمایشی')
		self.assertContains(response, reverse('orders:list'))
		self.assertContains(response, reverse('gems:history'))
		self.assertContains(response, reverse('club:course_list'))

	def test_incomplete_profile_has_an_optional_dashboard_link(self):
		user = get_user_model().objects.create_user(
			phone='09120000012',
			is_profile_complete=False,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, reverse('phone_auth:complete_profile'))

	def test_phone_is_shown_when_no_name_is_set(self):
		user = get_user_model().objects.create_user(
			phone='09120000011',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertContains(response, '۰۹۱۲۰۰۰۰۰۱۱')  # Persian digits of the phone

)
		self.assertNotEqual(otp.code_hash, code)
		self.assertTrue(otp.verify(code))

		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(user.username, self.phone)
		self.assertEqual(user.role, get_user_model().Role.COACH)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

	def test_new_student_signup_redeems_invite_after_phone_verification(self):
		self.request_code(role='student')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(student.role, get_user_model().Role.STUDENT)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student, invite=self.invite).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 1)
		self.assertNotIn('otp_invite_code', self.client.session)

	def test_missing_invite_prompts_after_phone_verification_without_orphan_user(self):
		self.request_code(role='student', invite_code='')
		response = self.verify_latest_code()
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'کد دعوت مربی را وارد کنید')
		self.assertTrue(self.client.session.get('otp_signup_verified'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_invalid_invite_can_be_corrected_without_reusing_otp(self):
		self.request_code(role='student', invite_code='bad code !')
		self.assertEqual(self.verify_latest_code().status_code, 200)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'این کد دعوت پیدا نشد')
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_existing_student_login_does_not_require_or_redeem_an_invite(self):
		student = get_user_model().objects.create_user(phone=self.phone)
		self.request_code(role='student', invite_code='stale autofill !')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		self.assertEqual(int(self.client.session['_auth_user_id']), student.pk)
		self.assertFalse(CoachStudent.objects.filter(student=student).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 0)

	def test_verified_signup_invite_step_expires_after_five_minutes(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		session = self.client.session
		session['otp_signup_verified_at'] = (timezone.now() - timedelta(minutes=6)).timestamp()
		session.save()

		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})

		self.assertRedirects(response, reverse('phone_auth:login'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_verified_signup_invite_step_stops_after_five_invalid_attempts(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		for attempt in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
			if attempt < 4:
				self.assertEqual(response.status_code, 200)
			else:
				self.assertRedirects(response, reverse('phone_auth:login'))

		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_otp_does_not_sign_in_an_inactive_existing_account(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_active=False,
		)
		self.request_code()

		response = self.verify_latest_code()

		self.assertEqual(response.status_code, 200)
		self.assertNotIn('_auth_user_id', self.client.session)
		self.assertNotIn('otp_phone', self.client.session)
		user.refresh_from_db()
		self.assertFalse(user.is_active)

	def test_invalid_code_attempts_are_persisted_and_code_is_consumed(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)

		for _ in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': '00000'})
			self.assertEqual(response.status_code, 200)

		otp.refresh_from_db()
		self.assertEqual(otp.attempts, 5)
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_expired_code_is_consumed_without_creating_user(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)
		otp.expires_at = timezone.now() - timedelta(seconds=1)
		otp.save(update_fields=['expires_at'])

		self.verify_latest_code()

		otp.refresh_from_db()
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_phone_cooldown_limits_resend(self):
		self.request_code()
		response = self.client.post(reverse('phone_auth:send_otp'))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(OTPCode.objects.filter(phone=self.phone).count(), 1)

	def test_otp_login_preserves_safe_next_for_incomplete_profile(self):
		self.request_code(next_url='/store/')
		response = self.verify_latest_code()

		self.assertRedirects(response, '/store/')
		user = get_user_model().objects.get(phone=self.phone)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)


	def test_completing_the_profile_later_keeps_the_user_signed_in(self):
		self.request_code()
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))

		response = self.client.post(reverse('phone_auth:complete_profile'), {
			'name': 'هنرجوی آزمایشی',
			'city': 'کرج',
		})

		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(user.is_profile_complete)
		self.assertEqual(user.city, 'کرج')
		self.assertFalse(user.has_usable_password())
		response = self.client.get(reverse('account'))
		self.assertTrue(response.wsgi_request.user.is_authenticated)


	def test_legacy_set_password_endpoint_redirects_to_otp_login(self):
		user = get_user_model().objects.create_user(phone=self.phone)
		self.client.force_login(user)

		response = self.client.get(reverse('phone_auth:set_password'))

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertFalse(user.has_usable_password())


	def test_existing_phone_account_keeps_its_role_and_password_hash(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_profile_complete=True,
			password='Existing-Password-914!',
		)
		original_password_hash = user.password
		self.request_code(role='coach')

		response = self.verify_latest_code()

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertEqual(user.pk, int(self.client.session['_auth_user_id']))
		self.assertEqual(user.role, get_user_model().Role.STUDENT)
		self.assertEqual(user.password, original_password_hash)


	def test_legacy_phone_less_staff_can_still_authenticate_by_username(self):
		staff = get_user_model().objects.create_user(
			username='legacy-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)

		self.assertIsNone(staff.phone)
		self.assertEqual(
			authenticate(username='legacy-staff', password='Existing-Admin-Password-914!'),
			staff,
		)

	def test_logout_remains_post_only_and_clears_session(self):
		self.request_code()
		self.verify_latest_code()
		response = self.client.post('/accounts/logout/')

		self.assertRedirects(response, '/')
		self.assertNotIn('_auth_user_id', self.client.session)


@override_settings(SMS_BACKEND='accounts.sms.FakeSMSBackend')
class OTPOnlyLoginTests(TestCase):
        phone = '09123456780'

        def setUp(self):
                cache.clear()
                FakeSMSBackend.messages.clear()

        def test_login_page_defaults_to_otp_and_has_no_password_field(self):
                response = self.client.get(reverse('phone_auth:login'), {'next': '/store/cart/'})

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'tp-sms-login-form')
                self.assertContains(response, 'name="next_url"')
                self.assertContains(response, 'value="/store/cart/"')
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'ورود با رمز')

        def test_posting_a_password_to_login_starts_otp_instead_of_authenticating(self):
                response = self.client.post(reverse('phone_auth:login'), {
                        'phone': self.phone,
                        'password': 'Ignored-Password-914!',
                })

                self.assertRedirects(response, reverse('phone_auth:verify_otp'))
                self.assertNotIn('_auth_user_id', self.client.session)
                self.assertEqual(len(FakeSMSBackend.messages), 1)

        def test_legacy_password_reset_endpoints_redirect_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:password_reset'))
                self.assertRedirects(response, reverse('phone_auth:login'))

                response = self.client.get(reverse('phone_auth:password_reset_confirm'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_legacy_set_password_endpoint_redirects_logged_out_users_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:set_password'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_profile_completion_form_does_not_ask_for_or_change_password(self):
                user = get_user_model().objects.create_user(
                        phone=self.phone,
                        is_profile_complete=False,
                )
                self.client.force_login(user)
                response = self.client.get(reverse('phone_auth:complete_profile'))

                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'name="password_confirm"')
                self.assertNotContains(response, 'name="role"')

                response = self.client.post(reverse('phone_auth:complete_profile'), {
                        'name': 'بدون رمز',
                        'city': 'تهران',
                        'role': 'coach',  # untrusted extra input must not change the stored role
                })

                self.assertRedirects(response, reverse('account'))
                user.refresh_from_db()
                self.assertTrue(user.is_profile_complete)
                self.assertEqual(user.role, get_user_model().Role.STUDENT)
                self.assertFalse(user.has_usable_password())


class CoachSignupLeadTests(TestCase):
	def test_new_coach_account_creates_one_open_lead(self):
		user = get_user_model().objects.create_user(
			phone='09120000001',
			is_profile_complete=False,
			role=get_user_model().Role.COACH,
		)

		lead = SignupLead.objects.get(user=user)

		self.assertEqual(lead.status, SignupLead.Status.NEW)
		self.assertEqual(lead.assigned_to, None)
		self.assertEqual(SignupLead.objects.filter(user=user).count(), 1)

	def test_student_account_does_not_create_call_center_lead(self):
		user = get_user_model().objects.create_user(phone='09120000002')

		self.assertFalse(SignupLead.objects.filter(user=user).exists())

	def test_lead_admin_is_hidden_from_non_call_center_user(self):
		staff = get_user_model().objects.create_user(
			username='unassigned-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		self.client.force_login(staff)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 403)

	def test_call_center_member_can_manage_leads_and_see_new_count(self):
		coach = get_user_model().objects.create_user(
			phone='09120000003',
			role=get_user_model().Role.COACH,
		)
		operator = get_user_model().objects.create_user(
			username='call-agent',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'سرنخ‌های جدید مربی: 1')
		self.assertContains(response, coach.phone)


class UserDeletionTests(TestCase):
	def test_admin_can_delete_a_coach_together_with_its_lead(self):
		# Regression: the lead admin used to refuse every delete, and Django
		# checks that permission for each cascaded object too — which made
		# coach accounts impossible to delete from the admin.
		staff = get_user_model().objects.create_superuser(
			phone='09120000180',
			password='Safe-Training-Password-914!',
		)
		coach = get_user_model().objects.create_user(
			phone='09120000181',
			role=get_user_model().Role.COACH,
		)
		self.assertTrue(SignupLead.objects.filter(user=coach).exists())
		self.client.force_login(staff)

		url = reverse('admin:accounts_user_delete', args=[coach.pk])
		self.assertEqual(self.client.get(url).status_code, 200)

		response = self.client.post(url, {'post': 'yes'})

		self.assertRedirects(response, reverse('admin:accounts_user_changelist'))
		self.assertFalse(get_user_model().objects.filter(phone='09120000181').exists())
		self.assertFalse(SignupLead.objects.filter(user__phone='09120000181').exists())

	def test_a_call_center_member_without_user_delete_rights_cannot_delete_a_lead(self):
		# Leads follow user deletion: the permission mirrors deleting the
		# account the lead belongs to, nothing more.
		coach = get_user_model().objects.create_user(
			phone='09120000182',
			role=get_user_model().Role.COACH,
		)
		lead = SignupLead.objects.get(user=coach)
		operator = get_user_model().objects.create_user(
			phone='09120000183',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_delete', args=[lead.pk]))

		self.assertEqual(response.status_code, 403)


class AccountPageTests(TestCase):
	def test_guest_still_sees_the_role_chooser(self):
		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'مسیرت را انتخاب کن')

	def test_student_page_renders_the_quick_links(self):
		user = get_user_model().objects.create_user(
			phone='09120000010',
			first_name='هنرجوی آزمایشی',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'هنرجوی آزمایشی')
		self.assertContains(response, reverse('orders:list'))
		self.assertContains(response, reverse('gems:history'))
		self.assertContains(response, reverse('club:course_list'))

	def test_incomplete_profile_has_an_optional_dashboard_link(self):
		user = get_user_model().objects.create_user(
			phone='09120000012',
			is_profile_complete=False,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, reverse('phone_auth:complete_profile'))

	def test_phone_is_shown_when_no_name_is_set(self):
		user = get_user_model().objects.create_user(
			phone='09120000011',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertContains(response, '۰۹۱۲۰۰۰۰۰۱۱')  # Persian digits of the phone



class OTPRateLimitTests(SimpleTestCase):
	def setUp(self):
		self.temp_dir = TemporaryDirectory()
		self.addCleanup(self.temp_dir.cleanup)
		settings_override = override_settings(OTP_RATE_LIMIT_DIR=self.temp_dir.name)
		settings_override.enable()
		self.addCleanup(settings_override.disable)

	def test_send_cooldown_is_shared_by_calls_using_the_same_private_store(self):
		claim_otp_send('09123456789', '192.0.2.10')

		with self.assertRaises(RateLimitExceeded):
			claim_otp_send('09123456789', '192.0.2.11')

		state_file = Path(self.temp_dir.name) / 'otp-send-rate-limit.json'
		self.assertTrue(state_file.is_file())

	def test_five_per_hour_limit_is_applied_after_cooldown_window(self):
		clock = [1000, 1061, 1122, 1183, 1244, 1305]
		with patch('accounts.otp_rate_limit.time.time', side_effect=clock):
			for _ in range(5):
				claim_otp_send('09123456789', '192.0.2.20')
			with self.assertRaises(RateLimitExceeded):
				claim_otp_send('09123456789', '192.0.2.20')

	def test_rate_limit_storage_uses_private_permissions(self):
		claim_otp_send('09123456789', '192.0.2.30')
		root = Path(self.temp_dir.name)
		self.assertEqual(stat.S_IMODE(root.stat().st_mode), 0o700)
		self.assertEqual(
			stat.S_IMODE((root / 'otp-send-rate-limit.lock').stat().st_mode),
			0o600,
		)
		self.assertEqual(
			stat.S_IMODE((root / 'otp-send-rate-limit.json').stat().st_mode),
			0o600,
		)

	def test_corrupt_rate_limit_state_fails_closed(self):
		claim_otp_send('09123456789', '192.0.2.40')
		(Path(self.temp_dir.name) / 'otp-send-rate-limit.json').write_text('{broken', encoding='utf-8')

		with self.assertRaises(ImproperlyConfigured):
			claim_otp_send('09123456780', '192.0.2.41')
)
		self.assertNotEqual(otp.code_hash, code)
		self.assertTrue(otp.verify(code))

		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(user.username, self.phone)
		self.assertEqual(user.role, get_user_model().Role.COACH)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

	def test_otp_verification_template_supports_four_to_eight_digits(self):
		self.request_code(role='coach')
		response = self.client.get(reverse('phone_auth:verify_otp'))

		self.assertContains(response, 'maxlength="8"')
		self.assertContains(response, 'pattern="[0-9۰-۹٠-٩]{4,8}"')
		self.assertContains(response, 'data-tp-otp-slot="7"')
		self.assertContains(response, 'کد یک‌بارمصرف ارسال‌شده')

	def test_new_student_signup_redeems_invite_after_phone_verification(self):
		self.request_code(role='student')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(student.role, get_user_model().Role.STUDENT)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student, invite=self.invite).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 1)
		self.assertNotIn('otp_invite_code', self.client.session)

	def test_missing_invite_prompts_after_phone_verification_without_orphan_user(self):
		self.request_code(role='student', invite_code='')
		response = self.verify_latest_code()
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'کد دعوت مربی را وارد کنید')
		self.assertTrue(self.client.session.get('otp_signup_verified'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_invalid_invite_can_be_corrected_without_reusing_otp(self):
		self.request_code(role='student', invite_code='bad code !')
		self.assertEqual(self.verify_latest_code().status_code, 200)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'این کد دعوت پیدا نشد')
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_existing_student_login_does_not_require_or_redeem_an_invite(self):
		student = get_user_model().objects.create_user(phone=self.phone)
		self.request_code(role='student', invite_code='stale autofill !')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		self.assertEqual(int(self.client.session['_auth_user_id']), student.pk)
		self.assertFalse(CoachStudent.objects.filter(student=student).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 0)

	def test_verified_signup_invite_step_expires_after_five_minutes(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		session = self.client.session
		session['otp_signup_verified_at'] = (timezone.now() - timedelta(minutes=6)).timestamp()
		session.save()

		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})

		self.assertRedirects(response, reverse('phone_auth:login'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_verified_signup_invite_step_stops_after_five_invalid_attempts(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		for attempt in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
			if attempt < 4:
				self.assertEqual(response.status_code, 200)
			else:
				self.assertRedirects(response, reverse('phone_auth:login'))

		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_otp_does_not_sign_in_an_inactive_existing_account(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_active=False,
		)
		self.request_code()

		response = self.verify_latest_code()

		self.assertEqual(response.status_code, 200)
		self.assertNotIn('_auth_user_id', self.client.session)
		self.assertNotIn('otp_phone', self.client.session)
		user.refresh_from_db()
		self.assertFalse(user.is_active)

	def test_invalid_code_attempts_are_persisted_and_code_is_consumed(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)

		for _ in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': '00000'})
			self.assertEqual(response.status_code, 200)

		otp.refresh_from_db()
		self.assertEqual(otp.attempts, 5)
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_expired_code_is_consumed_without_creating_user(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)
		otp.expires_at = timezone.now() - timedelta(seconds=1)
		otp.save(update_fields=['expires_at'])

		self.verify_latest_code()

		otp.refresh_from_db()
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_phone_cooldown_limits_resend(self):
		self.request_code()
		response = self.client.post(reverse('phone_auth:send_otp'))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(OTPCode.objects.filter(phone=self.phone).count(), 1)

	def test_otp_login_preserves_safe_next_for_incomplete_profile(self):
		self.request_code(next_url='/store/')
		response = self.verify_latest_code()

		self.assertRedirects(response, '/store/')
		user = get_user_model().objects.get(phone=self.phone)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)


	def test_completing_the_profile_later_keeps_the_user_signed_in(self):
		self.request_code()
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))

		response = self.client.post(reverse('phone_auth:complete_profile'), {
			'name': 'هنرجوی آزمایشی',
			'city': 'کرج',
		})

		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(user.is_profile_complete)
		self.assertEqual(user.city, 'کرج')
		self.assertFalse(user.has_usable_password())
		response = self.client.get(reverse('account'))
		self.assertTrue(response.wsgi_request.user.is_authenticated)


	def test_legacy_set_password_endpoint_redirects_to_otp_login(self):
		user = get_user_model().objects.create_user(phone=self.phone)
		self.client.force_login(user)

		response = self.client.get(reverse('phone_auth:set_password'))

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertFalse(user.has_usable_password())


	def test_existing_phone_account_keeps_its_role_and_password_hash(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_profile_complete=True,
			password='Existing-Password-914!',
		)
		original_password_hash = user.password
		self.request_code(role='coach')

		response = self.verify_latest_code()

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertEqual(user.pk, int(self.client.session['_auth_user_id']))
		self.assertEqual(user.role, get_user_model().Role.STUDENT)
		self.assertEqual(user.password, original_password_hash)


	def test_legacy_phone_less_staff_can_still_authenticate_by_username(self):
		staff = get_user_model().objects.create_user(
			username='legacy-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)

		self.assertIsNone(staff.phone)
		self.assertEqual(
			authenticate(username='legacy-staff', password='Existing-Admin-Password-914!'),
			staff,
		)

	def test_logout_remains_post_only_and_clears_session(self):
		self.request_code()
		self.verify_latest_code()
		response = self.client.post('/accounts/logout/')

		self.assertRedirects(response, '/')
		self.assertNotIn('_auth_user_id', self.client.session)


@override_settings(SMS_BACKEND='accounts.sms.FakeSMSBackend')
class OTPOnlyLoginTests(TestCase):
        phone = '09123456780'

        def setUp(self):
                cache.clear()
                FakeSMSBackend.messages.clear()

        def test_login_page_defaults_to_otp_and_has_no_password_field(self):
                response = self.client.get(reverse('phone_auth:login'), {'next': '/store/cart/'})

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'tp-sms-login-form')
                self.assertContains(response, 'name="next_url"')
                self.assertContains(response, 'value="/store/cart/"')
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'ورود با رمز')

        def test_posting_a_password_to_login_starts_otp_instead_of_authenticating(self):
                response = self.client.post(reverse('phone_auth:login'), {
                        'phone': self.phone,
                        'password': 'Ignored-Password-914!',
                })

                self.assertRedirects(response, reverse('phone_auth:verify_otp'))
                self.assertNotIn('_auth_user_id', self.client.session)
                self.assertEqual(len(FakeSMSBackend.messages), 1)

        def test_legacy_password_reset_endpoints_redirect_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:password_reset'))
                self.assertRedirects(response, reverse('phone_auth:login'))

                response = self.client.get(reverse('phone_auth:password_reset_confirm'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_legacy_set_password_endpoint_redirects_logged_out_users_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:set_password'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_profile_completion_form_does_not_ask_for_or_change_password(self):
                user = get_user_model().objects.create_user(
                        phone=self.phone,
                        is_profile_complete=False,
                )
                self.client.force_login(user)
                response = self.client.get(reverse('phone_auth:complete_profile'))

                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'name="password_confirm"')
                self.assertNotContains(response, 'name="role"')

                response = self.client.post(reverse('phone_auth:complete_profile'), {
                        'name': 'بدون رمز',
                        'city': 'تهران',
                        'role': 'coach',  # untrusted extra input must not change the stored role
                })

                self.assertRedirects(response, reverse('account'))
                user.refresh_from_db()
                self.assertTrue(user.is_profile_complete)
                self.assertEqual(user.role, get_user_model().Role.STUDENT)
                self.assertFalse(user.has_usable_password())


class CoachSignupLeadTests(TestCase):
	def test_new_coach_account_creates_one_open_lead(self):
		user = get_user_model().objects.create_user(
			phone='09120000001',
			is_profile_complete=False,
			role=get_user_model().Role.COACH,
		)

		lead = SignupLead.objects.get(user=user)

		self.assertEqual(lead.status, SignupLead.Status.NEW)
		self.assertEqual(lead.assigned_to, None)
		self.assertEqual(SignupLead.objects.filter(user=user).count(), 1)

	def test_student_account_does_not_create_call_center_lead(self):
		user = get_user_model().objects.create_user(phone='09120000002')

		self.assertFalse(SignupLead.objects.filter(user=user).exists())

	def test_lead_admin_is_hidden_from_non_call_center_user(self):
		staff = get_user_model().objects.create_user(
			username='unassigned-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		self.client.force_login(staff)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 403)

	def test_call_center_member_can_manage_leads_and_see_new_count(self):
		coach = get_user_model().objects.create_user(
			phone='09120000003',
			role=get_user_model().Role.COACH,
		)
		operator = get_user_model().objects.create_user(
			username='call-agent',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'سرنخ‌های جدید مربی: 1')
		self.assertContains(response, coach.phone)


class UserDeletionTests(TestCase):
	def test_admin_can_delete_a_coach_together_with_its_lead(self):
		# Regression: the lead admin used to refuse every delete, and Django
		# checks that permission for each cascaded object too — which made
		# coach accounts impossible to delete from the admin.
		staff = get_user_model().objects.create_superuser(
			phone='09120000180',
			password='Safe-Training-Password-914!',
		)
		coach = get_user_model().objects.create_user(
			phone='09120000181',
			role=get_user_model().Role.COACH,
		)
		self.assertTrue(SignupLead.objects.filter(user=coach).exists())
		self.client.force_login(staff)

		url = reverse('admin:accounts_user_delete', args=[coach.pk])
		self.assertEqual(self.client.get(url).status_code, 200)

		response = self.client.post(url, {'post': 'yes'})

		self.assertRedirects(response, reverse('admin:accounts_user_changelist'))
		self.assertFalse(get_user_model().objects.filter(phone='09120000181').exists())
		self.assertFalse(SignupLead.objects.filter(user__phone='09120000181').exists())

	def test_a_call_center_member_without_user_delete_rights_cannot_delete_a_lead(self):
		# Leads follow user deletion: the permission mirrors deleting the
		# account the lead belongs to, nothing more.
		coach = get_user_model().objects.create_user(
			phone='09120000182',
			role=get_user_model().Role.COACH,
		)
		lead = SignupLead.objects.get(user=coach)
		operator = get_user_model().objects.create_user(
			phone='09120000183',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_delete', args=[lead.pk]))

		self.assertEqual(response.status_code, 403)


class AccountPageTests(TestCase):
	def test_guest_still_sees_the_role_chooser(self):
		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'مسیرت را انتخاب کن')

	def test_student_page_renders_the_quick_links(self):
		user = get_user_model().objects.create_user(
			phone='09120000010',
			first_name='هنرجوی آزمایشی',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'هنرجوی آزمایشی')
		self.assertContains(response, reverse('orders:list'))
		self.assertContains(response, reverse('gems:history'))
		self.assertContains(response, reverse('club:course_list'))

	def test_incomplete_profile_has_an_optional_dashboard_link(self):
		user = get_user_model().objects.create_user(
			phone='09120000012',
			is_profile_complete=False,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, reverse('phone_auth:complete_profile'))

	def test_phone_is_shown_when_no_name_is_set(self):
		user = get_user_model().objects.create_user(
			phone='09120000011',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertContains(response, '۰۹۱۲۰۰۰۰۰۱۱')  # Persian digits of the phone

)
		self.assertNotEqual(otp.code_hash, code)
		self.assertTrue(otp.verify(code))

		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(user.username, self.phone)
		self.assertEqual(user.role, get_user_model().Role.COACH)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

	def test_new_student_signup_redeems_invite_after_phone_verification(self):
		self.request_code(role='student')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(student.role, get_user_model().Role.STUDENT)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student, invite=self.invite).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 1)
		self.assertNotIn('otp_invite_code', self.client.session)

	def test_missing_invite_prompts_after_phone_verification_without_orphan_user(self):
		self.request_code(role='student', invite_code='')
		response = self.verify_latest_code()
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'کد دعوت مربی را وارد کنید')
		self.assertTrue(self.client.session.get('otp_signup_verified'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_invalid_invite_can_be_corrected_without_reusing_otp(self):
		self.request_code(role='student', invite_code='bad code !')
		self.assertEqual(self.verify_latest_code().status_code, 200)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'این کد دعوت پیدا نشد')
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_existing_student_login_does_not_require_or_redeem_an_invite(self):
		student = get_user_model().objects.create_user(phone=self.phone)
		self.request_code(role='student', invite_code='stale autofill !')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		self.assertEqual(int(self.client.session['_auth_user_id']), student.pk)
		self.assertFalse(CoachStudent.objects.filter(student=student).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 0)

	def test_verified_signup_invite_step_expires_after_five_minutes(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		session = self.client.session
		session['otp_signup_verified_at'] = (timezone.now() - timedelta(minutes=6)).timestamp()
		session.save()

		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})

		self.assertRedirects(response, reverse('phone_auth:login'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_verified_signup_invite_step_stops_after_five_invalid_attempts(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		for attempt in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
			if attempt < 4:
				self.assertEqual(response.status_code, 200)
			else:
				self.assertRedirects(response, reverse('phone_auth:login'))

		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_otp_does_not_sign_in_an_inactive_existing_account(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_active=False,
		)
		self.request_code()

		response = self.verify_latest_code()

		self.assertEqual(response.status_code, 200)
		self.assertNotIn('_auth_user_id', self.client.session)
		self.assertNotIn('otp_phone', self.client.session)
		user.refresh_from_db()
		self.assertFalse(user.is_active)

	def test_invalid_code_attempts_are_persisted_and_code_is_consumed(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)

		for _ in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': '00000'})
			self.assertEqual(response.status_code, 200)

		otp.refresh_from_db()
		self.assertEqual(otp.attempts, 5)
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_expired_code_is_consumed_without_creating_user(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)
		otp.expires_at = timezone.now() - timedelta(seconds=1)
		otp.save(update_fields=['expires_at'])

		self.verify_latest_code()

		otp.refresh_from_db()
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_phone_cooldown_limits_resend(self):
		self.request_code()
		response = self.client.post(reverse('phone_auth:send_otp'))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(OTPCode.objects.filter(phone=self.phone).count(), 1)

	def test_otp_login_preserves_safe_next_for_incomplete_profile(self):
		self.request_code(next_url='/store/')
		response = self.verify_latest_code()

		self.assertRedirects(response, '/store/')
		user = get_user_model().objects.get(phone=self.phone)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)


	def test_completing_the_profile_later_keeps_the_user_signed_in(self):
		self.request_code()
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))

		response = self.client.post(reverse('phone_auth:complete_profile'), {
			'name': 'هنرجوی آزمایشی',
			'city': 'کرج',
		})

		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(user.is_profile_complete)
		self.assertEqual(user.city, 'کرج')
		self.assertFalse(user.has_usable_password())
		response = self.client.get(reverse('account'))
		self.assertTrue(response.wsgi_request.user.is_authenticated)


	def test_legacy_set_password_endpoint_redirects_to_otp_login(self):
		user = get_user_model().objects.create_user(phone=self.phone)
		self.client.force_login(user)

		response = self.client.get(reverse('phone_auth:set_password'))

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertFalse(user.has_usable_password())


	def test_existing_phone_account_keeps_its_role_and_password_hash(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_profile_complete=True,
			password='Existing-Password-914!',
		)
		original_password_hash = user.password
		self.request_code(role='coach')

		response = self.verify_latest_code()

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertEqual(user.pk, int(self.client.session['_auth_user_id']))
		self.assertEqual(user.role, get_user_model().Role.STUDENT)
		self.assertEqual(user.password, original_password_hash)


	def test_legacy_phone_less_staff_can_still_authenticate_by_username(self):
		staff = get_user_model().objects.create_user(
			username='legacy-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)

		self.assertIsNone(staff.phone)
		self.assertEqual(
			authenticate(username='legacy-staff', password='Existing-Admin-Password-914!'),
			staff,
		)

	def test_logout_remains_post_only_and_clears_session(self):
		self.request_code()
		self.verify_latest_code()
		response = self.client.post('/accounts/logout/')

		self.assertRedirects(response, '/')
		self.assertNotIn('_auth_user_id', self.client.session)


@override_settings(SMS_BACKEND='accounts.sms.FakeSMSBackend')
class OTPOnlyLoginTests(TestCase):
        phone = '09123456780'

        def setUp(self):
                cache.clear()
                FakeSMSBackend.messages.clear()

        def test_login_page_defaults_to_otp_and_has_no_password_field(self):
                response = self.client.get(reverse('phone_auth:login'), {'next': '/store/cart/'})

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'tp-sms-login-form')
                self.assertContains(response, 'name="next_url"')
                self.assertContains(response, 'value="/store/cart/"')
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'ورود با رمز')

        def test_posting_a_password_to_login_starts_otp_instead_of_authenticating(self):
                response = self.client.post(reverse('phone_auth:login'), {
                        'phone': self.phone,
                        'password': 'Ignored-Password-914!',
                })

                self.assertRedirects(response, reverse('phone_auth:verify_otp'))
                self.assertNotIn('_auth_user_id', self.client.session)
                self.assertEqual(len(FakeSMSBackend.messages), 1)

        def test_legacy_password_reset_endpoints_redirect_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:password_reset'))
                self.assertRedirects(response, reverse('phone_auth:login'))

                response = self.client.get(reverse('phone_auth:password_reset_confirm'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_legacy_set_password_endpoint_redirects_logged_out_users_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:set_password'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_profile_completion_form_does_not_ask_for_or_change_password(self):
                user = get_user_model().objects.create_user(
                        phone=self.phone,
                        is_profile_complete=False,
                )
                self.client.force_login(user)
                response = self.client.get(reverse('phone_auth:complete_profile'))

                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'name="password_confirm"')
                self.assertNotContains(response, 'name="role"')

                response = self.client.post(reverse('phone_auth:complete_profile'), {
                        'name': 'بدون رمز',
                        'city': 'تهران',
                        'role': 'coach',  # untrusted extra input must not change the stored role
                })

                self.assertRedirects(response, reverse('account'))
                user.refresh_from_db()
                self.assertTrue(user.is_profile_complete)
                self.assertEqual(user.role, get_user_model().Role.STUDENT)
                self.assertFalse(user.has_usable_password())


class CoachSignupLeadTests(TestCase):
	def test_new_coach_account_creates_one_open_lead(self):
		user = get_user_model().objects.create_user(
			phone='09120000001',
			is_profile_complete=False,
			role=get_user_model().Role.COACH,
		)

		lead = SignupLead.objects.get(user=user)

		self.assertEqual(lead.status, SignupLead.Status.NEW)
		self.assertEqual(lead.assigned_to, None)
		self.assertEqual(SignupLead.objects.filter(user=user).count(), 1)

	def test_student_account_does_not_create_call_center_lead(self):
		user = get_user_model().objects.create_user(phone='09120000002')

		self.assertFalse(SignupLead.objects.filter(user=user).exists())

	def test_lead_admin_is_hidden_from_non_call_center_user(self):
		staff = get_user_model().objects.create_user(
			username='unassigned-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		self.client.force_login(staff)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 403)

	def test_call_center_member_can_manage_leads_and_see_new_count(self):
		coach = get_user_model().objects.create_user(
			phone='09120000003',
			role=get_user_model().Role.COACH,
		)
		operator = get_user_model().objects.create_user(
			username='call-agent',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'سرنخ‌های جدید مربی: 1')
		self.assertContains(response, coach.phone)


class UserDeletionTests(TestCase):
	def test_admin_can_delete_a_coach_together_with_its_lead(self):
		# Regression: the lead admin used to refuse every delete, and Django
		# checks that permission for each cascaded object too — which made
		# coach accounts impossible to delete from the admin.
		staff = get_user_model().objects.create_superuser(
			phone='09120000180',
			password='Safe-Training-Password-914!',
		)
		coach = get_user_model().objects.create_user(
			phone='09120000181',
			role=get_user_model().Role.COACH,
		)
		self.assertTrue(SignupLead.objects.filter(user=coach).exists())
		self.client.force_login(staff)

		url = reverse('admin:accounts_user_delete', args=[coach.pk])
		self.assertEqual(self.client.get(url).status_code, 200)

		response = self.client.post(url, {'post': 'yes'})

		self.assertRedirects(response, reverse('admin:accounts_user_changelist'))
		self.assertFalse(get_user_model().objects.filter(phone='09120000181').exists())
		self.assertFalse(SignupLead.objects.filter(user__phone='09120000181').exists())

	def test_a_call_center_member_without_user_delete_rights_cannot_delete_a_lead(self):
		# Leads follow user deletion: the permission mirrors deleting the
		# account the lead belongs to, nothing more.
		coach = get_user_model().objects.create_user(
			phone='09120000182',
			role=get_user_model().Role.COACH,
		)
		lead = SignupLead.objects.get(user=coach)
		operator = get_user_model().objects.create_user(
			phone='09120000183',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_delete', args=[lead.pk]))

		self.assertEqual(response.status_code, 403)


class AccountPageTests(TestCase):
	def test_guest_still_sees_the_role_chooser(self):
		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'مسیرت را انتخاب کن')

	def test_student_page_renders_the_quick_links(self):
		user = get_user_model().objects.create_user(
			phone='09120000010',
			first_name='هنرجوی آزمایشی',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'هنرجوی آزمایشی')
		self.assertContains(response, reverse('orders:list'))
		self.assertContains(response, reverse('gems:history'))
		self.assertContains(response, reverse('club:course_list'))

	def test_incomplete_profile_has_an_optional_dashboard_link(self):
		user = get_user_model().objects.create_user(
			phone='09120000012',
			is_profile_complete=False,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, reverse('phone_auth:complete_profile'))

	def test_phone_is_shown_when_no_name_is_set(self):
		user = get_user_model().objects.create_user(
			phone='09120000011',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertContains(response, '۰۹۱۲۰۰۰۰۰۱۱')  # Persian digits of the phone



class OTPRateLimitTests(SimpleTestCase):
	def setUp(self):
		self.temp_dir = TemporaryDirectory()
		self.addCleanup(self.temp_dir.cleanup)
		settings_override = override_settings(OTP_RATE_LIMIT_DIR=self.temp_dir.name)
		settings_override.enable()
		self.addCleanup(settings_override.disable)

	def test_send_cooldown_is_shared_by_calls_using_the_same_private_store(self):
		claim_otp_send('09123456789', '192.0.2.10')

		with self.assertRaises(RateLimitExceeded):
			claim_otp_send('09123456789', '192.0.2.11')

		state_file = Path(self.temp_dir.name) / 'otp-send-rate-limit.json'
		self.assertTrue(state_file.is_file())

	def test_five_per_hour_limit_is_applied_after_cooldown_window(self):
		clock = [1000, 1061, 1122, 1183, 1244, 1305]
		with patch('accounts.otp_rate_limit.time.time', side_effect=clock):
			for _ in range(5):
				claim_otp_send('09123456789', '192.0.2.20')
			with self.assertRaises(RateLimitExceeded):
				claim_otp_send('09123456789', '192.0.2.20')

	def test_rate_limit_storage_uses_private_permissions(self):
		claim_otp_send('09123456789', '192.0.2.30')
		root = Path(self.temp_dir.name)
		self.assertEqual(stat.S_IMODE(root.stat().st_mode), 0o700)
		self.assertEqual(
			stat.S_IMODE((root / 'otp-send-rate-limit.lock').stat().st_mode),
			0o600,
		)
		self.assertEqual(
			stat.S_IMODE((root / 'otp-send-rate-limit.json').stat().st_mode),
			0o600,
		)

	def test_corrupt_rate_limit_state_fails_closed(self):
		claim_otp_send('09123456789', '192.0.2.40')
		(Path(self.temp_dir.name) / 'otp-send-rate-limit.json').write_text('{broken', encoding='utf-8')

		with self.assertRaises(ImproperlyConfigured):
			claim_otp_send('09123456780', '192.0.2.41')
)
		self.assertTrue(otp.verify(code))

		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(user.username, self.phone)
		self.assertEqual(user.role, get_user_model().Role.COACH)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

	def test_otp_verification_template_supports_four_to_eight_digits(self):
		self.request_code(role='coach')
		response = self.client.get(reverse('phone_auth:verify_otp'))

		self.assertContains(response, 'maxlength="8"')
		self.assertContains(response, 'pattern="[0-9۰-۹٠-٩]{4,8}"')
		self.assertContains(response, 'data-tp-otp-slot="7"')
		self.assertContains(response, 'کد یک‌بارمصرف ارسال‌شده')

	def test_new_student_signup_redeems_invite_after_phone_verification(self):
		self.request_code(role='student')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(student.role, get_user_model().Role.STUDENT)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student, invite=self.invite).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 1)
		self.assertNotIn('otp_invite_code', self.client.session)

	def test_missing_invite_prompts_after_phone_verification_without_orphan_user(self):
		self.request_code(role='student', invite_code='')
		response = self.verify_latest_code()
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'کد دعوت مربی را وارد کنید')
		self.assertTrue(self.client.session.get('otp_signup_verified'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_invalid_invite_can_be_corrected_without_reusing_otp(self):
		self.request_code(role='student', invite_code='bad code !')
		self.assertEqual(self.verify_latest_code().status_code, 200)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'این کد دعوت پیدا نشد')
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_existing_student_login_does_not_require_or_redeem_an_invite(self):
		student = get_user_model().objects.create_user(phone=self.phone)
		self.request_code(role='student', invite_code='stale autofill !')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		self.assertEqual(int(self.client.session['_auth_user_id']), student.pk)
		self.assertFalse(CoachStudent.objects.filter(student=student).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 0)

	def test_verified_signup_invite_step_expires_after_five_minutes(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		session = self.client.session
		session['otp_signup_verified_at'] = (timezone.now() - timedelta(minutes=6)).timestamp()
		session.save()

		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})

		self.assertRedirects(response, reverse('phone_auth:login'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_verified_signup_invite_step_stops_after_five_invalid_attempts(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		for attempt in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
			if attempt < 4:
				self.assertEqual(response.status_code, 200)
			else:
				self.assertRedirects(response, reverse('phone_auth:login'))

		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_otp_does_not_sign_in_an_inactive_existing_account(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_active=False,
		)
		self.request_code()

		response = self.verify_latest_code()

		self.assertEqual(response.status_code, 200)
		self.assertNotIn('_auth_user_id', self.client.session)
		self.assertNotIn('otp_phone', self.client.session)
		user.refresh_from_db()
		self.assertFalse(user.is_active)

	def test_invalid_code_attempts_are_persisted_and_code_is_consumed(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)

		for _ in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': '00000'})
			self.assertEqual(response.status_code, 200)

		otp.refresh_from_db()
		self.assertEqual(otp.attempts, 5)
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_expired_code_is_consumed_without_creating_user(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)
		otp.expires_at = timezone.now() - timedelta(seconds=1)
		otp.save(update_fields=['expires_at'])

		self.verify_latest_code()

		otp.refresh_from_db()
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_phone_cooldown_limits_resend(self):
		self.request_code()
		response = self.client.post(reverse('phone_auth:send_otp'))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(OTPCode.objects.filter(phone=self.phone).count(), 1)

	def test_otp_login_preserves_safe_next_for_incomplete_profile(self):
		self.request_code(next_url='/store/')
		response = self.verify_latest_code()

		self.assertRedirects(response, '/store/')
		user = get_user_model().objects.get(phone=self.phone)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)


	def test_completing_the_profile_later_keeps_the_user_signed_in(self):
		self.request_code()
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))

		response = self.client.post(reverse('phone_auth:complete_profile'), {
			'name': 'هنرجوی آزمایشی',
			'city': 'کرج',
		})

		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(user.is_profile_complete)
		self.assertEqual(user.city, 'کرج')
		self.assertFalse(user.has_usable_password())
		response = self.client.get(reverse('account'))
		self.assertTrue(response.wsgi_request.user.is_authenticated)


	def test_legacy_set_password_endpoint_redirects_to_otp_login(self):
		user = get_user_model().objects.create_user(phone=self.phone)
		self.client.force_login(user)

		response = self.client.get(reverse('phone_auth:set_password'))

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertFalse(user.has_usable_password())


	def test_existing_phone_account_keeps_its_role_and_password_hash(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_profile_complete=True,
			password='Existing-Password-914!',
		)
		original_password_hash = user.password
		self.request_code(role='coach')

		response = self.verify_latest_code()

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertEqual(user.pk, int(self.client.session['_auth_user_id']))
		self.assertEqual(user.role, get_user_model().Role.STUDENT)
		self.assertEqual(user.password, original_password_hash)


	def test_legacy_phone_less_staff_can_still_authenticate_by_username(self):
		staff = get_user_model().objects.create_user(
			username='legacy-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)

		self.assertIsNone(staff.phone)
		self.assertEqual(
			authenticate(username='legacy-staff', password='Existing-Admin-Password-914!'),
			staff,
		)

	def test_logout_remains_post_only_and_clears_session(self):
		self.request_code()
		self.verify_latest_code()
		response = self.client.post('/accounts/logout/')

		self.assertRedirects(response, '/')
		self.assertNotIn('_auth_user_id', self.client.session)


@override_settings(SMS_BACKEND='accounts.sms.FakeSMSBackend')
class OTPOnlyLoginTests(TestCase):
        phone = '09123456780'

        def setUp(self):
                cache.clear()
                FakeSMSBackend.messages.clear()

        def test_login_page_defaults_to_otp_and_has_no_password_field(self):
                response = self.client.get(reverse('phone_auth:login'), {'next': '/store/cart/'})

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'tp-sms-login-form')
                self.assertContains(response, 'name="next_url"')
                self.assertContains(response, 'value="/store/cart/"')
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'ورود با رمز')

        def test_posting_a_password_to_login_starts_otp_instead_of_authenticating(self):
                response = self.client.post(reverse('phone_auth:login'), {
                        'phone': self.phone,
                        'password': 'Ignored-Password-914!',
                })

                self.assertRedirects(response, reverse('phone_auth:verify_otp'))
                self.assertNotIn('_auth_user_id', self.client.session)
                self.assertEqual(len(FakeSMSBackend.messages), 1)

        def test_legacy_password_reset_endpoints_redirect_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:password_reset'))
                self.assertRedirects(response, reverse('phone_auth:login'))

                response = self.client.get(reverse('phone_auth:password_reset_confirm'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_legacy_set_password_endpoint_redirects_logged_out_users_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:set_password'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_profile_completion_form_does_not_ask_for_or_change_password(self):
                user = get_user_model().objects.create_user(
                        phone=self.phone,
                        is_profile_complete=False,
                )
                self.client.force_login(user)
                response = self.client.get(reverse('phone_auth:complete_profile'))

                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'name="password_confirm"')
                self.assertNotContains(response, 'name="role"')

                response = self.client.post(reverse('phone_auth:complete_profile'), {
                        'name': 'بدون رمز',
                        'city': 'تهران',
                        'role': 'coach',  # untrusted extra input must not change the stored role
                })

                self.assertRedirects(response, reverse('account'))
                user.refresh_from_db()
                self.assertTrue(user.is_profile_complete)
                self.assertEqual(user.role, get_user_model().Role.STUDENT)
                self.assertFalse(user.has_usable_password())


class CoachSignupLeadTests(TestCase):
	def test_new_coach_account_creates_one_open_lead(self):
		user = get_user_model().objects.create_user(
			phone='09120000001',
			is_profile_complete=False,
			role=get_user_model().Role.COACH,
		)

		lead = SignupLead.objects.get(user=user)

		self.assertEqual(lead.status, SignupLead.Status.NEW)
		self.assertEqual(lead.assigned_to, None)
		self.assertEqual(SignupLead.objects.filter(user=user).count(), 1)

	def test_student_account_does_not_create_call_center_lead(self):
		user = get_user_model().objects.create_user(phone='09120000002')

		self.assertFalse(SignupLead.objects.filter(user=user).exists())

	def test_lead_admin_is_hidden_from_non_call_center_user(self):
		staff = get_user_model().objects.create_user(
			username='unassigned-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		self.client.force_login(staff)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 403)

	def test_call_center_member_can_manage_leads_and_see_new_count(self):
		coach = get_user_model().objects.create_user(
			phone='09120000003',
			role=get_user_model().Role.COACH,
		)
		operator = get_user_model().objects.create_user(
			username='call-agent',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'سرنخ‌های جدید مربی: 1')
		self.assertContains(response, coach.phone)


class UserDeletionTests(TestCase):
	def test_admin_can_delete_a_coach_together_with_its_lead(self):
		# Regression: the lead admin used to refuse every delete, and Django
		# checks that permission for each cascaded object too — which made
		# coach accounts impossible to delete from the admin.
		staff = get_user_model().objects.create_superuser(
			phone='09120000180',
			password='Safe-Training-Password-914!',
		)
		coach = get_user_model().objects.create_user(
			phone='09120000181',
			role=get_user_model().Role.COACH,
		)
		self.assertTrue(SignupLead.objects.filter(user=coach).exists())
		self.client.force_login(staff)

		url = reverse('admin:accounts_user_delete', args=[coach.pk])
		self.assertEqual(self.client.get(url).status_code, 200)

		response = self.client.post(url, {'post': 'yes'})

		self.assertRedirects(response, reverse('admin:accounts_user_changelist'))
		self.assertFalse(get_user_model().objects.filter(phone='09120000181').exists())
		self.assertFalse(SignupLead.objects.filter(user__phone='09120000181').exists())

	def test_a_call_center_member_without_user_delete_rights_cannot_delete_a_lead(self):
		# Leads follow user deletion: the permission mirrors deleting the
		# account the lead belongs to, nothing more.
		coach = get_user_model().objects.create_user(
			phone='09120000182',
			role=get_user_model().Role.COACH,
		)
		lead = SignupLead.objects.get(user=coach)
		operator = get_user_model().objects.create_user(
			phone='09120000183',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_delete', args=[lead.pk]))

		self.assertEqual(response.status_code, 403)


class AccountPageTests(TestCase):
	def test_guest_still_sees_the_role_chooser(self):
		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'مسیرت را انتخاب کن')

	def test_student_page_renders_the_quick_links(self):
		user = get_user_model().objects.create_user(
			phone='09120000010',
			first_name='هنرجوی آزمایشی',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'هنرجوی آزمایشی')
		self.assertContains(response, reverse('orders:list'))
		self.assertContains(response, reverse('gems:history'))
		self.assertContains(response, reverse('club:course_list'))

	def test_incomplete_profile_has_an_optional_dashboard_link(self):
		user = get_user_model().objects.create_user(
			phone='09120000012',
			is_profile_complete=False,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, reverse('phone_auth:complete_profile'))

	def test_phone_is_shown_when_no_name_is_set(self):
		user = get_user_model().objects.create_user(
			phone='09120000011',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertContains(response, '۰۹۱۲۰۰۰۰۰۱۱')  # Persian digits of the phone

)
		self.assertNotEqual(otp.code_hash, code)
		self.assertTrue(otp.verify(code))

		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(user.username, self.phone)
		self.assertEqual(user.role, get_user_model().Role.COACH)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

	def test_new_student_signup_redeems_invite_after_phone_verification(self):
		self.request_code(role='student')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(student.role, get_user_model().Role.STUDENT)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student, invite=self.invite).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 1)
		self.assertNotIn('otp_invite_code', self.client.session)

	def test_missing_invite_prompts_after_phone_verification_without_orphan_user(self):
		self.request_code(role='student', invite_code='')
		response = self.verify_latest_code()
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'کد دعوت مربی را وارد کنید')
		self.assertTrue(self.client.session.get('otp_signup_verified'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_invalid_invite_can_be_corrected_without_reusing_otp(self):
		self.request_code(role='student', invite_code='bad code !')
		self.assertEqual(self.verify_latest_code().status_code, 200)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'این کد دعوت پیدا نشد')
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_existing_student_login_does_not_require_or_redeem_an_invite(self):
		student = get_user_model().objects.create_user(phone=self.phone)
		self.request_code(role='student', invite_code='stale autofill !')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		self.assertEqual(int(self.client.session['_auth_user_id']), student.pk)
		self.assertFalse(CoachStudent.objects.filter(student=student).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 0)

	def test_verified_signup_invite_step_expires_after_five_minutes(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		session = self.client.session
		session['otp_signup_verified_at'] = (timezone.now() - timedelta(minutes=6)).timestamp()
		session.save()

		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})

		self.assertRedirects(response, reverse('phone_auth:login'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_verified_signup_invite_step_stops_after_five_invalid_attempts(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		for attempt in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
			if attempt < 4:
				self.assertEqual(response.status_code, 200)
			else:
				self.assertRedirects(response, reverse('phone_auth:login'))

		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_otp_does_not_sign_in_an_inactive_existing_account(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_active=False,
		)
		self.request_code()

		response = self.verify_latest_code()

		self.assertEqual(response.status_code, 200)
		self.assertNotIn('_auth_user_id', self.client.session)
		self.assertNotIn('otp_phone', self.client.session)
		user.refresh_from_db()
		self.assertFalse(user.is_active)

	def test_invalid_code_attempts_are_persisted_and_code_is_consumed(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)

		for _ in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': '00000'})
			self.assertEqual(response.status_code, 200)

		otp.refresh_from_db()
		self.assertEqual(otp.attempts, 5)
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_expired_code_is_consumed_without_creating_user(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)
		otp.expires_at = timezone.now() - timedelta(seconds=1)
		otp.save(update_fields=['expires_at'])

		self.verify_latest_code()

		otp.refresh_from_db()
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_phone_cooldown_limits_resend(self):
		self.request_code()
		response = self.client.post(reverse('phone_auth:send_otp'))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(OTPCode.objects.filter(phone=self.phone).count(), 1)

	def test_otp_login_preserves_safe_next_for_incomplete_profile(self):
		self.request_code(next_url='/store/')
		response = self.verify_latest_code()

		self.assertRedirects(response, '/store/')
		user = get_user_model().objects.get(phone=self.phone)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)


	def test_completing_the_profile_later_keeps_the_user_signed_in(self):
		self.request_code()
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))

		response = self.client.post(reverse('phone_auth:complete_profile'), {
			'name': 'هنرجوی آزمایشی',
			'city': 'کرج',
		})

		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(user.is_profile_complete)
		self.assertEqual(user.city, 'کرج')
		self.assertFalse(user.has_usable_password())
		response = self.client.get(reverse('account'))
		self.assertTrue(response.wsgi_request.user.is_authenticated)


	def test_legacy_set_password_endpoint_redirects_to_otp_login(self):
		user = get_user_model().objects.create_user(phone=self.phone)
		self.client.force_login(user)

		response = self.client.get(reverse('phone_auth:set_password'))

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertFalse(user.has_usable_password())


	def test_existing_phone_account_keeps_its_role_and_password_hash(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_profile_complete=True,
			password='Existing-Password-914!',
		)
		original_password_hash = user.password
		self.request_code(role='coach')

		response = self.verify_latest_code()

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertEqual(user.pk, int(self.client.session['_auth_user_id']))
		self.assertEqual(user.role, get_user_model().Role.STUDENT)
		self.assertEqual(user.password, original_password_hash)


	def test_legacy_phone_less_staff_can_still_authenticate_by_username(self):
		staff = get_user_model().objects.create_user(
			username='legacy-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)

		self.assertIsNone(staff.phone)
		self.assertEqual(
			authenticate(username='legacy-staff', password='Existing-Admin-Password-914!'),
			staff,
		)

	def test_logout_remains_post_only_and_clears_session(self):
		self.request_code()
		self.verify_latest_code()
		response = self.client.post('/accounts/logout/')

		self.assertRedirects(response, '/')
		self.assertNotIn('_auth_user_id', self.client.session)


@override_settings(SMS_BACKEND='accounts.sms.FakeSMSBackend')
class OTPOnlyLoginTests(TestCase):
        phone = '09123456780'

        def setUp(self):
                cache.clear()
                FakeSMSBackend.messages.clear()

        def test_login_page_defaults_to_otp_and_has_no_password_field(self):
                response = self.client.get(reverse('phone_auth:login'), {'next': '/store/cart/'})

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'tp-sms-login-form')
                self.assertContains(response, 'name="next_url"')
                self.assertContains(response, 'value="/store/cart/"')
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'ورود با رمز')

        def test_posting_a_password_to_login_starts_otp_instead_of_authenticating(self):
                response = self.client.post(reverse('phone_auth:login'), {
                        'phone': self.phone,
                        'password': 'Ignored-Password-914!',
                })

                self.assertRedirects(response, reverse('phone_auth:verify_otp'))
                self.assertNotIn('_auth_user_id', self.client.session)
                self.assertEqual(len(FakeSMSBackend.messages), 1)

        def test_legacy_password_reset_endpoints_redirect_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:password_reset'))
                self.assertRedirects(response, reverse('phone_auth:login'))

                response = self.client.get(reverse('phone_auth:password_reset_confirm'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_legacy_set_password_endpoint_redirects_logged_out_users_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:set_password'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_profile_completion_form_does_not_ask_for_or_change_password(self):
                user = get_user_model().objects.create_user(
                        phone=self.phone,
                        is_profile_complete=False,
                )
                self.client.force_login(user)
                response = self.client.get(reverse('phone_auth:complete_profile'))

                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'name="password_confirm"')
                self.assertNotContains(response, 'name="role"')

                response = self.client.post(reverse('phone_auth:complete_profile'), {
                        'name': 'بدون رمز',
                        'city': 'تهران',
                        'role': 'coach',  # untrusted extra input must not change the stored role
                })

                self.assertRedirects(response, reverse('account'))
                user.refresh_from_db()
                self.assertTrue(user.is_profile_complete)
                self.assertEqual(user.role, get_user_model().Role.STUDENT)
                self.assertFalse(user.has_usable_password())


class CoachSignupLeadTests(TestCase):
	def test_new_coach_account_creates_one_open_lead(self):
		user = get_user_model().objects.create_user(
			phone='09120000001',
			is_profile_complete=False,
			role=get_user_model().Role.COACH,
		)

		lead = SignupLead.objects.get(user=user)

		self.assertEqual(lead.status, SignupLead.Status.NEW)
		self.assertEqual(lead.assigned_to, None)
		self.assertEqual(SignupLead.objects.filter(user=user).count(), 1)

	def test_student_account_does_not_create_call_center_lead(self):
		user = get_user_model().objects.create_user(phone='09120000002')

		self.assertFalse(SignupLead.objects.filter(user=user).exists())

	def test_lead_admin_is_hidden_from_non_call_center_user(self):
		staff = get_user_model().objects.create_user(
			username='unassigned-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		self.client.force_login(staff)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 403)

	def test_call_center_member_can_manage_leads_and_see_new_count(self):
		coach = get_user_model().objects.create_user(
			phone='09120000003',
			role=get_user_model().Role.COACH,
		)
		operator = get_user_model().objects.create_user(
			username='call-agent',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'سرنخ‌های جدید مربی: 1')
		self.assertContains(response, coach.phone)


class UserDeletionTests(TestCase):
	def test_admin_can_delete_a_coach_together_with_its_lead(self):
		# Regression: the lead admin used to refuse every delete, and Django
		# checks that permission for each cascaded object too — which made
		# coach accounts impossible to delete from the admin.
		staff = get_user_model().objects.create_superuser(
			phone='09120000180',
			password='Safe-Training-Password-914!',
		)
		coach = get_user_model().objects.create_user(
			phone='09120000181',
			role=get_user_model().Role.COACH,
		)
		self.assertTrue(SignupLead.objects.filter(user=coach).exists())
		self.client.force_login(staff)

		url = reverse('admin:accounts_user_delete', args=[coach.pk])
		self.assertEqual(self.client.get(url).status_code, 200)

		response = self.client.post(url, {'post': 'yes'})

		self.assertRedirects(response, reverse('admin:accounts_user_changelist'))
		self.assertFalse(get_user_model().objects.filter(phone='09120000181').exists())
		self.assertFalse(SignupLead.objects.filter(user__phone='09120000181').exists())

	def test_a_call_center_member_without_user_delete_rights_cannot_delete_a_lead(self):
		# Leads follow user deletion: the permission mirrors deleting the
		# account the lead belongs to, nothing more.
		coach = get_user_model().objects.create_user(
			phone='09120000182',
			role=get_user_model().Role.COACH,
		)
		lead = SignupLead.objects.get(user=coach)
		operator = get_user_model().objects.create_user(
			phone='09120000183',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_delete', args=[lead.pk]))

		self.assertEqual(response.status_code, 403)


class AccountPageTests(TestCase):
	def test_guest_still_sees_the_role_chooser(self):
		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'مسیرت را انتخاب کن')

	def test_student_page_renders_the_quick_links(self):
		user = get_user_model().objects.create_user(
			phone='09120000010',
			first_name='هنرجوی آزمایشی',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'هنرجوی آزمایشی')
		self.assertContains(response, reverse('orders:list'))
		self.assertContains(response, reverse('gems:history'))
		self.assertContains(response, reverse('club:course_list'))

	def test_incomplete_profile_has_an_optional_dashboard_link(self):
		user = get_user_model().objects.create_user(
			phone='09120000012',
			is_profile_complete=False,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, reverse('phone_auth:complete_profile'))

	def test_phone_is_shown_when_no_name_is_set(self):
		user = get_user_model().objects.create_user(
			phone='09120000011',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertContains(response, '۰۹۱۲۰۰۰۰۰۱۱')  # Persian digits of the phone



class OTPRateLimitTests(SimpleTestCase):
	def setUp(self):
		self.temp_dir = TemporaryDirectory()
		self.addCleanup(self.temp_dir.cleanup)
		settings_override = override_settings(OTP_RATE_LIMIT_DIR=self.temp_dir.name)
		settings_override.enable()
		self.addCleanup(settings_override.disable)

	def test_send_cooldown_is_shared_by_calls_using_the_same_private_store(self):
		claim_otp_send('09123456789', '192.0.2.10')

		with self.assertRaises(RateLimitExceeded):
			claim_otp_send('09123456789', '192.0.2.11')

		state_file = Path(self.temp_dir.name) / 'otp-send-rate-limit.json'
		self.assertTrue(state_file.is_file())

	def test_five_per_hour_limit_is_applied_after_cooldown_window(self):
		clock = [1000, 1061, 1122, 1183, 1244, 1305]
		with patch('accounts.otp_rate_limit.time.time', side_effect=clock):
			for _ in range(5):
				claim_otp_send('09123456789', '192.0.2.20')
			with self.assertRaises(RateLimitExceeded):
				claim_otp_send('09123456789', '192.0.2.20')

	def test_rate_limit_storage_uses_private_permissions(self):
		claim_otp_send('09123456789', '192.0.2.30')
		root = Path(self.temp_dir.name)
		self.assertEqual(stat.S_IMODE(root.stat().st_mode), 0o700)
		self.assertEqual(
			stat.S_IMODE((root / 'otp-send-rate-limit.lock').stat().st_mode),
			0o600,
		)
		self.assertEqual(
			stat.S_IMODE((root / 'otp-send-rate-limit.json').stat().st_mode),
			0o600,
		)

	def test_corrupt_rate_limit_state_fails_closed(self):
		claim_otp_send('09123456789', '192.0.2.40')
		(Path(self.temp_dir.name) / 'otp-send-rate-limit.json').write_text('{broken', encoding='utf-8')

		with self.assertRaises(ImproperlyConfigured):
			claim_otp_send('09123456780', '192.0.2.41')
)
		self.assertNotEqual(otp.code_hash, code)
		self.assertTrue(otp.verify(code))

		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(user.username, self.phone)
		self.assertEqual(user.role, get_user_model().Role.COACH)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

	def test_otp_verification_template_supports_four_to_eight_digits(self):
		self.request_code(role='coach')
		response = self.client.get(reverse('phone_auth:verify_otp'))

		self.assertContains(response, 'maxlength="8"')
		self.assertContains(response, 'pattern="[0-9۰-۹٠-٩]{4,8}"')
		self.assertContains(response, 'data-tp-otp-slot="7"')
		self.assertContains(response, 'کد یک‌بارمصرف ارسال‌شده')

	def test_new_student_signup_redeems_invite_after_phone_verification(self):
		self.request_code(role='student')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(student.role, get_user_model().Role.STUDENT)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student, invite=self.invite).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 1)
		self.assertNotIn('otp_invite_code', self.client.session)

	def test_missing_invite_prompts_after_phone_verification_without_orphan_user(self):
		self.request_code(role='student', invite_code='')
		response = self.verify_latest_code()
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'کد دعوت مربی را وارد کنید')
		self.assertTrue(self.client.session.get('otp_signup_verified'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_invalid_invite_can_be_corrected_without_reusing_otp(self):
		self.request_code(role='student', invite_code='bad code !')
		self.assertEqual(self.verify_latest_code().status_code, 200)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'این کد دعوت پیدا نشد')
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_existing_student_login_does_not_require_or_redeem_an_invite(self):
		student = get_user_model().objects.create_user(phone=self.phone)
		self.request_code(role='student', invite_code='stale autofill !')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		self.assertEqual(int(self.client.session['_auth_user_id']), student.pk)
		self.assertFalse(CoachStudent.objects.filter(student=student).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 0)

	def test_verified_signup_invite_step_expires_after_five_minutes(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		session = self.client.session
		session['otp_signup_verified_at'] = (timezone.now() - timedelta(minutes=6)).timestamp()
		session.save()

		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})

		self.assertRedirects(response, reverse('phone_auth:login'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_verified_signup_invite_step_stops_after_five_invalid_attempts(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		for attempt in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
			if attempt < 4:
				self.assertEqual(response.status_code, 200)
			else:
				self.assertRedirects(response, reverse('phone_auth:login'))

		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_otp_does_not_sign_in_an_inactive_existing_account(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_active=False,
		)
		self.request_code()

		response = self.verify_latest_code()

		self.assertEqual(response.status_code, 200)
		self.assertNotIn('_auth_user_id', self.client.session)
		self.assertNotIn('otp_phone', self.client.session)
		user.refresh_from_db()
		self.assertFalse(user.is_active)

	def test_invalid_code_attempts_are_persisted_and_code_is_consumed(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)

		for _ in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': '00000'})
			self.assertEqual(response.status_code, 200)

		otp.refresh_from_db()
		self.assertEqual(otp.attempts, 5)
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_expired_code_is_consumed_without_creating_user(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)
		otp.expires_at = timezone.now() - timedelta(seconds=1)
		otp.save(update_fields=['expires_at'])

		self.verify_latest_code()

		otp.refresh_from_db()
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_phone_cooldown_limits_resend(self):
		self.request_code()
		response = self.client.post(reverse('phone_auth:send_otp'))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(OTPCode.objects.filter(phone=self.phone).count(), 1)

	def test_otp_login_preserves_safe_next_for_incomplete_profile(self):
		self.request_code(next_url='/store/')
		response = self.verify_latest_code()

		self.assertRedirects(response, '/store/')
		user = get_user_model().objects.get(phone=self.phone)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)


	def test_completing_the_profile_later_keeps_the_user_signed_in(self):
		self.request_code()
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))

		response = self.client.post(reverse('phone_auth:complete_profile'), {
			'name': 'هنرجوی آزمایشی',
			'city': 'کرج',
		})

		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(user.is_profile_complete)
		self.assertEqual(user.city, 'کرج')
		self.assertFalse(user.has_usable_password())
		response = self.client.get(reverse('account'))
		self.assertTrue(response.wsgi_request.user.is_authenticated)


	def test_legacy_set_password_endpoint_redirects_to_otp_login(self):
		user = get_user_model().objects.create_user(phone=self.phone)
		self.client.force_login(user)

		response = self.client.get(reverse('phone_auth:set_password'))

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertFalse(user.has_usable_password())


	def test_existing_phone_account_keeps_its_role_and_password_hash(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_profile_complete=True,
			password='Existing-Password-914!',
		)
		original_password_hash = user.password
		self.request_code(role='coach')

		response = self.verify_latest_code()

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertEqual(user.pk, int(self.client.session['_auth_user_id']))
		self.assertEqual(user.role, get_user_model().Role.STUDENT)
		self.assertEqual(user.password, original_password_hash)


	def test_legacy_phone_less_staff_can_still_authenticate_by_username(self):
		staff = get_user_model().objects.create_user(
			username='legacy-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)

		self.assertIsNone(staff.phone)
		self.assertEqual(
			authenticate(username='legacy-staff', password='Existing-Admin-Password-914!'),
			staff,
		)

	def test_logout_remains_post_only_and_clears_session(self):
		self.request_code()
		self.verify_latest_code()
		response = self.client.post('/accounts/logout/')

		self.assertRedirects(response, '/')
		self.assertNotIn('_auth_user_id', self.client.session)


@override_settings(SMS_BACKEND='accounts.sms.FakeSMSBackend')
class OTPOnlyLoginTests(TestCase):
        phone = '09123456780'

        def setUp(self):
                cache.clear()
                FakeSMSBackend.messages.clear()

        def test_login_page_defaults_to_otp_and_has_no_password_field(self):
                response = self.client.get(reverse('phone_auth:login'), {'next': '/store/cart/'})

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'tp-sms-login-form')
                self.assertContains(response, 'name="next_url"')
                self.assertContains(response, 'value="/store/cart/"')
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'ورود با رمز')

        def test_posting_a_password_to_login_starts_otp_instead_of_authenticating(self):
                response = self.client.post(reverse('phone_auth:login'), {
                        'phone': self.phone,
                        'password': 'Ignored-Password-914!',
                })

                self.assertRedirects(response, reverse('phone_auth:verify_otp'))
                self.assertNotIn('_auth_user_id', self.client.session)
                self.assertEqual(len(FakeSMSBackend.messages), 1)

        def test_legacy_password_reset_endpoints_redirect_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:password_reset'))
                self.assertRedirects(response, reverse('phone_auth:login'))

                response = self.client.get(reverse('phone_auth:password_reset_confirm'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_legacy_set_password_endpoint_redirects_logged_out_users_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:set_password'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_profile_completion_form_does_not_ask_for_or_change_password(self):
                user = get_user_model().objects.create_user(
                        phone=self.phone,
                        is_profile_complete=False,
                )
                self.client.force_login(user)
                response = self.client.get(reverse('phone_auth:complete_profile'))

                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'name="password_confirm"')
                self.assertNotContains(response, 'name="role"')

                response = self.client.post(reverse('phone_auth:complete_profile'), {
                        'name': 'بدون رمز',
                        'city': 'تهران',
                        'role': 'coach',  # untrusted extra input must not change the stored role
                })

                self.assertRedirects(response, reverse('account'))
                user.refresh_from_db()
                self.assertTrue(user.is_profile_complete)
                self.assertEqual(user.role, get_user_model().Role.STUDENT)
                self.assertFalse(user.has_usable_password())


class CoachSignupLeadTests(TestCase):
	def test_new_coach_account_creates_one_open_lead(self):
		user = get_user_model().objects.create_user(
			phone='09120000001',
			is_profile_complete=False,
			role=get_user_model().Role.COACH,
		)

		lead = SignupLead.objects.get(user=user)

		self.assertEqual(lead.status, SignupLead.Status.NEW)
		self.assertEqual(lead.assigned_to, None)
		self.assertEqual(SignupLead.objects.filter(user=user).count(), 1)

	def test_student_account_does_not_create_call_center_lead(self):
		user = get_user_model().objects.create_user(phone='09120000002')

		self.assertFalse(SignupLead.objects.filter(user=user).exists())

	def test_lead_admin_is_hidden_from_non_call_center_user(self):
		staff = get_user_model().objects.create_user(
			username='unassigned-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		self.client.force_login(staff)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 403)

	def test_call_center_member_can_manage_leads_and_see_new_count(self):
		coach = get_user_model().objects.create_user(
			phone='09120000003',
			role=get_user_model().Role.COACH,
		)
		operator = get_user_model().objects.create_user(
			username='call-agent',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'سرنخ‌های جدید مربی: 1')
		self.assertContains(response, coach.phone)


class UserDeletionTests(TestCase):
	def test_admin_can_delete_a_coach_together_with_its_lead(self):
		# Regression: the lead admin used to refuse every delete, and Django
		# checks that permission for each cascaded object too — which made
		# coach accounts impossible to delete from the admin.
		staff = get_user_model().objects.create_superuser(
			phone='09120000180',
			password='Safe-Training-Password-914!',
		)
		coach = get_user_model().objects.create_user(
			phone='09120000181',
			role=get_user_model().Role.COACH,
		)
		self.assertTrue(SignupLead.objects.filter(user=coach).exists())
		self.client.force_login(staff)

		url = reverse('admin:accounts_user_delete', args=[coach.pk])
		self.assertEqual(self.client.get(url).status_code, 200)

		response = self.client.post(url, {'post': 'yes'})

		self.assertRedirects(response, reverse('admin:accounts_user_changelist'))
		self.assertFalse(get_user_model().objects.filter(phone='09120000181').exists())
		self.assertFalse(SignupLead.objects.filter(user__phone='09120000181').exists())

	def test_a_call_center_member_without_user_delete_rights_cannot_delete_a_lead(self):
		# Leads follow user deletion: the permission mirrors deleting the
		# account the lead belongs to, nothing more.
		coach = get_user_model().objects.create_user(
			phone='09120000182',
			role=get_user_model().Role.COACH,
		)
		lead = SignupLead.objects.get(user=coach)
		operator = get_user_model().objects.create_user(
			phone='09120000183',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_delete', args=[lead.pk]))

		self.assertEqual(response.status_code, 403)


class AccountPageTests(TestCase):
	def test_guest_still_sees_the_role_chooser(self):
		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'مسیرت را انتخاب کن')

	def test_student_page_renders_the_quick_links(self):
		user = get_user_model().objects.create_user(
			phone='09120000010',
			first_name='هنرجوی آزمایشی',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'هنرجوی آزمایشی')
		self.assertContains(response, reverse('orders:list'))
		self.assertContains(response, reverse('gems:history'))
		self.assertContains(response, reverse('club:course_list'))

	def test_incomplete_profile_has_an_optional_dashboard_link(self):
		user = get_user_model().objects.create_user(
			phone='09120000012',
			is_profile_complete=False,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, reverse('phone_auth:complete_profile'))

	def test_phone_is_shown_when_no_name_is_set(self):
		user = get_user_model().objects.create_user(
			phone='09120000011',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertContains(response, '۰۹۱۲۰۰۰۰۰۱۱')  # Persian digits of the phone

)
		self.assertNotEqual(otp.code_hash, code)
		self.assertTrue(otp.verify(code))

		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(user.username, self.phone)
		self.assertEqual(user.role, get_user_model().Role.COACH)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

	def test_new_student_signup_redeems_invite_after_phone_verification(self):
		self.request_code(role='student')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertEqual(student.role, get_user_model().Role.STUDENT)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student, invite=self.invite).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 1)
		self.assertNotIn('otp_invite_code', self.client.session)

	def test_missing_invite_prompts_after_phone_verification_without_orphan_user(self):
		self.request_code(role='student', invite_code='')
		response = self.verify_latest_code()
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'کد دعوت مربی را وارد کنید')
		self.assertTrue(self.client.session.get('otp_signup_verified'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_invalid_invite_can_be_corrected_without_reusing_otp(self):
		self.request_code(role='student', invite_code='bad code !')
		self.assertEqual(self.verify_latest_code().status_code, 200)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'این کد دعوت پیدا نشد')
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})
		self.assertRedirects(response, reverse('account'))
		student = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(CoachStudent.objects.filter(coach=self.inviter_profile, student=student).exists())

	def test_existing_student_login_does_not_require_or_redeem_an_invite(self):
		student = get_user_model().objects.create_user(phone=self.phone)
		self.request_code(role='student', invite_code='stale autofill !')
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))
		self.assertEqual(int(self.client.session['_auth_user_id']), student.pk)
		self.assertFalse(CoachStudent.objects.filter(student=student).exists())
		self.invite.refresh_from_db()
		self.assertEqual(self.invite.uses, 0)

	def test_verified_signup_invite_step_expires_after_five_minutes(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		session = self.client.session
		session['otp_signup_verified_at'] = (timezone.now() - timedelta(minutes=6)).timestamp()
		session.save()

		response = self.client.post(reverse('phone_auth:verify_otp'), {'code': self.invite.code})

		self.assertRedirects(response, reverse('phone_auth:login'))
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_verified_signup_invite_step_stops_after_five_invalid_attempts(self):
		self.request_code(role='student', invite_code='')
		self.verify_latest_code()

		for attempt in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': 'NOPE2345'})
			if attempt < 4:
				self.assertEqual(response.status_code, 200)
			else:
				self.assertRedirects(response, reverse('phone_auth:login'))

		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())
		self.assertNotIn('otp_signup_verified', self.client.session)

	def test_otp_does_not_sign_in_an_inactive_existing_account(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_active=False,
		)
		self.request_code()

		response = self.verify_latest_code()

		self.assertEqual(response.status_code, 200)
		self.assertNotIn('_auth_user_id', self.client.session)
		self.assertNotIn('otp_phone', self.client.session)
		user.refresh_from_db()
		self.assertFalse(user.is_active)

	def test_invalid_code_attempts_are_persisted_and_code_is_consumed(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)

		for _ in range(5):
			response = self.client.post(reverse('phone_auth:verify_otp'), {'code': '00000'})
			self.assertEqual(response.status_code, 200)

		otp.refresh_from_db()
		self.assertEqual(otp.attempts, 5)
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_expired_code_is_consumed_without_creating_user(self):
		self.request_code()
		otp = OTPCode.objects.get(phone=self.phone)
		otp.expires_at = timezone.now() - timedelta(seconds=1)
		otp.save(update_fields=['expires_at'])

		self.verify_latest_code()

		otp.refresh_from_db()
		self.assertTrue(otp.is_used)
		self.assertFalse(get_user_model().objects.filter(phone=self.phone).exists())

	def test_phone_cooldown_limits_resend(self):
		self.request_code()
		response = self.client.post(reverse('phone_auth:send_otp'))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(OTPCode.objects.filter(phone=self.phone).count(), 1)

	def test_otp_login_preserves_safe_next_for_incomplete_profile(self):
		self.request_code(next_url='/store/')
		response = self.verify_latest_code()

		self.assertRedirects(response, '/store/')
		user = get_user_model().objects.get(phone=self.phone)
		self.assertFalse(user.is_profile_complete)
		self.assertFalse(user.has_usable_password())
		self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)


	def test_completing_the_profile_later_keeps_the_user_signed_in(self):
		self.request_code()
		response = self.verify_latest_code()
		self.assertRedirects(response, reverse('account'))

		response = self.client.post(reverse('phone_auth:complete_profile'), {
			'name': 'هنرجوی آزمایشی',
			'city': 'کرج',
		})

		self.assertRedirects(response, reverse('account'))
		user = get_user_model().objects.get(phone=self.phone)
		self.assertTrue(user.is_profile_complete)
		self.assertEqual(user.city, 'کرج')
		self.assertFalse(user.has_usable_password())
		response = self.client.get(reverse('account'))
		self.assertTrue(response.wsgi_request.user.is_authenticated)


	def test_legacy_set_password_endpoint_redirects_to_otp_login(self):
		user = get_user_model().objects.create_user(phone=self.phone)
		self.client.force_login(user)

		response = self.client.get(reverse('phone_auth:set_password'))

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertFalse(user.has_usable_password())


	def test_existing_phone_account_keeps_its_role_and_password_hash(self):
		user = get_user_model().objects.create_user(
			phone=self.phone,
			role=get_user_model().Role.STUDENT,
			is_profile_complete=True,
			password='Existing-Password-914!',
		)
		original_password_hash = user.password
		self.request_code(role='coach')

		response = self.verify_latest_code()

		self.assertRedirects(response, reverse('account'))
		user.refresh_from_db()
		self.assertEqual(user.pk, int(self.client.session['_auth_user_id']))
		self.assertEqual(user.role, get_user_model().Role.STUDENT)
		self.assertEqual(user.password, original_password_hash)


	def test_legacy_phone_less_staff_can_still_authenticate_by_username(self):
		staff = get_user_model().objects.create_user(
			username='legacy-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)

		self.assertIsNone(staff.phone)
		self.assertEqual(
			authenticate(username='legacy-staff', password='Existing-Admin-Password-914!'),
			staff,
		)

	def test_logout_remains_post_only_and_clears_session(self):
		self.request_code()
		self.verify_latest_code()
		response = self.client.post('/accounts/logout/')

		self.assertRedirects(response, '/')
		self.assertNotIn('_auth_user_id', self.client.session)


@override_settings(SMS_BACKEND='accounts.sms.FakeSMSBackend')
class OTPOnlyLoginTests(TestCase):
        phone = '09123456780'

        def setUp(self):
                cache.clear()
                FakeSMSBackend.messages.clear()

        def test_login_page_defaults_to_otp_and_has_no_password_field(self):
                response = self.client.get(reverse('phone_auth:login'), {'next': '/store/cart/'})

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'tp-sms-login-form')
                self.assertContains(response, 'name="next_url"')
                self.assertContains(response, 'value="/store/cart/"')
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'ورود با رمز')

        def test_posting_a_password_to_login_starts_otp_instead_of_authenticating(self):
                response = self.client.post(reverse('phone_auth:login'), {
                        'phone': self.phone,
                        'password': 'Ignored-Password-914!',
                })

                self.assertRedirects(response, reverse('phone_auth:verify_otp'))
                self.assertNotIn('_auth_user_id', self.client.session)
                self.assertEqual(len(FakeSMSBackend.messages), 1)

        def test_legacy_password_reset_endpoints_redirect_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:password_reset'))
                self.assertRedirects(response, reverse('phone_auth:login'))

                response = self.client.get(reverse('phone_auth:password_reset_confirm'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_legacy_set_password_endpoint_redirects_logged_out_users_to_otp_login(self):
                response = self.client.get(reverse('phone_auth:set_password'))
                self.assertRedirects(response, reverse('phone_auth:login'))

        def test_profile_completion_form_does_not_ask_for_or_change_password(self):
                user = get_user_model().objects.create_user(
                        phone=self.phone,
                        is_profile_complete=False,
                )
                self.client.force_login(user)
                response = self.client.get(reverse('phone_auth:complete_profile'))

                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'name="password"')
                self.assertNotContains(response, 'name="password_confirm"')
                self.assertNotContains(response, 'name="role"')

                response = self.client.post(reverse('phone_auth:complete_profile'), {
                        'name': 'بدون رمز',
                        'city': 'تهران',
                        'role': 'coach',  # untrusted extra input must not change the stored role
                })

                self.assertRedirects(response, reverse('account'))
                user.refresh_from_db()
                self.assertTrue(user.is_profile_complete)
                self.assertEqual(user.role, get_user_model().Role.STUDENT)
                self.assertFalse(user.has_usable_password())


class CoachSignupLeadTests(TestCase):
	def test_new_coach_account_creates_one_open_lead(self):
		user = get_user_model().objects.create_user(
			phone='09120000001',
			is_profile_complete=False,
			role=get_user_model().Role.COACH,
		)

		lead = SignupLead.objects.get(user=user)

		self.assertEqual(lead.status, SignupLead.Status.NEW)
		self.assertEqual(lead.assigned_to, None)
		self.assertEqual(SignupLead.objects.filter(user=user).count(), 1)

	def test_student_account_does_not_create_call_center_lead(self):
		user = get_user_model().objects.create_user(phone='09120000002')

		self.assertFalse(SignupLead.objects.filter(user=user).exists())

	def test_lead_admin_is_hidden_from_non_call_center_user(self):
		staff = get_user_model().objects.create_user(
			username='unassigned-staff',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		self.client.force_login(staff)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 403)

	def test_call_center_member_can_manage_leads_and_see_new_count(self):
		coach = get_user_model().objects.create_user(
			phone='09120000003',
			role=get_user_model().Role.COACH,
		)
		operator = get_user_model().objects.create_user(
			username='call-agent',
			password='Existing-Admin-Password-914!',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_changelist'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'سرنخ‌های جدید مربی: 1')
		self.assertContains(response, coach.phone)


class UserDeletionTests(TestCase):
	def test_admin_can_delete_a_coach_together_with_its_lead(self):
		# Regression: the lead admin used to refuse every delete, and Django
		# checks that permission for each cascaded object too — which made
		# coach accounts impossible to delete from the admin.
		staff = get_user_model().objects.create_superuser(
			phone='09120000180',
			password='Safe-Training-Password-914!',
		)
		coach = get_user_model().objects.create_user(
			phone='09120000181',
			role=get_user_model().Role.COACH,
		)
		self.assertTrue(SignupLead.objects.filter(user=coach).exists())
		self.client.force_login(staff)

		url = reverse('admin:accounts_user_delete', args=[coach.pk])
		self.assertEqual(self.client.get(url).status_code, 200)

		response = self.client.post(url, {'post': 'yes'})

		self.assertRedirects(response, reverse('admin:accounts_user_changelist'))
		self.assertFalse(get_user_model().objects.filter(phone='09120000181').exists())
		self.assertFalse(SignupLead.objects.filter(user__phone='09120000181').exists())

	def test_a_call_center_member_without_user_delete_rights_cannot_delete_a_lead(self):
		# Leads follow user deletion: the permission mirrors deleting the
		# account the lead belongs to, nothing more.
		coach = get_user_model().objects.create_user(
			phone='09120000182',
			role=get_user_model().Role.COACH,
		)
		lead = SignupLead.objects.get(user=coach)
		operator = get_user_model().objects.create_user(
			phone='09120000183',
			is_staff=True,
		)
		group, _ = Group.objects.get_or_create(name='call_center')
		operator.groups.add(group)
		self.client.force_login(operator)

		response = self.client.get(reverse('admin:accounts_signuplead_delete', args=[lead.pk]))

		self.assertEqual(response.status_code, 403)


class AccountPageTests(TestCase):
	def test_guest_still_sees_the_role_chooser(self):
		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'مسیرت را انتخاب کن')

	def test_student_page_renders_the_quick_links(self):
		user = get_user_model().objects.create_user(
			phone='09120000010',
			first_name='هنرجوی آزمایشی',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'هنرجوی آزمایشی')
		self.assertContains(response, reverse('orders:list'))
		self.assertContains(response, reverse('gems:history'))
		self.assertContains(response, reverse('club:course_list'))

	def test_incomplete_profile_has_an_optional_dashboard_link(self):
		user = get_user_model().objects.create_user(
			phone='09120000012',
			is_profile_complete=False,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, reverse('phone_auth:complete_profile'))

	def test_phone_is_shown_when_no_name_is_set(self):
		user = get_user_model().objects.create_user(
			phone='09120000011',
			is_profile_complete=True,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('account'))

		self.assertContains(response, '۰۹۱۲۰۰۰۰۰۱۱')  # Persian digits of the phone



class OTPRateLimitTests(SimpleTestCase):
	def setUp(self):
		self.temp_dir = TemporaryDirectory()
		self.addCleanup(self.temp_dir.cleanup)
		settings_override = override_settings(OTP_RATE_LIMIT_DIR=self.temp_dir.name)
		settings_override.enable()
		self.addCleanup(settings_override.disable)

	def test_send_cooldown_is_shared_by_calls_using_the_same_private_store(self):
		claim_otp_send('09123456789', '192.0.2.10')

		with self.assertRaises(RateLimitExceeded):
			claim_otp_send('09123456789', '192.0.2.11')

		state_file = Path(self.temp_dir.name) / 'otp-send-rate-limit.json'
		self.assertTrue(state_file.is_file())

	def test_five_per_hour_limit_is_applied_after_cooldown_window(self):
		clock = [1000, 1061, 1122, 1183, 1244, 1305]
		with patch('accounts.otp_rate_limit.time.time', side_effect=clock):
			for _ in range(5):
				claim_otp_send('09123456789', '192.0.2.20')
			with self.assertRaises(RateLimitExceeded):
				claim_otp_send('09123456789', '192.0.2.20')

	def test_rate_limit_storage_uses_private_permissions(self):
		claim_otp_send('09123456789', '192.0.2.30')
		root = Path(self.temp_dir.name)
		self.assertEqual(stat.S_IMODE(root.stat().st_mode), 0o700)
		self.assertEqual(
			stat.S_IMODE((root / 'otp-send-rate-limit.lock').stat().st_mode),
			0o600,
		)
		self.assertEqual(
			stat.S_IMODE((root / 'otp-send-rate-limit.json').stat().st_mode),
			0o600,
		)

	def test_corrupt_rate_limit_state_fails_closed(self):
		claim_otp_send('09123456789', '192.0.2.40')
		(Path(self.temp_dir.name) / 'otp-send-rate-limit.json').write_text('{broken', encoding='utf-8')

		with self.assertRaises(ImproperlyConfigured):
			claim_otp_send('09123456780', '192.0.2.41')
