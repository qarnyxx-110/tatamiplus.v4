from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from accounts.auth_services import OTPInvalid, consume_otp, send_otp
from accounts.forms import OTPVerifyForm
from accounts.models import OTPCode
from accounts.sms import MeliPayamakError, MeliPayamakSMSBackend


OTP_URL = 'https://console.melipayamak.com/api/send/otp/test-console-key'
ADVANCED_URL = 'https://console.melipayamak.com/api/send/advanced/test-console-key'
SENDER = '50004001166638'
PHONE = '09123456789'


@override_settings(
    SMS_BACKEND='accounts.sms.MeliPayamakSMSBackend',
    MELIPAYAMAK_OTP_URL=OTP_URL,
    MELIPAYAMAK_ADVANCED_URL=ADVANCED_URL,
    MELIPAYAMAK_SENDER=SENDER,
)
class MeliPayamakBackendTests(SimpleTestCase):
    def mock_post(self, status_code=200, payload=None, side_effect=None):
        response = Mock()
        response.status_code = status_code
        response.json.return_value = payload if payload is not None else {}
        patcher = patch('accounts.sms.requests.post')
        self.addCleanup(patcher.stop)
        post = patcher.start()
        if side_effect is not None:
            post.side_effect = side_effect
        else:
            post.return_value = response
        return post

    def test_otp_returns_the_code_generated_by_the_provider(self):
        post = self.mock_post(payload={'code': '711270', 'status': 'عملیات موفق'})

        code = MeliPayamakSMSBackend().send_otp(PHONE, '000000')

        self.assertEqual(code, '711270')
        post.assert_called_once_with(OTP_URL, json={'to': PHONE}, timeout=15, allow_redirects=False)

    def test_otp_rejects_missing_or_malformed_code(self):
        self.mock_post(payload={'status': 'کد ارسال نشد'})
        with self.assertRaises(MeliPayamakError):
            MeliPayamakSMSBackend().send_otp(PHONE, '000000')

        for invalid_code in ('1234', '12345', '1234567', '12345678', 'ABC123'):
            with self.subTest(code=invalid_code):
                response = Mock(status_code=200)
                response.json.return_value = {'code': invalid_code, 'status': 'عملیات موفق'}
                with patch('accounts.sms.requests.post', return_value=response):
                    with self.assertRaises(MeliPayamakError):
                        MeliPayamakSMSBackend().send_otp(PHONE, '000000')

    def test_http_200_with_provider_error_is_not_treated_as_success(self):
        self.mock_post(payload={'status': 'ارسال نشده'})
        with self.assertRaisesMessage(MeliPayamakError, 'ارسال نشده'):
            MeliPayamakSMSBackend().send_otp(PHONE, '000000')

    def test_advanced_sms_uses_recipient_array_and_sender_line(self):
        post = self.mock_post(payload={'recIds': [12345], 'status': 'عملیات موفق'})

        MeliPayamakSMSBackend().send_text(PHONE, 'پیام آزمایشی')

        post.assert_called_once_with(
            ADVANCED_URL,
            json={'from': SENDER, 'to': [PHONE], 'text': 'پیام آزمایشی'},
            timeout=15,
            allow_redirects=False,
        )

    def test_advanced_sms_requires_receipt_and_sender(self):
        self.mock_post(payload={'status': 'ارسال نشده'})
        with self.assertRaisesMessage(MeliPayamakError, 'ارسال نشده'):
            MeliPayamakSMSBackend().send_text(PHONE, 'پیام آزمایشی')

        with override_settings(MELIPAYAMAK_SENDER=''):
            with self.assertRaises(ImproperlyConfigured):
                MeliPayamakSMSBackend().send_text(PHONE, 'پیام آزمایشی')

    def test_missing_endpoint_and_untrusted_host_fail_closed(self):
        with override_settings(MELIPAYAMAK_OTP_URL=''):
            with self.assertRaises(ImproperlyConfigured):
                MeliPayamakSMSBackend().send_otp(PHONE, '000000')
        unsafe_urls = (
            'https://attacker.invalid/collect/key',
            'https://console.melipayamak.com.evil.invalid/api/send/otp/key',
            'https://user:pass@console.melipayamak.com/api/send/otp/key',
            'http://console.melipayamak.com/api/send/otp/key',
            'https://console.melipayamak.com/api/send/otp/key?next=https://attacker.invalid',
        )
        for unsafe_url in unsafe_urls:
            with self.subTest(url=unsafe_url), override_settings(MELIPAYAMAK_OTP_URL=unsafe_url):
                with self.assertRaises(ImproperlyConfigured):
                    MeliPayamakSMSBackend().send_otp(PHONE, '000000')

    def test_redirect_is_rejected_and_not_followed(self):
        post = self.mock_post(status_code=302, payload={'code': '711270'})
        with self.assertRaises(MeliPayamakError):
            MeliPayamakSMSBackend().send_otp(PHONE, '000000')
        post.assert_called_once_with(
            OTP_URL, json={'to': PHONE}, timeout=15, allow_redirects=False
        )

    def test_request_exception_does_not_expose_console_key(self):
        import requests

        self.mock_post(side_effect=requests.ConnectionError(
            'connection refused: /api/send/otp/test-console-key'
        ))
        with self.assertRaises(MeliPayamakError) as caught:
            MeliPayamakSMSBackend().send_otp(PHONE, '000000')
        self.assertNotIn('test-console-key', str(caught.exception))
        self.assertIsNone(caught.exception.__cause__)


@override_settings(
    SMS_BACKEND='accounts.sms.MeliPayamakSMSBackend',
    MELIPAYAMAK_OTP_URL=OTP_URL,
    MELIPAYAMAK_ADVANCED_URL=ADVANCED_URL,
    MELIPAYAMAK_SENDER=SENDER,
)
class MeliPayamakOTPFlowTests(TestCase):
    def setUp(self):
        self.rate_limit_dir = TemporaryDirectory()
        self.addCleanup(self.rate_limit_dir.cleanup)
        rate_limit_settings = override_settings(OTP_RATE_LIMIT_DIR=self.rate_limit_dir.name)
        rate_limit_settings.enable()
        self.addCleanup(rate_limit_settings.disable)
        cache.clear()

    @patch('accounts.sms.requests.post')
    def test_hash_stored_is_for_the_exact_six_digit_code_sent_by_gateway(self, post):
        response = Mock(status_code=200)
        response.json.return_value = {'code': '711270', 'status': 'عملیات موفق'}
        post.return_value = response

        otp = send_otp(PHONE)

        self.assertTrue(otp.verify('711270'))
        self.assertFalse(otp.verify('000000'))

    def test_only_exactly_six_digit_codes_are_valid_in_current_backend_form(self):
        for code in ('711270', '۱۲۳۴۵۶', '١٢٣٤٥٦'):
            with self.subTest(code=code):
                form = OTPVerifyForm({'code': code})
                self.assertTrue(form.is_valid(), form.errors)
        for code in ('123', '1234', '12345', '1234567', '12345678', 'ABC123'):
            with self.subTest(code=code):
                form = OTPVerifyForm({'code': code})
                self.assertFalse(form.is_valid())

    def test_service_rejects_non_six_digit_codes_without_burning_otp(self):
        otp = OTPCode.objects.create(
            phone=PHONE,
            code_hash=OTPCode.digest(PHONE, '711270'),
            expires_at=timezone.now() + timedelta(seconds=120),
        )
        for code in ('1234', '12345', '1234567', '12345678'):
            with self.subTest(code=code), self.assertRaises(OTPInvalid):
                consume_otp(PHONE, code)

        otp.refresh_from_db()
        self.assertEqual(otp.attempts, 0)
        self.assertFalse(otp.is_used)

    def test_missing_sms_backend_does_not_consume_rate_limit_slot(self):
        with override_settings(SMS_BACKEND=''):
            with self.assertRaises(ImproperlyConfigured):
                send_otp(PHONE)

        state_file = Path(self.rate_limit_dir.name) / 'otp-send-rate-limit.json'
        self.assertFalse(state_file.exists())

    def test_failed_gateway_send_does_not_create_or_invalidate_an_otp(self):
        previous = OTPCode.objects.create(
            phone=PHONE,
            code_hash=OTPCode.digest(PHONE, '123456'),
            expires_at=timezone.now() + timedelta(seconds=120),
        )
        response = Mock(status_code=200)
        response.json.return_value = {'status': 'ارسال نشده'}

        with patch('accounts.sms.requests.post', return_value=response):
            with self.assertRaises(MeliPayamakError):
                send_otp(PHONE)

        previous.refresh_from_db()
        self.assertFalse(previous.is_used)
        self.assertEqual(OTPCode.objects.filter(phone=PHONE).count(), 1)
