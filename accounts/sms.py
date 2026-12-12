import logging
import re
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

logger = logging.getLogger(__name__)


class SMSDeliveryError(Exception):
    """The configured gateway refused the message or could not be reached."""


class MeliPayamakError(SMSDeliveryError):
    """MeliPayamak answered, but not in a way that delivers a message."""


class ConsoleSMSBackend:
    def send_otp(self, phone, code):
        if not settings.DEBUG:
            raise ImproperlyConfigured('Console SMS delivery is only available in DEBUG mode.')
        logger.warning('DEV OTP for %s: %s', phone[-4:].rjust(len(phone), '*'), code)

    def send_text(self, phone, message):
        if not settings.DEBUG:
            raise ImproperlyConfigured('Console SMS delivery is only available in DEBUG mode.')
        logger.warning('DEV SMS to %s: %s', phone[-4:].rjust(len(phone), '*'), message)


class FakeSMSBackend:
    messages = []
    texts = []

    def send_otp(self, phone, code):
        self.messages.append((phone, code))

    def send_text(self, phone, message):
        self.texts.append((phone, message))


def _describe(data):
    """Return a bounded provider error description safe for UI/log output."""
    if not isinstance(data, dict):
        return 'MeliPayamak rejected the request.'
    if data.get('status'):
        return str(data['status'])[:300]
    errors = data.get('errors')
    if isinstance(errors, dict):
        parts = [
            f'{key}: {", ".join(str(item) for item in values)}'
            for key, values in errors.items()
            if isinstance(values, list)
        ]
        if parts:
            return f'{data.get("title", "Invalid request")} ({"; ".join(parts)})'[:300]
    if data.get('title'):
        return str(data['title'])[:300]
    return 'MeliPayamak rejected the request.'


def _redact(text):
    """Remove console endpoint keys from any provider/transport error text."""
    for url in (settings.MELIPAYAMAK_OTP_URL, settings.MELIPAYAMAK_ADVANCED_URL):
        if not isinstance(url, str) or not url:
            continue
        text = text.replace(url, 'https://console.melipayamak.com/api/send/...')
        try:
            key = urlsplit(url).path.rstrip('/').rsplit('/', 1)[-1]
        except ValueError:
            key = ''
        if key:
            text = text.replace(key, '<console-key>')
    return text[:500]


class MeliPayamakSMSBackend:
    """Client for MeliPayamak console OTP and advanced-message APIs."""

    timeout = 15
    _OTP_PREFIX = '/api/send/otp/'
    _ADVANCED_PREFIX = '/api/send/advanced/'
    _HOST = 'console.melipayamak.com'

    def send_otp(self, phone, code):
        data = self._post(settings.MELIPAYAMAK_OTP_URL, {'to': phone}, self._OTP_PREFIX)
        delivered = data.get('code')
        if delivered is None:
            raise MeliPayamakError(_redact(_describe(data)))
        delivered = str(delivered).strip()
        if not re.fullmatch(r'[0-9]{4,8}', delivered):
            raise MeliPayamakError('MeliPayamak returned an OTP with an unsupported format.')
        return delivered

    def send_text(self, phone, message):
        sender = settings.MELIPAYAMAK_SENDER
        if not sender:
            raise ImproperlyConfigured('Set MELIPAYAMAK_SENDER before sending advanced SMS.')
        data = self._post(settings.MELIPAYAMAK_ADVANCED_URL, {
            'from': sender,
            'to': [phone],
            'text': message,
        }, self._ADVANCED_PREFIX)
        if not data.get('recIds'):
            raise MeliPayamakError(_redact(_describe(data)))
        return list(data['recIds'])

    def delivery_status(self, rec_ids):
        status_path = '/api/receive/status/'
        advanced_url = settings.MELIPAYAMAK_ADVANCED_URL
        self._validate_endpoint(advanced_url, self._ADVANCED_PREFIX)
        key = urlsplit(advanced_url).path.rsplit('/', 1)[-1]
        url = f'https://{self._HOST}{status_path}{key}'
        rec_ids = [int(receipt) for receipt in rec_ids]
        data = self._post(url, {'recIds': rec_ids}, status_path)
        statuses = data.get('results') or []
        codes = data.get('resultsAsCode') or []
        return [
            {
                'rec_id': receipt,
                'code': codes[index] if index < len(codes) else None,
                'status': statuses[index] if index < len(statuses) else '',
            }
            for index, receipt in enumerate(rec_ids)
        ]

    def _validate_endpoint(self, url, expected_path):
        if not isinstance(url, str) or not url:
            raise ImproperlyConfigured('MeliPayamak endpoint is not configured.')
        try:
            parsed = urlsplit(url)
            port = parsed.port
        except ValueError:
            raise ImproperlyConfigured('The configured MeliPayamak endpoint is invalid.') from None
        token = parsed.path[len(expected_path):] if parsed.path.startswith(expected_path) else ''
        valid = (
            parsed.scheme == 'https'
            and parsed.hostname == self._HOST
            and parsed.username is None
            and parsed.password is None
            and port in (None, 443)
            and not parsed.query
            and not parsed.fragment
            and bool(token)
            and '/' not in token
            and not any(ch.isspace() for ch in token)
        )
        if not valid:
            raise ImproperlyConfigured('The configured MeliPayamak endpoint is invalid.')
        return url

    def _post(self, url, payload, endpoint_path):
        url = self._validate_endpoint(url, endpoint_path)
        try:
            response = requests.post(
                url,
                json=payload,
                timeout=self.timeout,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            raise MeliPayamakError(_redact(f'{type(exc).__name__}: {exc}')) from None

        # A redirect is not proof of provider acceptance. Never follow it when
        # the URL path contains a private console key.
        if not 200 <= response.status_code < 300:
            try:
                error_data = response.json()
            except ValueError:
                error_data = None
            if isinstance(error_data, dict):
                detail = _redact(_describe(error_data))
            else:
                detail = f'HTTP {response.status_code}'
            raise MeliPayamakError(f'MeliPayamak request failed ({detail}).')

        try:
            data = response.json()
        except ValueError:
            raise MeliPayamakError(
                f'MeliPayamak answered with HTTP {response.status_code} and a non-JSON body.'
            ) from None
        if not isinstance(data, dict):
            raise MeliPayamakError('MeliPayamak answered with an unexpected payload.')
        return data
