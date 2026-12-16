from tempfile import TemporaryDirectory

from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from accounts.sms import FakeSMSBackend


class OTPFrontendContractTests(SimpleTestCase):
    def setUp(self):
        self.rate_limit_dir = TemporaryDirectory()
        self.addCleanup(self.rate_limit_dir.cleanup)
        FakeSMSBackend.messages.clear()
        self.settings_override = override_settings(
            SMS_BACKEND='accounts.sms.FakeSMSBackend',
            OTP_RATE_LIMIT_DIR=self.rate_limit_dir.name,
        )
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)

    def test_verification_page_uses_fresh_eight_slot_assets(self):
        login_response = self.client.post(reverse('phone_auth:sms_login'), {
            'phone': '09123456789',
            'role': 'coach',
        })
        self.assertEqual(login_response.status_code, 302)

        response = self.client.get(reverse('phone_auth:verify_otp'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-tp-otp-slot="7"')
        self.assertContains(response, 'v=20261216-otp-4-8-v1-3')
        self.assertNotContains(response, 'v=20261205-otp-six-digit-v1-2')
